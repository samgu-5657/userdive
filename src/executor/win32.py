"""ctypes bindings for the Win32 APIs used by the executor (user32, kernel32, dwmapi).

All coordinates are physical pixels; the executor package makes the process per-monitor DPI
aware (v2) on import, before any window or coordinate API is used.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import secrets
import time

import guard

# Written into dwExtraInfo of every event this process injects, so the input hooks can tell our own
# SendInput apart from other injected input. Random per process.
AGENT_TAG = 0x4C000000 | secrets.randbits(24)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD),
                ("szDevice", wt.WCHAR * 32)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ULONG_PTR), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
MOUSEEVENTF_VIRTUALDESK, MOUSEEVENTF_ABSOLUTE = 0x4000, 0x8000
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0001, 0x0002, 0x0004
WHEEL_DELTA = 120
WM_CLOSE, WM_GETTEXT, WM_GETTEXTLENGTH, WM_HOTKEY, WM_QUIT = 0x0010, 0x000D, 0x000E, 0x0312, 0x0012
SW_MINIMIZE, SW_MAXIMIZE, SW_RESTORE, SW_SHOW = 6, 3, 9, 5
GA_ROOT = 2
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
DPI_AWARENESS_PER_MONITOR_AWARE = 2


def _sig(fn, argtypes, restype):
    fn.argtypes = argtypes
    fn.restype = restype


_sig(user32.SendInput, [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int], wt.UINT)
_sig(user32.GetCursorPos, [ctypes.POINTER(wt.POINT)], wt.BOOL)
_sig(user32.SetCursorPos, [ctypes.c_int, ctypes.c_int], wt.BOOL)
_sig(user32.GetSystemMetrics, [ctypes.c_int], ctypes.c_int)
_sig(user32.MapVirtualKeyW, [wt.UINT, wt.UINT], wt.UINT)
_sig(user32.VkKeyScanW, [wt.WCHAR], ctypes.c_short)
_sig(user32.GetForegroundWindow, [], wt.HWND)
_sig(user32.SetForegroundWindow, [wt.HWND], wt.BOOL)
_sig(user32.BringWindowToTop, [wt.HWND], wt.BOOL)
_sig(user32.SwitchToThisWindow, [wt.HWND, wt.BOOL], None)
_sig(user32.ShowWindow, [wt.HWND, ctypes.c_int], wt.BOOL)
for _n in ("IsWindow", "IsWindowVisible", "IsIconic", "IsZoomed"):
    _sig(getattr(user32, _n), [wt.HWND], wt.BOOL)
_sig(user32.GetWindowTextLengthW, [wt.HWND], ctypes.c_int)
_sig(user32.GetWindowTextW, [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int)
_sig(user32.GetClassNameW, [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int)
_sig(user32.GetWindowRect, [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL)
_sig(user32.GetClientRect, [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL)
_sig(user32.ClientToScreen, [wt.HWND, ctypes.POINTER(wt.POINT)], wt.BOOL)
_sig(user32.GetWindowThreadProcessId, [wt.HWND, ctypes.POINTER(wt.DWORD)], wt.DWORD)
_sig(user32.AttachThreadInput, [wt.DWORD, wt.DWORD, wt.BOOL], wt.BOOL)
_sig(user32.PostMessageW, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], wt.BOOL)
_sig(user32.SendMessageTimeoutW, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT,
                                  ctypes.POINTER(ULONG_PTR)], LRESULT)
_sig(user32.WindowFromPoint, [wt.POINT], wt.HWND)
_sig(user32.GetAncestor, [wt.HWND, wt.UINT], wt.HWND)
_sig(user32.EnumWindows, [WNDENUMPROC, wt.LPARAM], wt.BOOL)
_sig(user32.SetWindowPos, [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT],
     wt.BOOL)
_sig(user32.RegisterHotKey, [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT], wt.BOOL)
_sig(user32.UnregisterHotKey, [wt.HWND, ctypes.c_int], wt.BOOL)
_sig(user32.GetMessageW, [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT], wt.BOOL)
_sig(user32.PeekMessageW, [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT], wt.BOOL)
_sig(user32.PostThreadMessageW, [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM], wt.BOOL)
_sig(user32.EnumDisplayMonitors, [wt.HDC, ctypes.POINTER(wt.RECT), MONITORENUMPROC, wt.LPARAM], wt.BOOL)
_sig(user32.GetMonitorInfoW, [wt.HMONITOR, ctypes.POINTER(MONITORINFOEXW)], wt.BOOL)
_sig(user32.GetDpiForWindow, [wt.HWND], wt.UINT)
_sig(user32.GetThreadDpiAwarenessContext, [], ctypes.c_void_p)
_sig(user32.GetAwarenessFromDpiAwarenessContext, [ctypes.c_void_p], ctypes.c_int)
_sig(user32.GetDoubleClickTime, [], wt.UINT)
_sig(user32.GetAsyncKeyState, [ctypes.c_int], ctypes.c_short)
_sig(user32.GetKeyboardLayout, [wt.DWORD], ctypes.c_void_p)
_sig(kernel32.GetCurrentThreadId, [], wt.DWORD)
_sig(kernel32.OpenProcess, [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE)
_sig(kernel32.QueryFullProcessImageNameW, [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)], wt.BOOL)
_sig(kernel32.CloseHandle, [wt.HANDLE], wt.BOOL)
_sig(kernel32.CreateToolhelp32Snapshot, [wt.DWORD, wt.DWORD], wt.HANDLE)
_sig(kernel32.Process32FirstW, [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)], wt.BOOL)
_sig(kernel32.Process32NextW, [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)], wt.BOOL)
_sig(dwmapi.DwmGetWindowAttribute, [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD], ctypes.c_long)


# ---------------------------------------------------------------- input
def _releases_only(i: INPUT) -> bool:
    if i.type == INPUT_KEYBOARD:
        return bool(i.ki.dwFlags & KEYEVENTF_KEYUP)
    f = i.mi.dwFlags
    return bool(f) and not f & ~(MOUSEEVENTF_LEFTUP | MOUSEEVENTF_RIGHTUP | MOUSEEVENTF_MIDDLEUP)


def send_inputs(inputs: list[INPUT]) -> None:
    n = len(inputs)
    if not n:
        return
    guard.require(release_only=all(_releases_only(i) for i in inputs))   # the single SendInput choke point
    arr = (INPUT * n)(*inputs)
    sent = user32.SendInput(n, arr, ctypes.sizeof(INPUT))
    if sent != n:
        raise OSError(ctypes.get_last_error(),
                      f"SendInput inserted {sent}/{n} events (input blocked, e.g. secure desktop)")


def mouse_input(dx: int = 0, dy: int = 0, data: int = 0, flags: int = 0, extra: int = 0) -> INPUT:
    i = INPUT(type=INPUT_MOUSE)
    i.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, extra)
    return i


def key_input(vk: int = 0, scan: int = 0, flags: int = 0, extra: int = 0) -> INPUT:
    i = INPUT(type=INPUT_KEYBOARD)
    i.ki = KEYBDINPUT(vk, scan, flags, 0, extra)
    return i


def cursor_pos() -> tuple[int, int]:
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def set_cursor_pos(x: int, y: int) -> bool:
    guard.require()
    return bool(user32.SetCursorPos(int(x), int(y)))


def key_is_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def keyboard_language(hwnd: int | None = None) -> int:
    """Language id (LOWORD of the HKL) of the keyboard layout active in a window's thread
    (default: the foreground window)."""
    h = hwnd if hwnd is not None else foreground()
    tid = window_thread(h) if h else 0
    return (user32.GetKeyboardLayout(tid) or 0) & 0xFFFF


# ---------------------------------------------------------------- screen
def virtual_screen() -> tuple[int, int, int, int]:
    g = user32.GetSystemMetrics
    return g(76), g(77), g(78), g(79)


def monitors() -> list[dict]:
    res: list[dict] = []

    def cb(hmon, hdc, rect, lparam):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r, w = mi.rcMonitor, mi.rcWork
            res.append({"rect": (r.left, r.top, r.right, r.bottom), "work": (w.left, w.top, w.right, w.bottom),
                        "primary": bool(mi.dwFlags & 1), "device": mi.szDevice})
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    return res


def thread_dpi_awareness() -> int:
    return user32.GetAwarenessFromDpiAwarenessContext(user32.GetThreadDpiAwarenessContext())


# ---------------------------------------------------------------- windows
def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def is_window(hwnd: int) -> bool:
    return bool(hwnd) and bool(user32.IsWindow(hwnd))


def window_text(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(max(n + 1, 2))
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def frame_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Visible frame without the invisible resize borders (DWM extended frame bounds)."""
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) == 0:
        return r.left, r.top, r.right, r.bottom
    return window_rect(hwnd)


def client_rect_screen(hwnd: int) -> tuple[int, int, int, int]:
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    p = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y, p.x + r.right, p.y + r.bottom


def is_cloaked(hwnd: int) -> bool:
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v))
    return v.value != 0


def window_pid(hwnd: int) -> int:
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_thread(hwnd: int) -> int:
    return user32.GetWindowThreadProcessId(hwnd, None)


def process_path(pid: int) -> str | None:
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return None
    finally:
        kernel32.CloseHandle(h)


def enum_windows() -> list[int]:
    """Top-level window handles in z-order (topmost first)."""
    out: list[int] = []

    def cb(h, _):
        out.append(h)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def root_window_at(x: int, y: int) -> int:
    h = user32.WindowFromPoint(wt.POINT(int(x), int(y)))
    return (user32.GetAncestor(h, GA_ROOT) or 0) if h else 0


def list_processes() -> list[tuple[int, str]]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    out = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.szExeFile))
            ok = kernel32.Process32NextW(snap, ctypes.byref(e))
    finally:
        kernel32.CloseHandle(snap)
    return out


def send_message_timeout(hwnd: int, msg: int, wparam: int = 0, lparam: int = 0, timeout_ms: int = 1000) -> int | None:
    res = ULONG_PTR(0)
    ok = user32.SendMessageTimeoutW(hwnd, msg, wparam, lparam, 0x0002, timeout_ms, ctypes.byref(res))  # SMTO_ABORTIFHUNG
    return res.value if ok else None


def get_control_text(hwnd: int, max_chars: int = 65536) -> str | None:
    """WM_GETTEXT on another process's control (marshalled by the system)."""
    n = send_message_timeout(hwnd, WM_GETTEXTLENGTH)
    if n is None:
        return None
    buf = ctypes.create_unicode_buffer(min(n, max_chars) + 1)
    if send_message_timeout(hwnd, WM_GETTEXT, len(buf), ctypes.addressof(buf)) is None:
        return None
    return buf.value


# ---------------------------------------------------------------- backend
class Win32Input:
    """InputBackend implementation using SendInput. Absolute moves are verified with
    GetCursorPos and corrected with SetCursorPos if the normalized mapping rounds off a pixel."""

    def __init__(self) -> None:
        self.moves = 0
        self.corrections = 0
        self.sent = 0                                      # events injected (hook health check)
        self.before_set_cursor = None                      # InputMonitor.expect_move

    def _send(self, inputs: list[INPUT]) -> None:
        send_inputs(inputs)
        self.sent += len(inputs)

    def move_abs(self, x: int, y: int) -> tuple[int, int]:
        l, t, w, h = virtual_screen()
        nx = int(round((x - l) * 65535 / max(1, w - 1)))
        ny = int(round((y - t) * 65535 / max(1, h - 1)))
        self._send([mouse_input(nx, ny, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                                AGENT_TAG)])
        self.moves += 1
        pos = cursor_pos()
        for _ in range(3):
            if pos == (x, y):
                break
            time.sleep(0.001)
            pos = cursor_pos()
        if pos != (x, y):
            if self.before_set_cursor is not None:
                self.before_set_cursor(x, y)
            set_cursor_pos(x, y)
            self.corrections += 1
            pos = cursor_pos()
        return pos

    def mouse_button(self, button: str, down: bool) -> None:
        flags = {("left", True): MOUSEEVENTF_LEFTDOWN, ("left", False): MOUSEEVENTF_LEFTUP,
                 ("right", True): MOUSEEVENTF_RIGHTDOWN, ("right", False): MOUSEEVENTF_RIGHTUP,
                 ("middle", True): MOUSEEVENTF_MIDDLEDOWN, ("middle", False): MOUSEEVENTF_MIDDLEUP}[(button, down)]
        self._send([mouse_input(flags=flags, extra=AGENT_TAG)])

    def wheel(self, delta: int, horizontal: bool = False) -> None:
        self._send([mouse_input(data=int(delta), flags=MOUSEEVENTF_HWHEEL if horizontal else MOUSEEVENTF_WHEEL,
                                extra=AGENT_TAG)])

    def key_events(self, events: list[tuple[str, int, bool, bool]]) -> None:
        inputs = []
        for kind, code, down, extended in events:
            if kind == "unicode":
                inputs.append(key_input(0, code, KEYEVENTF_UNICODE | (0 if down else KEYEVENTF_KEYUP), AGENT_TAG))
            else:
                flags = (KEYEVENTF_EXTENDEDKEY if extended else 0) | (0 if down else KEYEVENTF_KEYUP)
                inputs.append(key_input(code, user32.MapVirtualKeyW(code, 0), flags, AGENT_TAG))
        self._send(inputs)

    def cursor_pos(self) -> tuple[int, int]:
        return cursor_pos()


def expand_path(p: str) -> str:
    return os.path.expandvars(os.path.expanduser(p))
