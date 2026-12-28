"""Read-only environment probe for Phase 2 (no input, no window changes)."""
import ctypes
import json
import subprocess
from importlib.metadata import version
from pathlib import Path

out = {}
for pkg in ("comtypes", "uiautomation", "httpx", "pillow", "mss", "pytest"):
    try:
        out[pkg] = version(pkg)
    except Exception as e:  # noqa: BLE001
        out[pkg] = f"missing: {e}"
tl = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout
names = [l.split('","')[0].strip('"') for l in tl.splitlines() if l]
out["notepad_running"] = sorted({n for n in names if n.lower() == "notepad.exe"})
out["interesting_running"] = sorted({n for n in names if n.lower() in ("msedge.exe", "chrome.exe", "code.exe", "kiro.exe", "llama-server.exe")})
u = ctypes.windll.user32
out["double_click_ms"] = u.GetDoubleClickTime()
out["keyboard_layout_hkl"] = hex(u.GetKeyboardLayout(0) & 0xFFFFFFFF)
Path(__file__).with_suffix(".out.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
