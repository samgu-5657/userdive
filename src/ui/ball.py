"""The floating ball: microphone on and off, pause and go on, back to the home window. Always on top.

It never takes the keyboard from the window in front, is left out of screenshots, and lets clicks through while the
assistant itself is working with the mouse, so the assistant can neither see nor press it.
"""
from __future__ import annotations

import ctypes
import sys
import time
import tkinter as tk
from ctypes import wintypes as wt
from typing import Callable

from PIL import Image

from . import paint
from .voice_bar import hide_from_screenshots
from .win_overlay import GA_ROOT, GWL_EXSTYLE

LAYERED, THROUGH, NO_FOCUS, NO_TASKBAR = 0x80000, 0x20, 0x8000000, 0x80
TO_DRAG = 6                                  # pixels before a press becomes moving the ball
JUST_PAUSED_S = 1.2                          # reaching for "pause" with the mouse already pauses: that click is no "go on"


class Presses:
    """What a press on the ball means. Knows nothing about windows."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock, self.state, self._since, self._came_from = clock, "off", 0.0, "off"

    def now(self, state: str) -> None:
        if state != self.state:
            self._came_from, self.state, self._since = self.state, state, self.clock()

    @property
    def go_on(self) -> bool:
        return self.state == "paused"

    def meaning(self, what: str) -> str:
        """mic | pause | go_on | home | paused (nothing to do: it has just been paused by the mouse) | """""
        if what != "task":
            return what
        if not self.go_on:
            return "pause"
        fresh = self._came_from in ("acting", "thinking") and self.clock() - self._since < JUST_PAUSED_S
        return "paused" if fresh else "go_on"


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


class _Header(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD), ("compression", wt.DWORD),
                ("image", wt.DWORD), ("xppm", wt.LONG), ("yppm", wt.LONG), ("used", wt.DWORD), ("important", wt.DWORD)]


def put_picture(hwnd: int, img: Image.Image) -> bool:
    """Give a window the shape and the smooth edges of an RGBA picture. Fully clear pixels let the mouse through."""
    if sys.platform != "win32":
        return False
    u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
    for fn, args, res in ((u.GetDC, [wt.HWND], wt.HDC), (u.ReleaseDC, [wt.HWND, wt.HDC], ctypes.c_int),
                          (g.CreateCompatibleDC, [wt.HDC], wt.HDC), (g.DeleteDC, [wt.HDC], wt.BOOL), (g.DeleteObject, [wt.HGDIOBJ], wt.BOOL),
                          (g.SelectObject, [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ),
                          (g.CreateDIBSection, [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD], wt.HBITMAP),
                          (u.UpdateLayeredWindow, [wt.HWND, wt.HDC, ctypes.c_void_p, ctypes.c_void_p, wt.HDC, ctypes.c_void_p, wt.DWORD,
                                                   ctypes.c_void_p, wt.DWORD], wt.BOOL)):
        fn.argtypes, fn.restype = args, res
    w, h = img.size
    alpha = img.getchannel("A")
    clear = Image.new("L", img.size, 0)
    r, gr, b = (Image.composite(c, clear, Image.new("L", img.size, 255)) for c in img.convert("RGB").split())
    from PIL import ImageChops
    data = Image.merge("RGBA", [*(ImageChops.multiply(c, alpha) for c in (b, gr, r)), alpha]).tobytes()          # BGRA, premultiplied
    screen = u.GetDC(None)
    dc = g.CreateCompatibleDC(screen)
    bits = ctypes.c_void_p()
    head = _Header(ctypes.sizeof(_Header), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bitmap = g.CreateDIBSection(screen, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
    try:
        ctypes.memmove(bits, data, len(data))
        old = g.SelectObject(dc, bitmap)
        size, zero, blend = wt.SIZE(w, h), wt.POINT(0, 0), _Blend(0, 0, 255, 1)
        ok = u.UpdateLayeredWindow(hwnd, screen, None, ctypes.byref(size), dc, ctypes.byref(zero), 0, ctypes.byref(blend), 2)
        g.SelectObject(dc, old)
        return bool(ok)
    finally:
        g.DeleteObject(bitmap)
        g.DeleteDC(dc)
        u.ReleaseDC(None, screen)


class Ball:
    """Belongs to the thread of `master`. do(what) is called with a meaning from Presses."""

    def __init__(self, master: tk.Misc, size: int, at: list[int], do: Callable[[str], None], moved: Callable[[list[int]], None]):
        self.size, self._do, self._moved = size, do, moved
        self.presses = Presses()
        self.mic = self.asks = self.halted = False
        self.ring = 0                        # how loud it is at the microphone
        self._hover, self._over, self._left_at = "", False, 0.0
        self._press: tuple[int, int, int, int] | None = None
        self._dragged = False
        self._through: bool | None = None
        self._drawn = None
        self.window = w = tk.Toplevel(master)
        w.withdraw()
        w.title("LCA 小球")
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        width, height = paint.ball_window(size)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        self.x, self.y = at if at else (sw - width - 40, sh * 2 // 3)
        self.x, self.y = min(max(0, self.x), sw - width), min(max(0, self.y), sh - height)
        w.geometry(f"{width}x{height}+{self.x}+{self.y}")
        for event, fn in (("<Enter>", self._enter), ("<Leave>", self._leave), ("<Motion>", self._motion), ("<ButtonPress-1>", self._down),
                          ("<B1-Motion>", self._drag), ("<ButtonRelease-1>", self._up)):
            w.bind(event, fn)
        w.update_idletasks()
        self.hwnd = 0
        if sys.platform == "win32":
            self.hwnd = ctypes.windll.user32.GetAncestor(w.winfo_id(), GA_ROOT) or w.winfo_id()
        self.click_through(False)            # before it is shown: this also keeps it from taking the keyboard
        front = ctypes.windll.user32.GetForegroundWindow() if self.hwnd else 0
        w.deiconify()
        w.update()
        if front and ctypes.windll.user32.GetForegroundWindow() == self.hwnd:
            ctypes.windll.user32.SetForegroundWindow(front)       # Tk activates what it shows: give the keyboard back
        self._through = None
        self.click_through(False)            # Tk sets its own style when the window appears
        self.hidden_from_screenshots = hide_from_screenshots(self.hwnd)
        self.draw()

    # ------------------------------------------------------------ look
    @property
    def left(self) -> bool:
        """The small buttons are on the side with more room."""
        return self.x + paint.ball_window(self.size)[0] / 2 > self.window.winfo_screenwidth() / 2

    def show(self, state: str, mic: bool, asks: bool = False, halted: bool = False, level: float = 0.0) -> None:
        self.ring = min(4, round(level * 4))
        self.presses.now(state)
        self.mic, self.asks, self.halted = mic, asks, halted
        self.click_through(state == "acting" and not asks)
        self.draw()

    def draw(self) -> None:
        state = self.presses.state
        look = "ask" if self.asks else "halted" if self.halted and state in ("listening", "off") else state
        extras = self._over or time.monotonic() - self._left_at < 0.7 or state in ("thinking", "acting", "paused")
        want = (self.size, look, self.mic, extras, self.presses.go_on, self.left, self._hover, self.ring)
        if want != self._drawn:
            self._drawn = want
            put_picture(self.hwnd, paint.ball(*want))

    def click_through(self, on: bool) -> None:
        if on == self._through or not self.hwnd:
            return
        self._through = on
        u = ctypes.windll.user32
        get, put = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW), getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        style = (get(self.hwnd, GWL_EXSTYLE) | LAYERED | NO_FOCUS | NO_TASKBAR) & ~THROUGH
        put(self.hwnd, GWL_EXSTYLE, style | (THROUGH if on else 0))

    # ------------------------------------------------------------ mouse
    def _enter(self, _e) -> None:
        self._over = True
        self.draw()

    def _leave(self, _e) -> None:
        self._over, self._left_at, self._hover = False, time.monotonic(), ""
        self.draw()

    def _motion(self, e) -> None:
        self._hover = paint.hit(self.size, self.left, e.x, e.y)
        self.draw()

    def _down(self, e) -> None:
        self._press, self._dragged = (e.x_root, e.y_root, self.x, self.y), False

    def _drag(self, e) -> None:
        if self._press is None:
            return
        px, py, x, y = self._press
        if not self._dragged and max(abs(e.x_root - px), abs(e.y_root - py)) < TO_DRAG:
            return
        self._dragged = True
        self.x, self.y = x + e.x_root - px, y + e.y_root - py
        self.window.geometry(f"+{self.x}+{self.y}")

    def _up(self, e) -> None:
        if self._press is None:
            return
        self._press = None
        if self._dragged:
            self.draw()
            self._moved([self.x, self.y])
            return
        what = paint.hit(self.size, self.left, e.x, e.y)
        if what:
            self._do(self.presses.meaning(what))

    def close(self) -> None:
        self.window.destroy()
