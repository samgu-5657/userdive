"""A practice page for trying the voice control: two buttons that work and one that stays grey, so that a command to
press it runs for some seconds and can be stopped by voice without any effect. This computer only.

    .venv\\Scripts\\python.exe scripts\\voice_practice.py          # prints the address, counts clicks; Ctrl+C ends it
"""
from __future__ import annotations

import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>语音练习页</title>
<style>body{font:22px "Microsoft YaHei",sans-serif;padding:50px;transition:background .2s}button{font:inherit;padding:16px 34px;margin:14px}
.on{background:#ffe9a8}</style><h1>语音练习页</h1><p id="s">灯现在是关着的</p>
<button id="a">开灯</button><button id="b">关灯</button><button disabled>抽奖</button>
<script>const set=(on)=>{document.body.className=on?"on":"";s.textContent=on?"灯现在是亮着的":"灯现在是关着的";fetch(on?"/on":"/off",{method:"POST"})}
a.onclick=()=>set(true);b.onclick=()=>set(false)</script></html>""".encode()


class Practice:
    def __init__(self, port: int = 0, said=print):
        class Handler(BaseHTTPRequestHandler):
            def _answer(self, body: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                self._answer(PAGE)

            def do_POST(self) -> None:  # noqa: N802
                if self.path in ("/on", "/off"):
                    outer.clicks.append(self.path[1:])
                    said(f"{time.strftime('%H:%M:%S')} 网页收到点击：{'开灯' if self.path == '/on' else '关灯'}（共 {len(outer.clicks)} 次）", flush=True)
                self._answer(b"")

            def log_message(self, *a) -> None:
                pass
        outer, self.clicks = self, []
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    page = Practice()
    print(page.url, flush=True)
    try:
        page.server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
