"""A strip at the bottom of the screen: is it listening, what did it hear, what is it doing, what does it wait for.

Takes no focus, lets clicks through, and is left out of screenshots, so the assistant never sees or hits it.
"""
from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from typing import Any

from .win_overlay import GA_ROOT, apply_click_through_no_activate

OFF, LISTENS, WORKS, WAITS, HALTED = "#475569", "#1f7a4c", "#2858a8", "#b45309", "#8f2d2d"
WDA_EXCLUDEFROMCAPTURE = 0x11
LONGEST = 60


def view(kind: str, text: str, listening: bool, key: str = "Ctrl+Alt+Shift+V") -> tuple[str, str, str]:
    """(badge, its colour, line of text) for something that speech.conversation reports."""
    short = text if len(text) <= LONGEST else text[:LONGEST - 1] + "…"
    if kind == "mic" and text == "on":
        return "在听", LISTENS, f"请说话。再按 {key} 关闭麦克风"
    if kind == "mic" or not listening:
        return "麦克风关", OFF, f"按 {key} 开始说话"
    return {"hearing": ("在听", LISTENS, short), "said": ("听到了", WORKS, short), "doing": ("在做", WORKS, short),
            "result": ("在听", LISTENS, short), "waiting": ("等你", WAITS, short), "ask": ("请确认", WAITS, short), "question": ("问你", WAITS, short),
            "halted": ("已停下", HALTED, f"听到“{short}”，可以接着说")}.get(kind, ("在听", LISTENS, short))


def hide_from_screenshots(hwnd: int, user32: Any | None = None) -> bool:
    if user32 is None:
        if sys.platform != "win32":
            return False
        user32 = ctypes.windll.user32
    return bool(user32.SetWindowDisplayAffinity(user32.GetAncestor(hwnd, GA_ROOT) or hwnd, WDA_EXCLUDEFROMCAPTURE))


class VoiceBar:
    """Create and update it in one thread, the one that calls refresh()."""

    def __init__(self, width: int = 820, height: int = 52, above_bottom: int = 64, master: tk.Misc | None = None):
        front = sys.platform == "win32" and ctypes.windll.user32.GetForegroundWindow()
        self.window = w = tk.Toplevel(master) if master else tk.Tk()
        w.title("LCA 语音状态")
        w.overrideredirect(True)
        w.attributes("-topmost", True, "-alpha", 0.94)
        w.configure(bg="#1d2430")
        self._badge = tk.Label(w, fg="#ffffff", font=("Microsoft YaHei UI", 13, "bold"), padx=14, pady=4, takefocus=0)
        self._badge.pack(side=tk.LEFT, padx=10)
        self._line = tk.Label(w, fg="#f1f5f9", bg="#1d2430", font=("Microsoft YaHei UI", 12), anchor="w", takefocus=0)
        self._line.pack(side=tk.LEFT, fill=tk.X, expand=True)
        width = min(width, w.winfo_screenwidth() - 20)
        w.geometry(f"{width}x{height}+{(w.winfo_screenwidth() - width) // 2}+{w.winfo_screenheight() - height - above_bottom}")
        self.listening = False
        self.show("mic", "off")
        w.update()
        apply_click_through_no_activate(w.winfo_id())
        self.hidden_from_screenshots = hide_from_screenshots(w.winfo_id())
        if front and master:
            ctypes.windll.user32.SetForegroundWindow(front)

    def show(self, kind: str, text: str) -> None:
        if kind == "mic":
            self.listening = text == "on"
        badge, colour, line = view(kind, text, self.listening)
        self._badge.configure(text=badge, bg=colour)
        self._line.configure(text=line)

    def refresh(self) -> None:
        self.window.attributes("-topmost", True)
        self.window.update()

    def close(self) -> None:
        self.window.destroy()
