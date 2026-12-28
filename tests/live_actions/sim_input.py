"""SIMULATED user input for live tests. This is test code standing in for the user; it is not part
of the executor and calls user32 directly.

Everything sent here is *injected* input (LLKHF/LLMHF_INJECTED set, no agent tag), so the input
monitor ignores it unless injected_is_user is enabled. It is NOT evidence that physical hardware
input is detected; that needs scripts/manual_takeover_check.py and a person.
"""
from __future__ import annotations

import ctypes

from executor import win32

_u32 = win32.user32
VK_CONTROL, VK_MENU, VK_SHIFT = 0x11, 0x12, 0x10
MOUSEEVENTF_MOVE, KEYEVENTF_KEYUP = 0x0001, 0x0002


def _send(inputs) -> None:
    arr = (win32.INPUT * len(inputs))(*inputs)
    _u32.SendInput(len(inputs), arr, ctypes.sizeof(win32.INPUT))


def tap(vk: int) -> None:
    _send([win32.key_input(vk, 0, 0), win32.key_input(vk, 0, KEYEVENTF_KEYUP)])


def hotkey(vk: int) -> None:
    """Ctrl+Alt+Shift+<vk>, as a user would press it."""
    mods = (VK_CONTROL, VK_MENU, VK_SHIFT)
    _send([win32.key_input(m, 0, 0) for m in mods]
          + [win32.key_input(vk, 0, 0), win32.key_input(vk, 0, KEYEVENTF_KEYUP)]
          + [win32.key_input(m, 0, KEYEVENTF_KEYUP) for m in reversed(mods)])


def nudge_mouse(dx: int = 25, dy: int = 15) -> None:
    """Relative mouse movement (produces a low-level hook event)."""
    _send([win32.mouse_input(dx, dy, 0, MOUSEEVENTF_MOVE)])


def move_cursor(x: int, y: int) -> None:
    """Teleport the cursor (used to restore it, and for the cursor-position takeover check)."""
    _u32.SetCursorPos(int(x), int(y))
