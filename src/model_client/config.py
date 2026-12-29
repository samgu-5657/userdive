"""Configuration for the local model client. Only local endpoints are accepted."""
from __future__ import annotations

import ipaddress
import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

from .exceptions import ConfigError

DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
PROJECT_ROOT = Path(__file__).resolve().parents[2]   # src/model_client/config.py -> project root
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "model_client.toml"
ENV_OVERRIDES = {"LCA_MODEL_BASE_URL": "base_url", "LCA_MODEL_API_KEY": "api_key", "LCA_MODEL_ID": "model",
                 "LCA_MODEL_LOG_DIR": "raw_log_dir"}


def is_local_host(host: str, allow_lan: bool = False) -> bool:
    """Loopback is always allowed; private LAN IPs only with allow_lan; hostnames other than
    'localhost' are refused because they could resolve to a remote (cloud) machine."""
    h = host.strip("[]").lower()
    if h == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    return allow_lan and ip.is_private


@dataclass(frozen=True)
class ModelClientConfig:
    base_url: str = DEFAULT_BASE_URL          # OpenAI-compatible root, e.g. http://127.0.0.1:8080/v1
    api_key: str | None = field(default=None, repr=False)
    model: str | None = None                  # None -> first id reported by GET /v1/models
    connect_timeout: float = 5.0
    read_timeout: float = 180.0               # max silence between bytes (non-stream: whole generation)
    write_timeout: float = 30.0
    health_timeout: float = 5.0
    stream: bool = True                       # default mode for LocalModelClient.ask()
    max_retries: int = 2                      # only for connect failures / HTTP 503, never mid-generation
    retry_backoff: float = 0.5
    allow_lan: bool = False
    raw_log_dir: str | None = None            # JSONL log of every request/response (images not inlined)
    image_max_tokens: int = 2116              # llama.cpp default cap for Qwen-VL images
    image_min_tokens: int = 1024              # grounding needs >= 1024 image tokens
    capability_cache_s: float = 30.0

    def __post_init__(self) -> None:
        parts = urlsplit(self.base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ConfigError(f"invalid base_url {self.base_url!r}")
        if not is_local_host(parts.hostname, self.allow_lan):
            raise ConfigError(
                f"refusing non-local model endpoint {parts.hostname!r}: this client only talks to local "
                "inference servers (allow_lan=true permits private LAN IP addresses)")
        for name in ("connect_timeout", "read_timeout", "write_timeout", "health_timeout"):
            if not getattr(self, name) > 0:
                raise ConfigError(f"{name} must be > 0")
        if self.max_retries < 0 or self.retry_backoff < 0:
            raise ConfigError("max_retries and retry_backoff must be >= 0")
        if not 0 < self.image_min_tokens <= self.image_max_tokens:
            raise ConfigError("need 0 < image_min_tokens <= image_max_tokens")
        if self.api_key == "":
            object.__setattr__(self, "api_key", None)
        if self.model == "":
            object.__setattr__(self, "model", None)
        object.__setattr__(self, "base_url", self.base_url.rstrip("/"))

    @property
    def server_root(self) -> str:
        """Server root for llama.cpp native endpoints (/health, /props, /slots)."""
        return self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url

    @classmethod
    def load(cls, path: str | Path | None = None, *, use_env: bool = True, **overrides) -> "ModelClientConfig":
        """Defaults <- config/model_client.toml [model_client] <- env (LCA_MODEL_*) <- overrides."""
        values: dict = {}
        p = Path(path) if path is not None else DEFAULT_CONFIG_PATH
        if path is not None and not p.exists():
            raise ConfigError(f"config file not found: {p}")
        if p.exists():
            with p.open("rb") as f:
                section = tomllib.load(f).get("model_client", {})
            unknown = set(section) - {f.name for f in fields(cls)}
            if unknown:
                raise ConfigError(f"unknown keys in {p}: {sorted(unknown)}")
            values.update(section)
            rl = values.get("raw_log_dir")
            if rl and not Path(rl).is_absolute():
                values["raw_log_dir"] = str((p.parent.parent / rl).resolve())
        if use_env:
            for env, key in ENV_OVERRIDES.items():
                if os.environ.get(env):
                    values[key] = os.environ[env]
        values.update(overrides)
        try:
            return cls(**values)
        except TypeError as e:
            raise ConfigError(str(e)) from e
