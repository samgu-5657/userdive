"""Read-only snapshot of open Notepad windows and tab names (no input, no focus change).
Used to prove that a test run did not touch Notepad. Usage: notepad_snapshot.py <out.json>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from executor import win32  # noqa: E402
from executor.windows import WindowManager  # noqa: E402
from uia import UIAClient  # noqa: E402

wm, uia = WindowManager(), UIAClient()
out = {"processes": sorted(p for p, n in win32.list_processes() if n.lower() == "notepad.exe"), "windows": []}
for w in wm.list_windows(include_untitled=True):
    if (w.process_name or "").lower() == "notepad.exe" and w.class_name == "Notepad":
        root = uia.from_handle(w.hwnd)
        out["windows"].append({"hwnd": w.hwnd, "title": w.title, "minimized": w.minimized,
                               "tabs": [t.name for t in uia.find_all(root, control_type="TabItem")]})
Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
