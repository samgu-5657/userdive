"""Pure-Python fixed-timestep simulation, symmetric combat, layout, AI, and logger for LCA Lanes.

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

WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
FIXED_DT = 1.0 / 30.0
MATCH_DURATION_S = 120.0
LOG_EVERY_STEPS = 3

ARENA_W = 24.0
ARENA_H = 18.0
RIVER_Y = ARENA_H * 0.5  # 9.0
RIVER_HALF_H = 0.75
LEFT_BRIDGE_X = 6.0
RIGHT_BRIDGE_X = 18.0
BRIDGE_HALF_W = 1.65

MAX_ENERGY = 10.0
START_ENERGY = 5.0
ENERGY_REGEN_PER_S = 1.0 / 2.5  # +1 energy every 2.5 seconds


@dataclass(frozen=True)
class Rect:
    """Axis-aligned rectangle in window-local logical pixels."""

    x: int
    y: int
    w: int
    h: int

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h

    def overlaps(self, other: "Rect") -> bool:
        return not (
            self.x + self.w <= other.x
            or other.x + other.w <= self.x
            or self.y + self.h <= other.y
            or other.y + other.h <= self.y
        )

    def to_dict(self, origin_x: int = 0, origin_y: int = 0) -> dict[str, int]:
        return {"x": origin_x + self.x, "y": origin_y + self.y, "w": self.w, "h": self.h}


ARENA_RECT = Rect(280, 56, 720, 540)
SCALE_PX = ARENA_RECT.w / ARENA_W  # 30.0 px per arena unit


def arena_to_screen(ax: float, ay: float, origin_x: int = 0, origin_y: int = 0) -> tuple[float, float]:
    return (origin_x + ARENA_RECT.x + ax * SCALE_PX, origin_y + ARENA_RECT.y + ay * SCALE_PX)


def screen_to_arena(sx: float, sy: float) -> tuple[float, float]:
    return ((sx - ARENA_RECT.x) / SCALE_PX, (sy - ARENA_RECT.y) / SCALE_PX)


class Difficulty(str, Enum):
    """Computer AI difficulty presets."""

    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"


@dataclass(frozen=True)
class CardSpec:
    """Unified stat table for all 8 cards (6 units + 2 spells)."""

    id: str
    label_zh: str
    kind: str  # "unit" | "spell"
    cost: int
    # Unit stats (ignored for spells)
    count: int = 1
    hp: float = 0.0
    damage: float = 0.0
    attack_interval: float = 1.0
    attack_range: float = 1.0
    speed: float = 0.0
    radius: float = 0.45
    flying: bool = False
    hits_air: bool = False
    buildings_only: bool = False
    splash_radius: float = 0.0
    # Spell stats (ignored for units)
    spell_radius: float = 0.0
    spell_delay: float = 0.0
    spell_damage: float = 0.0
    tower_damage_mult: float = 0.5


CARD_SPECS: dict[str, CardSpec] = {
    "knight": CardSpec(
        id="knight",
        label_zh="轻盾兵",
        kind="unit",
        cost=2,
        count=1,
        hp=220.0,
        damage=42.0,
        attack_interval=0.9,
        attack_range=1.1,
        speed=2.1,
        radius=0.42,
        flying=False,
        hits_air=False,
    ),
    "swarm": CardSpec(
        id="swarm",
        label_zh="小兵群",
        kind="unit",
        cost=3,
        count=4,
        hp=72.0,
        damage=26.0,
        attack_interval=0.8,
        attack_range=0.95,
        speed=2.45,
        radius=0.28,
        flying=False,
        hits_air=False,
    ),
    "archer": CardSpec(
        id="archer",
        label_zh="弓手",
        kind="unit",
        cost=3,
        count=2,
        hp=95.0,
        damage=28.0,
        attack_interval=0.85,
        attack_range=4.2,
        speed=2.0,
        radius=0.32,
        flying=False,
        hits_air=True,
    ),
    "giant": CardSpec(
        id="giant",
        label_zh="重甲车",
        kind="unit",
        cost=5,
        count=1,
        hp=620.0,
        damage=88.0,
        attack_interval=1.3,
        attack_range=1.3,
        speed=1.35,
        radius=0.60,
        flying=False,
        hits_air=False,
        buildings_only=True,
    ),
    "drone": CardSpec(
        id="drone",
        label_zh="飞翼",
        kind="unit",
        cost=4,
        count=1,
        hp=185.0,
        damage=44.0,
        attack_interval=0.95,
        attack_range=3.5,
        speed=2.25,
        radius=0.40,
        flying=True,
        hits_air=True,
    ),
    "bomber": CardSpec(
        id="bomber",
        label_zh="爆破手",
        kind="unit",
        cost=4,
        count=1,
        hp=145.0,
        damage=58.0,
        attack_interval=1.35,
        attack_range=3.8,
        speed=1.9,
        radius=0.38,
        flying=False,
        hits_air=False,
        splash_radius=1.45,
    ),
    "zap": CardSpec(
        id="zap",
        label_zh="闪击",
        kind="spell",
        cost=2,
        spell_radius=1.8,
        spell_delay=0.15,
        spell_damage=95.0,
        tower_damage_mult=0.45,
    ),
    "meteor": CardSpec(
        id="meteor",
        label_zh="陨石",
        kind="spell",
        cost=5,
        spell_radius=3.0,
        spell_delay=1.05,
        spell_damage=250.0,
        tower_damage_mult=0.55,
    ),
}

DECK_ORDER: tuple[str, ...] = (
    "knight",
    "swarm",
    "archer",
    "giant",
    "drone",
    "bomber",
    "zap",
    "meteor",
)

TOWER_HP_OUTER = 520.0
TOWER_HP_MAIN = 900.0
TOWER_RANGE_OUTER = 4.9
TOWER_RANGE_MAIN = 5.4
TOWER_DAMAGE_OUTER = 42.0
TOWER_DAMAGE_MAIN = 56.0
TOWER_INTERVAL = 0.85


def _other_side(side: str) -> str:
    return "enemy" if side == "player" else "player"


@dataclass
class Tower:
    id: str
    side: str  # "player" | "enemy"
    slot: str  # "left" | "right" | "main"
    x: float
    y: float
    hp: float
    max_hp: float
    attack_range: float
    damage: float
    attack_interval: float
    cooldown: float = 0.0
    radius: float = 1.05


@dataclass
class Unit:
    id: int
    card_id: str
    side: str
    x: float
    y: float
    hp: float
    max_hp: float
    cooldown: float = 0.0


@dataclass
class PendingSpell:
    id: int
    card_id: str
    side: str
    x: float
    y: float
    remaining_s: float
    radius: float
    damage: float
    tower_damage_mult: float


@dataclass
class EffectFlash:
    x: float
    y: float
    radius: float
    color: str
    remaining_s: float


@dataclass(frozen=True)
class LanesConfig:
    """Configuration for one Lanes Battle match."""

    difficulty: Difficulty = Difficulty.NORMAL
    seed: int = 42

    def __post_init__(self) -> None:
        if not isinstance(self.difficulty, Difficulty):
            object.__setattr__(self, "difficulty", Difficulty(self.difficulty))


def compute_layout(phase: str) -> dict[str, Rect]:
    """Return clickable regions for the current phase as pure window-local Rects."""
    if phase == "start":
        return {"btn_start": Rect(520, 410, 240, 68)}
    if phase == "ended":
        return {"btn_replay": Rect(520, 460, 240, 68)}
    regions: dict[str, Rect] = {"arena": ARENA_RECT}
    for i in range(4):
        regions[f"card_{i}"] = Rect(422 + i * 120, 612, 108, 92)
    return regions


def _dist(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


class LanesGame:
    """Deterministic fixed-timestep symmetric two-lane battle simulation."""

    def __init__(self, config: LanesConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self._ai_rngs = {
            "enemy": random.Random(config.seed ^ 0x11A5),
            "player": random.Random(config.seed ^ 0x22B6),
        }
        self.phase = "start"  # "start" | "playing" | "ended"
        self.winner: str | None = None  # "player" | "enemy" | "draw" | None
        self.end_reason = ""
        self.elapsed_s = 0.0
        self.step_index = 0
        self.selected_slot: int | None = None
        self._next_id = 1
        self.towers: list[Tower] = []
        self.units: list[Unit] = []
        self.spells: list[PendingSpell] = []
        self.effects: list[EffectFlash] = []
        self.energy: dict[str, float] = {"player": START_ENERGY, "enemy": START_ENERGY}
        self.hands: dict[str, list[str]] = {"player": [], "enemy": []}
        self.queues: dict[str, list[str]] = {"player": [], "enemy": []}
        self.cards_played: dict[str, int] = {"player": 0, "enemy": 0}
        self._ai_cooldown: dict[str, float] = {"player": 0.0, "enemy": 0.0}
        self._init_entities()

    def _init_entities(self) -> None:
        self.towers = [
            Tower("enemy_left", "enemy", "left", LEFT_BRIDGE_X, 3.8, TOWER_HP_OUTER, TOWER_HP_OUTER, TOWER_RANGE_OUTER, TOWER_DAMAGE_OUTER, TOWER_INTERVAL),
            Tower("enemy_right", "enemy", "right", RIGHT_BRIDGE_X, 3.8, TOWER_HP_OUTER, TOWER_HP_OUTER, TOWER_RANGE_OUTER, TOWER_DAMAGE_OUTER, TOWER_INTERVAL),
            Tower("enemy_main", "enemy", "main", ARENA_W * 0.5, 1.9, TOWER_HP_MAIN, TOWER_HP_MAIN, TOWER_RANGE_MAIN, TOWER_DAMAGE_MAIN, TOWER_INTERVAL, radius=1.25),
            Tower("player_left", "player", "left", LEFT_BRIDGE_X, ARENA_H - 3.8, TOWER_HP_OUTER, TOWER_HP_OUTER, TOWER_RANGE_OUTER, TOWER_DAMAGE_OUTER, TOWER_INTERVAL),
            Tower("player_right", "player", "right", RIGHT_BRIDGE_X, ARENA_H - 3.8, TOWER_HP_OUTER, TOWER_HP_OUTER, TOWER_RANGE_OUTER, TOWER_DAMAGE_OUTER, TOWER_INTERVAL),
            Tower("player_main", "player", "main", ARENA_W * 0.5, ARENA_H - 1.9, TOWER_HP_MAIN, TOWER_HP_MAIN, TOWER_RANGE_MAIN, TOWER_DAMAGE_MAIN, TOWER_INTERVAL, radius=1.25),
        ]
        self.units = []
        self.spells = []
        self.effects = []
        self.energy = {"player": START_ENERGY, "enemy": START_ENERGY}
        self.cards_played = {"player": 0, "enemy": 0}
        self._ai_cooldown = {"player": 0.4, "enemy": 0.4}
        deck = list(DECK_ORDER)
        self._rng.shuffle(deck)
        self.hands = {"player": deck[:4], "enemy": deck[:4]}
        self.queues = {"player": deck[4:], "enemy": deck[4:]}
        self._next_id = 1
        self.selected_slot = None
        self.winner = None
        self.end_reason = ""
        self.elapsed_s = 0.0
        self.step_index = 0

    def start(self) -> None:
        self._rng = random.Random(self.config.seed)
        self._ai_rngs = {
            "enemy": random.Random(self.config.seed ^ 0x11A5),
            "player": random.Random(self.config.seed ^ 0x22B6),
        }
        self._init_entities()
        self.phase = "playing"

    def restart(self) -> None:
        self.config = LanesConfig(difficulty=self.config.difficulty, seed=self.config.seed + 1)
        self.start()

    def can_place(self, side: str, card_id: str, ax: float, ay: float) -> bool:
        """Check whether ``card_id`` may be placed at arena coords ``(ax, ay)`` by ``side``."""
        if not (0.2 <= ax <= ARENA_W - 0.2 and 0.2 <= ay <= ARENA_H - 0.2):
            return False
        spec = CARD_SPECS[card_id]
        if spec.kind == "spell":
            return True
        # Units may only be placed on their own half (outside the river).
        if side == "player":
            return ay >= RIVER_Y + RIVER_HALF_H
        return ay <= RIVER_Y - RIVER_HALF_H

    def play_card(self, side: str, slot: int, ax: float, ay: float) -> bool:
        """Attempt to play hand card at ``slot`` (0..3) at arena coords ``(ax, ay)``."""
        if self.phase != "playing":
            return False
        if not (0 <= slot < 4):
            return False
        card_id = self.hands[side][slot]
        spec = CARD_SPECS[card_id]
        if self.energy[side] + 1e-9 < spec.cost:
            return False
        if not self.can_place(side, card_id, ax, ay):
            return False

        self.energy[side] = max(0.0, self.energy[side] - spec.cost)
        self.cards_played[side] += 1

        # Fixed-order cycle: pull next from front of queue, push played card to back.
        replacement = self.queues[side].pop(0)
        self.hands[side][slot] = replacement
        self.queues[side].append(card_id)

        if side == "player":
            self.selected_slot = None

        if spec.kind == "spell":
            self.spells.append(
                PendingSpell(
                    id=self._next_id,
                    card_id=card_id,
                    side=side,
                    x=ax,
                    y=ay,
                    remaining_s=spec.spell_delay,
                    radius=spec.spell_radius,
                    damage=spec.spell_damage,
                    tower_damage_mult=spec.tower_damage_mult,
                )
            )
            self._next_id += 1
        else:
            offsets = self._spawn_offsets(spec.count)
            for dx, dy in offsets:
                ux = _clamp(ax + dx, 0.5, ARENA_W - 0.5)
                uy = _clamp(ay + dy, 0.5, ARENA_H - 0.5)
                self.units.append(
                    Unit(
                        id=self._next_id,
                        card_id=card_id,
                        side=side,
                        x=ux,
                        y=uy,
                        hp=spec.hp,
                        max_hp=spec.hp,
                    )
                )
                self._next_id += 1
        return True

    def _spawn_offsets(self, count: int) -> list[tuple[float, float]]:
        if count == 1:
            return [(0.0, 0.0)]
        if count == 2:
            return [(-0.45, 0.0), (0.45, 0.0)]
        return [(-0.45, -0.35), (0.45, -0.35), (-0.45, 0.35), (0.45, 0.35)]

    def _choose_target(
        self,
        ux: float,
        uy: float,
        side: str,
        *,
        buildings_only: bool,
        hits_air: bool,
    ) -> tuple[str, Any, float, float, float] | None:
        """Pick nearest valid enemy target symmetrically without favoring either side."""
        opp = _other_side(side)
        candidates: list[tuple[float, float, float, str, Any, float, float, float]] = []

        for t in self.towers:
            if t.side == opp and t.hp > 0:
                d = _dist(ux, uy, t.x, t.y)
                candidates.append((round(d, 6), round(abs(t.x - ux), 6), round(abs(t.y - uy), 6), "tower", t, t.x, t.y, t.radius))

        if not buildings_only:
            for u in self.units:
                if u.side == opp and u.hp > 0:
                    uspec = CARD_SPECS[u.card_id]
                    if uspec.flying and not hits_air:
                        continue
                    d = _dist(ux, uy, u.x, u.y)
                    candidates.append((round(d, 6), round(abs(u.x - ux), 6), round(abs(u.y - uy), 6), "unit", u, u.x, u.y, uspec.radius))

        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
        best = candidates[0]
        return (best[3], best[4], best[5], best[6], best[7])

    def _step_position(self, u: Unit, tx: float, ty: float, speed: float) -> tuple[float, float]:
        """Compute next position for one unit, enforcing bridge crossing for ground units."""
        spec = CARD_SPECS[u.card_id]
        goal_x, goal_y = tx, ty
        if not spec.flying:
            crosses_river = (u.y - RIVER_Y) * (ty - RIVER_Y) < 0.0
            in_left_bridge = abs(u.x - LEFT_BRIDGE_X) <= BRIDGE_HALF_W - 0.15
            in_right_bridge = abs(u.x - RIGHT_BRIDGE_X) <= BRIDGE_HALF_W - 0.15
            if crosses_river and not (in_left_bridge or in_right_bridge):
                bridge_x = LEFT_BRIDGE_X if abs(u.x - LEFT_BRIDGE_X) <= abs(u.x - RIGHT_BRIDGE_X) else RIGHT_BRIDGE_X
                goal_x = bridge_x
                goal_y = RIVER_Y

        dx = goal_x - u.x
        dy = goal_y - u.y
        d = math.hypot(dx, dy)
        if d <= 1e-6:
            return (u.x, u.y)
        move = min(d, speed * FIXED_DT)
        nx = _clamp(u.x + (dx / d) * move, 0.4, ARENA_W - 0.4)
        ny = _clamp(u.y + (dy / d) * move, 0.4, ARENA_H - 0.4)

        if not spec.flying:
            on_bridge = (
                abs(nx - LEFT_BRIDGE_X) <= BRIDGE_HALF_W
                or abs(nx - RIGHT_BRIDGE_X) <= BRIDGE_HALF_W
            )
            if not on_bridge and abs(ny - RIVER_Y) < RIVER_HALF_H:
                # Prevent stepping into river water off the bridge.
                if u.y <= RIVER_Y:
                    ny = RIVER_Y - RIVER_HALF_H
                else:
                    ny = RIVER_Y + RIVER_HALF_H
        return (nx, ny)

    def _finish_match(self, winner: str, reason: str) -> None:
        self.phase = "ended"
        self.winner = winner
        self.end_reason = reason
        self.selected_slot = None

    def _check_victory(self) -> None:
        p_main = next(t for t in self.towers if t.id == "player_main")
        e_main = next(t for t in self.towers if t.id == "enemy_main")
        p_dead = p_main.hp <= 0.0
        e_dead = e_main.hp <= 0.0
        if p_dead and e_dead:
            self._finish_match("draw", "both_main_destroyed")
            return
        if e_dead:
            self._finish_match("player", "main_destroyed")
            return
        if p_dead:
            self._finish_match("enemy", "main_destroyed")
            return

        if self.elapsed_s >= MATCH_DURATION_S:
            p_cnt = sum(1 for t in self.towers if t.side == "player" and t.hp > 0)
            e_cnt = sum(1 for t in self.towers if t.side == "enemy" and t.hp > 0)
            if p_cnt > e_cnt:
                self._finish_match("player", "more_towers")
            elif e_cnt > p_cnt:
                self._finish_match("enemy", "more_towers")
            else:
                p_pct = p_main.hp / p_main.max_hp
                e_pct = e_main.hp / e_main.max_hp
                if abs(p_pct - e_pct) <= 1e-6:
                    self._finish_match("draw", "timeout_tie")
                elif p_pct > e_pct:
                    self._finish_match("player", "main_hp_pct")
                else:
                    self._finish_match("enemy", "main_hp_pct")

    def step(self, *, run_enemy_ai: bool = True, run_player_ai: bool = False) -> list[dict[str, Any]]:
        """Advance simulation by one fixed step (1/30 s) symmetrically."""
        events: list[dict[str, Any]] = []
        if self.phase != "playing":
            return events

        self.step_index += 1
        self.elapsed_s = self.step_index * FIXED_DT

        # 1. Regenerate energy simultaneously
        for side in ("player", "enemy"):
            self.energy[side] = min(MAX_ENERGY, self.energy[side] + ENERGY_REGEN_PER_S * FIXED_DT)

        # 2. Optional AI decisions (seat-isolated dicts only!)
        if run_player_ai:
            self._ai_cooldown["player"] -= FIXED_DT
            if self._ai_cooldown["player"] <= 0.0:
                act = choose_ai_action(
                    self.visible_state("player"),
                    difficulty=self.config.difficulty,
                    rng=self._ai_rngs["player"],
                )
                if act is not None and self.play_card("player", act["slot"], act["x"], act["y"]):
                    self._ai_cooldown["player"] = 0.65
                    events.append({"side": "player", **act})
        if run_enemy_ai:
            self._ai_cooldown["enemy"] -= FIXED_DT
            if self._ai_cooldown["enemy"] <= 0.0:
                act = choose_ai_action(
                    self.visible_state("enemy"),
                    difficulty=self.config.difficulty,
                    rng=self._ai_rngs["enemy"],
                )
                if act is not None and self.play_card("enemy", act["slot"], act["x"], act["y"]):
                    self._ai_cooldown["enemy"] = 0.65
                    events.append({"side": "enemy", **act})

        # 3. Decay visual flashes
        self.effects = [
            EffectFlash(e.x, e.y, e.radius, e.color, e.remaining_s - FIXED_DT)
            for e in self.effects
            if e.remaining_s - FIXED_DT > 0.0
        ]

        # Damage accumulator ensures simultaneous resolution (no first-mover advantage).
        unit_dmg: dict[int, float] = {}
        tower_dmg: dict[str, float] = {}

        # 4. Resolve spells against snapshot positions
        next_spells: list[PendingSpell] = []
        for sp in self.spells:
            sp.remaining_s -= FIXED_DT
            if sp.remaining_s <= 0.0:
                opp = _other_side(sp.side)
                self.effects.append(
                    EffectFlash(
                        sp.x,
                        sp.y,
                        sp.radius,
                        "#facc15" if sp.card_id == "zap" else "#f97316",
                        0.32,
                    )
                )
                for u in self.units:
                    if u.side == opp and u.hp > 0:
                        if _dist(sp.x, sp.y, u.x, u.y) <= sp.radius + CARD_SPECS[u.card_id].radius:
                            unit_dmg[u.id] = unit_dmg.get(u.id, 0.0) + sp.damage
                for t in self.towers:
                    if t.side == opp and t.hp > 0:
                        if _dist(sp.x, sp.y, t.x, t.y) <= sp.radius + t.radius:
                            tower_dmg[t.id] = tower_dmg.get(t.id, 0.0) + sp.damage * sp.tower_damage_mult
            else:
                next_spells.append(sp)
        self.spells = next_spells

        # 5. Simultaneous unit movement & attack intents based on pre-step snapshot
        new_positions: dict[int, tuple[float, float]] = {}
        for u in self.units:
            if u.hp <= 0:
                continue
            spec = CARD_SPECS[u.card_id]
            u.cooldown = max(0.0, u.cooldown - FIXED_DT)
            tgt = self._choose_target(
                u.x,
                u.y,
                u.side,
                buildings_only=spec.buildings_only,
                hits_air=spec.hits_air,
            )
            if tgt is None:
                continue
            kind, obj, tx, ty, tr = tgt
            dist = _dist(u.x, u.y, tx, ty)
            if dist <= spec.attack_range + tr:
                if u.cooldown <= 1e-9:
                    u.cooldown = spec.attack_interval
                    if kind == "tower":
                        tower_dmg[obj.id] = tower_dmg.get(obj.id, 0.0) + spec.damage
                    else:
                        unit_dmg[obj.id] = unit_dmg.get(obj.id, 0.0) + spec.damage
                        if spec.splash_radius > 0.0:
                            opp = _other_side(u.side)
                            self.effects.append(EffectFlash(tx, ty, spec.splash_radius, "#fb923c", 0.16))
                            for other_u in self.units:
                                if other_u.side == opp and other_u.id != obj.id and other_u.hp > 0:
                                    if not CARD_SPECS[other_u.card_id].flying:
                                        if _dist(tx, ty, other_u.x, other_u.y) <= spec.splash_radius:
                                            unit_dmg[other_u.id] = unit_dmg.get(other_u.id, 0.0) + spec.damage
            else:
                new_positions[u.id] = self._step_position(u, tx, ty, spec.speed)

        # 6. Simultaneous tower attacks based on pre-step snapshot
        for t in self.towers:
            if t.hp <= 0:
                continue
            t.cooldown = max(0.0, t.cooldown - FIXED_DT)
            opp = _other_side(t.side)
            in_range: list[tuple[float, float, float, Unit]] = []
            for u in self.units:
                if u.side == opp and u.hp > 0:
                    d = _dist(t.x, t.y, u.x, u.y)
                    if d <= t.attack_range + CARD_SPECS[u.card_id].radius:
                        in_range.append((round(d, 6), round(abs(u.x - t.x), 6), round(abs(u.y - t.y), 6), u))
            if in_range and t.cooldown <= 1e-9:
                in_range.sort(key=lambda item: (item[0], item[1], item[2]))
                target_u = in_range[0][3]
                t.cooldown = t.attack_interval
                unit_dmg[target_u.id] = unit_dmg.get(target_u.id, 0.0) + t.damage

        # 7. Apply positions & all damage together
        for u in self.units:
            if u.id in new_positions:
                u.x, u.y = new_positions[u.id]
            if u.id in unit_dmg:
                u.hp = max(0.0, u.hp - unit_dmg[u.id])
        self.units = [u for u in self.units if u.hp > 0.0]

        for t in self.towers:
            if t.id in tower_dmg:
                t.hp = max(0.0, t.hp - tower_dmg[t.id])

        # 8. Victory check
        self._check_victory()
        return events

    def mirror_swap(self) -> "LanesGame":
        """Return a fresh game with player and enemy sides exactly swapped/mirrored."""
        swapped = LanesGame(self.config)
        swapped.phase = self.phase
        swapped.elapsed_s = self.elapsed_s
        swapped.step_index = self.step_index
        swapped.energy = {"player": self.energy["enemy"], "enemy": self.energy["player"]}
        swapped.hands = {"player": list(self.hands["enemy"]), "enemy": list(self.hands["player"])}
        swapped.queues = {"player": list(self.queues["enemy"]), "enemy": list(self.queues["player"])}
        swapped.towers = [
            Tower(
                id=f"{_other_side(t.side)}_{t.slot}",
                side=_other_side(t.side),
                slot=t.slot,
                x=t.x,
                y=ARENA_H - t.y,
                hp=t.hp,
                max_hp=t.max_hp,
                attack_range=t.attack_range,
                damage=t.damage,
                attack_interval=t.attack_interval,
                cooldown=t.cooldown,
                radius=t.radius,
            )
            for t in self.towers
        ]
        swapped.units = [
            Unit(
                id=u.id,
                card_id=u.card_id,
                side=_other_side(u.side),
                x=u.x,
                y=ARENA_H - u.y,
                hp=u.hp,
                max_hp=u.max_hp,
                cooldown=u.cooldown,
            )
            for u in self.units
        ]
        swapped.spells = [
            PendingSpell(
                id=s.id,
                card_id=s.card_id,
                side=_other_side(s.side),
                x=s.x,
                y=ARENA_H - s.y,
                remaining_s=s.remaining_s,
                radius=s.radius,
                damage=s.damage,
                tower_damage_mult=s.tower_damage_mult,
            )
            for s in self.spells
        ]
        return swapped

    def handle_click(self, px: float, py: float) -> str | None:
        layout = compute_layout(self.phase)
        if self.phase == "start":
            if layout["btn_start"].contains(px, py):
                self.start()
                return "start"
            return None
        if self.phase == "ended":
            if layout["btn_replay"].contains(px, py):
                self.restart()
                return "restart"
            return None

        for i in range(4):
            if layout[f"card_{i}"].contains(px, py):
                self.toggle_slot(i)
                return "select_card"
        if layout["arena"].contains(px, py) and self.selected_slot is not None:
            ax, ay = screen_to_arena(px, py)
            if self.play_card("player", self.selected_slot, ax, ay):
                return "play_card"
            return "invalid_place"
        return None

    def toggle_slot(self, slot: int) -> None:
        if not (0 <= slot < 4):
            return
        if self.selected_slot == slot:
            self.selected_slot = None
        else:
            self.selected_slot = slot

    def visible_state(
        self,
        seat: str = "player",
        *,
        origin_x: int = 0,
        origin_y: int = 0,
    ) -> dict[str, Any]:
        """Pure dict of information visible to ``seat`` (hides opponent hand/queue/energy)."""
        layout = compute_layout(self.phase)
        units_out = []
        for u in self.units:
            sx, sy = arena_to_screen(u.x, u.y, origin_x, origin_y)
            units_out.append(
                {
                    "id": u.id,
                    "card_id": u.card_id,
                    "side": u.side,
                    "x": round(u.x, 3),
                    "y": round(u.y, 3),
                    "screen_x": round(sx, 2),
                    "screen_y": round(sy, 2),
                    "hp": round(u.hp, 2),
                    "max_hp": round(u.max_hp, 2),
                    "flying": CARD_SPECS[u.card_id].flying,
                }
            )
        towers_out = []
        for t in self.towers:
            sx, sy = arena_to_screen(t.x, t.y, origin_x, origin_y)
            towers_out.append(
                {
                    "id": t.id,
                    "side": t.side,
                    "slot": t.slot,
                    "x": t.x,
                    "y": t.y,
                    "screen_x": round(sx, 2),
                    "screen_y": round(sy, 2),
                    "hp": round(t.hp, 2),
                    "max_hp": round(t.max_hp, 2),
                }
            )
        return {
            "seat": seat,
            "phase": self.phase,
            "winner": self.winner,
            "time_remaining_s": round(max(0.0, MATCH_DURATION_S - self.elapsed_s), 3),
            "self_energy": round(self.energy[seat], 3),
            "self_hand": list(self.hands[seat]),
            "next_card": self.queues[seat][0],
            "selected_slot": self.selected_slot if seat == "player" else None,
            "towers": towers_out,
            "units": units_out,
            "spells": [
                {"card_id": s.card_id, "side": s.side, "x": round(s.x, 3), "y": round(s.y, 3), "remaining_s": round(s.remaining_s, 3)}
                for s in self.spells
            ],
            "clickable": {k: r.to_dict(origin_x, origin_y) for k, r in layout.items()},
        }

    def hidden_state(self) -> dict[str, Any]:
        """Return computer opponent's hidden hand, cycle queue, and energy."""
        return {
            "enemy_energy": round(self.energy["enemy"], 3),
            "enemy_hand": list(self.hands["enemy"]),
            "enemy_queue": list(self.queues["enemy"]),
        }

    def summary(self) -> dict[str, Any]:
        p_towers = sum(1 for t in self.towers if t.side == "player" and t.hp > 0)
        e_towers = sum(1 for t in self.towers if t.side == "enemy" and t.hp > 0)
        p_main = next(t for t in self.towers if t.id == "player_main")
        e_main = next(t for t in self.towers if t.id == "enemy_main")
        return {
            "seed": self.config.seed,
            "difficulty": self.config.difficulty.value,
            "winner": self.winner,
            "player_won": self.winner == "player",
            "end_reason": self.end_reason,
            "elapsed_s": round(self.elapsed_s, 3),
            "player_towers": p_towers,
            "enemy_towers": e_towers,
            "player_main_hp_pct": round(p_main.hp / p_main.max_hp, 4),
            "enemy_main_hp_pct": round(e_main.hp / e_main.max_hp, 4),
            "player_cards_played": self.cards_played["player"],
            "enemy_cards_played": self.cards_played["enemy"],
        }


def _find_slot(hand: list[str], card_id: str, energy: float) -> int | None:
    for i, cid in enumerate(hand):
        if cid == card_id and CARD_SPECS[cid].cost <= energy:
            return i
    return None


def _lane_x(lane: str) -> float:
    return LEFT_BRIDGE_X if lane == "left" else RIGHT_BRIDGE_X


def _own_spawn_y(seat: str, defensive: bool) -> float:
    if seat == "player":
        return 12.2 if defensive else 10.6
    return 5.8 if defensive else 7.4


def choose_ai_action(
    view: dict[str, Any],
    *,
    difficulty: Difficulty,
    rng: random.Random,
) -> dict[str, Any] | None:
    """Seat-isolated AI using only ``view`` (dict). Same energy & cards for all tiers."""
    assert isinstance(view, dict), "AI must only receive a visible-state dict"
    if view["phase"] != "playing":
        return None

    seat: str = view["seat"]
    opp = _other_side(seat)
    energy: float = view["self_energy"]
    hand: list[str] = view["self_hand"]
    units: list[dict[str, Any]] = view["units"]
    towers: list[dict[str, Any]] = view["towers"]

    affordable = [i for i, cid in enumerate(hand) if CARD_SPECS[cid].cost <= energy]
    if not affordable:
        return None

    # --- EASY: plays random affordable card at a rough valid spot ---
    if difficulty == Difficulty.EASY:
        if rng.random() > 0.55 and energy < 8.5:
            return None
        slot = rng.choice(affordable)
        cid = hand[slot]
        spec = CARD_SPECS[cid]
        if spec.kind == "spell":
            return {"slot": slot, "x": rng.uniform(2.0, ARENA_W - 2.0), "y": rng.uniform(2.0, ARENA_H - 2.0)}
        lane = rng.choice(("left", "right"))
        y = rng.uniform(10.0, 16.5) if seat == "player" else rng.uniform(1.5, 8.0)
        return {"slot": slot, "x": _lane_x(lane) + rng.uniform(-2.0, 2.0), "y": y}

    # Analyze threats per lane
    opp_units = [u for u in units if u["side"] == opp]
    own_half_threats: dict[str, list[dict[str, Any]]] = {"left": [], "right": []}
    for u in opp_units:
        in_own_half = (u["y"] >= RIVER_Y - 1.5) if seat == "player" else (u["y"] <= RIVER_Y + 1.5)
        if in_own_half:
            lane = "left" if u["x"] < ARENA_W * 0.5 else "right"
            own_half_threats[lane].append(u)

    def weak_enemy_lane() -> str:
        l_hp = sum(t["hp"] for t in towers if t["side"] == opp and t["slot"] == "left")
        r_hp = sum(t["hp"] for t in towers if t["side"] == opp and t["slot"] == "right")
        if l_hp == 0 and r_hp > 0:
            return "right"
        if r_hp == 0 and l_hp > 0:
            return "left"
        return "left" if l_hp <= r_hp else "right"

    # --- NORMAL: defend threatened lane, else push on weaker lane ---
    if difficulty == Difficulty.NORMAL:
        for lane in ("left", "right"):
            threats = own_half_threats[lane]
            if not threats:
                continue
            unit_slots = [i for i in affordable if CARD_SPECS[hand[i]].kind == "unit"]
            if unit_slots:
                slot = unit_slots[0]
                return {"slot": slot, "x": _lane_x(lane), "y": _own_spawn_y(seat, defensive=True)}
        if energy < 5.0:
            return None
        lane = weak_enemy_lane()
        unit_slots = [i for i in affordable if CARD_SPECS[hand[i]].kind == "unit"]
        if unit_slots:
            slot = max(unit_slots, key=lambda i: CARD_SPECS[hand[i]].cost)
            return {"slot": slot, "x": _lane_x(lane), "y": _own_spawn_y(seat, defensive=False)}
        return None

    # --- HARD: counter-picks, AoE spells vs clusters, lethal spells, elixir discipline ---
    # 1. Lethal spell on nearly dead enemy tower
    for t in towers:
        if t["side"] == opp and 0 < t["hp"] <= 137:
            for sp_id in ("zap", "meteor"):
                s = _find_slot(hand, sp_id, energy)
                if s is not None:
                    spec = CARD_SPECS[sp_id]
                    if t["hp"] <= spec.spell_damage * spec.tower_damage_mult:
                        return {"slot": s, "x": t["x"], "y": t["y"]}

    # 2. Value spell on enemy clusters
    if len(opp_units) >= 2:
        for u in opp_units:
            cluster = [o for o in opp_units if _dist(u["x"], u["y"], o["x"], o["y"]) <= 2.4]
            if len(cluster) >= 3:
                ms = _find_slot(hand, "meteor", energy)
                if ms is not None:
                    cx = sum(o["x"] for o in cluster) / len(cluster)
                    cy = sum(o["y"] for o in cluster) / len(cluster)
                    return {"slot": ms, "x": cx, "y": cy}
            if len(cluster) >= 2 and all(o["hp"] <= 110 for o in cluster):
                zs = _find_slot(hand, "zap", energy)
                if zs is not None:
                    cx = sum(o["x"] for o in cluster) / len(cluster)
                    cy = sum(o["y"] for o in cluster) / len(cluster)
                    return {"slot": zs, "x": cx, "y": cy}

    # 3. Counter active lane threats
    threat_lane = max(
        ("left", "right"),
        key=lambda ln: sum(u["hp"] for u in own_half_threats[ln]),
    )
    threats = own_half_threats[threat_lane]
    if threats:
        has_air = any(u["flying"] for u in threats)
        has_giant = any(u["card_id"] == "giant" for u in threats)
        has_swarm = any(u["card_id"] == "swarm" for u in threats)
        prefs: list[str]
        if has_air:
            prefs = ["archer", "drone", "zap", "meteor"]
        elif has_giant:
            prefs = ["swarm", "drone", "knight", "archer", "bomber"]
        elif has_swarm:
            prefs = ["bomber", "zap", "drone", "knight", "archer"]
        else:
            prefs = ["knight", "archer", "bomber", "drone", "swarm"]
        tx = sum(u["x"] for u in threats) / len(threats)
        ty = sum(u["y"] for u in threats) / len(threats)
        for cid in prefs:
            s = _find_slot(hand, cid, energy)
            if s is not None:
                spec = CARD_SPECS[cid]
                if spec.kind == "spell":
                    return {"slot": s, "x": tx, "y": ty}
                return {"slot": s, "x": _lane_x(threat_lane), "y": _own_spawn_y(seat, defensive=True)}
        return None

    # 4. Save energy for coordinated push (giant front + ranged/splash behind)
    lane = weak_enemy_lane()
    own_pushers = [
        u for u in units
        if u["side"] == seat and u["card_id"] == "giant"
        and ((u["x"] < ARENA_W * 0.5) == (lane == "left"))
    ]
    if own_pushers and energy >= 3.0:
        for cid in ("bomber", "drone", "archer"):
            s = _find_slot(hand, cid, energy)
            if s is not None:
                return {"slot": s, "x": _lane_x(lane), "y": _own_spawn_y(seat, defensive=True)}

    if energy < 7.0 and view["time_remaining_s"] > 15.0:
        return None

    for cid in ("giant", "drone", "bomber", "knight", "archer", "swarm"):
        s = _find_slot(hand, cid, energy)
        if s is not None:
            return {"slot": s, "x": _lane_x(lane), "y": _own_spawn_y(seat, defensive=False)}
    return None


class SimplePlayer:
    """Seat-isolated player using only ``visible`` dicts (uses normal strategy)."""

    def __init__(self, difficulty: Difficulty = Difficulty.NORMAL, seed: int = 0) -> None:
        self.difficulty = difficulty
        self.rng = random.Random(seed)

    def choose(self, view: dict[str, Any]) -> dict[str, Any] | None:
        assert isinstance(view, dict), "SimplePlayer must only receive a visible-state dict"
        return choose_ai_action(view, difficulty=self.difficulty, rng=self.rng)


def run_headless_match(
    *,
    player_ai: Difficulty,
    enemy_ai: Difficulty,
    seed: int = 0,
) -> dict[str, Any]:
    """Run one complete 2-minute match without UI between two seat-isolated AIs."""
    game = LanesGame(LanesConfig(difficulty=enemy_ai, seed=seed))
    game.start()
    p_bot = SimplePlayer(difficulty=player_ai, seed=seed ^ 0x33C7)
    p_cd = 0.4
    max_steps = int(MATCH_DURATION_S / FIXED_DT) + 10
    for _ in range(max_steps):
        if game.phase != "playing":
            break
        p_cd -= FIXED_DT
        if p_cd <= 0.0:
            act = p_bot.choose(game.visible_state("player"))
            if act is not None and game.play_card("player", act["slot"], act["x"], act["y"]):
                p_cd = 0.65
        game.step(run_enemy_ai=True, run_player_ai=False)
    return game.summary()


class JsonlLogger:
    """Append-and-flush UTF-8 JSONL event logger."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = self.path.open("a", encoding="utf-8", newline="\n")

    def write(self, record: dict[str, Any]) -> None:
        self._fp.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._fp.flush()

    def close(self) -> None:
        if not self._fp.closed:
            self._fp.flush()
            self._fp.close()

    def __enter__(self) -> "JsonlLogger":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
