"""Write-authorization gate.

Every function that changes the desktop (SendInput, SetCursorPos, window changes, UIA patterns,
process launch, file writes, clipboard writes) calls require() first. Authorization exists only
while ExecutorController.execute() runs a validated, safety-checked write action ("execute"), or
while held keys/buttons are being released ("release").

This prevents modules from reaching the low-level write path by accident or through a forgotten
shortcut. It is NOT a security boundary against hostile code in the same Python process (which
could call ctypes directly); that would need the executor in a separate process.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Callable, Iterator

_tls = threading.local()


class NotAuthorized(PermissionError):
    """A desktop write was attempted outside ExecutorController.execute()."""


def _stack() -> list:
    s = getattr(_tls, "stack", None)
    if s is None:
        s = _tls.stack = []
    return s


@contextmanager
def authorized(mode: str, check: Callable[[], None] | None = None) -> Iterator[None]:
    """mode: "execute" (check() is run before every write; it raises to abort) or "release"."""
    if mode not in ("execute", "release"):
        raise ValueError(f"unknown mode {mode!r}")
    s = _stack()
    s.append((mode, check))
    try:
        yield
    finally:
        s.pop()


def require(release_only: bool = False) -> None:
    """Call immediately before writing. release_only: the write can only let go of something
    (key up, button up, clipboard restore), which must stay possible after a halt."""
    s = _stack()
    if not s:
        raise NotAuthorized("desktop writes are only possible through ExecutorController.execute()")
    mode, check = s[-1]
    if release_only:
        return
    if mode != "execute":
        raise NotAuthorized("only releasing keys/buttons is allowed here")
    if check is not None:
        check()


def checkpoint() -> None:
    """Abort a long wait if the running action has been halted. No-op outside an action."""
    s = _stack()
    if s and s[-1][1] is not None:
        s[-1][1]()
