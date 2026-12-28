"""Mouse control on top of an InputBackend (SendInput). Coordinates are physical screen pixels.

These methods do no validation or safety checks themselves: they are only reachable through
ExecutorController.execute(), and the backend refuses writes without its authorization (guard).

Held buttons are tracked under a lock shared with the keyboard, so release_all() (called from
another thread on takeover / stop) cannot run between "button sent" and "button recorded".
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from .interfaces import InputBackend

Checkpoint = Callable[[], None] | None
BUTTONS = ("left", "right", "middle")
WHEEL_DELTA = 120
SLICE_S = 0.01


def _cp(checkpoint: Checkpoint) -> None:
    if checkpoint is not None:
        checkpoint()


def sleep_checked(seconds: float, checkpoint: Checkpoint = None) -> None:
    """Sleep in small slices so a halt interrupts long waits within ~10 ms."""
    end = time.monotonic() + seconds
    while True:
        _cp(checkpoint)
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(SLICE_S, left))


class Mouse:
    def __init__(self, backend: InputBackend, *, click_interval_s: float = 0.05, lock=None):
        self.backend = backend
        self.click_interval_s = click_interval_s
        self._held: set[str] = set()
        self._lock = lock or threading.RLock()

    @property
    def held_buttons(self) -> set[str]:
        return set(self._held)

    def position(self) -> tuple[int, int]:
        return self.backend.cursor_pos()

    def move_to(self, x: int, y: int) -> tuple[int, int]:
        return self.backend.move_abs(int(x), int(y))

    def mouse_down(self, button: str = "left") -> None:
        self._check(button)
        with self._lock:
            self.backend.mouse_button(button, True)
            self._held.add(button)

    def mouse_up(self, button: str = "left") -> None:
        self._check(button)
        with self._lock:
            self.backend.mouse_button(button, False)
            self._held.discard(button)

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1, checkpoint: Checkpoint = None,
              interval_s: float | None = None) -> tuple[int, int]:
        self._check(button)
        pos = self.move_to(x, y)
        for i in range(clicks):
            _cp(checkpoint)
            if i:
                sleep_checked(self.click_interval_s if interval_s is None else interval_s, checkpoint)
            try:
                self.mouse_down(button)
            finally:
                if button in self._held:
                    self.mouse_up(button)
        return pos

    def double_click(self, x: int, y: int, button: str = "left", checkpoint: Checkpoint = None) -> tuple[int, int]:
        return self.click(x, y, button, clicks=2, checkpoint=checkpoint)

    def right_click(self, x: int, y: int, checkpoint: Checkpoint = None) -> tuple[int, int]:
        return self.click(x, y, "right", checkpoint=checkpoint)

    def drag(self, start_x: int, start_y: int, end_x: int, end_y: int, button: str = "left",
             duration_s: float = 0.3, checkpoint: Checkpoint = None) -> tuple[int, int]:
        self._check(button)
        self.move_to(start_x, start_y)
        steps = max(5, int(duration_s / 0.016))
        try:
            self.mouse_down(button)
            sleep_checked(0.03, checkpoint)
            for i in range(1, steps + 1):
                _cp(checkpoint)
                x = round(start_x + (end_x - start_x) * i / steps)
                y = round(start_y + (end_y - start_y) * i / steps)
                self.move_to(x, y)
                sleep_checked(duration_s / steps, checkpoint)
            pos = self.move_to(end_x, end_y)
            sleep_checked(0.03, checkpoint)
        finally:
            if button in self._held:       # a halt may already have released it
                self.mouse_up(button)
        return pos

    def scroll(self, x: int, y: int, amount: int, horizontal: bool = False, checkpoint: Checkpoint = None,
               interval_s: float = 0.01) -> tuple[int, int]:
        """amount in wheel notches; positive = up (or right when horizontal)."""
        pos = self.move_to(x, y)
        step = 1 if amount > 0 else -1
        for _ in range(abs(int(amount))):
            _cp(checkpoint)
            self.backend.wheel(step * WHEEL_DELTA, horizontal)
            sleep_checked(interval_s, checkpoint)
        return pos

    def release_all(self) -> None:
        with self._lock:
            for b in list(self._held):
                try:
                    self.backend.mouse_button(b, False)
                except OSError:          # e.g. secure desktop: stays tracked, retried on the next release
                    continue
                self._held.discard(b)

    @staticmethod
    def _check(button: str) -> None:
        if button not in BUTTONS:
            raise ValueError(f"unknown mouse button {button!r}")
