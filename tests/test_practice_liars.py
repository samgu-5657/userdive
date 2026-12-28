"""Unit tests for LCA Liars (吹牛牌) rules, layout, AI isolation, and logging."""
from __future__ import annotations

import json
from pathlib import Path
import random
import pytest

from practice.liars.core import (
    CYLINDER_SLOTS,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    JsonlLogger,
    LiarsConfig,
    LiarsGame,
    LiarsMemory,
    Personality,
    SimplePlayer,
    build_deck,
    choose_opponent_action,
    compute_layout,
    run_headless_game,
)


def test_deck_composition() -> None:
    deck = build_deck()
    assert len(deck) == 20
    assert deck.count("Q") == 6
    assert deck.count("K") == 6
    assert deck.count("A") == 6
    assert deck.count("J") == 2


def test_layout_in_bounds_and_non_overlapping() -> None:
    cases = [
        ("start", {}),
        ("ended", {}),
        ("reveal", {}),
        ("playing", {"hand_size": 5, "can_play": True, "can_challenge": True}),
        ("playing", {"hand_size": 3, "can_play": True, "can_challenge": False}),
    ]
    for phase, kwargs in cases:
        rects = compute_layout(phase, **kwargs)
        assert rects
        items = list(rects.items())
        for name, r in items:
            assert 0 <= r.x and r.x + r.w <= WINDOW_WIDTH, f"{phase}:{name} x out"
            assert 0 <= r.y and r.y + r.h <= WINDOW_HEIGHT, f"{phase}:{name} y out"
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                assert not items[i][1].overlaps(items[j][1]), f"{phase}: {items[i][0]} overlaps {items[j][0]}"


def test_joker_counts_as_truth_and_both_penalties() -> None:
    g = LiarsGame(LiarsConfig(seed=1))
    g.start()
    g.table_card = "Q"
    g.turn = 0
    g.hands[0] = ["Q", "J", "K", "A", "Q"]
    g.hands[1] = ["K", "K", "K", "K", "K"]
    g._out_slot = [5, 5, 5, 5]

    # Truthful play with Joker -> challenger (seat 1) is penalized
    g.apply_action(0, {"type": "play", "indices": [0, 1]}, pause_on_reveal=False)
    assert g.turn == 1
    g.apply_action(1, {"type": "challenge"}, pause_on_reveal=False)
    assert g.penalties[1] == 1
    assert g.penalties[0] == 0
    assert g.turn == 1  # penalized player starts next round

    # Lie play -> bluffer (seat 0) is penalized
    g.table_card = "A"
    g.turn = 0
    g.hands[0] = ["Q", "K", "Q", "K", "Q"]
    g.last_play = None
    g.apply_action(0, {"type": "play", "indices": [0]}, pause_on_reveal=False)
    g.apply_action(1, {"type": "challenge"}, pause_on_reveal=False)
    assert g.penalties[0] == 1
    assert g.turn == 0


def test_forced_challenge_and_skip_empty_hands() -> None:
    g = LiarsGame(LiarsConfig(seed=2))
    g.start()
    g.table_card = "K"
    g.alive = [True, True, True, False]
    g.hands = [["K"], [], ["Q"], []]
    g.turn = 0
    g.last_play = None
    g._out_slot = [5, 5, 5, 5]

    # Seat 0 plays last card; seat 1 has 0 cards so must be skipped -> turn goes to seat 2
    g.apply_action(0, {"type": "play", "indices": [0]}, pause_on_reveal=False)
    assert g.turn == 2
    # Seat 2 is the only alive player with cards -> MUST challenge
    assert g.must_challenge(2)
    acts = g.legal_actions(2)
    assert acts == [{"type": "challenge"}]
    with pytest.raises(ValueError):
        g.apply_action(2, {"type": "play", "indices": [0]}, pause_on_reveal=False)


def test_starter_after_elimination_and_sixth_penalty_eliminates() -> None:
    g = LiarsGame(LiarsConfig(seed=3))
    g.start()
    g._out_slot = [5, 5, 5, 5]
    # Penalize seat 1 five times: still alive until 6th
    for k in range(5):
        assert not g._apply_penalty(1)
        assert g.alive[1]
    assert g._apply_penalty(1)
    assert not g.alive[1]
    assert g.penalties[1] == CYLINDER_SLOTS

    # Eliminated penalized player passes starter to next alive seat
    g = LiarsGame(LiarsConfig(seed=4))
    g.start()
    g.alive = [True, True, True, True]
    g.table_card = "Q"
    g.hands = [["K"], ["Q"], ["A"], ["Q"]]
    g.turn = 0
    g._out_slot = [0, 5, 5, 5]  # seat 0 eliminated on 1st penalty
    g.apply_action(0, {"type": "play", "indices": [0]}, pause_on_reveal=False)
    g.apply_action(1, {"type": "challenge"}, pause_on_reveal=False, continue_after_player_out=True)
    assert not g.alive[0]
    assert g.turn == 1  # next alive after seat 0


def test_first_round_starter_is_random_across_seeds() -> None:
    starters = set()
    for seed in range(40):
        g = LiarsGame(LiarsConfig(seed=seed))
        g.start()
        starters.add(g.turn)
    assert len(starters) >= 3


def test_200_random_legal_games_terminate_and_hide_secrets() -> None:
    for seed in range(200):
        rng = random.Random(2000 + seed)
        g = LiarsGame(LiarsConfig(seed=seed))
        g.start()
        steps = 0
        while g.phase != "ended":
            steps += 1
            assert steps < 2000
            seat = 0 if g.phase == "reveal" else g.turn
            acts = g.legal_actions(seat)
            assert acts
            g.apply_action(seat, rng.choice(acts), pause_on_reveal=False)
            if g.phase == "playing":
                v = g.visible_state(0)
                assert "opponent_hands" not in v
                assert "face_down_cards" not in v
                assert "out_slots" not in v
                assert "hands" not in v
                assert len(v["self_hand"]) == len(g.hands[0])


def test_determinism_and_replay_seed() -> None:
    r1 = run_headless_game(LiarsConfig(seed=77))
    r2 = run_headless_game(LiarsConfig(seed=77))
    assert r1 == r2

    g = LiarsGame(LiarsConfig(seed=10))
    g.start()
    g.restart()
    assert g.config.seed == 11


def test_ai_and_simple_player_receive_only_dict_view() -> None:
    bot = SimplePlayer(seed=1)
    g = LiarsGame(LiarsConfig(seed=5))
    g.start()
    act = bot.choose(g.visible_state(0))
    assert act["type"] in ("play", "challenge", "continue")

    with pytest.raises(AssertionError):
        bot.choose(g)  # type: ignore[arg-type]

    mem = LiarsMemory()
    with pytest.raises(AssertionError):
        choose_opponent_action(g, personality=Personality.COUNTER, memory=mem, rng=random.Random(0))  # type: ignore[arg-type]


def test_jsonl_logger_appends_and_separates_hidden(tmp_path: Path) -> None:
    path = tmp_path / "liars.jsonl"
    logger = JsonlLogger(path)
    g = LiarsGame(LiarsConfig(seed=12))
    g.start()
    logger.write({"time_s": 0.0, "event": "start", "visible": g.visible_state(0), "hidden": g.hidden_state()})
    seat = g.turn
    act = g.legal_actions(seat)[0]
    g.apply_action(seat, act, pause_on_reveal=False)
    logger.write({"time_s": 0.2, "event": "step", "visible": g.visible_state(0), "hidden": g.hidden_state()})
    logger.close()

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    rec1 = json.loads(lines[1])
    assert "opponent_hands" not in rec1["visible"]
    assert "face_down_cards" not in rec1["visible"]
    assert "out_slots" not in rec1["visible"]
    assert "out_slots" in rec1["hidden"]
