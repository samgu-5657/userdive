"""Pure-Python motion, sampling, scoring, and JSONL logging logic for aim practice.

This module intentionally does not import tkinter or any desktop-control library.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import math
from pathlib import Path
import random
from typing import Any


class Mode(str, Enum):
    """Target movement modes."""

    STATIC = "static"
    LINEAR = "linear"
    RANDOM = "random"


MODE_LABELS_ZH: dict[Mode, str] = {
    Mode.STATIC: "静止目标",
    Mode.LINEAR: "匀速移动",
    Mode.RANDOM: "随机变向",
}


@dataclass(frozen=True)
class AimConfig:
    """Configuration for one aim practice session."""

    mode: Mode = Mode.STATIC
    radius: float = 28.0
    speed: float = 180.0
    count: int = 10
    seed: int = 42
    width: int = 1280
    height: int = 720
    tick_ms: int = 16
    min_turn_interval: float = 0.35
    max_turn_interval: float = 0.90
    top_margin: float = 56.0
    side_margin: float = 16.0

    def __post_init__(self) -> None:
        if not isinstance(self.mode, Mode):
            object.__setattr__(self, "mode", Mode(self.mode))
        if self.radius <= 0:
            raise ValueError(f"radius must be positive, got {self.radius}")
        if self.speed < 0:
            raise ValueError(f"speed must be non-negative, got {self.speed}")
        if self.count < 1:
            raise ValueError(f"count must be >= 1, got {self.count}")
        if self.tick_ms < 1:
            raise ValueError(f"tick_ms must be >= 1, got {self.tick_ms}")
        if self.min_turn_interval <= 0 or self.max_turn_interval < self.min_turn_interval:
            raise ValueError(
                f"Invalid turn interval range: [{self.min_turn_interval}, {self.max_turn_interval}]"
            )
        min_x = self.side_margin + self.radius
        max_x = self.width - self.side_margin - self.radius
        min_y = self.top_margin + self.radius
        max_y = self.height - self.side_margin - self.radius
        if max_x <= min_x or max_y <= min_y:
            raise ValueError(
                f"Arena {self.width}x{self.height} is too small for radius {self.radius}"
            )

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Return allowed target center bounds (min_x, min_y, max_x, max_y)."""
        return (
            self.side_margin + self.radius,
            self.top_margin + self.radius,
            self.width - self.side_margin - self.radius,
            self.height - self.side_margin - self.radius,
        )


@dataclass
class Target:
    """State of a single target in arena-local coordinates."""

    index: int
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    spawn_time: float
    next_turn_time: float | None = None

    def screen_center(self, origin_x: float = 0.0, origin_y: float = 0.0) -> tuple[float, float]:
        """Convert target center to screen physical pixel coordinates."""
        return (origin_x + self.x, origin_y + self.y)


@dataclass(frozen=True)
class ClickRecord:
    """Recorded click outcome in screen physical pixels."""

    timestamp: float
    target_index: int
    hit: bool
    error_px: float
    reaction_s: float
    target_x: float
    target_y: float
    cursor_x: float
    cursor_y: float

    def to_event(self) -> dict[str, Any]:
        return {
            "type": "click",
            "timestamp": round(self.timestamp, 6),
            "target_index": self.target_index,
            "hit": self.hit,
            "error_px": round(self.error_px, 3),
            "reaction_s": round(self.reaction_s, 6),
            "target_x": round(self.target_x, 3),
            "target_y": round(self.target_y, 3),
            "cursor_x": round(self.cursor_x, 3),
            "cursor_y": round(self.cursor_y, 3),
        }


@dataclass(frozen=True)
class SampleRecord:
    """Periodic (16 ms) target and cursor sample in screen physical pixels."""

    timestamp: float
    target_index: int
    target_x: float
    target_y: float
    cursor_x: float
    cursor_y: float
    inside: bool

    def to_event(self) -> dict[str, Any]:
        return {
            "type": "sample",
            "timestamp": round(self.timestamp, 6),
            "target_index": self.target_index,
            "target_x": round(self.target_x, 3),
            "target_y": round(self.target_y, 3),
            "cursor_x": round(self.cursor_x, 3),
            "cursor_y": round(self.cursor_y, 3),
            "inside": self.inside,
        }


def _reflect(value: float, low: float, high: float, velocity: float) -> tuple[float, float]:
    """Reflect a coordinate inside [low, high] and flip velocity accordingly."""
    if high <= low:
        return (low, 0.0)
    while value < low or value > high:
        if value < low:
            value = low + (low - value)
            velocity = abs(velocity)
        elif value > high:
            value = high - (value - high)
            velocity = -abs(velocity)
    return (value, velocity)


class AimSession:
    """Deterministic aim practice session state machine."""

    def __init__(self, config: AimConfig, start_time: float = 0.0) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self.start_time = start_time
        self.elapsed = 0.0
        self.finished = False
        self.clicks: list[ClickRecord] = []
        self.samples: list[SampleRecord] = []
        self._hit_count = 0
        self._current_target: Target | None = None
        self._spawn_next(timestamp=start_time)

    @property
    def current_target(self) -> Target | None:
        return self._current_target

    @property
    def hits(self) -> int:
        return self._hit_count

    @property
    def misses(self) -> int:
        return len(self.clicks) - self._hit_count

    def _random_velocity(self) -> tuple[float, float]:
        if self.config.mode == Mode.STATIC or self.config.speed == 0.0:
            return (0.0, 0.0)
        angle = self._rng.uniform(0.0, 2.0 * math.pi)
        return (math.cos(angle) * self.config.speed, math.sin(angle) * self.config.speed)

    def _spawn_next(self, timestamp: float) -> None:
        if self._hit_count >= self.config.count:
            self._current_target = None
            self.finished = True
            return

        min_x, min_y, max_x, max_y = self.config.bounds
        x = self._rng.uniform(min_x, max_x)
        y = self._rng.uniform(min_y, max_y)
        vx, vy = self._random_velocity()
        next_turn_time: float | None = None
        if self.config.mode == Mode.RANDOM and self.config.speed > 0.0:
            interval = self._rng.uniform(
                self.config.min_turn_interval,
                self.config.max_turn_interval,
            )
            next_turn_time = self.elapsed + interval

        self._current_target = Target(
            index=self._hit_count,
            x=x,
            y=y,
            vx=vx,
            vy=vy,
            radius=self.config.radius,
            spawn_time=timestamp,
            next_turn_time=next_turn_time,
        )

    def step(self, dt: float) -> None:
        """Advance simulation time and move the current target deterministically."""
        if dt < 0:
            raise ValueError(f"dt must be non-negative, got {dt}")
        if self.finished or self._current_target is None or dt == 0.0:
            return

        target = self._current_target
        remaining = dt
        min_x, min_y, max_x, max_y = self.config.bounds

        while remaining > 0.0:
            if (
                self.config.mode == Mode.RANDOM
                and target.next_turn_time is not None
                and self.elapsed + remaining >= target.next_turn_time
            ):
                step_dt = max(0.0, target.next_turn_time - self.elapsed)
                if step_dt > 0.0:
                    target.x, target.vx = _reflect(
                        target.x + target.vx * step_dt, min_x, max_x, target.vx
                    )
                    target.y, target.vy = _reflect(
                        target.y + target.vy * step_dt, min_y, max_y, target.vy
                    )
                    self.elapsed += step_dt
                    remaining -= step_dt
                target.vx, target.vy = self._random_velocity()
                target.next_turn_time = self.elapsed + self._rng.uniform(
                    self.config.min_turn_interval,
                    self.config.max_turn_interval,
                )
            else:
                target.x, target.vx = _reflect(
                    target.x + target.vx * remaining, min_x, max_x, target.vx
                )
                target.y, target.vy = _reflect(
                    target.y + target.vy * remaining, min_y, max_y, target.vy
                )
                self.elapsed += remaining
                remaining = 0.0

    def record_sample(
        self,
        timestamp: float,
        cursor_x: float,
        cursor_y: float,
        origin_x: float = 0.0,
        origin_y: float = 0.0,
    ) -> SampleRecord | None:
        """Record one periodic sample of target and cursor positions in physical pixels."""
        if self.finished or self._current_target is None:
            return None
        target = self._current_target
        tx, ty = target.screen_center(origin_x, origin_y)
        error_px = math.hypot(cursor_x - tx, cursor_y - ty)
        record = SampleRecord(
            timestamp=timestamp,
            target_index=target.index,
            target_x=tx,
            target_y=ty,
            cursor_x=float(cursor_x),
            cursor_y=float(cursor_y),
            inside=error_px <= target.radius,
        )
        self.samples.append(record)
        return record

    def register_click(
        self,
        timestamp: float,
        cursor_x: float,
        cursor_y: float,
        origin_x: float = 0.0,
        origin_y: float = 0.0,
    ) -> ClickRecord | None:
        """Evaluate a click at screen physical pixel coordinates against the active target."""
        if self.finished or self._current_target is None:
            return None
        target = self._current_target
        tx, ty = target.screen_center(origin_x, origin_y)
        error_px = math.hypot(cursor_x - tx, cursor_y - ty)
        hit = error_px <= target.radius
        reaction_s = max(0.0, timestamp - target.spawn_time)
        record = ClickRecord(
            timestamp=timestamp,
            target_index=target.index,
            hit=hit,
            error_px=error_px,
            reaction_s=reaction_s,
            target_x=tx,
            target_y=ty,
            cursor_x=float(cursor_x),
            cursor_y=float(cursor_y),
        )
        self.clicks.append(record)
        if hit:
            self._hit_count += 1
            self._spawn_next(timestamp=timestamp)
        return record

    def summary(self) -> dict[str, Any]:
        """Compute the JSON summary dictionary for the session."""
        total_clicks = len(self.clicks)
        hit_clicks = [c for c in self.clicks if c.hit]
        hits = len(hit_clicks)
        misses = total_clicks - hits
        hit_rate = (hits / total_clicks) if total_clicks > 0 else 0.0
        mean_error_px = (
            sum(c.error_px for c in self.clicks) / total_clicks if total_clicks > 0 else 0.0
        )
        mean_time_s = (
            sum(c.reaction_s for c in hit_clicks) / hits if hits > 0 else 0.0
        )
        total_samples = len(self.samples)
        on_target_samples = sum(1 for s in self.samples if s.inside)
        on_target_ratio = (on_target_samples / total_samples) if total_samples > 0 else 0.0

        return {
            "mode": self.config.mode.value,
            "seed": self.config.seed,
            "radius": self.config.radius,
            "speed": self.config.speed,
            "target_count": self.config.count,
            "finished": self.finished,
            "hits": hits,
            "misses": misses,
            "total_clicks": total_clicks,
            "hit_rate": round(hit_rate, 6),
            "mean_error_px": round(mean_error_px, 3),
            "mean_time_s": round(mean_time_s, 6),
            "on_target_ratio": round(on_target_ratio, 6),
            "samples": total_samples,
            "samples_on_target": on_target_samples,
            "total_time_s": round(self.elapsed, 6),
        }


class JsonlLogger:
    """Append-only UTF-8 JSONL event logger."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = self.path.open("w", encoding="utf-8", newline="\n")

    def write(self, event: dict[str, Any], flush: bool = False) -> None:
        self._fp.write(json.dumps(event, ensure_ascii=False) + "\n")
        if flush:
            self._fp.flush()

    def close(self) -> None:
        if not self._fp.closed:
            self._fp.flush()
            self._fp.close()

    def __enter__(self) -> "JsonlLogger":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
