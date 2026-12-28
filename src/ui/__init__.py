"""UI components for status display and action confirmation (demo-only, no executor import)."""
from __future__ import annotations

from .logic import (
    DEFAULT_CONFIRM_TIMEOUT_SECONDS,
    STATUS_COLORS,
    STATUS_LABELS,
    AgentStatus,
    ConfirmOutcome,
    ConfirmRequest,
    ConfirmResult,
    ConfirmSession,
    StatusSnapshot,
    compute_overlay_exstyle,
    compute_top_bar_geometry,
)

__all__ = [
    "AgentStatus",
    "ConfirmOutcome",
    "ConfirmRequest",
    "ConfirmResult",
    "ConfirmSession",
    "DEFAULT_CONFIRM_TIMEOUT_SECONDS",
    "STATUS_COLORS",
    "STATUS_LABELS",
    "StatusSnapshot",
    "compute_overlay_exstyle",
    "compute_top_bar_geometry",
]
