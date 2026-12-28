"""Unit tests for practice/catcher/core.py (pure logic, no tkinter)."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from practice.catcher.core import (
    FIXED_DT,
    CatcherConfig,
    CatcherGame,
    Difficulty,
    FallingItem,
    JsonlLogger,
    simple_rule_player,
)


def test_core_does_not_import_tkinter() -> None:
    core_src = (Path(__file__).resolve().parents[1] / "practice" / "catcher" / "core.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(core_src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("tkinter") for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            assert not node.module.startswith("tkinter")


def test_same_seed_and_keys_produce_identical_outcome() -> None:
    cfg = CatcherConfig(difficulty=Difficulty.NORMAL, seed=123, duration_s=15.0)
    g1 = CatcherGame(cfg)
    g2 = CatcherGame(cfg)

    for step in range(900):
        keys = {"left"} if (step // 45) % 2 == 0 else {"right"}
        g1.step(keys)
        g2.step(keys)
        assert g1.basket_x == g2.basket_x
        assert g1.score == g2.score
        assert g1.lives == g2.lives
        assert len(g1.items) == len(g2.items)
        if g1.finished:
            break

    assert g1.summary() == g2.summary()


def test_coin_catch_and_stone_collision() -> None:
    cfg = CatcherConfig(difficulty=Difficulty.EASY, seed=1, duration_s=10.0, lives=3)
    game = CatcherGame(cfg)
    game._next_spawn_s = 999.0  # disable random spawns for exact physics check
    game.items.append(FallingItem(1, "coin", game.basket_x, game.basket_y - 10.0, 200.0, 14.0))
    game.coins_spawned = 1
    game.step(())
    assert game.score == 10
    assert game.coins_caught == 1

    game.items.append(FallingItem(2, "stone", game.basket_x, game.basket_y - 10.0, 200.0, 16.0))
    game.step(())
    assert game.stones_hit == 1
    assert game.lives == 2


def test_game_ends_on_zero_lives_or_duration() -> None:
    cfg = CatcherConfig(difficulty=Difficulty.EASY, seed=7, duration_s=1.0, lives=1)
    game = CatcherGame(cfg)
    game._next_spawn_s = 999.0
    game.items.append(FallingItem(1, "stone", game.basket_x, game.basket_y - 5.0, 100.0, 16.0))
    game.step(())
    assert game.finished
    assert game.end_reason == "no_lives"
    assert game.lives == 0

    game2 = CatcherGame(CatcherConfig(duration_s=0.5))
    game2._next_spawn_s = 999.0
    for _ in range(40):
        game2.step(())
    assert game2.finished
    assert game2.end_reason == "time_up"
    assert abs(game2.elapsed - 0.5) <= FIXED_DT


def test_jsonl_log_record_and_file(tmp_path: Path) -> None:
    log_path = tmp_path / "catcher.jsonl"
    game = CatcherGame(CatcherConfig(seed=5, duration_s=2.0))
    with JsonlLogger(log_path) as logger:
        for _ in range(30):
            keys = {"d"}
            game.step(keys)
            logger.write(game.log_record(keys, origin_x=100, origin_y=50))

    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 30
    last = lines[-1]
    assert set(last.keys()) >= {"time_s", "basket_x", "basket_y", "score", "lives", "keys", "items"}
    assert last["keys"] == ["d"]
    assert last["basket_x"] >= 100
    assert last["basket_y"] > 50


@pytest.mark.parametrize("difficulty", list(Difficulty))
def test_simple_rule_player_achieves_reasonable_score(difficulty: Difficulty) -> None:
    cfg = CatcherConfig(difficulty=difficulty, seed=42, duration_s=20.0, lives=3)
    game = CatcherGame(cfg)
    max_steps = int(round(cfg.duration_s / FIXED_DT)) + 10
    for _ in range(max_steps):
        if game.finished:
            break
        game.step(simple_rule_player(game))

    summary = game.summary()
    assert summary["finished"] is True
    assert summary["score"] >= 30, f"Low score for {difficulty.value}: {summary}"
    assert summary["catch_rate"] >= 0.4, f"Low catch rate for {difficulty.value}: {summary}"
    assert summary["survival_time_s"] >= 5.0
