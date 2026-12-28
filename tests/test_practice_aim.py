"""Unit tests for the pure-Python core logic of practice.aim."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys

import pytest

from practice.aim.app import parse_args
from practice.aim.core import AimConfig, AimSession, JsonlLogger, Mode


def _trace(mode: Mode, seed: int, steps: int = 120, dt: float = 0.016) -> list[tuple[float, float]]:
    cfg = AimConfig(mode=mode, radius=24, speed=220, count=3, seed=seed)
    session = AimSession(cfg, start_time=100.0)
    points: list[tuple[float, float]] = []
    for _ in range(steps):
        target = session.current_target
        assert target is not None
        points.append((round(target.x, 8), round(target.y, 8)))
        session.step(dt)
    return points


@pytest.mark.parametrize("mode", [Mode.STATIC, Mode.LINEAR, Mode.RANDOM])
def test_same_seed_is_reproducible(mode: Mode) -> None:
    assert _trace(mode, seed=12345) == _trace(mode, seed=12345)


@pytest.mark.parametrize("mode", [Mode.STATIC, Mode.LINEAR, Mode.RANDOM])
def test_different_seeds_differ(mode: Mode) -> None:
    assert _trace(mode, seed=1) != _trace(mode, seed=2)


def test_static_target_does_not_move() -> None:
    cfg = AimConfig(mode=Mode.STATIC, radius=25, speed=300, count=2, seed=7)
    session = AimSession(cfg, start_time=0.0)
    assert session.current_target is not None
    x0, y0 = session.current_target.x, session.current_target.y
    session.step(5.0)
    assert (session.current_target.x, session.current_target.y) == (x0, y0)


def test_linear_target_constant_speed_and_bounds() -> None:
    cfg = AimConfig(mode=Mode.LINEAR, radius=30, speed=400, count=1, seed=11)
    session = AimSession(cfg, start_time=0.0)
    min_x, min_y, max_x, max_y = cfg.bounds
    target = session.current_target
    assert target is not None
    assert math.isclose(math.hypot(target.vx, target.vy), cfg.speed, rel_tol=1e-9)

    for _ in range(500):
        session.step(0.016)
        assert min_x <= target.x <= max_x
        assert min_y <= target.y <= max_y
        assert math.isclose(math.hypot(target.vx, target.vy), cfg.speed, rel_tol=1e-9)


def test_random_mode_changes_direction_and_stays_in_bounds() -> None:
    cfg = AimConfig(
        mode=Mode.RANDOM,
        radius=25,
        speed=300,
        count=1,
        seed=99,
        min_turn_interval=0.2,
        max_turn_interval=0.3,
    )
    session = AimSession(cfg, start_time=0.0)
    min_x, min_y, max_x, max_y = cfg.bounds
    target = session.current_target
    assert target is not None
    initial_dir = (target.vx, target.vy)
    saw_direction_change = False

    for _ in range(100):
        session.step(0.016)
        assert min_x <= target.x <= max_x
        assert min_y <= target.y <= max_y
        if not math.isclose(target.vx, initial_dir[0]) or not math.isclose(
            target.vy, initial_dir[1]
        ):
            saw_direction_change = True

    assert saw_direction_change


def test_scoring_clicks_and_screen_offset() -> None:
    cfg = AimConfig(mode=Mode.STATIC, radius=20, speed=0, count=2, seed=5)
    session = AimSession(cfg, start_time=10.0)
    origin_x, origin_y = 100.0, 50.0

    # Miss on first target (offset by 40 px right in screen physical pixels).
    t0 = session.current_target
    assert t0 is not None
    tx0, ty0 = t0.screen_center(origin_x, origin_y)
    miss = session.register_click(10.5, tx0 + 40.0, ty0, origin_x=origin_x, origin_y=origin_y)
    assert miss is not None
    assert not miss.hit
    assert math.isclose(miss.error_px, 40.0)
    assert session.current_target is t0

    # Hit first target (offset by 6 px, 8 px -> 10 px error <= radius 20).
    hit0 = session.register_click(11.0, tx0 + 6.0, ty0 + 8.0, origin_x=origin_x, origin_y=origin_y)
    assert hit0 is not None
    assert hit0.hit
    assert math.isclose(hit0.error_px, 10.0)
    assert math.isclose(hit0.reaction_s, 1.0)
    assert not session.finished

    # Sample cursor inside and outside second target.
    t1 = session.current_target
    assert t1 is not None and t1 is not t0
    tx1, ty1 = t1.screen_center(origin_x, origin_y)
    s_in = session.record_sample(11.016, tx1, ty1, origin_x=origin_x, origin_y=origin_y)
    s_out = session.record_sample(11.032, tx1 + 100.0, ty1, origin_x=origin_x, origin_y=origin_y)
    assert s_in is not None and s_in.inside
    assert s_out is not None and not s_out.inside

    # Hit second target dead center to finish session.
    hit1 = session.register_click(12.5, tx1, ty1, origin_x=origin_x, origin_y=origin_y)
    assert hit1 is not None and hit1.hit
    assert math.isclose(hit1.error_px, 0.0)
    assert math.isclose(hit1.reaction_s, 1.5)
    assert session.finished
    assert session.register_click(13.0, 0.0, 0.0) is None
    assert session.record_sample(13.0, 0.0, 0.0) is None

    summary = session.summary()
    assert summary["hits"] == 2
    assert summary["misses"] == 1
    assert summary["total_clicks"] == 3
    assert math.isclose(summary["hit_rate"], 2 / 3, abs_tol=1e-5)
    assert math.isclose(summary["mean_error_px"], 50 / 3, abs_tol=1e-2)
    assert math.isclose(summary["mean_time_s"], 1.25, abs_tol=1e-6)
    assert math.isclose(summary["on_target_ratio"], 0.5, abs_tol=1e-6)
    assert summary["finished"] is True


def test_empty_session_summary_handles_zero_division() -> None:
    session = AimSession(AimConfig(), start_time=0.0)
    summary = session.summary()
    assert summary["hit_rate"] == 0.0
    assert summary["mean_error_px"] == 0.0
    assert summary["mean_time_s"] == 0.0
    assert summary["on_target_ratio"] == 0.0
    assert summary["finished"] is False


def test_invalid_config_raises() -> None:
    with pytest.raises(ValueError):
        AimConfig(radius=0)
    with pytest.raises(ValueError):
        AimConfig(speed=-1)
    with pytest.raises(ValueError):
        AimConfig(count=0)
    with pytest.raises(ValueError):
        AimConfig(radius=500, width=400, height=400)


def test_jsonl_logger_writes_valid_events(tmp_path: Path) -> None:
    log_file = tmp_path / "nested" / "aim.jsonl"
    session = AimSession(AimConfig(count=1, seed=3), start_time=50.0)
    t = session.current_target
    assert t is not None

    with JsonlLogger(log_file) as logger:
        s = session.record_sample(50.016, t.x + 200.0, t.y + 300.0, origin_x=200.0, origin_y=300.0)
        assert s is not None
        logger.write(s.to_event())
        c = session.register_click(50.4, t.x + 200.0, t.y + 300.0, origin_x=200.0, origin_y=300.0)
        assert c is not None
        logger.write(c.to_event(), flush=True)

    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    sample_ev = json.loads(lines[0])
    click_ev = json.loads(lines[1])
    assert sample_ev["type"] == "sample"
    assert sample_ev["inside"] is True
    assert math.isclose(sample_ev["target_x"], t.x + 200.0, abs_tol=1e-2)
    assert math.isclose(sample_ev["cursor_y"], t.y + 300.0, abs_tol=1e-2)
    assert click_ev["type"] == "click"
    assert click_ev["hit"] is True
    assert "timestamp" in click_ev


def test_parse_args_and_core_does_not_import_tkinter() -> None:
    cfg, log_path, summary_path = parse_args(
        ["--mode", "linear", "--radius", "22", "--speed", "250", "--count", "8", "--seed", "77",
         "--log", "out.jsonl", "--summary", "sum.json"]
    )
    assert cfg.mode == Mode.LINEAR
    assert cfg.radius == 22.0
    assert cfg.speed == 250.0
    assert cfg.count == 8
    assert cfg.seed == 77
    assert log_path == Path("out.jsonl")
    assert summary_path == Path("sum.json")

    import ast

    core_src = Path("practice/aim/core.py").read_text(encoding="utf-8")
    tree = ast.parse(core_src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "tkinter" not in imported
    assert "practice.aim.core" in sys.modules
