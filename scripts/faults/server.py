"""Local-only HTTP server serving fault-injection practice pages (stdlib only).

Always binds exclusively to 127.0.0.1 and never opens a browser automatically.
"""
from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

HOST = "127.0.0.1"
FAULTS: tuple[str, ...] = ("none", "popup", "rename", "slow", "move", "disabled", "error")
TEMPLATE_PATH = Path(__file__).resolve().parent / "index.html"


def render_page(fault: str) -> str:
    """Render the practice HTML page for one fault mode."""
    if fault not in FAULTS:
        raise ValueError(f"Unknown fault mode: {fault!r}")
    next_label = "继续" if fault == "rename" else "下一步"
    submit_label = "确认领取" if fault == "rename" else "提交申请"
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    return (
        html.replace("__FAULT__", fault)
        .replace("__NEXT_LABEL__", next_label)
        .replace("__SUBMIT_LABEL__", submit_label)
    )


class FaultServer:
    """Running 127.0.0.1 fault-injection HTTP server with thread-safe event logging."""

    def __init__(self, port: int = 0) -> None:
        self._lock = threading.Lock()
        self._events: list[dict[str, Any]] = []
        self._stopped = False
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                # Silence noisy stderr access logs during tests.
                return

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                if parsed.path in ("/", "/index.html"):
                    qs = parse_qs(parsed.query)
                    fault = qs.get("fault", ["none"])[0]
                    if fault not in FAULTS:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"不支持的故障类型：{fault}"})
                        return
                    body = render_page(fault).encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if parsed.path == "/events":
                    self._send_json(HTTPStatus.OK, {"events": parent.events()})
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到页面"})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                if parsed.path != "/event":
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "未找到接口"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                raw = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "JSON 格式错误"})
                    return
                if not isinstance(data, dict) or not isinstance(data.get("name"), str) or not data["name"].strip():
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "缺少事件名称 name"})
                    return

                parent.record_event(data["name"].strip(), data.get("detail", {}))
                self._send_json(HTTPStatus.OK, {"ok": True})

        # Strictly bind to loopback only.
        self._httpd = ThreadingHTTPServer((HOST, int(port)), _Handler)
        self.host = HOST
        self.port = int(self._httpd.server_address[1])
        self.url = f"http://{self.host}:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def record_event(self, name: str, detail: Any = None) -> None:
        with self._lock:
            self._events.append(
                {
                    "time": round(time.time(), 6),
                    "name": name,
                    "detail": detail if detail is not None else {},
                }
            )

    def events(self) -> list[dict[str, Any]]:
        """Return a snapshot copy of recorded events (time, name, detail)."""
        with self._lock:
            return [dict(item) for item in self._events]

    def stop(self) -> None:
        """Shut down the HTTP server and release its listening socket."""
        if self._stopped:
            return
        self._stopped = True
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=2.0)

    def __enter__(self) -> "FaultServer":
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()


def start(port: int = 0) -> FaultServer:
    """Start the local-only fault simulation server on 127.0.0.1."""
    return FaultServer(port=port)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="启动本机故障模拟练习网页（不会自动打开浏览器）")
    ap.add_argument("--port", type=int, default=0, help="监听端口（默认 0 自动分配，仅限 127.0.0.1）")
    args = ap.parse_args(argv)
    srv = start(port=args.port)
    print(f"已启动：{srv.url}/?fault=none （按 Ctrl+C 停止）", flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
