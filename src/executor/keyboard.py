"""Keyboard control on top of an InputBackend (SendInput).

* type_text sends Unicode (KEYEVENTF_UNICODE) per UTF-16 code unit, so Chinese, emoji and
  punctuation are typed independently of the keyboard layout and IME state. '\\n' -> Enter,
  '\\t' -> Tab.
* press / key_down / key_up / hotkey send virtual keys (with scan codes and the extended flag).
  Use them for control keys and shortcuts, not for text: with a Chinese IME active, letter keys
  would go into IME composition.
* Held keys are tracked so release_all() (emergency stop) never leaves a modifier stuck.
"""
from __future__ import annotations

import ctypes
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .interfaces import InputBackend
from .mouse import sleep_checked

Checkpoint = Callable[[], None] | None

VK: dict[str, int] = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "pause": 0x13,
    "capslock": 0x14, "escape": 0x1B, "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23,
    "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C,
    "insert": 0x2D, "delete": 0x2E, "win": 0x5B, "rwin": 0x5C, "apps": 0x5D, "multiply": 0x6A, "add": 0x6B,
    "subtract": 0x6D, "decimal": 0x6E, "divide": 0x6F, "numlock": 0x90, "scrolllock": 0x91,
    "lshift": 0xA0, "rshift": 0xA1, "lctrl": 0xA2, "rctrl": 0xA3, "lalt": 0xA4, "ralt": 0xA5,
    "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF, "medianext": 0xB0, "mediaprevious": 0xB1, "mediaplay": 0xB3,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
    **{f"numpad{i}": 0x60 + i for i in range(10)},
}
ALIASES = {"control": "ctrl", "return": "enter", "esc": "escape", "del": "delete", "ins": "insert",
           "pgup": "pageup", "pgdn": "pagedown", "arrowleft": "left", "arrowright": "right", "arrowup": "up",
           "arrowdown": "down", "lwin": "win", "cmd": "win", "command": "win", "super": "win", "windows": "win",
           "option": "alt", "menu": "alt", "spacebar": "space", "back": "backspace", "caps": "capslock",
           "prtsc": "printscreen"}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90, 0xA3, 0xA5,
            0x2C}
MODIFIERS = {"ctrl", "shift", "alt", "win", "lctrl", "rctrl", "lshift", "rshift", "lalt", "ralt", "rwin"}
VK_SHIFT, VK_CONTROL, VK_MENU, VK_RETURN, VK_TAB = 0x10, 0x11, 0x12, 0x0D, 0x09


@dataclass(frozen=True)
class KeySpec:
    name: str
    vk: int
    extended: bool = False
    shift: bool = False        # character keys that need Shift on the current layout (e.g. '?')

    @property
    def is_modifier(self) -> bool:
        return self.name in MODIFIERS


def normalize_key_name(name: str) -> str:
    n = str(name).strip()
    if len(n) == 1:
        return n.lower() if n.isalpha() else n
    n = n.lower().replace(" ", "")
    return ALIASES.get(n, n)


def parse_key(name: str) -> KeySpec:
    """Key name -> KeySpec. Accepts names (enter, ctrl, f5, ...) and single printable ASCII chars."""
    n = normalize_key_name(name)
    if n in VK:
        vk = VK[n]
        return KeySpec(n, vk, vk in EXTENDED)
    if len(n) == 1 and n.isascii() and n.isprintable():
        if n.isalnum():
            return KeySpec(n, ord(n.upper()))
        r = ctypes.windll.user32.VkKeyScanW(ctypes.c_wchar(n))
        if r == -1 or (r & 0xFF) == 0xFF:
            raise ValueError(f"character {n!r} has no key on the current keyboard layout")
        shift_state = (r >> 8) & 0xFF
        if shift_state & 0x06:  # needs Ctrl/Alt (AltGr) -> use type_text instead
            raise ValueError(f"character {n!r} needs AltGr on this layout; use type_text")
        return KeySpec(n, r & 0xFF, False, bool(shift_state & 1))
    raise ValueError(f"unknown key {name!r}")


def parse_combo(combo: str) -> list[str]:
    """'ctrl+shift+s' or 'ctrl s' (UI-TARS style) -> ['ctrl', 'shift', 's']"""
    parts = [p for p in combo.replace("+", " ").split() if p]
    if not parts:
        raise ValueError("empty key combination")
    return [normalize_key_name(p) for p in parts]


def combo_key(keys: list[str]) -> frozenset[str]:
    """Order-insensitive identity of a combination, for policy matching."""
    out = set()
    for k in keys:
        k = normalize_key_name(k)
        out.add({"lctrl": "ctrl", "rctrl": "ctrl", "lshift": "shift", "rshift": "shift", "lalt": "alt",
                 "ralt": "alt", "rwin": "win"}.get(k, k))
    return frozenset(out)


class Keyboard:
    def __init__(self, backend: InputBackend, *, key_interval_s: float = 0.0, lock=None):
        self.backend = backend
        self.key_interval_s = key_interval_s
        self._held: dict[int, KeySpec] = {}
        self._lock = lock or threading.RLock()     # shared with the mouse, see mouse.py

    @property
    def held_keys(self) -> list[str]:
        return [k.name for k in self._held.values()]

    def _send(self, spec: KeySpec, down: bool) -> None:
        with self._lock:
            self.backend.key_events([("vk", spec.vk, down, spec.extended)])
            if down:
                self._held[spec.vk] = spec
            else:
                self._held.pop(spec.vk, None)

    def key_down(self, key: str) -> None:
        spec = parse_key(key)
        if spec.shift and VK_SHIFT not in self._held:
            self._send(KeySpec("shift", VK_SHIFT), True)
        self._send(spec, True)

    def key_up(self, key: str) -> None:
        spec = parse_key(key)
        self._send(spec, False)
        if spec.shift and VK_SHIFT in self._held and self._held[VK_SHIFT].name == "shift":
            self._send(KeySpec("shift", VK_SHIFT), False)

    def press(self, key: str, repeat: int = 1, checkpoint: Checkpoint = None) -> None:
        spec = parse_key(key)
        for _ in range(repeat):
            if checkpoint:
                checkpoint()
            ev = [("vk", spec.vk, True, spec.extended), ("vk", spec.vk, False, spec.extended)]
            if spec.shift:
                ev = [("vk", VK_SHIFT, True, False)] + ev + [("vk", VK_SHIFT, False, False)]
            self.backend.key_events(ev)   # one atomic batch per key press
            if self.key_interval_s:
                sleep_checked(self.key_interval_s, checkpoint)

    def hotkey(self, *keys: str, checkpoint: Checkpoint = None) -> None:
        """Press keys in order, release in reverse order. Keys are always released, even on error."""
        specs = [parse_key(k) for k in keys]
        if not specs:
            raise ValueError("hotkey needs at least one key")
        pressed: list[KeySpec] = []
        try:
            for s in specs:
                if checkpoint:
                    checkpoint()
                self._send(s, True)
                pressed.append(s)
                time.sleep(0.01)
        finally:
            for s in reversed(pressed):
                if s.vk in self._held:       # a halt may already have released it
                    self._send(s, False)

    def type_text(self, text: str, interval_s: float = 0.0, checkpoint: Checkpoint = None) -> int:
        """Type text as Unicode input. Returns the number of characters sent."""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        n = 0
        for ch in text:
            if checkpoint:
                checkpoint()
            if ch == "\n":
                self.backend.key_events([("vk", VK_RETURN, True, False), ("vk", VK_RETURN, False, False)])
            elif ch == "\t":
                self.backend.key_events([("vk", VK_TAB, True, False), ("vk", VK_TAB, False, False)])
            else:
                b = ch.encode("utf-16-le")
                units = [int.from_bytes(b[i:i + 2], "little") for i in range(0, len(b), 2)]
                ev = [("unicode", u, True, False) for u in units] + [("unicode", u, False, False) for u in units]
                if len(units) == 1:
                    ev = [("unicode", units[0], True, False), ("unicode", units[0], False, False)]
                self.backend.key_events(ev)
            n += 1
            if interval_s:
                sleep_checked(interval_s, checkpoint)
        return n

    def release_all(self) -> None:
        with self._lock:
            for vk, spec in list(self._held.items()):
                try:
                    self.backend.key_events([("vk", vk, False, spec.extended)])
                except OSError:          # stays tracked, retried on the next release
                    continue
                self._held.pop(vk, None)
