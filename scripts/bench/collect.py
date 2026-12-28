"""Collect scenes for the element-location benchmark (milestone M2): a screenshot plus its UI Automation elements.

    .venv\\Scripts\\python.exe scripts\\bench\\collect.py [--scenes browser meeting travel vscode explorer notepad]

REAL windows are opened and closed (keep your hands off; Ctrl+Alt+Shift+S stops). Browser and VS Code run
with a throw-away profile, Explorer shows a temp folder, Notepad a temp file (close Notepad first).
Scenes stay on this computer in logs/bench (ignored by git). Before a picture is stored, everything
outside the window is painted over, and so are the user's own Notepad tabs and Explorer's navigation pane.
"""
from __future__ import annotations

import argparse
import dataclasses
import functools
import json
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "live_actions")]

from PIL import Image, ImageDraw  # noqa: E402

from executor import ExecutorConfig, ExecutorController, SafetyState, win32  # noqa: E402
from executor.own_tab import OwnTab  # noqa: E402
from test_live_launch import ISOLATED_ARGS, remove_profile, wait_for  # noqa: E402

OUT = ROOT / "logs" / "bench"
PAGES = Path(__file__).with_name("pages")                    # each page.html is a scene of that name
CANVAS = {"canvas_play": [30, 30, 120, 44, "#2f7d4f", "播放"], "canvas_pause": [180, 30, 120, 44, "#8a5a00", "暂停"],
          "canvas_export": [330, 30, 150, 44, "#2b5fb3", "导出图片"], "canvas_zoom_in": [560, 30, 44, 44, "#555555", "+"],
          "canvas_zoom_out": [620, 30, 44, 44, "#555555", "-"], "canvas_undo": [30, 120, 120, 44, "#6a3fa0", "撤销"],
          "canvas_layers": [180, 120, 150, 44, "#a03f5c", "图层设置"], "canvas_help": [740, 160, 120, 40, "#3f8fa0", "查看教程"]}


class Failed(Exception):
    pass


def ok(r, what):
    if not r.success:
        raise Failed(f"{what}: {r.error_code}")
    return r


def masked(image: Image.Image, region, window, hide) -> Image.Image:
    """Only the window, minus the hidden rectangles; the picture keeps its full-screen size and coordinates."""
    out = Image.new("RGB", image.size, (96, 96, 96))
    box = (window[0] - region.left, window[1] - region.top, window[2] - region.left, window[3] - region.top)
    box = (max(box[0], 0), max(box[1], 0), min(box[2], image.width), min(box[3], image.height))
    out.paste(image.crop(box), box[:2])
    draw = ImageDraw.Draw(out)
    for left, top, right, bottom in hide:
        draw.rectangle((left - region.left, top - region.top, right - region.left - 1, bottom - region.top - 1),
                       fill=(200, 200, 200))
    return out


def covered(rect, hide) -> bool:
    x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    return any(a <= x < c and b <= y < d for a, b, c, d in hide)


def store(ctl, name: str, hwnd: int, hide=lambda els: [], extra=lambda els: {}) -> None:
    ctl.safety.allowed_windows = {hwnd}
    ok(ctl.focus_window(hwnd, allow_repeat=True), "focus")
    time.sleep(1.2)                                          # animations, late toolbars
    if win32.foreground() != hwnd:
        raise Failed("the window is not in front")
    els = ok(ctl.execute({"action": "uia_snapshot", "parameters": {"hwnd": hwnd}}), "uia_snapshot").data["elements"]
    cap = ok(ctl.screenshot(), "screenshot").data["capture"]
    window = ok(ctl.get_window_bounds(hwnd), "bounds").data["frame"]
    hidden = hide(els)
    truth = extra(els)
    OUT.mkdir(parents=True, exist_ok=True)
    masked(cap.image, cap.region, window, hidden).save(OUT / f"{name}.png")
    keep = [e for e in els if not covered(e["rect"], hidden)]
    r = cap.region
    (OUT / f"{name}.json").write_text(json.dumps({
        "scene": name, "region": [r.left, r.top, r.width, r.height], "window": list(window), "elements": keep,
        "extra_truth": truth, "hidden": len(hidden)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: {len(keep)} elements, {len(hidden)} areas painted over, extra targets {len(truth)}", flush=True)


def page_truth(html: str) -> dict:
    """Places drawn on the page's canvas, from its <script id="truth">: {key: [x, y, w, h]} in canvas pixels."""
    return json.loads(re.search(r'id="truth">(.*?)</script>', html, re.S).group(1))


def canvas_truth(canvas: dict, els) -> dict:
    box = next((e["rect"] for e in els if e["name"] == "bench-canvas"), None)
    if box is None:
        raise Failed("the canvas was not found in UI Automation")
    return {k: [box[0] + x, box[1] + y, box[0] + x + w, box[1] + y + h] for k, (x, y, w, h, *_) in canvas.items()}


def isolated(ctl, app: str, arg: str, mark: str, folder: Path):
    spec = ctl._apps.specs[app]
    ctl._apps.specs[app] = dataclasses.replace(spec, args=[f"--user-data-dir={folder / 'profile'}", *ISOLATED_ARGS[app]])
    try:
        hwnd = ok(ctl.launch_application(app, [arg]), f"launch {app}").data["hwnd"]
    finally:
        ctl._apps.specs[app] = spec
    if not wait_for(lambda: mark in win32.window_text(hwnd), 15):
        raise Failed(f"{app} does not show our content")
    return hwnd


def browser(ctl) -> None:
    source = Path(__file__).with_name("page.html").read_text(encoding="utf-8")
    web_page(ctl, "browser", source.replace("__CANVAS__", json.dumps(CANVAS, ensure_ascii=False)), CANVAS)


def own_page(ctl, name: str) -> None:
    source = (PAGES / f"{name}.html").read_text(encoding="utf-8")
    web_page(ctl, name, source, page_truth(source))


def web_page(ctl, name: str, source: str, canvas: dict) -> None:
    title = f"LCA bench {uuid.uuid4().hex}"
    html = source.replace("__TITLE__", title).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    folder = Path(tempfile.mkdtemp(prefix=f"lca_edge_{uuid.uuid4().hex}_"))
    try:
        hwnd = isolated(ctl, "edge", f"http://127.0.0.1:{srv.server_port}/", title, folder)
        ok(ctl.maximize_window(hwnd), "maximize")
        # browsers build their UI Automation tree on first request: ask until the page is in it
        has_page = lambda: any(e["name"] == "bench-canvas" for e in ctl.execute(  # noqa: E731
            {"action": "uia_snapshot", "parameters": {"hwnd": hwnd}}).data.get("elements", []))
        if not wait_for(has_page, 15, 0.5):
            raise Failed("the page is not visible to UI Automation")
        store(ctl, name, hwnd, extra=functools.partial(canvas_truth, canvas))
        ok(ctl.close_window(hwnd), "close")
    finally:
        srv.shutdown()
        remove_profile(folder)


def vscode(ctl) -> None:
    folder = Path(tempfile.mkdtemp(prefix=f"lca_vscode_{uuid.uuid4().hex}_"))
    project = folder / f"shop_{uuid.uuid4().hex[:8]}"
    (project / "docs").mkdir(parents=True)
    for name, text in {"main.py": "def total(items):\n    return sum(items)\n", "README.md": "# Shop\n",
                       "config.json": "{}\n", "docs/guide.md": "# Guide\n"}.items():
        (project / name).write_text(text, encoding="utf-8")
    try:
        hwnd = isolated(ctl, "vscode", str(project), project.name, folder)
        ok(ctl.maximize_window(hwnd), "maximize")
        time.sleep(3)                                        # the workbench keeps loading after the title is set
        # Electron builds its UI Automation tree only after it was asked, and maybe not at all
        t0 = time.monotonic()
        names = lambda: [e["name"] for e in ctl.execute(  # noqa: E731
            {"action": "uia_snapshot", "parameters": {"hwnd": hwnd}}).data.get("elements", [])]
        full = wait_for(lambda: any("main.py" in n for n in names()), 12, 0.5)
        print(f"vscode: content in UI Automation: {full} after {time.monotonic() - t0:.1f} s", flush=True)
        store(ctl, "vscode", hwnd)
        ok(ctl.close_window(hwnd), "close")
    finally:
        remove_profile(folder)


def explorer(ctl) -> None:
    folder = Path.home() / "Documents" / f"lca_bench_{uuid.uuid4().hex[:8]}"
    folder.mkdir()                                           # ours: created here, removed below
    try:
        for d in ("合同", "照片", "旧版本"):
            (folder / d).mkdir()
        for f in ("报价单.txt", "会议记录.txt", "readme.txt", "预算 2026.csv"):
            (folder / f).write_text("bench", encoding="utf-8")
        before = {w["hwnd"] for w in ctl.list_windows().data["windows"]}
        ok(ctl.execute({"action": "file_open_in_explorer", "parameters": {"path": str(folder)}}), "open explorer")
        found = []

        def appeared():
            found[:] = [w["hwnd"] for w in ctl.list_windows().data["windows"] if w["hwnd"] not in before
                        and w["class_name"] == "CabinetWClass" and folder.name in w["title"]]
            return bool(found)
        if not wait_for(appeared, 10):
            raise Failed("no new Explorer window")
        hwnd = found[0]
        ctl.safety.owned_windows.add(hwnd)                   # a new window that shows our temp folder
        l, t, w, h = win32.virtual_screen()
        ok(ctl.execute({"action": "move_window", "parameters": {"hwnd": hwnd, "x": l + w // 3, "y": t + h // 5,
                                                                "width": 1500, "height": 950}}), "move")

        def navigation(els):                                 # shows the user's own folders and drives
            return [e["rect"] for e in els if e["control_type"] == "Tree"]
        store(ctl, "explorer", hwnd, hide=navigation)
        ok(ctl.close_window(hwnd), "close")
    finally:
        time.sleep(0.5)
        shutil.rmtree(folder, ignore_errors=True)


def notepad(ctl) -> None:
    if ctl.is_application_running("notepad").data.get("running") is not False:
        raise Failed("Notepad is running: close its window first")
    fd = Path(tempfile.mkdtemp(prefix="lca_bench_"))
    path = fd / f"lca_bench_{uuid.uuid4().hex[:8]}.txt"
    text = f"LCA marker {uuid.uuid4().hex}"
    path.write_text(text, encoding="utf-8")
    try:
        r = ok(ctl.launch_application("notepad", [str(path)]), "launch notepad")
        tab = OwnTab(ctl, r.data["hwnd"], path, text)
        tab.claim(r.data["shared_window"])

        def user_tabs(els):
            return [e["rect"] for e in els if e["control_type"] == "TabItem" and not e["name"].startswith(path.name)]
        store(ctl, "notepad", tab.hwnd, hide=user_tabs)
        tab.close()
    finally:
        shutil.rmtree(fd, ignore_errors=True)


SCENES = {"browser": browser, "vscode": vscode, "explorer": explorer, "notepad": notepad,
          **{p.stem: functools.partial(own_page, name=p.stem) for p in sorted(PAGES.glob("*.html"))}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", nargs="+", choices=SCENES, default=list(SCENES))
    a = ap.parse_args()
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=False)
    ctl.safety.allowed_windows = set()
    front = win32.foreground()
    failed = 0
    try:
        if ctl.start_hotkeys().errors:
            print("the emergency stop hotkey is not available")
            return 1
        for name in a.scenes:
            if ctl.safety.state is not SafetyState.RUNNING:
                print(f"stopped by the user ({ctl.safety.reason}); nothing more is opened")
                return 1
            try:
                SCENES[name](ctl)
            except Exception as e:  # noqa: BLE001 - one scene failing must not lose the others
                failed += 1
                print(f"{name}: FAILED - {type(e).__name__}: {e}", flush=True)
        return 1 if failed else 0
    finally:
        if ctl.safety.state is SafetyState.RUNNING:
            ctl.focus_window(front, allow_repeat=True)
        ctl.close()


if __name__ == "__main__":
    raise SystemExit(main())
