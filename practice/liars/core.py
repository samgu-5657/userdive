"""Pure-Python rules, layout, seat-isolated AI, simple player, and JSONL logger for LCA Liars.

This module intentionally does not import tkinter or any desktop-control library.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import itertools
import json
from math import comb
from pathlib import Path
import random
from typing import Any

WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
NUM_PLAYERS = 4
HAND_SIZE = 5
CYLINDER_SLOTS = 6
MAX_PLAY_CARDS = 3
TABLE_CARDS: tuple[str, ...] = ("Q", "K", "A")
JOKER = "J"
CARD_LABELS_ZH: dict[str, str] = {"Q": "Q", "K": "K", "A": "A", "J": "王"}
BASE_OPPONENT_DELAY_S = 1.0


class Personality(str, Enum):
    """Computer opponent personalities assigned randomly to seats 1..3."""

    CAUTIOUS = "cautious"
    BLUFFER = "bluffer"
    COUNTER = "counter"


PERSONALITY_LABELS_ZH: dict[str, str] = {
    "player": "玩家",
    Personality.CAUTIOUS.value: "谨慎",
    Personality.BLUFFER.value: "爱吹牛",
    Personality.COUNTER.value: "会算",
}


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
class LiarsConfig:
    """Configuration for one Liars' Deck session."""

    seed: int = 42
    speed: float = 1.0

    def __post_init__(self) -> None:
        if self.speed <= 0:
            raise ValueError(f"speed must be positive, got {self.speed}")


def build_deck() -> list[str]:
    """Return a fresh 20-card deck: 6 Q, 6 K, 6 A, 2 Jokers."""
    return ["Q"] * 6 + ["K"] * 6 + ["A"] * 6 + [JOKER] * 2


def compute_layout(
    phase: str,
    *,
    hand_size: int = 0,
    can_play: bool = False,
    can_challenge: bool = False,
) -> dict[str, Rect]:
    """Return clickable regions for the current screen/phase as pure window-local Rects."""
    if phase == "start":
        return {"btn_start": Rect(520, 410, 240, 68)}
    if phase == "ended":
        return {"btn_replay": Rect(520, 460, 240, 68)}
    if phase == "reveal":
        return {"btn_continue": Rect(540, 486, 200, 56)}

    regions: dict[str, Rect] = {}
    if hand_size > 0 and can_play:
        card_w = 104
        card_h = 136
        gap = 20
        total_w = hand_size * card_w + (hand_size - 1) * gap
        start_x = 460 - total_w // 2
        card_y = 524
        for i in range(hand_size):
            regions[f"card_{i}"] = Rect(start_x + i * (card_w + gap), card_y, card_w, card_h)
    if can_play:
        regions["btn_play"] = Rect(880, 536, 170, 56)
    if can_challenge:
        regions["btn_challenge"] = Rect(1070, 536, 170, 56)
    return regions


def seat_panel_rect(seat: int) -> Rect:
    """Visual info panel rectangle for each seat (0=bottom player, 1=left, 2=top, 3=right)."""
    if seat == 0:
        return Rect(32, 504, 150, 172)
    if seat == 1:
        return Rect(32, 224, 240, 156)
    if seat == 2:
        return Rect(490, 78, 300, 118)
    return Rect(1008, 224, 240, 156)


class LiarsMemory:
    """Seat-local memory that updates strictly from a seat's visible view dicts."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.round_number = -1
        self.cards_played_this_round = 0
        self._last_event_id = -1

    def observe(self, view: dict[str, Any]) -> None:
        rnd = int(view.get("round_number", 0))
        if rnd != self.round_number:
            self.round_number = rnd
            self.cards_played_this_round = 0
        eid = int(view.get("event_id", -1))
        if eid != self._last_event_id:
            self._last_event_id = eid
            ev = view.get("last_event")
            if isinstance(ev, dict) and ev.get("kind") == "play":
                self.cards_played_this_round += int(ev.get("count", 0))


def _estimate_lie_prob(view: dict[str, Any]) -> float:
    """Estimate probability that the last play contains at least one lie card.

    Uses only the seat's own hand and the table card (never hidden opponent hands).
    """
    last_play = view.get("last_play")
    if not last_play:
        return 0.0
    k = int(last_play["count"])
    table_card: str = view["table_card"]
    hand: list[str] = view["self_hand"]
    known_truth = sum(1 for c in hand if c == table_card or c == JOKER)
    unknown_pool = 20 - len(hand)
    truth_remaining = max(0, 8 - known_truth)  # 6 table cards + 2 Jokers
    if k > unknown_pool:
        return 1.0
    if truth_remaining < k:
        return 1.0
    p_all_truth = comb(truth_remaining, k) / comb(unknown_pool, k)
    return max(0.0, min(1.0, 1.0 - p_all_truth))


class LiarsGame:
    """Deterministic state machine for 4-player Liars' Deck (吹牛牌)."""

    def __init__(self, config: LiarsConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self._bot_rngs: dict[int, random.Random] = {}
        self._memories: dict[int, LiarsMemory] = {i: LiarsMemory() for i in range(NUM_PLAYERS)}
        self.phase = "start"
        self.round_number = 0
        self.table_card = "Q"
        self.turn = 0
        self.alive: list[bool] = [True] * NUM_PLAYERS
        self.hands: list[list[str]] = [[] for _ in range(NUM_PLAYERS)]
        self.penalties: list[int] = [0] * NUM_PLAYERS
        self._out_slot: list[int] = [5] * NUM_PLAYERS  # hidden: 0..5, eliminated when penalties-1 == _out_slot
        self.personalities: list[str] = ["player", "cautious", "bluffer", "counter"]
        self.names: list[str] = ["玩家", "电脑1", "电脑2", "电脑3"]
        self.last_play: dict[str, Any] | None = None
        self._last_play_cards: list[str] = []  # hidden face-down cards
        self.selected: set[int] = set()
        self.reveal_info: dict[str, Any] | None = None
        self.winner: int | None = None
        self.player_rank: int | None = None
        self.elimination_order: list[int] = []
        self.last_action = "点击“开始”进入吹牛牌。"
        self._event_id = 0
        self._last_event: dict[str, Any] = {}
        self._pending_next_starter: int | None = None
        self._pending_game_end: bool = False
        self.stats: dict[str, Any] = {}
        self._reset_stats()

    def _reset_stats(self) -> None:
        self.stats = {
            "rounds": 0,
            "plays": 0,
            "challenges": 0,
            "lies_caught": 0,
            "false_challenges": 0,
            "penalties_total": 0,
        }

    def start(self) -> None:
        """Start a new match deterministically from ``config.seed``."""
        self._rng = random.Random(self.config.seed)
        self._bot_rngs = {i: random.Random(self.config.seed ^ (0x1010 * (i + 1))) for i in range(1, NUM_PLAYERS)}
        for m in self._memories.values():
            m.reset()

        # Assign personalities randomly across seats 1..3.
        bots = [Personality.CAUTIOUS.value, Personality.BLUFFER.value, Personality.COUNTER.value]
        self._rng.shuffle(bots)
        self.personalities = ["player"] + bots
        self.names = ["玩家"] + [f"{PERSONALITY_LABELS_ZH[p]}（{i}号）" for i, p in enumerate(bots, start=1)]

        self.alive = [True] * NUM_PLAYERS
        self.penalties = [0] * NUM_PLAYERS
        self._out_slot = [self._rng.randint(0, CYLINDER_SLOTS - 1) for _ in range(NUM_PLAYERS)]
        self.elimination_order = []
        self.winner = None
        self.player_rank = None
        self.round_number = 0
        self._event_id = 0
        self._last_event = {}
        self.selected.clear()
        self.reveal_info = None
        self._pending_next_starter = None
        self._pending_game_end = False
        self._reset_stats()

        first_starter = self._rng.randint(0, NUM_PLAYERS - 1)
        self._start_round(starter=first_starter, prefix="")

    def restart(self) -> None:
        """Start a new match using ``seed + 1``."""
        self.config = LiarsConfig(seed=self.config.seed + 1, speed=self.config.speed)
        self.start()

    def _record_event(self, kind: str, actor: int, **extra: Any) -> None:
        self._event_id += 1
        self._last_event = {"kind": kind, "actor": actor, **extra}

    def _next_alive_from(self, seat: int, *, require_cards: bool = False) -> int:
        for step in range(1, NUM_PLAYERS + 1):
            cand = (seat + step) % NUM_PLAYERS
            if not self.alive[cand]:
                continue
            if require_cards and not self.hands[cand]:
                continue
            return cand
        raise RuntimeError("No eligible next player found")

    def _start_round(self, starter: int, prefix: str) -> None:
        self.round_number += 1
        self.stats["rounds"] += 1
        self.table_card = self._rng.choice(TABLE_CARDS)
        deck = build_deck()
        self._rng.shuffle(deck)
        self.hands = [[] for _ in range(NUM_PLAYERS)]
        pos = 0
        for s in range(NUM_PLAYERS):
            if self.alive[s]:
                self.hands[s] = sorted(deck[pos : pos + HAND_SIZE], key=lambda c: ("QKAJ".index(c)))
                pos += HAND_SIZE
        self.last_play = None
        self._last_play_cards = []
        self.selected.clear()
        self.reveal_info = None
        self.turn = starter if self.alive[starter] else self._next_alive_from(starter)
        self.phase = "playing"
        self._record_event("round_start", -1, round_number=self.round_number, table_card=self.table_card)
        self.last_action = f"{prefix}第 {self.round_number} 轮开始，桌牌为【{self.table_card}】，由 {self.names[self.turn]} 先手。"
        for ms, m in self._memories.items():
            m.observe(self.visible_state(ms))

    def alive_count(self) -> int:
        return sum(1 for a in self.alive if a)

    def must_challenge(self, seat: int) -> bool:
        """True if ``seat`` has a previous play to challenge and no other alive player has cards."""
        if self.last_play is None:
            return False
        return all(len(self.hands[s]) == 0 for s in range(NUM_PLAYERS) if s != seat and self.alive[s])

    def can_challenge(self, seat: int) -> bool:
        return self.phase == "playing" and self.turn == seat and self.last_play is not None

    def can_play(self, seat: int) -> bool:
        return (
            self.phase == "playing"
            and self.turn == seat
            and len(self.hands[seat]) > 0
            and not self.must_challenge(seat)
        )

    def legal_actions(self, seat: int) -> list[dict[str, Any]]:
        """Enumerate legal actions for ``seat``."""
        if self.phase == "reveal":
            return [{"type": "continue"}] if seat == 0 else []
        if self.phase != "playing" or self.turn != seat:
            return []
        actions: list[dict[str, Any]] = []
        if self.can_challenge(seat):
            actions.append({"type": "challenge"})
        if self.can_play(seat):
            n = len(self.hands[seat])
            for k in range(1, min(MAX_PLAY_CARDS, n) + 1):
                for combo in itertools.combinations(range(n), k):
                    actions.append({"type": "play", "indices": list(combo)})
        return actions

    def _apply_penalty(self, seat: int) -> bool:
        """Advance ``seat``'s penalty cylinder; return True if eliminated."""
        self.stats["penalties_total"] += 1
        slot_index = self.penalties[seat]
        self.penalties[seat] += 1
        eliminated = slot_index == self._out_slot[seat] or self.penalties[seat] >= CYLINDER_SLOTS
        if eliminated and self.alive[seat]:
            self.alive[seat] = False
            self.hands[seat] = []
            self.elimination_order.append(seat)
        return eliminated

    def _finalize_challenge_state(self, *, continue_after_player_out: bool = False) -> None:
        if self._pending_game_end:
            self.phase = "ended"
            return
        if self.alive_count() <= 1:
            survivors = [s for s in range(NUM_PLAYERS) if self.alive[s]]
            self.winner = survivors[0] if survivors else None
            self.player_rank = 1 if self.winner == 0 else self.player_rank
            self.phase = "ended"
            return
        if not self.alive[0] and not continue_after_player_out:
            self.phase = "ended"
            return
        starter = self._pending_next_starter if self._pending_next_starter is not None else 0
        self._pending_next_starter = None
        self._start_round(starter=starter, prefix="")

    def apply_action(
        self,
        seat: int,
        action: dict[str, Any],
        *,
        pause_on_reveal: bool = True,
        continue_after_player_out: bool = False,
    ) -> None:
        """Apply one legal action dict for ``seat``."""
        act_type = action.get("type")
        if act_type == "continue":
            if self.phase != "reveal":
                raise ValueError(f"Cannot continue during phase={self.phase}")
            self.reveal_info = None
            self._finalize_challenge_state(continue_after_player_out=continue_after_player_out)
            return

        if self.phase != "playing":
            raise ValueError(f"Cannot act during phase={self.phase}")
        if self.turn != seat:
            raise ValueError(f"Not seat {seat}'s turn (current={self.turn})")

        if act_type == "play":
            if not self.can_play(seat):
                raise ValueError(f"Seat {seat} must challenge and cannot play")
            raw_indices = list(action["indices"])
            if not (1 <= len(raw_indices) <= MAX_PLAY_CARDS):
                raise ValueError(f"Must play 1..3 cards, got {raw_indices}")
            if len(set(raw_indices)) != len(raw_indices):
                raise ValueError(f"Duplicate card indices: {raw_indices}")
            hand = self.hands[seat]
            if any(not (0 <= idx < len(hand)) for idx in raw_indices):
                raise ValueError(f"Card index out of range: {raw_indices}")

            played_cards = [hand[i] for i in sorted(raw_indices)]
            for idx in sorted(raw_indices, reverse=True):
                hand.pop(idx)
            self._last_play_cards = played_cards
            self.last_play = {"seat": seat, "count": len(played_cards)}
            self.selected.clear()
            self.stats["plays"] += 1
            self._record_event("play", seat, count=len(played_cards))
            next_seat = self._next_alive_from(seat, require_cards=True)
            self.turn = next_seat
            self.last_action = f"{self.names[seat]} 打出 {len(played_cards)} 张牌，声称全是 {self.table_card}。轮到 {self.names[self.turn]}。"
            for ms, m in self._memories.items():
                m.observe(self.visible_state(ms))
            return

        if act_type == "challenge":
            if not self.can_challenge(seat) or self.last_play is None:
                raise ValueError(f"Seat {seat} cannot challenge right now")
            accused = int(self.last_play["seat"])
            flipped = list(self._last_play_cards)
            is_lie = any(c != self.table_card and c != JOKER for c in flipped)
            penalized = accused if is_lie else seat
            self.stats["challenges"] += 1
            if is_lie:
                self.stats["lies_caught"] += 1
            else:
                self.stats["false_challenges"] += 1

            eliminated = self._apply_penalty(penalized)
            if penalized == 0 and eliminated:
                self.player_rank = self.alive_count() + 1

            if self.alive_count() <= 1:
                survivors = [s for s in range(NUM_PLAYERS) if self.alive[s]]
                self.winner = survivors[0] if survivors else None
                if self.winner == 0:
                    self.player_rank = 1
                self._pending_game_end = True
            elif not self.alive[0] and not continue_after_player_out:
                self._pending_game_end = True
            else:
                self._pending_game_end = False

            self._pending_next_starter = (
                penalized if self.alive[penalized] else self._next_alive_from(penalized)
            )

            flipped_zh = "、".join(CARD_LABELS_ZH[c] for c in flipped)
            verdict_zh = "是吹牛！" if is_lie else "是真话！"
            elim_zh = f"{self.names[penalized]} 第 {self.penalties[penalized]} 次受罚并出局！" if eliminated else f"{self.names[penalized]} 受罚（{self.penalties[penalized]}/6）。"
            msg = f"{self.names[seat]} 质疑 {self.names[accused]}：翻开【{flipped_zh}】，{verdict_zh}{elim_zh}"

            self.reveal_info = {
                "challenger": seat,
                "accused": accused,
                "cards": flipped,
                "table_card": self.table_card,
                "is_lie": is_lie,
                "penalized": penalized,
                "eliminated": eliminated,
                "text": msg,
            }
            self.last_action = msg
            self._record_event("challenge", seat, accused=accused, is_lie=is_lie, penalized=penalized, eliminated=eliminated)

            if pause_on_reveal:
                self.phase = "reveal"
            else:
                self.reveal_info = None
                self._finalize_challenge_state(continue_after_player_out=continue_after_player_out)
            return

        raise ValueError(f"Unknown action type: {act_type}")

    def handle_click(self, px: float, py: float) -> str | None:
        """Process a window-local click from seat 0 (player)."""
        layout = compute_layout(
            self.phase,
            hand_size=len(self.hands[0]),
            can_play=self.can_play(0),
            can_challenge=self.can_challenge(0),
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
                self.apply_action(0, {"type": "continue"}, pause_on_reveal=True)
                return "continue"
            if key.startswith("card_"):
                idx = int(key.split("_", 1)[1])
                if idx in self.selected:
                    self.selected.remove(idx)
                elif len(self.selected) < MAX_PLAY_CARDS:
                    self.selected.add(idx)
                return "toggle_card"
            if key == "btn_play":
                if not self.selected:
                    self.last_action = "请先选择 1 到 3 张要打出的牌。"
                    return "no_cards_selected"
                self.apply_action(0, {"type": "play", "indices": sorted(self.selected)}, pause_on_reveal=True)
                return "player_play"
            if key == "btn_challenge":
                self.apply_action(0, {"type": "challenge"}, pause_on_reveal=True)
                return "player_challenge"
        return None

    def opponent_step(
        self,
        *,
        pause_on_reveal: bool = True,
        continue_after_player_out: bool = False,
    ) -> str:
        """Ask the current seat-isolated computer opponent to act."""
        seat = self.turn
        if self.phase != "playing" or seat == 0:
            raise ValueError(f"Not an opponent turn (phase={self.phase}, turn={seat})")
        view = self.visible_state(seat)
        personality = Personality(self.personalities[seat])
        action = choose_opponent_action(
            view,
            personality=personality,
            memory=self._memories[seat],
            rng=self._bot_rngs[seat],
        )
        self.apply_action(
            seat,
            action,
            pause_on_reveal=pause_on_reveal,
            continue_after_player_out=continue_after_player_out,
        )
        return str(action["type"])

    def visible_state(
        self,
        seat: int = 0,
        *,
        origin_x: int = 0,
        origin_y: int = 0,
    ) -> dict[str, Any]:
        """Build a pure dict containing ONLY information visible from ``seat``.

        Never includes other players' hands, face-down played cards, or any
        cylinder elimination slot position.
        """
        layout = compute_layout(
            self.phase,
            hand_size=len(self.hands[seat]),
            can_play=self.can_play(seat),
            can_challenge=self.can_challenge(seat),
        )
        return {
            "seat": seat,
            "phase": self.phase,
            "round_number": self.round_number,
            "table_card": self.table_card,
            "turn": self.turn,
            "self_hand": list(self.hands[seat]),
            "selected": sorted(self.selected) if seat == 0 else [],
            "card_counts": [len(h) for h in self.hands],
            "penalties": list(self.penalties),
            "alive": list(self.alive),
            "names": list(self.names),
            "last_play": dict(self.last_play) if self.last_play is not None else None,
            "must_challenge": self.must_challenge(seat) if self.turn == seat else False,
            "can_play": self.can_play(seat),
            "can_challenge": self.can_challenge(seat),
            "reveal": dict(self.reveal_info) if self.reveal_info is not None else None,
            "winner": self.winner,
            "player_rank": self.player_rank,
            "last_action": self.last_action,
            "event_id": self._event_id,
            "last_event": dict(self._last_event),
            "clickable": {k: r.to_dict(origin_x, origin_y) for k, r in layout.items()},
        }

    def hidden_state(self) -> dict[str, Any]:
        """Return hidden ground-truth state not visible to the human player."""
        return {
            "opponent_hands": [list(self.hands[i]) for i in range(1, NUM_PLAYERS)],
            "face_down_cards": list(self._last_play_cards),
            "out_slots": list(self._out_slot),
            "personalities": list(self.personalities),
        }

    def summary(self) -> dict[str, Any]:
        """Return end-of-game summary statistics."""
        winner_personality = self.personalities[self.winner] if self.winner is not None else None
        return {
            "seed": self.config.seed,
            "winner": self.winner,
            "winner_personality": winner_personality,
            "player_won": self.winner == 0,
            "player_rank": self.player_rank,
            "penalties": list(self.penalties),
            "personalities": list(self.personalities),
            **self.stats,
        }


def _truth_and_bluff_indices(hand: list[str], table_card: str) -> tuple[list[int], list[int]]:
    truth = [i for i, c in enumerate(hand) if c == table_card or c == JOKER]
    bluff = [i for i, c in enumerate(hand) if c != table_card and c != JOKER]
    return truth, bluff


def choose_opponent_action(
    view: dict[str, Any],
    *,
    personality: Personality,
    memory: LiarsMemory,
    rng: random.Random,
) -> dict[str, Any]:
    """Choose an action strictly from ``view`` (dict) and ``memory``."""
    assert isinstance(view, dict), "AI must only receive a visible-state dict"
    memory.observe(view)

    if view["must_challenge"]:
        return {"type": "challenge"}

    hand: list[str] = view["self_hand"]
    table_card: str = view["table_card"]
    truth, bluff = _truth_and_bluff_indices(hand, table_card)
    can_chal = bool(view["can_challenge"])
    last_play = view["last_play"]

    if personality == Personality.CAUTIOUS:
        if can_chal and last_play is not None:
            p_lie = _estimate_lie_prob(view)
            if p_lie >= 0.85 or (int(last_play["count"]) == 3 and rng.random() < 0.25):
                return {"type": "challenge"}
        if truth:
            return {"type": "play", "indices": truth[:1]}
        return {"type": "play", "indices": [0]}

    if personality == Personality.BLUFFER:
        if can_chal and last_play is not None:
            p_lie = _estimate_lie_prob(view)
            if p_lie >= 0.72 or rng.random() < 0.28:
                return {"type": "challenge"}
        if bluff and rng.random() < 0.70:
            k = rng.randint(1, min(2, len(bluff)))
            return {"type": "play", "indices": sorted(rng.sample(bluff, k))}
        if truth:
            k = rng.randint(1, min(2, len(truth)))
            return {"type": "play", "indices": sorted(rng.sample(truth, k))}
        return {"type": "play", "indices": [0]}

    # COUNTER (会算): calculates lie probability from own hand & card count.
    if can_chal and last_play is not None:
        p_lie = _estimate_lie_prob(view)
        if p_lie >= 0.58:
            return {"type": "challenge"}
    if truth:
        # Play 1-2 truthful cards, preferring non-Joker when available.
        non_joker = [i for i in truth if hand[i] == table_card]
        pool = non_joker if non_joker else truth
        k = 2 if (len(pool) >= 2 and rng.random() < 0.4) else 1
        return {"type": "play", "indices": sorted(pool[:k])}
    # Forced to bluff: play only 1 card to reduce suspicion.
    return {"type": "play", "indices": [rng.choice(bluff)]}


class SimplePlayer:
    """Seat-isolated baseline player that reads only ``visible`` dicts."""

    def __init__(self, seed: int = 0) -> None:
        self.memory = LiarsMemory()
        self.rng = random.Random(seed)

    def choose(self, view: dict[str, Any]) -> dict[str, Any]:
        assert isinstance(view, dict), "SimplePlayer must only receive a visible-state dict"
        if view["phase"] == "reveal":
            return {"type": "continue"}
        return choose_opponent_action(
            view,
            personality=Personality.COUNTER,
            memory=self.memory,
            rng=self.rng,
        )


def run_headless_game(
    config: LiarsConfig,
    player: SimplePlayer | None = None,
    *,
    continue_after_player_out: bool = False,
) -> dict[str, Any]:
    """Run one complete match without UI using the seat-isolated SimplePlayer."""
    bot = player if player is not None else SimplePlayer(seed=config.seed ^ 0x2468)
    game = LiarsGame(config)
    game.start()
    steps = 0
    while game.phase != "ended":
        steps += 1
        if steps > 5000:
            raise RuntimeError("Liars game did not terminate within 5000 steps")
        if game.phase == "reveal" or game.turn == 0:
            act = bot.choose(game.visible_state(0))
            game.apply_action(
                0,
                act,
                pause_on_reveal=False,
                continue_after_player_out=continue_after_player_out,
            )
        else:
            game.opponent_step(
                pause_on_reveal=False,
                continue_after_player_out=continue_after_player_out,
            )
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
