"""Top-level window queries and management via Win32."""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import guard

from . import win32
from .interfaces import InputBackend
from .results import FocusFailed, NotFound

u32 = win32.user32


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    process_name: str | None
    process_path: str | None
    rect: tuple[int, int, int, int]        # GetWindowRect (includes invisible resize borders)
    frame: tuple[int, int, int, int]       # visible frame (DWM extended frame bounds)
    visible: bool
    minimized: bool
    maximized: bool
    cloaked: bool
    foreground: bool

    def to_dict(self) -> dict:
        return asdict(self)


class WindowManager:
    def __init__(self, input_backend: InputBackend | None = None, *, alt_fallback: bool = True,
                 alt_guard=None):
        """alt_guard: callable returning True if a synthetic Alt key may be sent to the current
        foreground window. Without a guard the Alt fallback is never used."""
        self.backend = input_backend
        self.alt_fallback = alt_fallback
        self.alt_guard = alt_guard
        self._proc_cache: dict[int, str | None] = {}

    # ------------------------------------------------------------ queries
    def _proc_path(self, pid: int) -> str | None:
        if pid not in self._proc_cache:
            self._proc_cache[pid] = win32.process_path(pid)
        return self._proc_cache[pid]

    def get_window(self, hwnd: int) -> WindowInfo:
        if not win32.is_window(hwnd):
            raise NotFound(f"window {hwnd} does not exist")
        pid = win32.window_pid(hwnd)
        path = self._proc_path(pid)
        return WindowInfo(
            hwnd=int(hwnd), title=win32.window_text(hwnd), class_name=win32.class_name(hwnd), pid=pid,
            process_name=Path(path).name if path else None, process_path=path, rect=win32.window_rect(hwnd),
            frame=win32.frame_rect(hwnd), visible=bool(u32.IsWindowVisible(hwnd)), minimized=bool(u32.IsIconic(hwnd)),
            maximized=bool(u32.IsZoomed(hwnd)), cloaked=win32.is_cloaked(hwnd), foreground=win32.foreground() == hwnd)

    def list_windows(self, *, include_untitled: bool = False, include_invisible: bool = False,
                     include_cloaked: bool = False) -> list[WindowInfo]:
        out = []
        for h in win32.enum_windows():
            if not include_invisible and not u32.IsWindowVisible(h):
                continue
            if not include_cloaked and win32.is_cloaked(h):
                continue
            if not include_untitled and not win32.window_text(h):
                continue
            try:
                out.append(self.get_window(h))
            except NotFound:
                continue
        return out

    def find_windows(self, *, title_contains: str | None = None, title_regex: str | None = None,
                     process_name: str | None = None, class_name: str | None = None,
                     pid: int | None = None) -> list[WindowInfo]:
        rx = re.compile(title_regex, re.I) if title_regex else None
        res = []
        for w in self.list_windows(include_untitled=True):
            if title_contains and title_contains.lower() not in w.title.lower():
                continue
            if rx and not rx.search(w.title):
                continue
            if process_name and (w.process_name or "").lower() != process_name.lower():
                continue
            if class_name and w.class_name != class_name:
                continue
            if pid is not None and w.pid != pid:
                continue
            res.append(w)
        return res

    def get_active_window(self) -> WindowInfo | None:
        h = win32.foreground()
        if not h:
            return None
        try:
            return self.get_window(h)
        except NotFound:
            return None

    def get_window_bounds(self, hwnd: int) -> dict:
        w = self.get_window(hwnd)
        return {"hwnd": w.hwnd, "rect": w.rect, "frame": w.frame, "client": win32.client_rect_screen(hwnd),
                "minimized": w.minimized, "maximized": w.maximized}

    # ------------------------------------------------------------ actions
    @staticmethod
    def _wait(pred, timeout_s: float, poll_s: float = 0.02) -> bool:
        end = time.monotonic() + timeout_s
        while True:
            if pred():
                return True
            if time.monotonic() >= end:
                return False
            guard.checkpoint()          # a halt aborts long waits
            time.sleep(poll_s)

    def focus_window(self, hwnd: int, timeout_s: float = 2.0) -> dict:
        """Bring a window to the foreground. Restores it if minimized. Verifies the result."""
        if not win32.is_window(hwnd):
            raise NotFound(f"window {hwnd} does not exist")
        guard.require()
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, win32.SW_RESTORE)
        elif not u32.IsWindowVisible(hwnd):
            u32.ShowWindow(hwnd, win32.SW_SHOW)
        is_fg = lambda: win32.foreground() == hwnd  # noqa: E731
        if is_fg():
            return {"method": "already_foreground"}
        methods = [("set_foreground", self._direct), ("attach_thread_input", self._attach),
                   ("switch_to_this_window", self._switch)]
        if self.alt_fallback and self.backend is not None and self.alt_guard is not None:
            methods.append(("alt_key", self._alt))   # guarded: see _alt
        for name, fn in methods:
            guard.require()             # re-checked before every attempt: a halt stops the sequence
            fn(hwnd)
            if self._wait(is_fg, 0.3):
                return {"method": name}
        if self._wait(is_fg, max(0.0, timeout_s - 0.3 * len(methods))):
            return {"method": "late"}
        raise FocusFailed(f"could not bring window {hwnd} to the foreground (foreground is {win32.foreground()})")

    @staticmethod
    def _direct(hwnd: int) -> None:
        u32.SetForegroundWindow(hwnd)

    @staticmethod
    def _attach(hwnd: int) -> None:
        me = win32.kernel32.GetCurrentThreadId()
        fg = win32.foreground()
        threads = {t for t in (win32.window_thread(fg) if fg else 0, win32.window_thread(hwnd)) if t and t != me}
        attached = [t for t in threads if u32.AttachThreadInput(me, t, True)]
        try:
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
        finally:
            for t in attached:
                u32.AttachThreadInput(me, t, False)

    @staticmethod
    def _switch(hwnd: int) -> None:
        u32.SwitchToThisWindow(hwnd, True)

    def _alt(self, hwnd: int) -> None:
        # A synthetic Alt tap makes this process the last input source, which Windows requires
        # before it lets SetForegroundWindow succeed from a background process. The Alt goes to the
        # window that is currently in front, so the guard (safety policy) is asked right before it.
        # Fail closed: anything other than a clear True (no guard, error, None) means no Alt.
        try:
            allowed = self.alt_guard is not None and self.alt_guard() is True
        except Exception:  # noqa: BLE001
            allowed = False
        if not allowed:
            return
        guard.require()
        self.backend.key_events([("vk", 0x12, True, False), ("vk", 0x12, False, False)])
        u32.SetForegroundWindow(hwnd)

    def _show(self, hwnd: int, cmd: int, check) -> bool:
        if not win32.is_window(hwnd):
            raise NotFound(f"window {hwnd} does not exist")
        guard.require()
        u32.ShowWindow(hwnd, cmd)
        return self._wait(check, 1.0)

    def minimize_window(self, hwnd: int) -> dict:
        return {"minimized": self._show(hwnd, win32.SW_MINIMIZE, lambda: bool(u32.IsIconic(hwnd)))}

    def maximize_window(self, hwnd: int) -> dict:
        return {"maximized": self._show(hwnd, win32.SW_MAXIMIZE, lambda: bool(u32.IsZoomed(hwnd)))}

    def restore_window(self, hwnd: int) -> dict:
        ok = self._show(hwnd, win32.SW_RESTORE, lambda: not u32.IsIconic(hwnd) and not u32.IsZoomed(hwnd))
        return {"restored": ok}

    def move_window(self, hwnd: int, x: int, y: int, width: int, height: int) -> dict:
        if not win32.is_window(hwnd):
            raise NotFound(f"window {hwnd} does not exist")
        guard.require()
        if u32.IsZoomed(hwnd) or u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, win32.SW_RESTORE)
        ok = bool(u32.SetWindowPos(hwnd, None, int(x), int(y), int(width), int(height), 0x0004 | 0x0010))  # NOZORDER|NOACTIVATE
        return {"moved": ok, "rect": win32.window_rect(hwnd)}

    def close_window(self, hwnd: int, timeout_s: float = 5.0) -> dict:
        """Ask the window to close (WM_CLOSE, like clicking X). The app may show a save prompt."""
        if not win32.is_window(hwnd):
            raise NotFound(f"window {hwnd} does not exist")
        guard.require()
        u32.PostMessageW(hwnd, win32.WM_CLOSE, 0, 0)
        closed = self._wait(lambda: not win32.is_window(hwnd), timeout_s, 0.05)
        return {"closed": closed}
