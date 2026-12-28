"""Pure-Python fixed-timestep logic, scoring, logging, and rule player for LCA Catcher.

This module intentionally does not import tkinter or any desktop-control library.
All physics steps advance deterministically at DT = 1/60 seconds.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
import random
from typing import Any, Collection

FIXED_DT = 1.0 / 60.0
DEFAULT_WIDTH = 960
DEFAULT_HEIGHT = 640
HUD_HEIGHT = 48


class Difficulty(str, Enum):
    """Game difficulty presets controlling fall speed and spawn rate."""

    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"


@dataclass(frozen=True)
class DifficultySpec:
    """Parameters for one difficulty level."""

    label_zh: str
    spawn_interval_s: float
    speed_min: float
    speed_max: float
    stone_prob: float
    max_items: int


DIFFICULTY_SPECS: dict[Difficulty, DifficultySpec] = {
    Difficulty.EASY: DifficultySpec(
        label_zh="简单",
        spawn_interval_s=0.95,
        speed_min=170.0,
        speed_max=250.0,
        stone_prob=0.25,
        max_items=8,
    ),
    Difficulty.NORMAL: DifficultySpec(
        label_zh="普通",
        spawn_interval_s=0.68,
        speed_min=230.0,
        speed_max=340.0,
        stone_prob=0.35,
        max_items=12,
    ),
    Difficulty.HARD: DifficultySpec(
        label_zh="困难",
        spawn_interval_s=0.46,
        speed_min=300.0,
        speed_max=450.0,
        stone_prob=0.45,
        max_items=16,
    ),
}


@dataclass(frozen=True)
class CatcherConfig:
    """Configuration for one Catcher game session."""

    difficulty: Difficulty = Difficulty.NORMAL
    seed: int = 42
    duration_s: float = 30.0
    width: int = DEFAULT_WIDTH
    height: int = DEFAULT_HEIGHT
    lives: int = 3
    basket_width: float = 104.0
    basket_height: float = 24.0
    basket_speed: float = 480.0
    coin_radius: float = 14.0
    stone_radius: float = 16.0

    def __post_init__(self) -> None:
        if not isinstance(self.difficulty, Difficulty):
            object.__setattr__(self, "difficulty", Difficulty(self.difficulty))
        if self.duration_s <= 0:
            raise ValueError(f"duration_s must be positive, got {self.duration_s}")
        if self.lives < 1:
            raise ValueError(f"lives must be >= 1, got {self.lives}")
        if self.width < 320 or self.height < 240:
            raise ValueError(f"window size too small: {self.width}x{self.height}")
        if self.basket_width <= 0 or self.basket_width >= self.width:
            raise ValueError(f"invalid basket_width: {self.basket_width}")
        if self.basket_speed <= 0:
            raise ValueError(f"basket_speed must be positive, got {self.basket_speed}")


@dataclass
class FallingItem:
    """One falling coin or stone in arena-local coordinates."""

    item_id: int
    kind: str  # "coin" | "stone"
    x: float
    y: float
    vy: float
    radius: float

    def to_log_dict(self, origin_x: float = 0.0, origin_y: float = 0.0) -> dict[str, Any]:
        return {
            "id": self.item_id,
            "kind": self.kind,
            "x": round(origin_x + self.x, 3),
            "y": round(origin_y + self.y, 3),
            "radius": self.radius,
        }


def _normalize_direction_keys(pressed_keys: Collection[str]) -> tuple[bool, bool]:
    """Map supported key names (Left/Right/A/D) to (move_left, move_right)."""
    keys = {k.lower() for k in pressed_keys}
    left = ("left" in keys) or ("a" in keys)
    right = ("right" in keys) or ("d" in keys)
    return (left, right)


class CatcherGame:
    """Deterministic fixed-timestep state machine for catching coins and dodging stones."""

    def __init__(self, config: CatcherConfig) -> None:
        self.config = config
        self.spec = DIFFICULTY_SPECS[config.difficulty]
        self._rng = random.Random(config.seed)
        self.reset()

    def reset(self) -> None:
        """Reset game state deterministically using ``config.seed``."""
        self._rng = random.Random(self.config.seed)
        self.elapsed = 0.0
        self.step_index = 0
        self.score = 0
        self.lives = self.config.lives
        self.basket_x = self.config.width * 0.5
        self.basket_y = self.config.height - 46.0
        self.items: list[FallingItem] = []
        self._next_item_id = 1
        self._next_spawn_s = 0.25
        self.coins_spawned = 0
        self.coins_caught = 0
        self.coins_missed = 0
        self.stones_hit = 0
        self.finished = False
        self.end_reason = ""

    def _spawn_item(self) -> None:
        if len(self.items) >= self.spec.max_items:
            return
        is_stone = self._rng.random() < self.spec.stone_prob
        kind = "stone" if is_stone else "coin"
        radius = self.config.stone_radius if is_stone else self.config.coin_radius
        margin = max(24.0, radius + 8.0)
        x = self._rng.uniform(margin, self.config.width - margin)
        y = HUD_HEIGHT - radius
        vy = self._rng.uniform(self.spec.speed_min, self.spec.speed_max)
        self.items.append(
            FallingItem(
                item_id=self._next_item_id,
                kind=kind,
                x=x,
                y=y,
                vy=vy,
                radius=radius,
            )
        )
        self._next_item_id += 1
        if kind == "coin":
            self.coins_spawned += 1

    def _hits_basket(self, item: FallingItem) -> bool:
        half_w = self.config.basket_width * 0.5
        half_h = self.config.basket_height * 0.5
        bx0 = self.basket_x - half_w
        bx1 = self.basket_x + half_w
        by0 = self.basket_y - half_h
        by1 = self.basket_y + half_h
        cx = max(bx0, min(item.x, bx1))
        cy = max(by0, min(item.y, by1))
        dx = item.x - cx
        dy = item.y - cy
        return (dx * dx + dy * dy) <= (item.radius * item.radius)

    def step(self, pressed_keys: Collection[str] = ()) -> None:
        """Advance the simulation by one fixed step (1/60 second)."""
        if self.finished:
            return

        left, right = _normalize_direction_keys(pressed_keys)
        vx = 0.0
        if left and not right:
            vx = -self.config.basket_speed
        elif right and not left:
            vx = self.config.basket_speed

        half_w = self.config.basket_width * 0.5
        self.basket_x = max(
            half_w,
            min(self.config.width - half_w, self.basket_x + vx * FIXED_DT),
        )

        self.step_index += 1
        self.elapsed = self.step_index * FIXED_DT

        while self.elapsed >= self._next_spawn_s:
            self._spawn_item()
            jitter = self._rng.uniform(0.85, 1.15)
            self._next_spawn_s += self.spec.spawn_interval_s * jitter

        remaining: list[FallingItem] = []
        for item in self.items:
            item.y += item.vy * FIXED_DT
            if self._hits_basket(item):
                if item.kind == "coin":
                    self.score += 10
                    self.coins_caught += 1
                else:
                    self.stones_hit += 1
                    self.lives -= 1
                continue
            if item.y - item.radius > self.config.height:
                if item.kind == "coin":
                    self.coins_missed += 1
                continue
            remaining.append(item)
        self.items = remaining

        if self.lives <= 0:
            self.lives = 0
            self.finished = True
            self.end_reason = "no_lives"
        elif self.elapsed >= self.config.duration_s:
            self.finished = True
            self.end_reason = "time_up"

    def log_record(
        self,
        pressed_keys: Collection[str],
        *,
        origin_x: float = 0.0,
        origin_y: float = 0.0,
    ) -> dict[str, Any]:
        """Build one per-step JSONL record using screen physical pixel coordinates."""
        return {
            "type": "step",
            "step": self.step_index,
            "time_s": round(self.elapsed, 6),
            "basket_x": round(origin_x + self.basket_x, 3),
            "basket_y": round(origin_y + self.basket_y, 3),
            "score": self.score,
            "lives": self.lives,
            "keys": sorted({k.lower() for k in pressed_keys}),
            "items": [it.to_log_dict(origin_x, origin_y) for it in self.items],
        }

    def summary(self) -> dict[str, Any]:
        """Compute end-of-game JSON summary metrics."""
        resolved_coins = self.coins_caught + self.coins_missed
        catch_rate = (self.coins_caught / resolved_coins) if resolved_coins > 0 else 0.0
        return {
            "difficulty": self.config.difficulty.value,
            "seed": self.config.seed,
            "duration_s": self.config.duration_s,
            "finished": self.finished,
            "end_reason": self.end_reason,
            "score": self.score,
            "coins_caught": self.coins_caught,
            "coins_missed": self.coins_missed,
            "coins_spawned": self.coins_spawned,
            "catch_rate": round(catch_rate, 6),
            "stones_hit": self.stones_hit,
            "lives_remaining": self.lives,
            "survival_time_s": round(self.elapsed, 6),
        }


def simple_rule_player(game: CatcherGame) -> set[str]:
    """Rule-based bot reading structured game state only (no screen capture).

    Dodges any stone dangerously close overhead; otherwise steers under the most
    urgent reachable coin.
    """
    half_w = game.config.basket_width * 0.5
    danger_x_margin = half_w + game.config.stone_radius + 14.0

    # Priority 1: dodge imminent stones threatening the basket.
    imminent_stones: list[tuple[float, FallingItem]] = []
    for item in game.items:
        if item.kind != "stone" or item.y > game.basket_y + game.config.basket_height * 0.5:
            continue
        dy = game.basket_y - item.y
        if dy <= 0:
            continue
        tti = dy / max(1.0, item.vy)
        if tti < 0.70 and abs(item.x - game.basket_x) < danger_x_margin:
            imminent_stones.append((tti, item))

    if imminent_stones:
        imminent_stones.sort(key=lambda pair: pair[0])
        stone = imminent_stones[0][1]
        # Move away from stone toward whichever side has more room.
        if stone.x >= game.basket_x:
            if game.basket_x - half_w > 12:
                return {"left"}
            return {"right"}
        if game.config.width - (game.basket_x + half_w) > 12:
            return {"right"}
        return {"left"}

    # Priority 2: chase the soonest coin that is reachable without walking into a stone.
    coins: list[tuple[float, FallingItem]] = []
    for item in game.items:
        if item.kind != "coin" or item.y > game.basket_y:
            continue
        dy = game.basket_y - item.y
        tti = dy / max(1.0, item.vy)
        travel_time = abs(item.x - game.basket_x) / max(1.0, game.config.basket_speed)
        if travel_time <= tti + 0.08:
            coins.append((tti, item))

    if not coins:
        return set()

    coins.sort(key=lambda pair: pair[0])
    target = coins[0][1]
    deadband = 10.0
    if target.x < game.basket_x - deadband:
        return {"left"}
    if target.x > game.basket_x + deadband:
        return {"right"}
    return set()


class JsonlLogger:
    """UTF-8 JSONL event logger matching practice/aim conventions."""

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
