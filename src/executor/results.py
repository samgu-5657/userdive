"""Structured results and error types of the executor."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    VALIDATION = "validation_error"
    BLOCKED = "blocked"
    CONFIRMATION_REQUIRED = "confirmation_required"
    EMERGENCY_STOP = "emergency_stop"
    PAUSED = "paused"
    TAKEOVER = "user_takeover"
    TIMEOUT = "timeout"
    DUPLICATE = "duplicate_action"
    CANCELLED = "cancelled"
    NOT_FOUND = "not_found"
    FOCUS_FAILED = "focus_failed"
    PATTERN_UNAVAILABLE = "pattern_unavailable"
    INPUT_FAILED = "input_failed"
    LAUNCH_FAILED = "launch_failed"
    INTERNAL = "internal_error"


class ExecutorError(Exception):
    code: ErrorCode = ErrorCode.INTERNAL

    def __init__(self, message: str, *, data: dict | None = None):
        super().__init__(message)
        self.data = data or {}


class ValidationError(ExecutorError):
    code = ErrorCode.VALIDATION


class SafetyBlocked(ExecutorError):
    code = ErrorCode.BLOCKED


class ConfirmationRequired(ExecutorError):
    code = ErrorCode.CONFIRMATION_REQUIRED


class EmergencyStopped(ExecutorError):
    code = ErrorCode.EMERGENCY_STOP


class Paused(ExecutorError):
    code = ErrorCode.PAUSED


class TakeoverDetected(ExecutorError):
    code = ErrorCode.TAKEOVER


class ActionTimeout(ExecutorError):
    code = ErrorCode.TIMEOUT


class DuplicateAction(ExecutorError):
    code = ErrorCode.DUPLICATE


class Cancelled(ExecutorError):
    code = ErrorCode.CANCELLED


class NotFound(ExecutorError):
    code = ErrorCode.NOT_FOUND


class FocusFailed(ExecutorError):
    code = ErrorCode.FOCUS_FAILED


class PatternUnavailable(ExecutorError):
    code = ErrorCode.PATTERN_UNAVAILABLE


class InputFailed(ExecutorError):
    code = ErrorCode.INPUT_FAILED


class LaunchFailed(ExecutorError):
    code = ErrorCode.LAUNCH_FAILED


@dataclass
class ActionResult:
    success: bool
    action: str
    duration_ms: float
    error: str | None = None
    error_code: str | None = None
    dry_run: bool = False
    risk: str | None = None
    action_id: str | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Plain data for logs and reports. A screenshot is reduced to its size and position."""
        shots = {k: v.describe() for k, v in self.data.items() if hasattr(v, "describe")}
        d = asdict(replace(self, data={k: v for k, v in self.data.items() if k not in shots}))
        d["data"].update(shots)
        return d

    @property
    def blocked(self) -> bool:
        return self.error_code in {ErrorCode.BLOCKED.value, ErrorCode.CONFIRMATION_REQUIRED.value,
                                   ErrorCode.EMERGENCY_STOP.value, ErrorCode.PAUSED.value,
                                   ErrorCode.TAKEOVER.value, ErrorCode.DUPLICATE.value, ErrorCode.CANCELLED.value,
                                   ErrorCode.VALIDATION.value}
