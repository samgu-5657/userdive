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
