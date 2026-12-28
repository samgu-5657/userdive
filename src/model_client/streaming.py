"""Server-Sent Events parsing and a cancellable streaming chat handle."""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, Iterable, Iterator

import httpx

from .exceptions import (ModelClientError, ModelResponseError, ModelTimeoutError, ModelUnavailableError,
                         RequestCancelledError)
from .schemas import ChatResult, Timings, Usage


def iter_sse_events(lines: Iterable[str]) -> Iterator[str]:
    """Yield the data payload of each SSE event. Handles comments, multi-line data and missing
    trailing blank line; ignores event/id/retry fields."""
    data: list[str] = []
    for line in lines:
        if line == "":
            if data:
                yield "\n".join(data)
                data = []
            continue
        if line.startswith(":"):
            continue
        name, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if name == "data":
            data.append(value)
    if data:
        yield "\n".join(data)


OpenFn = Callable[[], tuple[Any, httpx.Response]]


class ChatStream:
    """Lazy, single-use streaming request. Iterating yields text deltas as they arrive.

    * ``cancel()`` may be called from any thread: it closes the HTTP response, which makes the
      server stop generating. Iteration then raises RequestCancelledError (with partial_text).
      While the server is still processing the prompt (before response headers arrive) the
      request cannot be interrupted at the socket level; cancellation takes effect as soon as
      the headers arrive.
    * Leaving a ``with`` block or calling ``close()`` before completion cancels the request.
    * ``result()`` drains the stream and returns a ChatResult (also after cancel / error, with
      the partial text, ``cancelled`` and ``error`` set).
    """

    def __init__(self, *, open_response: OpenFn, request: dict, images: list[dict], model: str | None,
                 on_delta: Callable[[str], None] | None = None,
                 on_status: Callable[[str, dict], None] | None = None,
                 on_finish: Callable[[ChatResult, BaseException | None], None] | None = None):
        self._open = open_response
        self._request = request
        self._images = images
        self._model = model
        self._on_delta = on_delta
        self._on_status = on_status
        self._on_finish = on_finish
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._cm: Any = None
        self._resp: httpx.Response | None = None
        self._gen: Iterator[str] | None = None
        self._parts: list[str] = []
        self._chunks: list[dict] = []
        self._finish_reason: str | None = None
        self._usage: Usage | None = None
        self._timings: Timings | None = None
        self._result: ChatResult | None = None
        self.headers_s: float | None = None

    # ------------------------------------------------------------ public API
    def __iter__(self) -> Iterator[str]:
        if self._gen is None:
            self._gen = self._run()
        return self._gen

    def __enter__(self) -> "ChatStream":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @property
    def finished(self) -> bool:
        return self._result is not None

    def text(self) -> str:
        return "".join(self._parts)

    def cancel(self) -> None:
        self._cancel.set()
        with self._lock:
            resp = self._resp
        if resp is not None:
            try:
                resp.close()
            except Exception:  # noqa: BLE001 - closing from another thread may race; the flag is what matters
                pass

    def close(self) -> None:
        if self._result is None:
            self.cancel()
        if self._gen is not None:
            self._gen.close()

    def result(self) -> ChatResult:
        for _ in self:
            pass
        if self._result is None:  # never started (closed before iteration)
            raise RequestCancelledError("stream closed before it started")
        return self._result

    # ------------------------------------------------------------ internals
    def _emit(self, state: str, info: dict | None = None) -> None:
        if self._on_status:
            try:
                self._on_status(state, info or {})
            except Exception:  # noqa: BLE001 - UI callbacks must not break inference
                pass

    def _close_response(self) -> None:
        with self._lock:
            cm, self._cm, self._resp = self._cm, None, None
        if cm is not None:
            try:
                cm.__exit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass

    def _cancelled_error(self, msg: str = "request cancelled") -> RequestCancelledError:
        return RequestCancelledError(msg, partial_text=self.text())

    def _run(self) -> Iterator[str]:
        t0 = time.perf_counter()
        first: float | None = None
        done = False
        err: BaseException | None = None
        try:
            if self._cancel.is_set():
                raise self._cancelled_error("cancelled before start")
            self._emit("request_sent", {"stream": True})
            cm, resp = self._open()
            self.headers_s = time.perf_counter() - t0
            with self._lock:
                self._cm, self._resp = cm, resp
            if self._cancel.is_set():
                raise self._cancelled_error("cancelled while waiting for the server")
            self._emit("waiting_first_token", {"headers_s": self.headers_s})
            for data in iter_sse_events(resp.iter_lines()):
                if self._cancel.is_set():
                    raise self._cancelled_error()
                if data.strip() == "[DONE]":
                    done = True
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError as e:
                    raise ModelResponseError(f"invalid JSON in SSE event: {data[:200]!r}", raw=data) from e
                if isinstance(chunk, dict) and chunk.get("error"):
                    e_ = chunk["error"]
                    msg = e_.get("message") if isinstance(e_, dict) else str(e_)
                    raise ModelResponseError(f"server error during streaming: {msg}", raw=chunk)
                self._chunks.append(chunk)
                self._model = chunk.get("model") or self._model
                if chunk.get("usage"):
                    self._usage = Usage.from_dict(chunk["usage"])
                if chunk.get("timings"):
                    self._timings = Timings.from_dict(chunk["timings"])
                for choice in chunk.get("choices") or []:
                    if choice.get("finish_reason"):
                        self._finish_reason = choice["finish_reason"]
                    text = (choice.get("delta") or {}).get("content") or ""
                    if text:
                        if first is None:
                            first = time.perf_counter() - t0
                            self._emit("generating", {"first_token_s": first})
                        self._parts.append(text)
                        if self._on_delta:
                            self._on_delta(text)
                        yield text
            if self._cancel.is_set():
                raise self._cancelled_error()
            if not done and self._finish_reason is None:
                raise ModelUnavailableError("stream ended before the server finished the response")
            done = True
        except ModelClientError as e:
            err = e
            raise
        except httpx.TimeoutException as e:
            err = self._cancelled_error() if self._cancel.is_set() else ModelTimeoutError(
                f"no data from the local model server within the read timeout ({type(e).__name__})")
            raise err from e
        except (httpx.HTTPError, httpx.StreamError) as e:
            err = self._cancelled_error() if self._cancel.is_set() else ModelUnavailableError(
                f"stream interrupted: {type(e).__name__}: {e}")
            raise err from e
        except Exception as e:  # noqa: BLE001
            if self._cancel.is_set():
                err = self._cancelled_error()
                raise err from e
            err = e
            raise
        finally:
            self._close_response()
            self._finalize(t0, first, done, err)

    def _finalize(self, t0: float, first: float | None, done: bool, err: BaseException | None) -> None:
        cancelled = isinstance(err, RequestCancelledError) or (not done and err is None)
        res = ChatResult(
            content=self.text(), finish_reason=self._finish_reason, model=self._model, usage=self._usage,
            timings=self._timings, latency_s=time.perf_counter() - t0, streamed=True, first_token_s=first,
            headers_s=self.headers_s, chunks=len(self._chunks), cancelled=cancelled,
            error=None if err is None else f"{type(err).__name__}: {err}", images=self._images,
            raw=self._chunks, request=self._request)
        self._result = res
        self._emit("cancelled" if cancelled else ("error" if err else "done"),
                   {"latency_s": res.latency_s, "first_token_s": first, "chunks": res.chunks})
        if self._on_finish:
            try:
                self._on_finish(res, err)
            except Exception:  # noqa: BLE001
                pass
