"""Local model client for an OpenAI-compatible llama.cpp server.

Local only: the base URL must be loopback (or private LAN with allow_lan). There is no fallback to
any other provider; when the server is unavailable every call raises ModelUnavailableError.
This module only sends requests and parses responses. It never executes model output.
"""
from __future__ import annotations

import json
import queue
import re
import socket
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Sequence

import httpx

from .config import ModelClientConfig
from .thinking import fitted
from .exceptions import (CapabilityError, ConfigError, ModelClientError, ModelHTTPError, ModelResponseError,
                         ModelTimeoutError, ModelUnavailableError, RequestCancelledError)
from .images import describe_data_url
from .schemas import ChatResult, EndpointCheck, JsonResult, ModelInfo, ServerHealth, Timings, Usage
from .streaming import ChatStream

Message = dict[str, Any]
StatusCallback = Callable[[str, dict], None]

_VALID_ROLES = {"system", "user", "assistant", "tool"}
_RESERVED_BODY_KEYS = {"messages", "stream", "model"}


# ---------------------------------------------------------------- request validation helpers
def inspect_messages(messages: Sequence[Message]) -> list[dict]:
    """Validate messages and return metadata of every image part (in order).

    Rejects images pasted as text, non-data-URL images (no remote fetching), and anything that is
    not PNG/JPEG.
    """
    if not isinstance(messages, (list, tuple)) or not messages:
        raise ValueError("messages must be a non-empty list")
    images: list[dict] = []
    for i, m in enumerate(messages):
        if not isinstance(m, dict) or m.get("role") not in _VALID_ROLES:
            raise ValueError(f"message {i}: invalid or missing role")
        c = m.get("content")
        if isinstance(c, str):
            if c.lstrip().startswith("data:image/"):
                raise ValueError(f"message {i}: image data passed as plain text; send it as an image_url part")
        elif isinstance(c, list):
            for j, p in enumerate(c):
                kind = p.get("type") if isinstance(p, dict) else None
                if kind == "text":
                    if not isinstance(p.get("text"), str):
                        raise ValueError(f"message {i} part {j}: text must be a string")
                    if p["text"].lstrip().startswith("data:image/"):
                        raise ValueError(f"message {i} part {j}: image data passed as text")
                elif kind == "image_url":
                    iu = p.get("image_url")
                    url = iu.get("url") if isinstance(iu, dict) else None
                    if not isinstance(url, str) or not url.startswith("data:"):
                        raise ValueError(f"message {i} part {j}: only local base64 data URLs are allowed")
                    try:
                        images.append(describe_data_url(url))
                    except Exception as e:  # noqa: BLE001
                        raise ValueError(f"message {i} part {j}: {e}") from e
                else:
                    raise ValueError(f"message {i} part {j}: unsupported content part type {kind!r}")
        elif c is None and m["role"] == "assistant" and m.get("tool_calls"):
            pass
        else:
            raise ValueError(f"message {i}: content must be a string or a list of content parts")
    return images


def sanitize(obj: Any) -> Any:
    """Deep copy with base64 image payloads replaced by a short description (for logs/results)."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "url" and isinstance(v, str) and v.startswith("data:"):
                out[k] = f"<{v.split(',', 1)[0]} {len(v)} chars>"
            else:
                out[k] = sanitize(v)
        return out
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return obj


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S)


def parse_json_content(text: str) -> Any:
    s = text.strip()
    m = _FENCE.match(s)
    if m:
        s = m.group(1)
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise ModelResponseError(f"model did not return valid JSON: {e}", raw=text) from e


def parse_models(payload: dict) -> list[ModelInfo]:
    legacy = {}
    for x in payload.get("models") or []:
        for key in (x.get("model"), x.get("name")):
            if key:
                legacy[key] = x
    out = []
    for e in payload.get("data") or []:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        meta = e.get("meta") or {}
        arch = e.get("architecture") or {}
        caps = (legacy.get(e["id"]) or {}).get("capabilities") or []
        if not caps:
            for a in e.get("aliases") or []:
                caps = (legacy.get(a) or {}).get("capabilities") or caps
        out.append(ModelInfo(
            id=e["id"], aliases=list(e.get("aliases") or []), owned_by=e.get("owned_by"),
            input_modalities=list(arch.get("input_modalities") or []), capabilities=list(caps),
            n_ctx=meta.get("n_ctx"), n_ctx_train=meta.get("n_ctx_train"), n_params=meta.get("n_params"),
            size_bytes=meta.get("size"), raw=e))
    if not out:
        for name, x in legacy.items():
            if name == x.get("model") or not x.get("model"):
                out.append(ModelInfo(id=name, capabilities=list(x.get("capabilities") or []), raw=x))
    return out


def _error_message(text: str) -> str:
    try:
        j = json.loads(text)
        e = j.get("error", j)
        return (e.get("message") if isinstance(e, dict) else str(e)) or text[:300]
    except (ValueError, AttributeError):
        return text[:300]


# ---------------------------------------------------------------- client
class LocalModelClient:
    """Synchronous client (thread-safe for concurrent requests; httpx.Client pools connections)."""

    def __init__(self, config: ModelClientConfig | None = None, *, transport: httpx.BaseTransport | None = None,
                 status_callback: StatusCallback | None = None):
        self.config = config or ModelClientConfig.load()
        c = self.config
        headers = {"Authorization": f"Bearer {c.api_key}"} if c.api_key else {}
        self._new_http = lambda: httpx.Client(
            timeout=httpx.Timeout(connect=c.connect_timeout, read=c.read_timeout, write=c.write_timeout,
                                  pool=c.connect_timeout),
            headers=headers, transport=transport,
            trust_env=False)  # ignore system proxy settings: requests must go straight to the local server
        self._http = self._new_http()
        self.stop_when: Callable[[], bool] | None = None     # asked again and again while chat() waits: give up now?
        self._status_callback = status_callback
        self._model: str | None = c.model
        self._health: tuple[float, ServerHealth] | None = None
        self._log_lock = threading.Lock()
        self._log_dir = Path(c.raw_log_dir) if c.raw_log_dir else None

    # ------------------------------------------------------------ lifecycle
    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "LocalModelClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ health / models
    def health(self) -> ServerHealth:
        """Probe /health, /v1/models and /props. Never raises for an offline server."""
        c = self.config
        checks: dict[str, EndpointCheck] = {}
        errors: list[str] = []
        timeout = httpx.Timeout(c.connect_timeout, read=c.health_timeout)

        def probe(name: str, url: str) -> Any:
            path = httpx.URL(url).path
            t0 = time.perf_counter()
            try:
                r = self._http.get(url, timeout=timeout)
            except httpx.HTTPError as e:
                checks[name] = EndpointCheck(path, False, None, None, f"{type(e).__name__}: {e}")
                errors.append(f"{path}: {type(e).__name__}: {e}")
                return None
            ms = round((time.perf_counter() - t0) * 1000, 2)
            ok = r.status_code == 200
            checks[name] = EndpointCheck(path, ok, r.status_code, ms, None if ok else _error_message(r.text))
            if not ok:
                errors.append(f"{path}: HTTP {r.status_code} {_error_message(r.text)}")
            try:
                return r.json()
            except ValueError:
                errors.append(f"{path}: response is not JSON")
                return None

        probe("health", c.server_root + "/health")
        hc = checks["health"]
        if hc.status_code is None:
            h = ServerHealth(False, "offline", c.base_url, checks, errors=errors)
            self._health = (time.monotonic(), h)
            return h
        status = "ok" if hc.ok else ("loading" if hc.status_code == 503 else "error")
        models_payload = probe("models", c.base_url + "/models")
        props = probe("props", c.server_root + "/props")
        models = parse_models(models_payload) if isinstance(models_payload, dict) else []
        props = props if isinstance(props, dict) else {}
        current = self._select_model(models)
        vision: bool | None = None
        mods = props.get("modalities")
        if isinstance(mods, dict) and "vision" in mods:
            vision = bool(mods["vision"])
        elif current is not None:
            vision = current.supports_images
        n_ctx = (props.get("default_generation_settings") or {}).get("n_ctx") or (current.n_ctx if current else None)
        h = ServerHealth(
            online=status == "ok", status=status, base_url=c.base_url, checks=checks, models=models,
            model_id=current.id if current else None, model_path=props.get("model_path"), vision=vision,
            n_ctx=n_ctx, build_info=props.get("build_info"), errors=errors)
        self._health = (time.monotonic(), h)
        return h

    def _select_model(self, models: list[ModelInfo]) -> ModelInfo | None:
        if not models:
            return None
        if self._model:
            for m in models:
                if self._model == m.id or self._model in m.aliases:
                    return m
            return None
        return models[0]

    def capabilities(self, max_age_s: float | None = None) -> ServerHealth:
        """Cached health (refreshed after capability_cache_s)."""
        age = self.config.capability_cache_s if max_age_s is None else max_age_s
        if self._health is None or time.monotonic() - self._health[0] > age or not self._health[1].online:
            return self.health()
        return self._health[1]

    def ensure_online(self) -> ServerHealth:
        h = self.health()
        if not h.online:
            raise ModelUnavailableError(
                f"local model server {self.config.base_url} is {h.status}: {'; '.join(h.errors) or 'no details'}. "
                "No other model provider is used.")
        return h

    def list_models(self) -> list[ModelInfo]:
        r = self._send("GET", self.config.base_url + "/models",
                       timeout=httpx.Timeout(self.config.connect_timeout, read=self.config.health_timeout))
        if r.status_code != 200:
            raise self._http_error(r.status_code, r.text)
        try:
            models = parse_models(r.json())
        except ValueError as e:
            raise ModelResponseError("GET /v1/models returned non-JSON", raw=r.text[:2000]) from e
        if not models:
            raise ModelResponseError("GET /v1/models returned no models", raw=r.text[:2000])
        return models

    def resolve_model(self) -> str:
        """Model id sent in requests: the configured/selected id, else the first id from /v1/models."""
        if self._model:
            return self._model
        h = self.capabilities()
        if not h.online:
            raise ModelUnavailableError(
                f"local model server {self.config.base_url} is {h.status} ({'; '.join(h.errors) or 'no details'}). "
                "No other model provider is used.")
        if not h.model_id:
            raise ModelResponseError("server reported no model id in /v1/models")
        return h.model_id

    def use_model(self, model_id: str) -> ModelInfo:
        """Switch the model id used for requests. Must be one the server lists (id or alias)."""
        for m in self.list_models():
            if model_id == m.id or model_id in m.aliases:
                self._model = m.id
                self._health = None
                return m
        raise ConfigError(f"model {model_id!r} is not served by {self.config.base_url}")

    @property
    def current_model(self) -> str | None:
        return self._model

    # ------------------------------------------------------------ chat
    def _prepare(self, messages: Sequence[Message], *, stream: bool, temperature: float | None,
                 max_tokens: int | None, stop: str | Sequence[str] | None, response_format: dict | None,
                 seed: int | None, extra: dict | None) -> tuple[dict, list[dict]]:
        images = inspect_messages(messages)
        if images:
            h = self.capabilities()
            if not h.online:
                raise ModelUnavailableError(f"local model server is {h.status}")
            if h.vision is not True:
                raise CapabilityError(
                    f"the loaded model ({h.model_id}) does not report image input "
                    f"(vision={h.vision}); refusing to send {len(images)} image(s)")
        body: dict[str, Any] = {"model": self.resolve_model(), "messages": list(messages), "stream": stream}
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = int(max_tokens)
        if stop:
            stops = [stop] if isinstance(stop, str) else list(stop)
            if not all(isinstance(s, str) and s for s in stops):
                raise ValueError("stop must be a non-empty string or a list of non-empty strings")
            body["stop"] = stops
        if response_format is not None:
            body["response_format"] = response_format
        if seed is not None:
            body["seed"] = seed
        if stream:
            body["stream_options"] = {"include_usage": True}
        extra = fitted(body["model"], body["messages"], extra)
        if extra:
            bad = _RESERVED_BODY_KEYS & set(extra)
            if bad:
                raise ValueError(f"extra cannot override {sorted(bad)}")
            body.update(extra)
        return body, images

    def chat(self, messages: Sequence[Message], *, temperature: float | None = 0.0, max_tokens: int | None = 512,
             stop: str | Sequence[str] | None = None, response_format: dict | None = None, seed: int | None = None,
             extra: dict | None = None, timeout: float | None = None) -> ChatResult:
        """Non-streaming chat completion."""
        body, images = self._prepare(messages, stream=False, temperature=temperature, max_tokens=max_tokens,
                                     stop=stop, response_format=response_format, seed=seed, extra=extra)
        self._emit("request_sent", {"stream": False, "images": len(images)})
        t0 = time.perf_counter()
        try:
            send = self._send_watched if self.stop_when else self._send
            r = send("POST", self.config.base_url + "/chat/completions", json_body=body,
                     timeout=self._timeout(timeout))
            latency = time.perf_counter() - t0
            if r.status_code != 200:
                raise self._http_error(r.status_code, r.text)
            try:
                payload = r.json()
            except ValueError as e:
                raise ModelResponseError("chat completion returned non-JSON", raw=r.text[:2000]) from e
            result = self._result_from_json(payload, latency, body, images)
        except ModelClientError as e:
            self._emit("error", {"error": str(e)})
            self._log("chat", body, None, e)
            raise
        self._emit("done", {"latency_s": result.latency_s, "completion_tokens": result.completion_tokens})
        self._log("chat", body, result, None)
        return result

    def stream_chat(self, messages: Sequence[Message], *, on_delta: Callable[[str], None] | None = None,
                    temperature: float | None = 0.0, max_tokens: int | None = 512,
                    stop: str | Sequence[str] | None = None, response_format: dict | None = None,
                    seed: int | None = None, extra: dict | None = None, timeout: float | None = None) -> ChatStream:
        """Streaming chat completion (SSE). The request starts when the returned stream is iterated."""
        body, images = self._prepare(messages, stream=True, temperature=temperature, max_tokens=max_tokens,
                                     stop=stop, response_format=response_format, seed=seed, extra=extra)
        url = self.config.base_url + "/chat/completions"
        t = self._timeout(timeout)
        return ChatStream(open_response=lambda: self._open_stream(url, body, t), request=sanitize(body),
                          images=images, model=body["model"], on_delta=on_delta, on_status=self._emit,
                          on_finish=lambda res, err: self._log("stream", body, res, err))

    def ask(self, messages: Sequence[Message], **kwargs) -> ChatResult:
        """Chat using the configured default mode (config.stream)."""
        if self.config.stream:
            on_delta = kwargs.pop("on_delta", None)
            return self.stream_chat(messages, on_delta=on_delta, **kwargs).result()
        kwargs.pop("on_delta", None)
        return self.chat(messages, **kwargs)

    def chat_json(self, messages: Sequence[Message], *, schema: dict | None = None, mode: str = "json_object",
                  schema_name: str = "response", **kwargs) -> JsonResult:
        """Grammar-constrained JSON output. mode: 'json_object' (optional schema) or 'json_schema'.

        Use for agent-side tools/planning only. UI-TARS GUI actions should stay in the model's native
        Thought/Action format (see model_client.uitars) instead of being forced into JSON.
        """
        if mode == "json_object":
            rf: dict[str, Any] = {"type": "json_object"}
            if schema is not None:
                rf["schema"] = schema
        elif mode == "json_schema":
            if schema is None:
                raise ValueError("json_schema mode needs a schema")
            rf = {"type": "json_schema", "json_schema": {"name": schema_name, "schema": schema, "strict": True}}
        else:
            raise ValueError("mode must be 'json_object' or 'json_schema'")
        res = self.chat(messages, response_format=rf, **kwargs)
        return JsonResult(res, parse_json_content(res.content))

    # ------------------------------------------------------------ transport helpers
    def _timeout(self, read: float | None) -> httpx.Timeout | None:
        if read is None:
            return None
        c = self.config
        return httpx.Timeout(connect=c.connect_timeout, read=read, write=c.write_timeout, pool=c.connect_timeout)

    def _backoff(self, attempt: int) -> None:
        if self.config.retry_backoff:
            time.sleep(self.config.retry_backoff * (2 ** attempt))

    def _send_watched(self, method: str, url: str, **kw) -> httpx.Response:
        """The same, but given up as soon as stop_when() says so. Reading a picture takes seconds and a "stop" must not wait
        for it. The connection is this request's own: closing it tells the server to stop as well."""
        if self.stop_when():
            raise RequestCancelledError("request cancelled")
        done: queue.SimpleQueue = queue.SimpleQueue()
        sockets: list[socket.socket] = []

        def trace(event: str, info: dict) -> None:
            if event == "connection.connect_tcp.complete":
                sockets.append(info["return_value"].get_extra_info("socket"))

        def work() -> None:
            try:
                with self._new_http() as own:
                    done.put((self._send(method, url, http=own, extensions={"trace": trace}, **kw), None))
            except BaseException as e:  # noqa: BLE001 - raised again by whoever waits
                done.put((None, e))
        threading.Thread(target=work, daemon=True, name="model-call").start()
        while True:
            try:
                r, error = done.get(timeout=0.05)
            except queue.Empty:
                if self.stop_when():
                    for s in list(sockets):
                        try:
                            s.shutdown(socket.SHUT_RDWR)     # wakes the waiting thread and tells the server
                        except OSError:
                            pass
                    raise RequestCancelledError("request cancelled") from None
                continue
            if error is not None:
                raise error
            return r

    def _send(self, method: str, url: str, *, json_body: dict | None = None, timeout: httpx.Timeout | None = None,
              http: httpx.Client | None = None, extensions: dict | None = None) -> httpx.Response:
        """One request with retries for connect failures and HTTP 503 only (nothing was generated yet)."""
        attempt = 0
        kw: dict[str, Any] = {"timeout": timeout if timeout is not None else httpx.USE_CLIENT_DEFAULT}
        if json_body is not None:
            kw["json"] = json_body
        if extensions:
            # what is given here replaces the client's own: the timeout has to be named again
            kw["extensions"] = {**extensions, "timeout": (timeout or self._http.timeout).as_dict()}
        while True:
            try:
                r = (http or self._http).request(method, url, **kw)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                if attempt >= self.config.max_retries:
                    raise ModelUnavailableError(
                        f"cannot connect to the local model server at {url} ({type(e).__name__}: {e}) "
                        f"after {attempt + 1} attempt(s). No other model provider is used.") from e
                self._backoff(attempt)
                attempt += 1
                continue
            except httpx.TimeoutException as e:
                raise ModelTimeoutError(f"{type(e).__name__} waiting for {url}") from e
            except httpx.HTTPError as e:
                raise ModelUnavailableError(f"connection to {url} failed: {type(e).__name__}: {e}") from e
            if r.status_code == 503 and attempt < self.config.max_retries:
                self._backoff(attempt)
                attempt += 1
                continue
            return r

    def _open_stream(self, url: str, body: dict, timeout: httpx.Timeout | None) -> tuple[Any, httpx.Response]:
        attempt = 0
        while True:
            cm = self._http.stream("POST", url, json=body,
                                   timeout=timeout if timeout is not None else httpx.USE_CLIENT_DEFAULT)
            try:
                resp = cm.__enter__()
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                if attempt >= self.config.max_retries:
                    raise ModelUnavailableError(
                        f"cannot connect to the local model server at {url} ({type(e).__name__}) "
                        f"after {attempt + 1} attempt(s). No other model provider is used.") from e
                self._backoff(attempt)
                attempt += 1
                continue
            except httpx.TimeoutException as e:
                raise ModelTimeoutError(f"{type(e).__name__} waiting for {url}") from e
            except httpx.HTTPError as e:
                raise ModelUnavailableError(f"connection to {url} failed: {type(e).__name__}: {e}") from e
            if resp.status_code != 200:
                text = resp.read().decode("utf-8", "replace")
                cm.__exit__(None, None, None)
                if resp.status_code == 503 and attempt < self.config.max_retries:
                    self._backoff(attempt)
                    attempt += 1
                    continue
                raise self._http_error(resp.status_code, text)
            return cm, resp

    @staticmethod
    def _http_error(status: int, text: str) -> ModelClientError:
        if status == 503:
            return ModelUnavailableError(f"local model server unavailable (HTTP 503): {_error_message(text)}")
        return ModelHTTPError(status, _error_message(text), text[:4000])

    @staticmethod
    def _result_from_json(payload: dict, latency: float, body: dict, images: list[dict]) -> ChatResult:
        choices = payload.get("choices") if isinstance(payload, dict) else None
        if not choices:
            raise ModelResponseError("chat completion has no choices", raw=payload)
        msg = choices[0].get("message") or {}
        return ChatResult(
            content=msg.get("content") or "", finish_reason=choices[0].get("finish_reason"),
            model=payload.get("model"), usage=Usage.from_dict(payload.get("usage")),
            timings=Timings.from_dict(payload.get("timings")), latency_s=latency, streamed=False,
            tool_calls=msg.get("tool_calls"), reasoning=msg.get("reasoning_content"), images=images,
            raw=payload, request=sanitize(body))

    def _emit(self, state: str, info: dict) -> None:
        if self._status_callback:
            try:
                self._status_callback(state, info)
            except Exception:  # noqa: BLE001 - status display must never break inference
                pass

    def _log(self, kind: str, body: dict, result: ChatResult | None, error: BaseException | None) -> None:
        if self._log_dir is None:
            return
        rec: dict[str, Any] = {"ts": datetime.now().isoformat(timespec="milliseconds"), "kind": kind,
                               "base_url": self.config.base_url, "request": sanitize(body),
                               "error": None if error is None else f"{type(error).__name__}: {error}"}
        if result is not None:
            rec["response"] = {
                "content": result.content, "finish_reason": result.finish_reason, "model": result.model,
                "usage": asdict(result.usage) if result.usage else None,
                "timings": asdict(result.timings) if result.timings else None,
                "latency_s": round(result.latency_s, 4), "first_token_s": result.first_token_s,
                "headers_s": result.headers_s, "chunks": result.chunks, "cancelled": result.cancelled,
                "images": result.images,
                "raw": result.raw if not result.streamed else {"last_chunks": (result.raw or [])[-2:]}}
        line = json.dumps(rec, ensure_ascii=False, default=str)
        with self._log_lock:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            with (self._log_dir / f"model_calls_{datetime.now():%Y%m%d}.jsonl").open("a", encoding="utf-8") as f:
                f.write(line + "\n")
