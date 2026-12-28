"""LCA Range (假人靶场) 3D first-person aiming practice game."""
from __future__ import annotations

from .core import (
    FIXED_DT,
    HFOV_DEG,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    PointerLockController,
    RangeConfig,
    RangeGame,
    SimplePlayer,
    SpeedPreset,
    compute_layout,
    project_point,
    run_headless_session,
    unproject_screen,
)

__all__ = [
    "FIXED_DT",
    "HFOV_DEG",
    "WINDOW_HEIGHT",
    "WINDOW_WIDTH",
    "PointerLockController",
    "RangeConfig",
    "RangeGame",
    "SimplePlayer",
    "SpeedPreset",
    "compute_layout",
    "project_point",
    "run_headless_session",
    "unproject_screen",
]
