"""Phase 2 acceptance demo: Notepad + keyboard + hotkeys + UIA + safe mouse + abort.

    .venv\\Scripts\\python.exe scripts\\phase2_demo.py            # dry run: prints what would happen
    .venv\\Scripts\\python.exe scripts\\phase2_demo.py --live     # really does it (temp file, closed after)
    add --auto-stop to trigger the emergency stop programmatically during the slow typing step

Press Ctrl+Alt+Shift+S at any time to stop. Input is restricted to the Notepad window it opens.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from executor import ExecutorConfig, ExecutorController  # noqa: E402


def show(label, r):
    status = "DRY" if r.dry_run else ("OK " if r.success else "ERR")
    print(f"[{status}] {label:<28} {r.duration_ms:8.1f} ms  {r.error_code or ''} {r.error or ''}".rstrip())
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="really operate the desktop")
    ap.add_argument("--auto-stop", action="store_true", help="trigger the emergency stop automatically")
    a = ap.parse_args()

    ctl = ExecutorController(ExecutorConfig.load())          # dry-run by default
    if a.live:
        ctl.enable_live()
    hk = ctl.start_hotkeys()
    print(f"mode={'LIVE' if a.live else 'DRY-RUN'}  emergency stop: {ctl.config.emergency_stop_hotkey}  "
          f"hotkeys registered: {[c for c, _ in hk.registered.values()]} errors: {hk.errors}")
    original_fg = (ctl.get_active_window().data.get("window") or {}).get("hwnd")
    fd, path = tempfile.mkstemp(prefix="lca_demo_", suffix=".txt")
    os.close(fd)
    try:
        r = show("launch_application notepad", ctl.launch_application("notepad", [path]))
        hwnd = r.data.get("hwnd") if r.success and not r.dry_run else None
        if a.live and not hwnd:
            return 1
        if hwnd:
            ctl.safety.allowed_windows = {hwnd}
        show("activate_application", ctl.activate_application("notepad"))
        aw = show("get_active_window", ctl.get_active_window())
        print("    active window:", (aw.data.get("window") or {}).get("title"))
        doc = show("uia_find Document", ctl.execute({"action": "uia_find", "parameters": {
            "hwnd": hwnd or 0, "control_type": "Document"}})) if hwnd else None
        if doc and doc.success and doc.data["count"]:
            el = doc.data["elements"][0]
            print(f"    UIA control: {el['control_type']} class={el['class_name']} rect={el['rect']} "
                  f"enabled={el['enabled']} patterns={el['patterns']}")
            l, t, rr, b = el["rect"]
            show("move_to document", ctl.move_to((l + rr) // 2, (t + b) // 2))
            show("click document", ctl.click((l + rr) // 2, (t + b) // 2))
        show("type_text", ctl.type_text("你好，Local Computer Agent! Phase 2 demo.\n", target_hwnd=hwnd))
        if a.auto_stop:
            threading.Timer(0.5, lambda: ctl.emergency_stop("demo auto-stop")).start()
        r = show("type_text (slow, stoppable)", ctl.type_text("This line is typed slowly so it can be stopped. " * 3,
                                                              interval_ms=30, target_hwnd=hwnd))
        if r.error_code == "emergency_stop":
            print("    stopped by emergency stop; next action is refused:")
            show("move_to after stop", ctl.move_to(10, 10))
            ctl.safety.reset()
            print("    reset by the user")
        show("hotkey ctrl+s", ctl.hotkey("ctrl", "s", target_hwnd=hwnd))
        time.sleep(0.5)
        if a.live:
            print("    saved file content:", repr(Path(path).read_text(encoding="utf-8-sig")[:120]))
        if hwnd:
            show("close_window", ctl.close_window(hwnd))
    finally:
        if original_fg:
            ctl.focus_window(original_fg)
        ctl.close()
        for _ in range(10):
            try:
                Path(path).unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.2)
    print("metrics:", {k: (v["count"], v["p50_ms"]) for k, v in ctl.metrics.summary()["actions"].items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
