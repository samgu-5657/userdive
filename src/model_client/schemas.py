"""Typed results returned by the local model client."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EndpointCheck:
    path: str
    ok: bool
    status_code: int | None
    latency_ms: float | None
    error: str | None = None


@dataclass
class ModelInfo:
    id: str
    aliases: list[str] = field(default_factory=list)
    owned_by: str | None = None
    input_modalities: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    n_ctx: int | None = None
    n_ctx_train: int | None = None
    n_params: int | None = None
    size_bytes: int | None = None
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def supports_images(self) -> bool | None:
        """True/False if the server says so, None if it does not report modalities."""
        if self.input_modalities:
            return "image" in self.input_modalities
        if self.capabilities:
            return "multimodal" in self.capabilities or "vision" in self.capabilities
        return None


@dataclass
class ServerHealth:
    online: bool
    status: str                      # "ok" | "loading" | "error" | "offline"
    base_url: str
    checks: dict[str, EndpointCheck] = field(default_factory=dict)
    models: list[ModelInfo] = field(default_factory=list)
    model_id: str | None = None      # id to send in requests (from /v1/models, not the GGUF name)
    model_path: str | None = None    # from /props (llama.cpp)
    vision: bool | None = None       # None = server did not report it; treated as "no vision"
    n_ctx: int | None = None
    build_info: str | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def latency_ms(self) -> float | None:
        c = self.checks.get("health")
        return c.latency_ms if c else None


@dataclass
class Usage:
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    cached_tokens: int | None = None

    @classmethod
    def from_dict(cls, d: dict | None) -> "Usage | None":
        if not d:
            return None
        return cls(d.get("prompt_tokens"), d.get("completion_tokens"), d.get("total_tokens"),
                   (d.get("prompt_tokens_details") or {}).get("cached_tokens"))


@dataclass
class Timings:
    """llama.cpp server timings (ms / tokens per second)."""
    prompt_n: int | None = None
    prompt_ms: float | None = None
    prompt_per_second: float | None = None
    predicted_n: int | None = None
    predicted_ms: float | None = None
    predicted_per_second: float | None = None
    cache_n: int | None = None

    @classmethod
    def from_dict(cls, d: dict | None) -> "Timings | None":
        if not d:
            return None
        return cls(d.get("prompt_n"), d.get("prompt_ms"), d.get("prompt_per_second"), d.get("predicted_n"),
                   d.get("predicted_ms"), d.get("predicted_per_second"), d.get("cache_n"))


@dataclass
class ChatResult:
    content: str
    finish_reason: str | None
    model: str | None
    usage: Usage | None
    timings: Timings | None
    latency_s: float                     # request start -> response complete
    streamed: bool
    first_token_s: float | None = None   # request start -> first non-empty text delta (stream only)
    headers_s: float | None = None       # request start -> HTTP response headers (stream only)
    chunks: int = 0                      # SSE data events received (stream only)
    cancelled: bool = False
    error: str | None = None
    tool_calls: list | None = None
    reasoning: str | None = None
    images: list[dict] = field(default_factory=list)   # metadata of every image actually sent
    raw: Any = field(default=None, repr=False)          # full JSON (non-stream) or list of SSE chunks
    request: dict = field(default_factory=dict, repr=False)  # sanitized request body

    @property
    def completion_tokens(self) -> int | None:
        if self.usage and self.usage.completion_tokens is not None:
            return self.usage.completion_tokens
        return self.timings.predicted_n if self.timings else None

    @property
    def tokens_per_second(self) -> float | None:
        if self.timings and self.timings.predicted_per_second:
            return self.timings.predicted_per_second
        n = self.completion_tokens
        if n and n > 1 and self.streamed and self.first_token_s is not None and self.latency_s > self.first_token_s:
            return (n - 1) / (self.latency_s - self.first_token_s)
        return None


@dataclass
class JsonResult:
    result: ChatResult
    data: Any
