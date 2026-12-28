"""Read-only: describe open Notepad windows (titles, UIA tabs/documents and their text). No input."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from executor.windows import WindowManager  # noqa: E402
from uia import UIAClient  # noqa: E402

wm, uia = WindowManager(), UIAClient()
out = []
for w in wm.list_windows(include_untitled=True):
    if (w.process_name or "").lower() != "notepad.exe":
        continue
    root = uia.from_handle(w.hwnd)
    info = {"hwnd": w.hwnd, "title": w.title, "class": w.class_name, "foreground": w.foreground,
            "tabs": [e.name for e in uia.find_all(root, control_type="TabItem")],
            "documents": []}
    for ct in ("Document", "Edit"):
        for e in uia.find_all(root, control_type=ct):
            info["documents"].append({"type": ct, "name": e.name, "class": e.class_name, "rect": e.rect,
                                      "patterns": e.patterns(), "text": (e.get_text(500) or e.get_value() or "")[:500]})
    info["tree"] = uia.tree(root, max_depth=4, max_nodes=80)
    out.append(info)
Path(__file__).with_suffix(".out.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str),
                                                   encoding="utf-8")
