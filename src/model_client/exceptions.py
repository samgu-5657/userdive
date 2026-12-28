"""Errors raised by the local model client.

None of these ever trigger a fallback to another provider: when the local server is unavailable
the caller gets an explicit error and decides what to do (normally: report it to the user).
"""
from __future__ import annotations

from typing import Any


class ModelClientError(Exception):
    """Base class for all model client errors."""


class ConfigError(ModelClientError):
    """Invalid configuration, e.g. a non-local endpoint or an unknown model id."""


class ModelUnavailableError(ModelClientError):
    """The local server is offline, still loading, or dropped the connection."""


class ModelTimeoutError(ModelClientError):
    """The server did not answer within the configured timeout."""


class ModelHTTPError(ModelClientError):
    """The server answered with a non-success HTTP status."""

    def __init__(self, status_code: int, message: str, body: str | None = None):
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.body = body


class ModelResponseError(ModelClientError):
    """The server answered, but the payload is not what was expected (bad JSON, missing fields)."""

    def __init__(self, message: str, raw: Any = None):
        super().__init__(message)
        self.raw = raw


class RequestCancelledError(ModelClientError):
    """The request was cancelled by the caller. ``partial_text`` holds text received so far."""

    def __init__(self, message: str = "request cancelled", partial_text: str = ""):
        super().__init__(message)
        self.partial_text = partial_text


class CapabilityError(ModelClientError):
    """The request needs a capability (e.g. image input) the loaded model does not report."""
