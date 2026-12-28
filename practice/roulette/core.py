"""Pure-Python rules, layout, seat-isolated AI, simple player, and JSONL logger for LCA Roulette.

This module intentionally does not import tkinter or any desktop-control library.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
import random
from typing import Any

WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
MIN_LIVES = 2
MAX_LIVES = 6
DEFAULT_LIVES = 4
MIN_SHELLS = 2
MAX_SHELLS = 8
MAX_ITEMS = 8
MIN_ITEMS_PER_LOAD = 1
MAX_ITEMS_PER_LOAD = 4
BASE_DEALER_DELAY_S = 0.8


class ItemKind(str, Enum):
    """The nine usable items in Roulette Duel."""

    MAGNIFIER = "magnifier"
    CIGARETTE = "cigarette"
    BEER = "beer"
    SAW = "saw"
    HANDCUFFS = "handcuffs"
    PHONE = "phone"
    INVERTER = "inverter"
    ADRENALINE = "adrenaline"
    MEDICINE = "medicine"


ITEM_LABELS_ZH: dict[str, str] = {
    ItemKind.MAGNIFIER.value: "放大镜",
    ItemKind.CIGARETTE.value: "香烟",
    ItemKind.BEER.value: "啤酒",
    ItemKind.SAW.value: "手锯",
    ItemKind.HANDCUFFS.value: "手铐",
    ItemKind.PHONE.value: "电话",
    ItemKind.INVERTER.value: "逆转器",
    ItemKind.ADRENALINE.value: "肾上腺素",
    ItemKind.MEDICINE.value: "过期药",
}

ALL_ITEMS: tuple[str, ...] = tuple(it.value for it in ItemKind)


class DealerMode(str, Enum):
    """Difficulty modes for the computer dealer."""

    NORMAL = "normal"
    SMART = "smart"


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
        return {
            "x": origin_x + self.x,
            "y": origin_y + self.y,
            "w": self.w,
            "h": self.h,
        }


@dataclass(frozen=True)
class RouletteConfig:
    """Configuration for one Roulette Duel session."""

    lives: int = DEFAULT_LIVES
    dealer: DealerMode = DealerMode.NORMAL
    seed: int = 42
    speed: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.dealer, DealerMode):
            object.__setattr__(self, "dealer", DealerMode(self.dealer))
        if not (MIN_LIVES <= self.lives <= MAX_LIVES):
            raise ValueError(f"lives must be between {MIN_LIVES} and {MAX_LIVES}, got {self.lives}")
        if self.speed <= 0:
            raise ValueError(f"speed must be positive, got {self.speed}")


def compute_layout(
    phase: str,
    *,
    player_item_count: int = 0,
    dealer_item_count: int = 0,
    stealing: bool = False,
    can_shoot: bool = False,
) -> dict[str, Rect]:
    """Return clickable regions for the current screen/phase as pure window-local Rects."""
    if phase == "start":
        return {"btn_start": Rect(520, 410, 240, 68)}
    if phase == "ended":
        return {"btn_replay": Rect(520, 460, 240, 68)}
    if phase in ("load_info", "reveal"):
        return {"btn_continue": Rect(540, 476, 200, 56)}

    regions: dict[str, Rect] = {}
    if stealing:
        for i in range(min(dealer_item_count, MAX_ITEMS)):
            col = i % 4
            row = i // 4
            regions[f"dealer_item_{i}"] = Rect(390 + col * 210, 88 + row * 64, 196, 54)
        regions["btn_cancel_steal"] = Rect(930, 386, 170, 54)
    elif can_shoot:
        regions["btn_shoot_opponent"] = Rect(390, 386, 220, 54)
        regions["btn_shoot_self"] = Rect(660, 386, 220, 54)
        for i in range(min(player_item_count, MAX_ITEMS)):
            col = i % 4
            row = i // 4
            regions[f"player_item_{i}"] = Rect(390 + col * 210, 502 + row * 68, 196, 56)
    return regions


def slot_rect(side: str, index: int) -> Rect:
    """Visual slot rectangle for an item slot (even when not currently clickable)."""
    col = index % 4
    row = index // 4
    if side == "dealer":
        return Rect(390 + col * 210, 88 + row * 64, 196, 54)
    return Rect(390 + col * 210, 502 + row * 68, 196, 56)


class ShellMemory:
    """Seat-local memory that updates strictly from a seat's visible view dicts."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.round_number = -1
        self.known_live = 0
        self.known_blank = 0
        self.load_known = False
        self.known_shells: dict[int, str] = {}  # offset from current shell (0 = current)
        self._last_event_id = -1

    def observe(self, view: dict[str, Any]) -> None:
        """Update memory exclusively from ``view`` (no access to the game object)."""
        rnd = view.get("round_number", 0)
        if rnd != self.round_number:
            self.round_number = rnd
            self.known_shells.clear()
            self.load_known = False
            self.known_live = 0
            self.known_blank = 0

        load_info = view.get("load_info")
        if load_info is not None and not self.load_known:
            self.known_live = int(load_info["live"])
            self.known_blank = int(load_info["blank"])
            self.load_known = True

        event_id = view.get("event_id", -1)
        if event_id != self._last_event_id:
            self._last_event_id = event_id
            ev = view.get("last_event")
            if isinstance(ev, dict):
                kind = ev.get("kind")
                if kind in ("fire", "eject"):
                    shell = ev.get("shell")
                    if self.load_known:
                        if shell == "live" and self.known_live > 0:
                            self.known_live -= 1
                        elif shell == "blank" and self.known_blank > 0:
                            self.known_blank -= 1
                    new_known: dict[int, str] = {}
                    for off, val in self.known_shells.items():
                        if off > 0:
                            new_known[off - 1] = val
                    self.known_shells = new_known
                elif kind == "inverter":
                    # Flip current shell if known; unknown live/blank counts become uncertain.
                    if 0 in self.known_shells:
                        self.known_shells[0] = "blank" if self.known_shells[0] == "live" else "live"
                    # Because we don't know which side flipped when unknown, drop exact counts unless current was known.
                    if 0 in self.known_shells and self.load_known:
                        if self.known_shells[0] == "live":
                            self.known_live += 1
                            self.known_blank = max(0, self.known_blank - 1)
                        else:
                            self.known_blank += 1
                            self.known_live = max(0, self.known_live - 1)
                    else:
                        self.load_known = False

        reveal = view.get("private_reveal")
        if isinstance(reveal, dict):
            res = reveal.get("result")
            if res in ("live", "blank"):
                off = int(reveal.get("offset", 0))
                self.known_shells[off] = res

    def live_probability(self, view: dict[str, Any]) -> float:
        """Estimate probability that the current shell is live."""
        if 0 in self.known_shells:
            return 1.0 if self.known_shells[0] == "live" else 0.0
        rem = int(view.get("shells_remaining", 0))
        if rem <= 0:
            return 0.5
        if self.load_known:
            # Subtract any known future shells from remaining counts.
            live = self.known_live
            blank = self.known_blank
            unknown_count = rem
            for off, val in self.known_shells.items():
                if 0 < off < rem:
                    unknown_count -= 1
                    if val == "live":
                        live -= 1
                    else:
                        blank -= 1
            live = max(0, live)
            blank = max(0, blank)
            total = live + blank
            if total > 0:
                return live / total
        return 0.5


def _other(seat: str) -> str:
    return "dealer" if seat == "player" else "player"


class RouletteGame:
    """Deterministic state machine for Roulette Duel."""

    def __init__(self, config: RouletteConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self._dealer_rng = random.Random(config.seed ^ 0x5A3C9E)
        self._dealer_memory = ShellMemory()
        self.phase = "start"
        self.turn = "player"
        self.winner: str | None = None
        self.end_reason = ""
        self.round_number = 0
        self.lives: dict[str, int] = {"player": config.lives, "dealer": config.lives}
        self.items: dict[str, list[str]] = {"player": [], "dealer": []}
        self.shells: list[str] = []
        self.saw_active = False
        self.handcuffed: dict[str, bool] = {"player": False, "dealer": False}
        self.last_shell: str | None = None
        self.last_shell_source: str | None = None
        self.last_action = "点击“开始”进入轮盘对决。"
        self._event_id = 0
        self._last_event: dict[str, Any] = {}
        self._player_reveal: dict[str, Any] | None = None
        self._dealer_last_reveal: dict[str, Any] | None = None
        self._dealer_private_log: list[dict[str, Any]] = []
        self._current_load_counts: tuple[int, int] = (0, 0)
        self.stealing = False
        self.stats: dict[str, Any] = {}
        self._reset_stats()

    def _reset_stats(self) -> None:
        self.stats = {
            "rounds": 0,
            "turns_taken": 0,
            "shots_fired": 0,
            "player_shots": 0,
            "dealer_shots": 0,
            "live_shots_hit": 0,
            "items_used": 0,
        }

    def start(self) -> None:
        """Start a fresh match using ``config.seed``."""
        self._rng = random.Random(self.config.seed)
        self._dealer_rng = random.Random(self.config.seed ^ 0x5A3C9E)
        self._dealer_memory.reset()
        self.winner = None
        self.end_reason = ""
        self.round_number = 0
        self.lives = {"player": self.config.lives, "dealer": self.config.lives}
        self.items = {"player": [], "dealer": []}
        self.shells = []
        self.saw_active = False
        self.handcuffed = {"player": False, "dealer": False}
        self.last_shell = None
        self.last_shell_source = None
        self._event_id = 0
        self._last_event = {}
        self._player_reveal = None
        self._dealer_last_reveal = None
        self._dealer_private_log = []
        self.stealing = False
        self._reset_stats()
        self._reload(announce_prefix="")

    def restart(self) -> None:
        """Start a new match with ``seed + 1``."""
        self.config = RouletteConfig(
            lives=self.config.lives,
            dealer=self.config.dealer,
            seed=self.config.seed + 1,
            speed=self.config.speed,
        )
        self.start()

    def _record_event(self, kind: str, actor: str, **extra: Any) -> None:
        self._event_id += 1
        self._last_event = {"kind": kind, "actor": actor, **extra}

    def _grant_items(self, seat: str, count: int) -> int:
        inv = self.items[seat]
        granted = 0
        for _ in range(count):
            if len(inv) >= MAX_ITEMS:
                break
            inv.append(self._rng.choice(ALL_ITEMS))
            granted += 1
        return granted

    def _reload(self, announce_prefix: str) -> None:
        total = self._rng.randint(MIN_SHELLS, MAX_SHELLS)
        live = self._rng.randint(1, total - 1)
        blank = total - live
        shells = ["live"] * live + ["blank"] * blank
        self._rng.shuffle(shells)
        self.shells = shells
        self._current_load_counts = (live, blank)

        self.saw_active = False
        self.handcuffed = {"player": False, "dealer": False}
        self.stealing = False
        self.turn = "player"
        self.round_number += 1
        self.stats["rounds"] += 1
        self._dealer_last_reveal = None
        self._dealer_private_log = []

        item_count = self._rng.randint(MIN_ITEMS_PER_LOAD, MAX_ITEMS_PER_LOAD)
        p_got = self._grant_items("player", item_count)
        d_got = self._grant_items("dealer", item_count)

        self._record_event("load", "system", round_number=self.round_number)
        self.phase = "load_info"
        load_msg = f"第 {self.round_number} 轮装弹：{live} 实弹 / {blank} 空弹；玩家 +{p_got} 道具，庄家 +{d_got} 道具。点击“继续”开始。"
        self.last_action = f"{announce_prefix}{load_msg}" if announce_prefix else load_msg
        self._dealer_memory.observe(self.visible_state("dealer"))

    def can_use_item(self, seat: str, index: int, target_index: int | None = None) -> bool:
        """Check whether ``seat`` can legally use item at ``index``."""
        if self.phase != "playing" or self.turn != seat:
            return False
        inv = self.items[seat]
        if not (0 <= index < len(inv)):
            return False
        item = inv[index]
        return self._can_execute_item(seat, item, target_index=target_index)

    def _can_execute_item(self, seat: str, item: str, *, target_index: int | None = None) -> bool:
        opp = _other(seat)
        if item == ItemKind.SAW.value:
            return not self.saw_active
        if item == ItemKind.HANDCUFFS.value:
            return not self.handcuffed[opp]
        if item == ItemKind.ADRENALINE.value:
            opp_items = self.items[opp]
            if target_index is not None:
                if not (0 <= target_index < len(opp_items)):
                    return False
                target_item = opp_items[target_index]
                if target_item == ItemKind.ADRENALINE.value:
                    return False
                return self._can_execute_item(seat, target_item)
            return any(
                it != ItemKind.ADRENALINE.value and self._can_execute_item(seat, it)
                for it in opp_items
            )
        return True

    def stealable_indices(self, seat: str) -> list[int]:
        """Indices of opponent items that ``seat`` may legally steal with adrenaline."""
        opp = _other(seat)
        return [
            i
            for i, it in enumerate(self.items[opp])
            if it != ItemKind.ADRENALINE.value and self._can_execute_item(seat, it)
        ]

    def usable_indices(self, seat: str) -> list[int]:
        """Indices of ``seat``'s own items that can legally be used right now."""
        if self.phase != "playing" or self.turn != seat:
            return []
        return [i for i in range(len(self.items[seat])) if self.can_use_item(seat, i)]

    def _apply_turn_advance(self, current: str, *, keep_turn: bool) -> None:
        if keep_turn:
            self.turn = current
            return
        opp = _other(current)
        if self.handcuffed[opp]:
            # Handcuffs skip exactly one turn, then unlock.
            self.handcuffed[opp] = False
            self.turn = current
        else:
            self.turn = opp

    def _check_game_over(self) -> bool:
        if self.lives["player"] <= 0:
            self.lives["player"] = 0
            self.winner = "dealer"
            self.phase = "ended"
            self.end_reason = "player_out_of_lives"
            self.stealing = False
            return True
        if self.lives["dealer"] <= 0:
            self.lives["dealer"] = 0
            self.winner = "player"
            self.phase = "ended"
            self.end_reason = "dealer_out_of_lives"
            self.stealing = False
            return True
        return False

    def _seat_label(self, seat: str) -> str:
        return "玩家" if seat == "player" else "庄家"

    def _shell_label(self, shell: str) -> str:
        return "实弹" if shell == "live" else "空弹"

    def _execute_item_effect(self, seat: str, item: str, *, stolen: bool = False) -> None:
        actor = self._seat_label(seat)
        opp = _other(seat)
        prefix = f"{actor}用肾上腺素拿走并使用了" if stolen else f"{actor}使用了"

        if item == ItemKind.MAGNIFIER.value:
            current = self.shells[0]
            self._record_event("item", seat, item=item, stolen=stolen)
            if seat == "player":
                self._player_reveal = {
                    "item": item,
                    "result": current,
                    "offset": 0,
                    "text": f"放大镜结果：当前这发是【{self._shell_label(current)}】",
                }
                self.phase = "reveal"
                self.last_action = f"{prefix}放大镜，查看了当前子弹。"
            else:
                self._dealer_last_reveal = {"item": item, "result": current, "offset": 0}
                self._dealer_private_log.append({"item": item, "result": current, "offset": 0})
                self.last_action = f"{prefix}放大镜。"
            return

        if item == ItemKind.CIGARETTE.value:
            before = self.lives[seat]
            self.lives[seat] = min(self.config.lives, before + 1)
            healed = self.lives[seat] - before
            self._record_event("item", seat, item=item, stolen=stolen)
            self.last_action = f"{prefix}香烟，恢复 {healed} 点生命（当前 {self.lives[seat]}）。"
            return

        if item == ItemKind.BEER.value:
            ejected = self.shells.pop(0)
            self.last_shell = ejected
            self.last_shell_source = "ejected"
            self._record_event("eject", seat, shell=ejected, item=item, stolen=stolen)
            msg = f"{prefix}啤酒，退出了【{self._shell_label(ejected)}】。"
            if not self.shells:
                self._reload(announce_prefix=msg + " ")
            else:
                self.last_action = msg
            return

        if item == ItemKind.SAW.value:
            self.saw_active = True
            self._record_event("item", seat, item=item, stolen=stolen)
            self.last_action = f"{prefix}手锯，下一枪伤害变为 2！"
            return

        if item == ItemKind.HANDCUFFS.value:
            self.handcuffed[opp] = True
            self._record_event("item", seat, item=item, stolen=stolen)
            self.last_action = f"{prefix}手铐，{self._seat_label(opp)}将跳过下一个回合。"
            return

        if item == ItemKind.PHONE.value:
            self._record_event("item", seat, item=item, stolen=stolen)
            if len(self.shells) <= 1:
                if seat == "player":
                    self._player_reveal = {
                        "item": item,
                        "result": "none",
                        "offset": -1,
                        "text": "神秘电话：只剩 1 发子弹，没有消息。",
                    }
                    self.phase = "reveal"
                else:
                    self._dealer_last_reveal = {"item": item, "result": "none", "offset": -1}
                    self._dealer_private_log.append({"item": item, "result": "none", "offset": -1})
                self.last_action = f"{prefix}电话，但只剩 1 发子弹，没有消息。"
            else:
                offset = self._rng.randint(1, len(self.shells) - 1)
                shell = self.shells[offset]
                if seat == "player":
                    self._player_reveal = {
                        "item": item,
                        "result": shell,
                        "offset": offset,
                        "text": f"神秘电话：从当前数第 {offset + 1} 发是【{self._shell_label(shell)}】",
                    }
                    self.phase = "reveal"
                    self.last_action = f"{prefix}电话，听到了后续子弹信息。"
                else:
                    self._dealer_last_reveal = {"item": item, "result": shell, "offset": offset}
                    self._dealer_private_log.append({"item": item, "result": shell, "offset": offset})
                    self.last_action = f"{prefix}电话。"
            return

        if item == ItemKind.INVERTER.value:
            self.shells[0] = "blank" if self.shells[0] == "live" else "live"
            self._record_event("inverter", seat, item=item, stolen=stolen)
            self.last_action = f"{prefix}逆转器，当前子弹已被反转（结果未知）。"
            return

        if item == ItemKind.MEDICINE.value:
            self._record_event("item", seat, item=item, stolen=stolen)
            if self._rng.random() < 0.5:
                before = self.lives[seat]
                self.lives[seat] = min(self.config.lives, before + 2)
                healed = self.lives[seat] - before
                self.last_action = f"{prefix}过期药：运气不错，恢复 {healed} 点生命（当前 {self.lives[seat]}）。"
            else:
                self.lives[seat] = max(0, self.lives[seat] - 1)
                self.last_action = f"{prefix}过期药：药效发作，扣除 1 点生命（当前 {self.lives[seat]}）。"
                if self._check_game_over():
                    self.last_action += f" {self._seat_label(self.winner or '')}获胜！"
            return

        raise ValueError(f"Unknown item: {item}")

    def apply_action(self, seat: str, action: dict[str, Any]) -> None:
        """Apply one legal action dict for ``seat``."""
        act_type = action.get("type")
        if act_type == "continue":
            if self.phase not in ("load_info", "reveal"):
                raise ValueError(f"Cannot continue during phase={self.phase}")
            prev_phase = self.phase
            self.phase = "playing"
            self._player_reveal = None
            if prev_phase == "load_info":
                self.last_action = f"第 {self.round_number} 轮开始，轮到{self._seat_label(self.turn)}。"
            self._dealer_memory.observe(self.visible_state("dealer"))
            return

        if self.phase != "playing":
            raise ValueError(f"Cannot act during phase={self.phase}")
        if self.turn != seat:
            raise ValueError(f"Not {seat}'s turn (current={self.turn})")

        if act_type == "use_item":
            idx = int(action["index"])
            target_idx_raw = action.get("target_index")
            target_idx = None if target_idx_raw is None else int(target_idx_raw)
            if not self.can_use_item(seat, idx, target_index=target_idx):
                raise ValueError(f"Illegal item use: seat={seat}, index={idx}, target_index={target_idx}")
            item = self.items[seat].pop(idx)
            self.stealing = False
            self.stats["items_used"] += 1
            if item == ItemKind.ADRENALINE.value:
                opp = _other(seat)
                if target_idx is None:
                    raise ValueError("adrenaline requires target_index")
                stolen_item = self.items[opp].pop(target_idx)
                self._execute_item_effect(seat, stolen_item, stolen=True)
            else:
                self._execute_item_effect(seat, item, stolen=False)
            if self.phase != "ended":
                self._dealer_memory.observe(self.visible_state("dealer", consume_reveal=True))
            return

        if act_type in ("shoot_opponent", "shoot_self"):
            self.stealing = False
            target = _other(seat) if act_type == "shoot_opponent" else seat
            shell = self.shells.pop(0)
            dmg = 2 if self.saw_active else 1
            self.saw_active = False
            self.last_shell = shell
            self.last_shell_source = "fired"
            self.stats["turns_taken"] += 1
            self.stats["shots_fired"] += 1
            if seat == "player":
                self.stats["player_shots"] += 1
            else:
                self.stats["dealer_shots"] += 1

            actor_zh = self._seat_label(seat)
            target_zh = "自己" if target == seat else self._seat_label(target)

            if shell == "live":
                self.stats["live_shots_hit"] += 1
                self.lives[target] = max(0, self.lives[target] - dmg)
                msg = f"{actor_zh}朝{target_zh}开枪：【实弹】，造成 {dmg} 点伤害！"
                keep_turn = False
            else:
                msg = f"{actor_zh}朝{target_zh}开枪：【空弹】。"
                keep_turn = target == seat

            self._record_event("fire", seat, shell=shell, target=target, damage=dmg if shell == "live" else 0)
            if self._check_game_over():
                self.last_action = f"{msg} {self._seat_label(self.winner or '')}获胜！"
                return

            if not self.shells:
                self._reload(announce_prefix=msg + " ")
            else:
                self._apply_turn_advance(seat, keep_turn=keep_turn)
                if not keep_turn and self.turn == seat:
                    msg += f" {self._seat_label(_other(seat))}被手铐跳过一回合。"
                self.last_action = f"{msg} 轮到{self._seat_label(self.turn)}。"
                self._dealer_memory.observe(self.visible_state("dealer"))
            return

        raise ValueError(f"Unknown action type: {act_type}")

    def legal_actions(self, seat: str) -> list[dict[str, Any]]:
        """Enumerate all legal actions for ``seat`` right now."""
        if self.phase in ("load_info", "reveal"):
            return [{"type": "continue"}] if seat == "player" else []
        if self.phase != "playing" or self.turn != seat:
            return []
        actions: list[dict[str, Any]] = [
            {"type": "shoot_opponent"},
            {"type": "shoot_self"},
        ]
        inv = self.items[seat]
        for i, item in enumerate(inv):
            if item == ItemKind.ADRENALINE.value:
                for t_idx in self.stealable_indices(seat):
                    actions.append({"type": "use_item", "index": i, "target_index": t_idx})
            elif self.can_use_item(seat, i):
                actions.append({"type": "use_item", "index": i})
        return actions

    def handle_click(self, px: float, py: float) -> str | None:
        """Process a window-local click from the player and return a short event label."""
        layout = compute_layout(
            self.phase,
            player_item_count=len(self.items["player"]),
            dealer_item_count=len(self.items["dealer"]),
            stealing=self.stealing,
            can_shoot=(self.phase == "playing" and self.turn == "player"),
        )
        for key, rect in layout.items():
            if not rect.contains(px, py):
                continue
            if key == "btn_start":
                self.start()
                return "start"
            if key == "btn_replay":
                self.restart()
                return "restart"
            if key == "btn_continue":
                self.apply_action("player", {"type": "continue"})
                return "continue"
            if key == "btn_cancel_steal":
                self.stealing = False
                self.last_action = "已取消选择要拿走的道具。"
                return "cancel_steal"
            if key == "btn_shoot_opponent":
                self.apply_action("player", {"type": "shoot_opponent"})
                return "player_shoot_opponent"
            if key == "btn_shoot_self":
                self.apply_action("player", {"type": "shoot_self"})
                return "player_shoot_self"
            if key.startswith("player_item_"):
                idx = int(key.rsplit("_", 1)[1])
                if not self.can_use_item("player", idx):
                    self.last_action = "该道具当前不能使用。"
                    return "invalid_item"
                if self.items["player"][idx] == ItemKind.ADRENALINE.value:
                    self._pending_adrenaline_idx = idx
                    self.stealing = True
                    self.last_action = "请点击庄家的一个可偷道具（或点取消）。"
                    return "enter_steal"
                self.apply_action("player", {"type": "use_item", "index": idx})
                return "player_use_item"
            if key.startswith("dealer_item_") and self.stealing:
                t_idx = int(key.rsplit("_", 1)[1])
                adr_idx = getattr(self, "_pending_adrenaline_idx", None)
                if adr_idx is None or not self.can_use_item("player", adr_idx, target_index=t_idx):
                    self.last_action = "不能拿走该道具。"
                    return "invalid_steal"
                self._pending_adrenaline_idx = None
                self.apply_action("player", {"type": "use_item", "index": adr_idx, "target_index": t_idx})
                return "player_steal_item"
        return None

    def dealer_step(self) -> str:
        """Ask the seat-isolated dealer AI for one action and apply it."""
        if self.phase != "playing" or self.turn != "dealer":
            raise ValueError(f"Dealer cannot act in phase={self.phase}, turn={self.turn}")
        view = self.visible_state("dealer")
        action = choose_dealer_action(
            view,
            mode=self.config.dealer,
            memory=self._dealer_memory,
            rng=self._dealer_rng,
        )
        self.apply_action("dealer", action)
        return str(action["type"])

    def visible_state(
        self,
        seat: str = "player",
        *,
        origin_x: int = 0,
        origin_y: int = 0,
        consume_reveal: bool = False,
    ) -> dict[str, Any]:
        """Build a pure dict containing ONLY information visible from ``seat``.

        Never includes remaining shell order, hidden live/blank counts after
        ``load_info``, or the opponent's private magnifier/phone results.
        """
        opp = _other(seat)
        layout = compute_layout(
            self.phase,
            player_item_count=len(self.items["player"]),
            dealer_item_count=len(self.items["dealer"]),
            stealing=self.stealing if seat == "player" else False,
            can_shoot=(self.phase == "playing" and self.turn == seat),
        )
        load_info: dict[str, int] | None = None
        if self.phase == "load_info":
            load_info = {"live": self._current_load_counts[0], "blank": self._current_load_counts[1]}

        private_reveal = self._player_reveal if seat == "player" else self._dealer_last_reveal
        if seat == "dealer" and self._dealer_last_reveal is not None:
            private_reveal = dict(self._dealer_last_reveal)
            if consume_reveal:
                self._dealer_last_reveal = None

        stealable = self.stealable_indices(seat) if self.phase == "playing" and self.turn == seat else []
        usable = self.usable_indices(seat)

        return {
            "seat": seat,
            "phase": self.phase,
            "turn": self.turn,
            "winner": self.winner,
            "dealer_mode": self.config.dealer.value,
            "round_number": self.round_number,
            "shells_remaining": len(self.shells),
            "load_info": load_info,
            "max_lives": self.config.lives,
            "self_lives": self.lives[seat],
            "opponent_lives": self.lives[opp],
            "player_lives": self.lives["player"],
            "dealer_lives": self.lives["dealer"],
            "self_items": list(self.items[seat]),
            "opponent_items": list(self.items[opp]),
            "player_items": list(self.items["player"]),
            "dealer_items": list(self.items["dealer"]),
            "saw_active": self.saw_active,
            "self_handcuffed": self.handcuffed[seat],
            "opponent_handcuffed": self.handcuffed[opp],
            "player_handcuffed": self.handcuffed["player"],
            "dealer_handcuffed": self.handcuffed["dealer"],
            "last_shell": self.last_shell,
            "last_shell_source": self.last_shell_source,
            "last_action": self.last_action,
            "event_id": self._event_id,
            "last_event": dict(self._last_event),
            "private_reveal": dict(private_reveal) if private_reveal is not None else None,
            "stealing": self.stealing if seat == "player" else False,
            "usable_items": usable,
            "stealable_items": stealable,
            "clickable": {k: r.to_dict(origin_x, origin_y) for k, r in layout.items()},
        }

    def hidden_state(self) -> dict[str, Any]:
        """Return hidden ground-truth state that the player cannot see."""
        return {
            "shells": list(self.shells),
            "live_remaining": self.shells.count("live"),
            "blank_remaining": self.shells.count("blank"),
            "dealer_private_reveals": [dict(x) for x in self._dealer_private_log],
        }

    def summary(self) -> dict[str, Any]:
        """Return end-of-game summary statistics."""
        return {
            "seed": self.config.seed,
            "dealer_mode": self.config.dealer.value,
            "starting_lives": self.config.lives,
            "winner": self.winner,
            "player_won": self.winner == "player",
            "end_reason": self.end_reason,
            "player_lives": self.lives["player"],
            "dealer_lives": self.lives["dealer"],
            **self.stats,
        }


def _find_item(items: list[str], kind: str, usable: set[int]) -> int | None:
    for i, it in enumerate(items):
        if it == kind and i in usable:
            return i
    return None


def _choose_smart_action(
    view: dict[str, Any],
    memory: ShellMemory,
    rng: random.Random,
) -> dict[str, Any]:
    """Seat-isolated smart strategy using probability estimation from visible info + memory."""
    memory.observe(view)
    items: list[str] = view["self_items"]
    opp_items: list[str] = view["opponent_items"]
    usable = set(view["usable_items"])
    stealable: list[int] = view["stealable_items"]
    self_hp: int = view["self_lives"]
    max_hp: int = view["max_lives"]
    opp_hp: int = view["opponent_lives"]
    saw_active: bool = view["saw_active"]
    opp_cuffed: bool = view["opponent_handcuffed"]
    shells_rem: int = view["shells_remaining"]

    p_live = memory.live_probability(view)

    # 1. Guaranteed heal if damaged.
    if self_hp < max_hp:
        cig = _find_item(items, ItemKind.CIGARETTE.value, usable)
        if cig is not None:
            return {"type": "use_item", "index": cig}

    # 2. If we know it's live, combo saw + cuffs and shoot opponent.
    if p_live >= 0.999:
        if not saw_active and opp_hp > 1:
            saw = _find_item(items, ItemKind.SAW.value, usable)
            if saw is not None:
                return {"type": "use_item", "index": saw}
        if not opp_cuffed and opp_hp > (2 if saw_active else 1):
            cuff = _find_item(items, ItemKind.HANDCUFFS.value, usable)
            if cuff is not None:
                return {"type": "use_item", "index": cuff}
        # Try stealing saw or handcuffs if lethal or helpful.
        adr = _find_item(items, ItemKind.ADRENALINE.value, usable)
        if adr is not None and stealable:
            for t_idx in stealable:
                if opp_items[t_idx] == ItemKind.SAW.value and not saw_active and opp_hp > 1:
                    return {"type": "use_item", "index": adr, "target_index": t_idx}
                if opp_items[t_idx] == ItemKind.HANDCUFFS.value and not opp_cuffed and opp_hp > (2 if saw_active else 1):
                    return {"type": "use_item", "index": adr, "target_index": t_idx}
        return {"type": "shoot_opponent"}

    # 3. If we know it's blank, invert to live if helpful; otherwise shoot self for free turn.
    if p_live <= 0.001:
        inv = _find_item(items, ItemKind.INVERTER.value, usable)
        if inv is not None:
            return {"type": "use_item", "index": inv}
        adr = _find_item(items, ItemKind.ADRENALINE.value, usable)
        if adr is not None and stealable:
            for t_idx in stealable:
                if opp_items[t_idx] == ItemKind.INVERTER.value:
                    return {"type": "use_item", "index": adr, "target_index": t_idx}
        return {"type": "shoot_self"}

    # 4. Uncertain shell: gather information or mitigate risk.
    mag = _find_item(items, ItemKind.MAGNIFIER.value, usable)
    if mag is not None:
        return {"type": "use_item", "index": mag}

    if shells_rem >= 2:
        phone = _find_item(items, ItemKind.PHONE.value, usable)
        if phone is not None and len(memory.known_shells) < shells_rem - 1:
            return {"type": "use_item", "index": phone}

    if self_hp < max_hp and (max_hp - self_hp) >= 2 and self_hp >= 2:
        med = _find_item(items, ItemKind.MEDICINE.value, usable)
        if med is not None:
            return {"type": "use_item", "index": med}

    # Steal high-value items from opponent when uncertain.
    adr = _find_item(items, ItemKind.ADRENALINE.value, usable)
    if adr is not None and stealable:
        priority = (
            ItemKind.CIGARETTE.value,
            ItemKind.MAGNIFIER.value,
            ItemKind.BEER.value,
            ItemKind.HANDCUFFS.value,
            ItemKind.SAW.value,
            ItemKind.PHONE.value,
            ItemKind.INVERTER.value,
        )
        for want in priority:
            if want == ItemKind.CIGARETTE.value and self_hp >= max_hp:
                continue
            for t_idx in stealable:
                if opp_items[t_idx] == want:
                    return {"type": "use_item", "index": adr, "target_index": t_idx}

    if not opp_cuffed and p_live >= 0.45:
        cuff = _find_item(items, ItemKind.HANDCUFFS.value, usable)
        if cuff is not None:
            return {"type": "use_item", "index": cuff}

    if p_live >= 0.4 and p_live <= 0.65 and not saw_active:
        beer = _find_item(items, ItemKind.BEER.value, usable)
        if beer is not None:
            return {"type": "use_item", "index": beer}

    if p_live >= 0.5:
        return {"type": "shoot_opponent"}
    return {"type": "shoot_self"}


def choose_dealer_action(
    view: dict[str, Any],
    *,
    mode: DealerMode,
    memory: ShellMemory,
    rng: random.Random,
) -> dict[str, Any]:
    """Choose a dealer action using only ``view`` (dict) and dealer's ``memory``."""
    assert isinstance(view, dict), "AI must only receive a visible-state dict"
    if mode == DealerMode.SMART:
        return _choose_smart_action(view, memory, rng)

    # Normal dealer: knows current shell -> act on it; otherwise casual items + 50/50 shot.
    memory.observe(view)
    usable = list(view["usable_items"])
    stealable = list(view["stealable_items"])
    items: list[str] = view["self_items"]

    if usable and rng.random() < 0.45:
        idx = rng.choice(usable)
        if items[idx] == ItemKind.ADRENALINE.value and stealable:
            return {"type": "use_item", "index": idx, "target_index": rng.choice(stealable)}
        if items[idx] != ItemKind.ADRENALINE.value:
            return {"type": "use_item", "index": idx}

    if 0 in memory.known_shells:
        return {"type": "shoot_opponent"} if memory.known_shells[0] == "live" else {"type": "shoot_self"}
    return {"type": "shoot_opponent"} if rng.random() < 0.5 else {"type": "shoot_self"}


class SimplePlayer:
    """Seat-isolated baseline player that reads only ``visible`` dicts."""

    def __init__(self, seed: int = 0) -> None:
        self.memory = ShellMemory()
        self.rng = random.Random(seed)

    def choose(self, view: dict[str, Any]) -> dict[str, Any]:
        """Return next action based strictly on ``view`` (never a game object)."""
        assert isinstance(view, dict), "SimplePlayer must only receive a visible-state dict"
        if view["phase"] in ("load_info", "reveal"):
            return {"type": "continue"}
        return _choose_smart_action(view, self.memory, self.rng)


def run_headless_game(config: RouletteConfig, player: SimplePlayer | None = None) -> dict[str, Any]:
    """Run one complete game without UI using the seat-isolated SimplePlayer."""
    bot = player if player is not None else SimplePlayer(seed=config.seed ^ 0x12345)
    game = RouletteGame(config)
    game.start()
    steps = 0
    while game.phase != "ended":
        steps += 1
        if steps > 5000:
            raise RuntimeError("Roulette game did not terminate within 5000 steps")
        if game.phase in ("load_info", "reveal") or game.turn == "player":
            action = bot.choose(game.visible_state("player"))
            game.apply_action("player", action)
        else:
            game.dealer_step()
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
