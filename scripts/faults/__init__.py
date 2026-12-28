"""Local-only fault-injection practice website for testing recovery behavior."""
from __future__ import annotations

from .server import FAULTS, FaultServer, start

__all__ = ["FAULTS", "FaultServer", "start"]
