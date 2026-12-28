"""Windows extended-style helpers to make overlay windows non-activating and click-through."""
from __future__ import annotations

import sys
from typing import Any

from .logic import compute_overlay_exstyle

GWL_EXSTYLE = -20
GA_ROOT = 2


def _default_user32() -> Any | None:
    if sys.platform != "win32":
        return None
    import ctypes

    return ctypes.windll.user32


def apply_click_through_no_activate(hwnd: int, user32: Any | None = None) -> bool:
    """Apply click-through and no-activate Win32 flags to the top-level window for hwnd.

    Returns True when styles were updated, False on non-Windows platforms or invalid handles.
    """
    api = user32 if user32 is not None else _default_user32()
    if api is None or not hwnd:
        return False

    get_ancestor = getattr(api, "GetAncestor", None)
    root_hwnd = int(get_ancestor(hwnd, GA_ROOT) or hwnd) if get_ancestor is not None else int(hwnd)

    get_long = getattr(api, "GetWindowLongPtrW", None) or api.GetWindowLongW
    set_long = getattr(api, "SetWindowLongPtrW", None) or api.SetWindowLongW
    current = int(get_long(root_hwnd, GWL_EXSTYLE))
    updated = compute_overlay_exstyle(current)
    set_long(root_hwnd, GWL_EXSTYLE, updated)
    return True


def bring_to_front(hwnd: int, user32: Any | None = None, kernel32: Any | None = None) -> bool:
    """Give our own window the keyboard. Windows refuses that to a program working in the background, unless it shares
    the input state of the window in front for a moment. Sends no input. Returns whether it worked."""
    if user32 is None or kernel32 is None:
        if sys.platform != "win32":
            return False
        import ctypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    root = int(user32.GetAncestor(hwnd, GA_ROOT) or hwnd)
    front = user32.GetForegroundWindow()
    if front == root:
        return True
    ours, theirs = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(front, None) if front else 0
    joined = bool(theirs and theirs != ours and user32.AttachThreadInput(ours, theirs, True))
    try:
        user32.BringWindowToTop(root)
        user32.SetForegroundWindow(root)
    finally:
        if joined:
            user32.AttachThreadInput(ours, theirs, False)
    return user32.GetForegroundWindow() == root
