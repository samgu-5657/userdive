"""Pure logic for the status bar and confirmation dialog (no tkinter, no executor)."""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

DEFAULT_CONFIRM_TIMEOUT_SECONDS = 30.0

# Win32 extended window styles for a topmost, non-activating, click-through overlay.
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
OVERLAY_EXSTYLE_FLAGS = (
    WS_EX_TOPMOST | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE
)


class AgentStatus(str, Enum):
    """High-level agent state shown on the top status bar."""

    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    USER_TAKEOVER = "user_takeover"


STATUS_LABELS: dict[AgentStatus, str] = {
    AgentStatus.RUNNING: "运行",
    AgentStatus.PAUSED: "暂停",
    AgentStatus.STOPPED: "停止",
    AgentStatus.USER_TAKEOVER: "你已接管",
}

STATUS_COLORS: dict[AgentStatus, str] = {
    AgentStatus.RUNNING: "#1f7a4c",
    AgentStatus.PAUSED: "#a3620a",
    AgentStatus.STOPPED: "#8f2d2d",
    AgentStatus.USER_TAKEOVER: "#2858a8",
}


@dataclass(frozen=True)
class StatusSnapshot:
    """Immutable view model for a single status bar update."""

    task: str
    step: str
    status: AgentStatus

    @property
    def status_label(self) -> str:
        return STATUS_LABELS[self.status]

    @property
    def status_color(self) -> str:
        return STATUS_COLORS[self.status]

    def format_text(self) -> str:
        task = self.task.strip() or "无"
        step = self.step.strip() or "等待中"
        return f"任务：{task}  |  步骤：{step}  |  状态：{self.status_label}"


class ConfirmOutcome(str, Enum):
    """Possible outcomes of a confirmation prompt."""

    APPROVED = "approved"
    CANCELLED = "cancelled"
    ESCAPED = "escaped"
    CLOSED = "closed"
    TIMEOUT = "timeout"


_CANCEL_OUTCOMES = {
    ConfirmOutcome.CANCELLED,
    ConfirmOutcome.ESCAPED,
    ConfirmOutcome.CLOSED,
    ConfirmOutcome.TIMEOUT,
}


@dataclass(frozen=True)
class ConfirmRequest:
    """Details displayed to the user before performing a sensitive action."""

    action: str
    target_window: str
    reason: str
    timeout_seconds: float = DEFAULT_CONFIRM_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        if not self.action.strip():
            raise ValueError("action must not be empty")
        if not self.target_window.strip():
            raise ValueError("target_window must not be empty")
        if not self.reason.strip():
            raise ValueError("reason must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


@dataclass(frozen=True)
class ConfirmResult:
    """Final immutable result of a confirmation dialog."""

    outcome: ConfirmOutcome
    elapsed_seconds: float

    @property
    def approved(self) -> bool:
        return self.outcome is ConfirmOutcome.APPROVED


class ConfirmSession:
    """Countdown and decision state machine that never defaults to approval."""

    def __init__(
        self,
        request: ConfirmRequest,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.request = request
        self._clock = clock
        self._started_at = clock()
        self._result: ConfirmResult | None = None

    @property
    def result(self) -> ConfirmResult | None:
        return self._result

    @property
    def decided(self) -> bool:
        return self._result is not None

    def elapsed_seconds(self) -> float:
        return max(0.0, self._clock() - self._started_at)

    def remaining_seconds(self) -> float:
        if self._result is not None:
            return 0.0
        return max(0.0, self.request.timeout_seconds - self.elapsed_seconds())

    def remaining_whole_seconds(self) -> int:
        return int(math.ceil(self.remaining_seconds()))

    def is_expired(self) -> bool:
        return self.remaining_seconds() <= 0.0

    def cancel_button_text(self) -> str:
        return f"取消（{self.remaining_whole_seconds()} 秒）"

    def countdown_text(self) -> str:
        rem = self.remaining_whole_seconds()
        if rem <= 0:
            return "已超时，已自动取消"
        return f"{rem} 秒内未回应将自动取消"

    def tick(self) -> ConfirmResult | None:
        """Advance timeout check; auto-cancels once the deadline passes."""
        if self._result is not None:
            return self._result
        if self.is_expired():
            self._result = ConfirmResult(
                outcome=ConfirmOutcome.TIMEOUT,
                elapsed_seconds=self.elapsed_seconds(),
            )
            return self._result
        return None

    def approve(self) -> ConfirmResult:
        """Record user approval unless already decided or timed out."""
        expired = self.tick()
        if expired is not None:
            return expired
        self._result = ConfirmResult(
            outcome=ConfirmOutcome.APPROVED,
            elapsed_seconds=self.elapsed_seconds(),
        )
        return self._result

    def cancel(self, outcome: ConfirmOutcome = ConfirmOutcome.CANCELLED) -> ConfirmResult:
        """Record a cancellation outcome (idempotent once decided)."""
        if outcome not in _CANCEL_OUTCOMES:
            raise ValueError(f"invalid cancel outcome: {outcome!r}")
        if self._result is not None:
            return self._result
        self._result = ConfirmResult(
            outcome=outcome,
            elapsed_seconds=self.elapsed_seconds(),
        )
        return self._result

    def finalize_default(self) -> ConfirmResult:
        """Fallback result if the UI tears down unexpectedly: always cancel."""
        if self._result is not None:
            return self._result
        return self.cancel(ConfirmOutcome.CLOSED)


def compute_overlay_exstyle(current_style: int) -> int:
    """Return a Win32 extended style mask with click-through and no-activate flags set."""
    return current_style | OVERLAY_EXSTYLE_FLAGS


def compute_top_bar_geometry(
    screen_width: int,
    bar_width: int = 760,
    bar_height: int = 44,
    top_margin: int = 10,
) -> tuple[int, int, int, int]:
    """Compute centered top-edge (width, height, x, y) clamped to the screen width."""
    width = max(240, min(bar_width, max(240, screen_width - 24)))
    height = max(28, bar_height)
    x = max(0, (screen_width - width) // 2)
    y = max(0, top_margin)
    return (width, height, x, y)
