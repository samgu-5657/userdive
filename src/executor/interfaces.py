"""Interfaces between the executor layers (real Win32 implementations and test fakes)."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from screen.coordinate_mapper import Region


@runtime_checkable
class InputBackend(Protocol):
    """Lowest layer: injects input. Implemented by executor.win32.Win32Input."""

    def move_abs(self, x: int, y: int) -> tuple[int, int]: ...
    def mouse_button(self, button: str, down: bool) -> None: ...
    def wheel(self, delta: int, horizontal: bool = False) -> None: ...
    def key_events(self, events: list[tuple[str, int, bool, bool]]) -> None:
        """events: (kind 'vk'|'unicode', code, down, extended) sent in one SendInput batch."""
    def cursor_pos(self) -> tuple[int, int]: ...


@runtime_checkable
class ScreenInfo(Protocol):
    def virtual_screen(self) -> Region: ...
    def monitors(self) -> list[Region]: ...
    def dpi_aware(self) -> bool: ...


@runtime_checkable
class SafetyProbe(Protocol):
    """Read-only desktop queries used by the safety controller."""

    def cursor_pos(self) -> tuple[int, int]: ...
    def foreground(self): ...                       # WindowInfo | None
    def window_at(self, x: int, y: int): ...        # WindowInfo | None (root window under the point)
    def element_context_at(self, x: int, y: int): ...  # ElementContext | None
    def focused_is_password(self) -> bool: ...
    def visible_windows(self) -> list: ...          # list[WindowInfo]
