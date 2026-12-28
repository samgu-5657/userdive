"""Physical user input detection with low-level hooks (WH_MOUSE_LL / WH_KEYBOARD_LL).

Origin of every event:
  * not injected                               -> the user's hardware -> takeover
  * injected with dwExtraInfo == AGENT_TAG     -> our own SendInput   -> ignored
  * injected by someone else                   -> ignored by default (injected_is_user=True counts it)

The hook callbacks only classify and set a flag (on_input); they never call UIA, the model or
SendInput. Key codes are never stored or logged.

Known limits: input remapped or replayed by other software (mouse/keyboard utilities, remote tools,
on-screen keyboard) is "injected" and ignored by default; while a higher-integrity (admin) window
is in front, Windows does not deliver its input to our hooks; the secure desktop (UAC) is invisible.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import threading
import time
from typing import Callable

from . import win32

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
LLMHF_INJECTED, LLKHF_INJECTED = 0x01, 0x10
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN = 0x200, 0x201, 0x204, 0x207
WM_MOUSEWHEEL, WM_XBUTTONDOWN, WM_MOUSEHWHEEL = 0x20A, 0x20B, 0x20E
BUTTON_DOWN = {WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN, WM_XBUTTONDOWN}
WHEEL = {WM_MOUSEWHEEL, WM_MOUSEHWHEEL}
MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}
REPEAT_WINDOW_S = 1.5      # a second key-down of a held key within this time is auto-repeat


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)

_u32, _k32 = win32.user32, win32.kernel32
_u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
_u32.SetWindowsHookExW.restype = wt.HHOOK
_u32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
_u32.CallNextHookEx.restype = ctypes.c_ssize_t
_u32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
_u32.UnhookWindowsHookEx.restype = wt.BOOL
_k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
_k32.GetModuleHandleW.restype = wt.HMODULE


class InputMonitor:
    def __init__(self, *, agent_tag: int = win32.AGENT_TAG, injected_is_user: bool = False,
                 move_threshold_px: int = 3, move_window_s: float = 0.5,
                 cursor_pos: Callable[[], tuple[int, int]] = win32.cursor_pos,
                 clock: Callable[[], float] = time.monotonic):
        self.agent_tag = agent_tag
        self.injected_is_user = injected_is_user
        self.move_threshold_px = move_threshold_px
        self.move_window_s = move_window_s
        self._cursor_pos = cursor_pos
        self._clock = clock
        self.on_input: Callable[[str], None] | None = None          # must be trivial (sets a flag)
        self.state_provider: Callable[[], str] | None = None
        self.agent_events = 0
        self.foreign_injected_events = 0
        self.physical_events = 0
        self.errors = 0
        self.last_physical: tuple[str, float] | None = None         # (kind, perf_counter)
        self.first_physical_at: float | None = None                 # perf_counter; see clear_marks()
        # User movement = _carry + (_last_pt - _anchor). Agent moves end a segment (new anchor) but keep what
        # the user has already moved: otherwise a slow, even movement during a drag would never add up.
        self._anchor: tuple[int, int] | None = None
        self._last_pt = (0, 0)
        self._carry = (0, 0)
        self._last_move = 0.0
        self._expected: tuple[int, int, float] | None = None
        self._pressed: dict[int, float] = {}
        self._chord: tuple[str, float] | None = None
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._hooks: list = []
        self._ready = threading.Event()
        self._call_next = _u32.CallNextHookEx
        self._mouse_cb = HOOKPROC(self._mouse_proc)
        self._key_cb = HOOKPROC(self._key_proc)

    # ------------------------------------------------------------ classification (pure logic)
    def _origin(self, injected: bool, extra: int) -> str:
        if not injected:
            return "user"
        if extra == self.agent_tag:
            return "agent"
        return "user" if self.injected_is_user else "foreign"

    def _signal(self, kind: str) -> None:
        now = time.perf_counter()
        self.physical_events += 1
        self.last_physical = (kind, now)
        if self.first_physical_at is None:
            self.first_physical_at = now
        if self.on_input is not None:
            self.on_input(kind)

    def _end_segment(self) -> None:
        """The cursor was moved by us: later user movement is measured from the new position."""
        if self._anchor is not None:
            self._carry = (self._carry[0] + self._last_pt[0] - self._anchor[0],
                           self._carry[1] + self._last_pt[1] - self._anchor[1])
            self._anchor = None

    def handle_mouse(self, message: int, x: int, y: int, injected: bool, extra: int) -> None:
        origin = self._origin(injected, extra)
        if origin == "agent":
            self.agent_events += 1
            self._end_segment()
            return
        if origin == "foreign":
            self.foreign_injected_events += 1
            return
        if message == WM_MOUSEMOVE:
            now = self._clock()
            exp = self._expected
            if exp is not None and (x, y) == exp[:2] and now < exp[2]:      # our own SetCursorPos
                self._expected = None
                self._end_segment()
                return
            if now - self._last_move > self.move_window_s:       # the user paused: start over
                self._anchor, self._carry = None, (0, 0)
            if self._anchor is None:
                self._anchor = self._cursor_pos()                # still the position before this movement
            self._last_move, self._last_pt = now, (x, y)
            if math.hypot(self._carry[0] + x - self._anchor[0],
                          self._carry[1] + y - self._anchor[1]) >= self.move_threshold_px:
                self._anchor, self._carry = None, (0, 0)
                self._signal("mouse move")
        elif message in BUTTON_DOWN:
            self._signal("mouse button")
        elif message in WHEEL:
            self._signal("mouse wheel")

    def handle_key(self, message: int, vk: int, injected: bool, extra: int) -> None:
        origin = self._origin(injected, extra)
        if origin == "agent":
            self.agent_events += 1
            return
        if origin == "foreign":
            self.foreign_injected_events += 1
            return
        if message in (WM_KEYUP, WM_SYSKEYUP):
            self._pressed.pop(vk, None)
            return
        if message not in (WM_KEYDOWN, WM_SYSKEYDOWN):
            return
        now = self._clock()
        repeat = vk in self._pressed and now - self._pressed[vk] < REPEAT_WINDOW_S
        if (vk in MODIFIER_VKS and not repeat and self.state_provider is not None
                and not any(m in self._pressed for m in MODIFIER_VKS if m != vk)):
            self._chord = (self.state_provider(), now)     # state before the user started a key chord
        self._pressed[vk] = now
        if not repeat:
            self._signal("keyboard input")

    def chord(self, max_age_s: float = 3.0) -> str | None:
        """Executor state at the moment the user's current key chord began (for the pause hotkey)."""
        c = self._chord
        return c[0] if c is not None and self._clock() - c[1] <= max_age_s else None

    def expect_move(self, x: int, y: int) -> None:
        """Called right before our own SetCursorPos, which may not be flagged as injected."""
        self._expected = (x, y, self._clock() + 0.2)

    def clear_marks(self) -> None:
        self.first_physical_at = None

    def stats(self) -> dict:
        return {"agent_events": self.agent_events, "foreign_injected_events": self.foreign_injected_events,
                "physical_events": self.physical_events, "errors": self.errors,
                "injected_is_user": self.injected_is_user, "healthy": self.healthy()}

    # ------------------------------------------------------------ hook plumbing
    def _mouse_proc(self, code, wparam, lparam):
        try:
            if code == 0:
                s = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT))[0]
                self.handle_mouse(wparam, s.pt.x, s.pt.y, bool(s.flags & LLMHF_INJECTED), s.dwExtraInfo)
        except Exception:  # noqa: BLE001 - a hook must never raise or block input
            self.errors += 1
        return self._call_next(None, code, wparam, lparam)

    def _key_proc(self, code, wparam, lparam):
        try:
            if code == 0:
                s = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT))[0]
                self.handle_key(wparam, s.vkCode, bool(s.flags & LLKHF_INJECTED), s.dwExtraInfo)
        except Exception:  # noqa: BLE001
            self.errors += 1
        return self._call_next(None, code, wparam, lparam)

    def _run(self) -> None:
        self._tid = _k32.GetCurrentThreadId()
        msg = wt.MSG()
        _u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        module = _k32.GetModuleHandleW(None)
        for kind, cb in ((WH_MOUSE_LL, self._mouse_cb), (WH_KEYBOARD_LL, self._key_cb)):
            h = _u32.SetWindowsHookExW(kind, cb, module, 0)
            if h:
                self._hooks.append(h)
        self._ready.set()
        try:
            if len(self._hooks) == 2:
                while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    pass
        finally:
            for h in self._hooks:
                _u32.UnhookWindowsHookEx(h)
            self._hooks = []

    def start(self, timeout_s: float = 2.0) -> bool:
        if self.healthy():
            return True
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="executor-input-hooks")
        self._thread.start()
        self._ready.wait(timeout_s)
        return self.healthy()

    def stop(self) -> None:
        t = self._thread
        if t is not None and t.is_alive():
            _u32.PostThreadMessageW(self._tid, win32.WM_QUIT, 0, 0)
            t.join(2)
        self._thread = None

    def healthy(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and len(self._hooks) == 2
