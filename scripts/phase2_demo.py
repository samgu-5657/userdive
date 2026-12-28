"""Phase 2 acceptance demo: Notepad + UIA + safe mouse + hotkeys + abort.

    .venv\\Scripts\\python.exe scripts\\phase2_demo.py                       # dry run: prints the plan
    .venv\\Scripts\\python.exe scripts\\phase2_demo.py --live                # really does it (temp file)
    .venv\\Scripts\\python.exe scripts\\phase2_demo.py --live --auto-stop    # also shows the emergency stop

Close Notepad first and keep your hands off mouse and keyboard; Ctrl+Alt+Shift+S stops at any time.

Notepad restores your previous tabs into the window it opens. The demo only sends input while its own
temp-file tab is provably the active one (see executor.own_tab), writes text through UI Automation (a
Chinese IME rewrites simulated typing in Notepad) and closes only its own tab. Any failed step ends the
demo without further input. Exit code: 0 only if every step succeeded.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from executor import ExecutorConfig, ExecutorController, SafetyState  # noqa: E402
from executor.own_tab import OwnTab, OwnTabError  # noqa: E402

TEXT = "你好，Local Computer Agent!\nPhase 2 demo 第二行：中文，标点。123 ABC\n"
DRAG_MS, STOP_AFTER_S = 2500, 0.8
PLAN = ["prove that the active tab is our temp file (title + full text); otherwise stop without input",
        "uia_set_value: write Chinese and English text, read it back",
        "move_to + click inside our document",
        f"slow drag inside our document ({DRAG_MS} ms, can be stopped; --auto-stop stops it)",
        "hotkey ctrl+s, verify the file on disk",
        "hotkey ctrl+w on our tab only, verify the other tabs are unchanged"]


class DemoFailed(Exception):
    pass


def show(label, r):
    status = "DRY" if r.dry_run else ("OK " if r.success else "ERR")
    print(f"[{status}] {label:<30} {r.duration_ms:8.1f} ms  {r.error_code or ''} {r.error or ''}".rstrip())
    return r


def must(label, r):
    if not show(label, r).success:
        raise DemoFailed(f"{label}: {r.error_code}")
    return r


def show_stop(ctl, tab, drag):
    """Emergency stop during a slow drag: it is interrupted, nothing stays held, new input is refused."""
    timer = threading.Timer(STOP_AFTER_S, lambda: ctl.emergency_stop("demo auto-stop"))
    timer.start()
    try:
        r = show("slow drag, stopped on purpose", drag())
    finally:
        timer.cancel()
    refused = show("move_to after the stop", ctl.move_to(10, 10))
    if ctl.safety.reason != "demo auto-stop":        # the user stopped it or took over: never undo that
        raise DemoFailed(f"halted by the user ({ctl.safety.reason})")
    if (r.error_code, refused.error_code) != ("emergency_stop", "emergency_stop"):
        raise DemoFailed("the emergency stop did not interrupt the drag and refuse the next action")
    if ctl.held_buttons or ctl.held_keys:
        raise DemoFailed("a button or key is still held after the stop")
    print("      stopped as expected, nothing held; reset by the demo that triggered it")
    ctl.safety.reset()
    tab.require()


def run_live(ctl, path: Path, marker: str, auto_stop: bool) -> None:
    r = must("launch_application notepad", ctl.launch_application("notepad", [str(path)]))
    hwnd = r.data["hwnd"]
    tab = OwnTab(ctl, hwnd, path, marker)
    tab.claim(r.data["shared_window"])
    print(f"      active tab is ours; other tabs in this window: {len(tab.others)}")
    ctl.safety.allowed_windows = {hwnd}
    must("activate_application", ctl.activate_application("notepad"))
    aw = must("get_active_window", ctl.get_active_window())
    if (aw.data.get("window") or {}).get("hwnd") != hwnd:
        raise DemoFailed("our Notepad window is not in front")
    doc = tab.document()
    print(f"      UIA control: {doc['control_type']} class={doc['class_name']} rect={doc['rect']} "
          f"patterns={doc['patterns']}")
    must("uia_set_value (read back)", tab.set_text(TEXT))
    left, top, right, bottom = doc["rect"]
    x, y = (left + right) // 2, (top + bottom) // 2
    must("move_to document", ctl.move_to(x, y))
    must("click document", ctl.click(x, y))
    tab.require()

    def drag():
        return ctl.drag(x, y, (left + x) // 2, (top + y) // 2, duration_ms=DRAG_MS)
    if auto_stop:
        show_stop(ctl, tab, drag)
    else:
        must("slow drag in the document", drag())
    must("hotkey ctrl+s (file verified)", tab.save())
    print("      saved file:", repr(path.read_text(encoding="utf-8-sig")))
    must("close our tab (others checked)", tab.close())
    print(f"      closed only our tab; {len(tab.others)} other tab(s) unchanged"
          + (", window left open" if tab.others else ""))


def run_dry(ctl, path: Path) -> None:
    must("launch_application notepad", ctl.launch_application("notepad", [str(path)]))
    must("activate_application", ctl.activate_application("notepad"))
    for step in PLAN:                                # these need the real window, so they are only listed
        print(f"[PLAN] {step}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")     # a legacy console code page must not end the demo
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="really operate the desktop")
    ap.add_argument("--auto-stop", action="store_true", help="trigger the emergency stop during the slow drag")
    a = ap.parse_args()

    ctl = ExecutorController(ExecutorConfig.load(), dry_run=True)
    path = None
    original_fg = None
    try:
        if a.live and ctl.is_application_running("notepad").data.get("running") is not False:
            print("Notepad is already running (or its state is unknown). Close it and run the demo again; "
                  "nothing was done.")
            return 1
        original_fg = (ctl.get_active_window().data.get("window") or {}).get("hwnd")
        if a.live:
            ctl.enable_live()
        hk = ctl.start_hotkeys()
        print(f"mode={'LIVE' if a.live else 'DRY-RUN'}  emergency stop: {ctl.config.emergency_stop_hotkey}  "
              f"hotkeys registered: {[c for c, _ in hk.registered.values()]} errors: {hk.errors}")
        if a.live and hk.errors:
            raise DemoFailed("the emergency stop / pause hotkeys are not available")
        marker = f"LCA marker {uuid.uuid4().hex}"    # identifies our tab by content, not only by name
        fd, name = tempfile.mkstemp(prefix="lca_demo_", suffix=".txt")
        path = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(marker)
        if a.live:
            run_live(ctl, path, marker, a.auto_stop)
        else:
            run_dry(ctl, path)
        print("RESULT: all steps succeeded" if a.live else "RESULT: dry run only, nothing was done")
        return 0
    except (DemoFailed, OwnTabError) as e:
        print(f"RESULT: FAILED - {e}\n      No further input was sent. If a tab named "
              f"{path.name if path else 'lca_demo_*'} is still open, close it by hand.")
        return 1
    finally:
        if a.live and original_fg and ctl.safety.state is SafetyState.RUNNING:   # never fight a user who took over
            ctl.focus_window(original_fg)
        ctl.close()
        for _ in range(10):
            try:
                if path:
                    path.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.2)


if __name__ == "__main__":
    raise SystemExit(main())
