"""Unit tests for LCA Roulette (轮盘对决) rules, layout, AI isolation, and logging."""
from __future__ import annotations

import json
from pathlib import Path
import random
import pytest

from practice.roulette.core import (
    MAX_ITEMS,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    DealerMode,
    ItemKind,
    JsonlLogger,
    RouletteConfig,
    RouletteGame,
    ShellMemory,
    SimplePlayer,
    choose_dealer_action,
    compute_layout,
    run_headless_game,
)


def _setup_playing(
    *,
    shells: list[str],
    player_items: list[str] | None = None,
    dealer_items: list[str] | None = None,
    lives: int = 4,
    seed: int = 1,
    dealer: DealerMode = DealerMode.NORMAL,
    turn: str = "player",
) -> RouletteGame:
    game = RouletteGame(RouletteConfig(lives=lives, dealer=dealer, seed=seed))
    game.start()
    game.apply_action("player", {"type": "continue"})
    game.shells = list(shells)
    game.items["player"] = list(player_items or [])
    game.items["dealer"] = list(dealer_items or [])
    game.lives = {"player": lives, "dealer": lives}
    game.turn = turn
    game.saw_active = False
    game.handcuffed = {"player": False, "dealer": False}
    return game


def test_config_validation() -> None:
    with pytest.raises(ValueError):
        RouletteConfig(lives=1)
    with pytest.raises(ValueError):
        RouletteConfig(lives=7)
    with pytest.raises(ValueError):
        RouletteConfig(speed=0)


def test_layout_in_bounds_and_non_overlapping() -> None:
    cases = [
        ("start", {}),
        ("ended", {}),
        ("load_info", {}),
        ("reveal", {}),
        ("playing", {"player_item_count": 8, "dealer_item_count": 8, "stealing": False, "can_shoot": True}),
        ("playing", {"player_item_count": 8, "dealer_item_count": 8, "stealing": True, "can_shoot": True}),
    ]
    for phase, kwargs in cases:
        rects = compute_layout(phase, **kwargs)
        assert rects
        items = list(rects.items())
        for name, r in items:
            assert 0 <= r.x and r.x + r.w <= WINDOW_WIDTH, f"{phase}:{name} x out of bounds"
            assert 0 <= r.y and r.y + r.h <= WINDOW_HEIGHT, f"{phase}:{name} y out of bounds"
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                assert not items[i][1].overlaps(items[j][1]), f"{phase}: {items[i][0]} overlaps {items[j][0]}"


def test_turn_switching_and_blank_self() -> None:
    g = _setup_playing(shells=["blank", "live", "blank"])
    g.apply_action("player", {"type": "shoot_self"})
    assert g.turn == "player"
    assert g.lives["player"] == 4

    g.apply_action("player", {"type": "shoot_opponent"})
    assert g.turn == "dealer"
    assert g.lives["dealer"] == 3

    g.apply_action("dealer", {"type": "shoot_opponent"})
    assert g.turn == "player"
    assert g.lives["player"] == 4


def test_item_magnifier_cigarette_beer_inverter() -> None:
    # Magnifier reveals only to player
    g = _setup_playing(shells=["live", "blank"], player_items=[ItemKind.MAGNIFIER.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.phase == "reveal"
    pv = g.visible_state("player")
    assert pv["private_reveal"]["result"] == "live"
    g.apply_action("player", {"type": "continue"})
    assert g.phase == "playing"

    # Cigarette caps at max lives
    g = _setup_playing(shells=["live", "blank"], player_items=[ItemKind.CIGARETTE.value, ItemKind.CIGARETTE.value], lives=4)
    g.lives["player"] = 3
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.lives["player"] == 4
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.lives["player"] == 4

    # Beer ejects and reveals shell; last shell triggers reload
    g = _setup_playing(shells=["live"], player_items=[ItemKind.BEER.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.last_shell == "live"
    assert g.last_shell_source == "ejected"
    assert g.phase == "load_info"
    assert g.turn == "player"

    # Inverter flips shell without showing result
    g = _setup_playing(shells=["blank", "live"], player_items=[ItemKind.INVERTER.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.shells[0] == "live"
    assert g.visible_state("player")["private_reveal"] is None


def test_item_saw_and_handcuffs_rules() -> None:
    g = _setup_playing(shells=["live", "blank", "live"], player_items=[ItemKind.SAW.value, ItemKind.SAW.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.saw_active
    assert not g.can_use_item("player", 0)
    with pytest.raises(ValueError):
        g.apply_action("player", {"type": "use_item", "index": 0})
    g.apply_action("player", {"type": "shoot_opponent"})
    assert g.lives["dealer"] == 2
    assert not g.saw_active

    # Saw also resets on blank shot
    g = _setup_playing(shells=["blank", "live"], player_items=[ItemKind.SAW.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    g.apply_action("player", {"type": "shoot_opponent"})
    assert not g.saw_active

    # Handcuffs skip only once and cannot stack
    g = _setup_playing(
        shells=["live", "live", "live"],
        player_items=[ItemKind.HANDCUFFS.value, ItemKind.HANDCUFFS.value],
    )
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert not g.can_use_item("player", 0)
    g.apply_action("player", {"type": "shoot_opponent"})
    assert g.turn == "player"  # dealer skipped once
    assert not g.handcuffed["dealer"]
    g.apply_action("player", {"type": "shoot_opponent"})
    assert g.turn == "dealer"  # now dealer gets turn


def test_item_phone_adrenaline_medicine() -> None:
    # Phone with 1 shell -> no message
    g = _setup_playing(shells=["live"], player_items=[ItemKind.PHONE.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    assert g.phase == "reveal"
    assert g.visible_state("player")["private_reveal"]["result"] == "none"

    # Phone with multiple shells -> reveals a future shell (offset >= 1)
    g = _setup_playing(shells=["live", "blank", "live"], player_items=[ItemKind.PHONE.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    rev = g.visible_state("player")["private_reveal"]
    assert rev["offset"] >= 1
    assert rev["result"] == g.shells[rev["offset"]]

    # Adrenaline cannot steal adrenaline or when opponent has no stealable item
    g = _setup_playing(
        shells=["live", "blank"],
        player_items=[ItemKind.ADRENALINE.value],
        dealer_items=[ItemKind.ADRENALINE.value],
    )
    assert not g.can_use_item("player", 0)
    g.items["dealer"] = [ItemKind.SAW.value]
    g.saw_active = True
    assert not g.can_use_item("player", 0)  # saw already active -> not usable
    g.saw_active = False
    assert g.can_use_item("player", 0, target_index=0)
    g.apply_action("player", {"type": "use_item", "index": 0, "target_index": 0})
    assert g.saw_active
    assert g.items["dealer"] == []
    assert g.items["player"] == []

    # Expired medicine can heal +2 (capped) or deal -1 (can end game)
    saw_heal = False
    saw_loss = False
    for seed in range(60):
        gm = _setup_playing(shells=["live", "blank"], player_items=[ItemKind.MEDICINE.value], lives=2, seed=seed)
        gm.lives["player"] = 1
        gm.apply_action("player", {"type": "use_item", "index": 0})
        if gm.phase == "ended" and gm.winner == "dealer":
            saw_loss = True
        elif gm.lives["player"] == 2:
            saw_heal = True
        if saw_heal and saw_loss:
            break
    assert saw_heal and saw_loss


def test_reload_clears_effects_and_player_starts() -> None:
    g = _setup_playing(shells=["blank"], player_items=[ItemKind.SAW.value, ItemKind.HANDCUFFS.value])
    g.apply_action("player", {"type": "use_item", "index": 0})
    g.apply_action("player", {"type": "use_item", "index": 0})
    g.apply_action("player", {"type": "shoot_opponent"})
    assert g.phase == "load_info"
    assert g.turn == "player"
    assert not g.saw_active
    assert not g.handcuffed["dealer"]
    assert len(g.items["player"]) <= MAX_ITEMS
    assert len(g.items["dealer"]) <= MAX_ITEMS


def test_dealer_private_reveal_not_in_player_visible() -> None:
    g = _setup_playing(shells=["live", "blank"], dealer_items=[ItemKind.MAGNIFIER.value], turn="dealer")
    g.apply_action("dealer", {"type": "use_item", "index": 0})
    pv = g.visible_state("player")
    assert pv["private_reveal"] is None
    assert "shells" not in pv
    assert "live_remaining" not in pv
    assert "blank_remaining" not in pv
    assert "dealer_private_reveals" not in pv
    # Hidden contains the ground truth & dealer's private reveal
    hv = g.hidden_state()
    assert hv["shells"] == ["live", "blank"]
    assert len(hv["dealer_private_reveals"]) == 1

    # Load counts disappear after continue
    g2 = RouletteGame(RouletteConfig(seed=7))
    g2.start()
    assert g2.visible_state("player")["load_info"] is not None
    g2.apply_action("player", {"type": "continue"})
    assert g2.visible_state("player")["load_info"] is None


def test_200_random_legal_games_terminate_and_respect_bounds() -> None:
    for seed in range(200):
        rng = random.Random(1000 + seed)
        g = RouletteGame(RouletteConfig(lives=2 + (seed % 5), dealer=DealerMode.NORMAL if seed % 2 == 0 else DealerMode.SMART, seed=seed))
        g.start()
        steps = 0
        while g.phase != "ended":
            steps += 1
            assert steps < 2000
            seat = "player" if (g.phase in ("load_info", "reveal") or g.turn == "player") else "dealer"
            acts = g.legal_actions(seat)
            assert acts
            g.apply_action(seat, rng.choice(acts))
            assert 0 <= g.lives["player"] <= g.config.lives
            assert 0 <= g.lives["dealer"] <= g.config.lives
            assert len(g.items["player"]) <= MAX_ITEMS
            assert len(g.items["dealer"]) <= MAX_ITEMS
            if g.phase == "playing":
                pv = g.visible_state("player")
                assert "shells" not in pv
                assert pv["load_info"] is None


def test_determinism_and_replay_seed() -> None:
    r1 = run_headless_game(RouletteConfig(lives=4, dealer=DealerMode.SMART, seed=123))
    r2 = run_headless_game(RouletteConfig(lives=4, dealer=DealerMode.SMART, seed=123))
    assert r1 == r2

    g = RouletteGame(RouletteConfig(seed=50))
    g.start()
    g.restart()
    assert g.config.seed == 51


def test_ai_and_simple_player_receive_only_dict_view() -> None:
    bot = SimplePlayer(seed=1)
    g = _setup_playing(shells=["live", "blank"])
    act = bot.choose(g.visible_state("player"))
    assert act["type"] in ("shoot_opponent", "shoot_self", "use_item", "continue")

    with pytest.raises(AssertionError):
        bot.choose(g)  # type: ignore[arg-type]

    mem = ShellMemory()
    with pytest.raises(AssertionError):
        choose_dealer_action(g, mode=DealerMode.SMART, memory=mem, rng=random.Random(0))  # type: ignore[arg-type]


def test_jsonl_logger_appends_and_flushes(tmp_path: Path) -> None:
    path = tmp_path / "roulette.jsonl"
    logger = JsonlLogger(path)
    g = RouletteGame(RouletteConfig(seed=9))
    g.start()
    logger.write({"time_s": 0.0, "event": "start", "visible": g.visible_state("player"), "hidden": g.hidden_state()})
    g.apply_action("player", {"type": "continue"})
    logger.write({"time_s": 0.1, "event": "continue", "visible": g.visible_state("player"), "hidden": g.hidden_state()})
    logger.close()

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    rec0 = json.loads(lines[0])
    rec1 = json.loads(lines[1])
    assert rec0["visible"]["load_info"] is not None
    assert rec1["visible"]["load_info"] is None
    assert "shells" not in rec1["visible"]
    assert "shells" in rec1["hidden"]
