"""The home window: voice, typing or plans only; the floating ball; models and settings. Opened by the desktop shortcut.

    .venv\\Scripts\\pythonw.exe scripts\\home.py
"""
from __future__ import annotations

import ctypes
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != ROOT / "scripts"]          # scripts/agent.py is not the package
TITLE, ERRORS = "桌面助手", ROOT / "logs" / "home_errors.log"


def note(text: str) -> None:
    ERRORS.parent.mkdir(exist_ok=True)
    with open(ERRORS, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")


def already_open() -> bool:
    """A second start only shows the window that is there."""
    if sys.platform != "win32":
        return False
    k, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.windll.user32
    k.CreateMutexW(None, False, "LCA-home-window")           # kept until this program ends
    if ctypes.get_last_error() != 183:
        return False
    hwnd = u.FindWindowW(None, TITLE)
    if hwnd:
        u.ShowWindow(hwnd, 9)
        u.SetForegroundWindow(hwnd)
    return True


def main() -> int:
    if already_open():
        return 0
    import tkinter as tk
    from tkinter import messagebox
    try:
        import executor  # noqa: F401 - sets how Windows scales our windows, before the first one
        from app.main import Desk
        root = tk.Tk()
        root.report_callback_exception = lambda *e: note("".join(traceback.format_exception(*e)))
        Desk(root)
        root.mainloop()
        return 0
    except Exception:  # noqa: BLE001 - started without a console: say it in a window
        note(traceback.format_exc())
        messagebox.showerror(TITLE, f"没有启动成功。详细信息在\n{ERRORS}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
