"""LCA Lanes (双路对战) real-time two-lane card battle practice game."""
from __future__ import annotations

from .core import (
    ARENA_H,
    ARENA_RECT,
    ARENA_W,
    CARD_SPECS,
    DECK_ORDER,
    FIXED_DT,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    Difficulty,
    LanesConfig,
    LanesGame,
    SimplePlayer,
    compute_layout,
    run_headless_match,
)

__all__ = [
    "ARENA_H",
    "ARENA_RECT",
    "ARENA_W",
    "CARD_SPECS",
    "DECK_ORDER",
    "FIXED_DT",
    "WINDOW_HEIGHT",
    "WINDOW_WIDTH",
    "Difficulty",
    "LanesConfig",
    "LanesGame",
    "SimplePlayer",
    "compute_layout",
    "run_headless_match",
]
