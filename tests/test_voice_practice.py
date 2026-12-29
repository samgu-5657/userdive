"""The practice page for voice: only on this computer, counts what was clicked; its buttons are told apart by name."""
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "scripts"))

from locator import Locator  # noqa: E402
from voice_practice import Practice  # noqa: E402


def test_clicks_are_counted():
    p = Practice(said=lambda *a, **k: None)
    threading.Thread(target=p.server.serve_forever, daemon=True).start()
    try:
        assert p.url.startswith("http://127.0.0.1:") and "抽奖" in urllib.request.urlopen(p.url).read().decode()
        for path in ("on", "off", "other"):
            urllib.request.urlopen(p.url + path, data=b"")
        assert p.clicks == ["on", "off"]
    finally:
        p.server.shutdown()
        p.server.server_close()


def test_buttons_are_found_without_looking_at_the_picture():
    def el(name, kind, x):
        return {"name": name, "control_type": kind, "rect": (x, 300, x + 100, 350)}
    els = [el("语音练习页", "Document", 0), el("灯现在是关着的", "Text", 0), el("开灯", "Button", 200), el("关灯", "Button", 400), el("抽奖", "Button", 600),
           el("点一下开灯按钮", "Text", 0), el("点一下关灯按钮", "Text", 0), el("点一下抽奖按钮", "Text", 0)]       # what the page tells the user to say
    for name in ("开灯", "关灯", "抽奖"):
        for said in (name, name + "按钮"):
            assert Locator(None).locate(said, els).name == name
