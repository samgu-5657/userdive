"""LIVE check that screenshot pixels and mouse coordinates are the same pixels (milestone M1).

Shows a small coloured window for a few seconds, finds it in screenshots and moves the mouse to the
edges found there. Nothing is clicked or typed. Screenshots stay in memory.
    $env:LCA_LIVE_ACTIONS = "1"
    .venv\\Scripts\\python.exe -m pytest -m live_actions tests\\live_actions\\test_live_capture.py
"""
from __future__ import annotations

import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import sim_input
from executor import ExecutorConfig, ExecutorController, SafetyState, win32

pytestmark = [pytest.mark.live_actions,
              pytest.mark.skipif(os.environ.get("LCA_LIVE_ACTIONS") != "1",
                                 reason="live action tests need LCA_LIVE_ACTIONS=1")]
ROOT = Path(__file__).resolve().parents[2]
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
COLOR, W, H = (255, 0, 254), 220, 140
PATCH = f"""
import ctypes, tkinter
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
import sys
r = tkinter.Tk(); r.overrideredirect(True); r.attributes("-topmost", True)
r.configure(bg="#{COLOR[0]:02x}{COLOR[1]:02x}{COLOR[2]:02x}")
r.geometry("{W}x{H}+%s+%s" % (sys.argv[1], sys.argv[2])); r.update()
print("READY", ctypes.windll.user32.GetAncestor(r.winfo_id(), 2), flush=True)
r.after(20000, r.destroy); r.mainloop()
"""


def find_patch(cap):
    """Bounding box of the patch colour in screen coordinates (right/bottom exclusive)."""
    import numpy as np
    hit = (np.asarray(cap.image) == COLOR).all(axis=2)
    ys, xs = hit.any(axis=1).nonzero()[0], hit.any(axis=0).nonzero()[0]
    if not len(xs):
        return None
    left, top = cap.to_screen(int(xs[0]), int(ys[0]))
    right, bottom = cap.to_screen(int(xs[-1]) + 1, int(ys[-1]) + 1)
    return [round(v) for v in (left, top, right, bottom)]


def test_screenshot_and_mouse_use_the_same_pixels():
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=False)
    ctl.safety.allowed_windows = set()                    # moving is allowed, clicking and typing are not
    cursor = win32.cursor_pos()
    l, t, w, h = win32.virtual_screen()
    rows = []
    try:
        for fx, fy in ((0.02, 0.03), (0.5, 0.5), (0.9, 0.85)):
            x, y = l + int(w * fx), t + int(h * fy)
            p = subprocess.Popen([sys.executable, "-c", PATCH, str(x), str(y)], stdout=subprocess.PIPE, text=True)
            try:
                word, hwnd = p.stdout.readline().split()
                assert word == "READY"
                time.sleep(0.4)
                full = ctl.screenshot()
                assert full.success, full.error_code
                box = find_patch(full.data["capture"])
                part = ctl.screenshot(region=[x - 30, y - 20, W + 60, H + 40])
                row = {"placed": [x, y, x + W, y + H], "found_full": box,
                       "found_region": find_patch(part.data["capture"]), "window_rect": list(win32.window_rect(int(hwnd))),
                       "full_ms": full.duration_ms, "region_ms": part.duration_ms, "mouse": []}
                rows.append(row)
                assert box is not None
                # corner pixels found in the image: just inside hits the window, one pixel further does not
                for px, py, inside in ((box[0], box[1], True), (box[2] - 1, box[3] - 1, True),
                                       (box[0] - 1, box[1], False), (box[2], box[3] - 1, False)):
                    r = ctl.move_to(px, py, allow_repeat=True)
                    assert r.success, r.error_code
                    under = win32.user32.GetAncestor(win32.user32.WindowFromPoint(wt.POINT(*win32.cursor_pos())), 2)
                    row["mouse"].append({"exact": win32.cursor_pos() == (px, py), "inside": inside,
                                         "hit": under == int(hwnd)})
            finally:
                p.kill()
                p.wait(5)
    finally:
        if ctl.safety.state is SafetyState.RUNNING:
            sim_input.move_cursor(*cursor)
        ctl.close()
        out = ROOT / "reports" / "runs" / f"m1_live_capture_{RUN_ID}.json"
        with out.open("x", encoding="utf-8") as f:
            json.dump({"run_id": RUN_ID, "screen": [l, t, w, h], "positions": rows}, f, indent=2)
    assert len(rows) == 3
    for row in rows:
        assert row["placed"] == row["found_full"] == row["found_region"] == row["window_rect"], row
        assert all(m["exact"] and m["hit"] == m["inside"] for m in row["mouse"]), row
