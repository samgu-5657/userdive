"""Unit tests for LCA Lanes (双路对战) simulation, symmetry, AI isolation, and logging."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from practice.lanes.core import (
    ARENA_H,
    ARENA_W,
    CARD_SPECS,
    FIXED_DT,
    LEFT_BRIDGE_X,
    MATCH_DURATION_S,
    MAX_ENERGY,
    RIVER_HALF_H,
    RIVER_Y,
    START_ENERGY,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    Difficulty,
    JsonlLogger,
    LanesConfig,
    LanesGame,
    SimplePlayer,
    Unit,
    choose_ai_action,
    compute_layout,
    run_headless_match,
)


def test_layout_in_bounds_and_non_overlapping() -> None:
    for phase in ("start", "playing", "ended"):
        rects = compute_layout(phase)
        assert rects
        items = list(rects.items())
        for name, r in items:
            assert 0 <= r.x and r.x + r.w <= WINDOW_WIDTH, f"{phase}:{name} x out"
            assert 0 <= r.y and r.y + r.h <= WINDOW_HEIGHT, f"{phase}:{name} y out"
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                assert not items[i][1].overlaps(items[j][1]), f"{phase}: {items[i][0]} overlaps {items[j][0]}"


def test_energy_regen_and_card_cycle() -> None:
    g = LanesGame(LanesConfig(seed=1))
    g.start()
    assert g.energy["player"] == START_ENERGY
    for _ in range(75):  # 2.5 s -> +1 energy
        g.step(run_enemy_ai=False)
    assert abs(g.energy["player"] - (START_ENERGY + 1.0)) < 0.05
    # Cap at 10
    for _ in range(600):
        g.step(run_enemy_ai=False)
    assert g.energy["player"] == MAX_ENERGY

    # Fixed-order card cycle
    g.start()
    g.energy["player"] = 10.0
    played = g.hands["player"][0]
    nxt = g.queues["player"][0]
    assert g.play_card("player", 0, LEFT_BRIDGE_X, 13.0)
    assert g.hands["player"][0] == nxt
    assert g.queues["player"][-1] == played


def test_placement_rules() -> None:
    g = LanesGame(LanesConfig(seed=2))
    g.start()
    assert not g.can_place("player", "knight", LEFT_BRIDGE_X, 5.0)  # enemy half
    assert g.can_place("player", "knight", LEFT_BRIDGE_X, 12.0)  # own half
    assert g.can_place("player", "zap", LEFT_BRIDGE_X, 3.0)  # spell anywhere


def test_bridge_crossing_ground_vs_flying() -> None:
    g = LanesGame(LanesConfig(seed=3))
    g.start()
    # Ground unit placed in center (away from bridges) must head toward a bridge, not walk across water.
    ground = Unit(id=101, card_id="knight", side="player", x=12.0, y=11.5, hp=220, max_hp=220)
    # Flying unit placed in center flies straight up across the river.
    flyer = Unit(id=102, card_id="drone", side="player", x=12.0, y=11.5, hp=185, max_hp=185)
    g.units = [ground, flyer]
    for _ in range(45):
        g.step(run_enemy_ai=False)
    assert abs(ground.x - 12.0) > 1.0  # steered horizontally toward bridge
    assert flyer.y < RIVER_Y - RIVER_HALF_H  # flew directly across river


def test_building_only_unit_ignores_enemy_units() -> None:
    g = LanesGame(LanesConfig(seed=4))
    g.start()
    # Place outside player's left tower range (y=14.2, range=4.9 -> reaches y=9.3)
    giant = Unit(id=201, card_id="giant", side="player", x=LEFT_BRIDGE_X, y=8.5, hp=620, max_hp=620)
    blocker = Unit(id=202, card_id="knight", side="enemy", x=LEFT_BRIDGE_X, y=7.5, hp=220, max_hp=220)
    g.units = [giant, blocker]
    for _ in range(30):
        g.step(run_enemy_ai=False)
    assert blocker.hp == 220.0  # giant completely ignored enemy knight


def test_victory_conditions_and_draws() -> None:
    # Simultaneous main tower destruction -> draw
    g = LanesGame(LanesConfig(seed=5))
    g.start()
    for t in g.towers:
        if t.slot == "main":
            t.hp = 0.0
    g._check_victory()
    assert g.phase == "ended" and g.winner == "draw"

    # Timeout: more towers wins
    g = LanesGame(LanesConfig(seed=5))
    g.start()
    g.elapsed_s = MATCH_DURATION_S
    next(t for t in g.towers if t.id == "enemy_left").hp = 0.0
    g._check_victory()
    assert g.winner == "player"

    # Timeout: equal towers -> main HP % wins
    g = LanesGame(LanesConfig(seed=5))
    g.start()
    g.elapsed_s = MATCH_DURATION_S
    next(t for t in g.towers if t.id == "player_main").hp = 400.0
    g._check_victory()
    assert g.winner == "enemy"

    # Timeout: exact tie -> draw
    g = LanesGame(LanesConfig(seed=5))
    g.start()
    g.elapsed_s = MATCH_DURATION_S
    g._check_victory()
    assert g.winner == "draw"


def test_exact_symmetry_when_swapping_sides() -> None:
    g1 = LanesGame(LanesConfig(seed=10))
    g1.start()
    g1.play_card("player", 0, LEFT_BRIDGE_X, 12.0)
    g1.play_card("enemy", 0, LEFT_BRIDGE_X, ARENA_H - 12.0)

    g2 = g1.mirror_swap()
    for _ in range(120):
        g1.step(run_enemy_ai=False)
        g2.step(run_enemy_ai=False)

    t1 = {(t.id, round(t.hp, 4)) for t in g1.towers}
    t2_mapped = {
        (f"{'enemy' if t.side == 'player' else 'player'}_{t.slot}", round(t.hp, 4))
        for t in g2.towers
    }
    assert t1 == t2_mapped
    assert g1.winner == (
        "draw" if g2.winner == "draw" else (None if g2.winner is None else ("enemy" if g2.winner == "player" else "player"))
    )


def test_five_simple_player_matches_finish_and_hide_enemy_hand() -> None:
    for seed in range(5):
        g = LanesGame(LanesConfig(difficulty=Difficulty.EASY, seed=seed))
        g.start()
        v = g.visible_state("player")
        assert "enemy_hand" not in v
        assert "enemy_energy" not in v
        assert "enemy_hand" in g.hidden_state()
        res = run_headless_match(player_ai=Difficulty.NORMAL, enemy_ai=Difficulty.EASY, seed=seed)
        assert res["winner"] in ("player", "enemy", "draw")


def test_ai_and_simple_player_dict_only() -> None:
    g = LanesGame(LanesConfig(seed=8))
    g.start()
    bot = SimplePlayer()
    with pytest.raises(AssertionError):
        bot.choose(g)  # type: ignore[arg-type]
    with pytest.raises(AssertionError):
        choose_ai_action(g, difficulty=Difficulty.HARD, rng=bot.rng)  # type: ignore[arg-type]


def test_jsonl_logger_records_visible_and_hidden(tmp_path: Path) -> None:
    path = tmp_path / "lanes.jsonl"
    logger = JsonlLogger(path)
    g = LanesGame(LanesConfig(seed=6))
    g.start()
    logger.write({"time_s": FIXED_DT, "event": "step", "visible": g.visible_state("player"), "hidden": g.hidden_state()})
    logger.close()
    rec = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert "units" in rec["visible"]
    assert "enemy_hand" not in rec["visible"]
    assert "enemy_hand" in rec["hidden"]
    assert ARENA_W == 24.0
