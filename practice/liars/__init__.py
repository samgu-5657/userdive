"""LCA Liars (吹牛牌) four-player bluffing card practice game."""
from __future__ import annotations

from .core import (
    LiarsConfig,
    LiarsGame,
    Personality,
    SimplePlayer,
    build_deck,
    compute_layout,
    run_headless_game,
)

__all__ = [
    "LiarsConfig",
    "LiarsGame",
    "Personality",
    "SimplePlayer",
    "build_deck",
    "compute_layout",
    "run_headless_game",
]
