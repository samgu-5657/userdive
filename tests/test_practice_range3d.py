"""Unit tests for LCA Range (假人靶场) projection, ray hits, pointer lock, and logging."""
from __future__ import annotations

import json
import math
from pathlib import Path
import pytest

from practice.range3d.core import (
    CENTER_X,
    CENTER_Y,
    EYE_POS,
    FIRE_COOLDOWN_S,
    FIXED_DT,
    FOCAL_PX,
    HEAD_RADIUS,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    DummyTarget,
    JsonlLogger,
    PointerLockController,
    RangeConfig,
    RangeGame,
    SimplePlayer,
    SpeedPreset,
    compute_layout,
    project_point,
    run_headless_session,
    unproject_screen,
)


class FakePointerAdapter:
    """Fake UI adapter recording cursor visibility and warp calls (no real cursor control)."""

    def __init__(self) -> None:
        self.hidden = False
        self.warps: list[tuple[int, int]] = []

    def set_cursor_hidden(self, hidden: bool) -> None:
        self.hidden = hidden

    def warp_to_center(self, cx: int, cy: int) -> None:
        self.warps.append((cx, cy))


def test_layout_in_bounds_and_non_overlapping() -> None:
    for phase in ("start", "paused", "ended"):
        rects = compute_layout(phase)
        assert rects
        items = list(rects.items())
        for name, r in items:
            assert 0 <= r.x and r.x + r.w <= WINDOW_WIDTH, f"{phase}:{name} x out"
            assert 0 <= r.y and r.y + r.h <= WINDOW_HEIGHT, f"{phase}:{name} y out"
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                assert not items[i][1].overlaps(items[j][1]), f"{phase}: overlap"


def test_projection_unprojection_round_trip() -> None:
    for yaw, pitch in [(0.0, 0.0), (25.0, -15.0), (-40.0, 30.0)]:
        for sx, sy in [(CENTER_X, CENTER_Y), (200.0, 150.0), (1050.0, 580.0)]:
            d = unproject_screen(sx, sy, yaw, pitch)
            pt = (EYE_POS[0] + d[0] * 12.0, EYE_POS[1] + d[1] * 12.0, EYE_POS[2] + d[2] * 12.0)
            proj = project_point(pt, yaw, pitch)
            assert proj is not None
            assert math.isclose(proj[0], sx, abs_tol=1e-4)
            assert math.isclose(proj[1], sy, abs_tol=1e-4)


def test_aim_at_head_and_edge_inside_outside() -> None:
    g = RangeGame(RangeConfig(count=5, speed=SpeedPreset.SLOW, seed=1))
    g.start()
    g.target = DummyTarget(index=1, angle_deg=0.0, distance=10.0, move_dir=1.0, move_speed=0.0, next_turn_time_s=99.0)
    hc = g.target.head_center()
    dy = hc[1] - EYE_POS[1]
    pitch_head = math.degrees(math.atan2(dy, 10.0))
    g.yaw_deg = 0.0
    g.pitch_deg = pitch_head
    assert g._check_hit() == "head"

    # Half-angle subtended by head sphere at 10 m
    edge_deg = math.degrees(math.asin(HEAD_RADIUS / math.hypot(10.0, dy)))
    g.yaw_deg = edge_deg * 0.90
    assert g._check_hit() == "head"
    g.yaw_deg = edge_deg * 1.15
    assert g._check_hit() is None


def test_body_takes_three_shots_and_head_takes_one() -> None:
    g = RangeGame(RangeConfig(count=5, speed=SpeedPreset.SLOW, seed=2))
    g.start()
    g.target = DummyTarget(index=1, angle_deg=0.0, distance=10.0, move_dir=1.0, move_speed=0.0, next_turn_time_s=99.0)
    # Aim at torso below head
    g.yaw_deg = 0.0
    g.pitch_deg = -4.0
    assert g._check_hit() == "body"

    for shot_num in (1, 2):
        g.cooldown_s = 0.0
        g.step(fire=True)
        assert g.target is not None
        assert g.target.body_hits == shot_num
        assert g.knockdowns == 0
    g.cooldown_s = 0.0
    g.step(fire=True)
    assert g.knockdowns == 1
    assert g.headshot_knockdowns == 0

    # Wait for respawn, then headshot takes 1
    for _ in range(40):
        g.step()
    assert g.target is not None
    hc = g.target.head_center()
    dx, dy, dz = hc[0] - EYE_POS[0], hc[1] - EYE_POS[1], hc[2] - EYE_POS[2]
    g.yaw_deg = math.degrees(math.atan2(dx, dz))
    g.pitch_deg = math.degrees(math.atan2(dy, math.hypot(dx, dz)))
    g.cooldown_s = 0.0
    g.step(fire=True)
    assert g.knockdowns == 2
    assert g.headshot_knockdowns == 1


def test_fire_cooldown_and_timeout() -> None:
    g = RangeGame(RangeConfig(count=2, speed=SpeedPreset.FAST, seed=3))
    g.start()
    g.step(fire=True)
    assert g.shots_fired == 1
    # Next step within 0.15s should NOT fire
    g.step(fire=True)
    assert g.shots_fired == 1
    # Advance past cooldown
    for _ in range(int(FIRE_COOLDOWN_S / FIXED_DT) + 2):
        g.step(fire=False)
    g.step(fire=True)
    assert g.shots_fired == 2

    # Let target time out (0.8s)
    for _ in range(60):
        g.step(fire=False)
    assert g.timeouts >= 1


def test_pointer_lock_warp_ignored_and_focus_loss_releases() -> None:
    adapter = FakePointerAdapter()
    lock = PointerLockController(adapter, center_x=CENTER_X, center_y=CENTER_Y)

    assert lock.engage()
    assert lock.locked
    assert adapter.hidden
    assert adapter.warps == [(CENTER_X, CENTER_Y)]

    # The synthetic warp back to center must NOT count as movement
    assert lock.on_motion(CENTER_X, CENTER_Y) == (0.0, 0.0)
    assert not lock.expecting_warp

    # Real player movement returns exact delta and schedules a warp
    assert lock.on_motion(CENTER_X + 18, CENTER_Y - 7) == (18.0, -7.0)
    assert len(adapter.warps) == 2
    # And the warp-back event is ignored again
    assert lock.on_motion(CENTER_X, CENTER_Y) == (0.0, 0.0)

    # Losing focus immediately unlocks and reveals cursor
    lock.on_focus_out()
    assert not lock.locked
    assert not adapter.hidden
    assert lock.on_motion(CENTER_X + 50, CENTER_Y + 20) == (0.0, 0.0)
    assert not lock.engage()


def test_determinism_and_replay_seed() -> None:
    cfg = RangeConfig(count=10, speed=SpeedPreset.MEDIUM, move=True, seed=99)
    assert run_headless_session(cfg) == run_headless_session(cfg)

    g = RangeGame(RangeConfig(seed=10))
    g.start()
    g.restart()
    assert g.config.seed == 11


def test_visible_hides_3d_position_and_simple_player_dict_only() -> None:
    g = RangeGame(RangeConfig(count=5, speed=SpeedPreset.MEDIUM, seed=7))
    g.start()
    v = g.visible_state()
    assert "target_pos" not in v
    assert "next_turn_time_s" not in v
    assert "move_speed" not in v
    h = g.hidden_state()
    assert h["target_pos"] is not None
    assert h["next_turn_time_s"] is not None

    bot = SimplePlayer()
    dyaw, dpitch, fire = bot.choose(v)
    assert -6.0 <= dyaw <= 6.0
    assert -6.0 <= dpitch <= 6.0
    assert isinstance(fire, bool)
    with pytest.raises(AssertionError):
        bot.choose(g)  # type: ignore[arg-type]


def test_jsonl_logger_records_visible_and_hidden(tmp_path: Path) -> None:
    path = tmp_path / "range.jsonl"
    logger = JsonlLogger(path)
    g = RangeGame(RangeConfig(count=3, seed=5))
    g.start()
    g.step()
    logger.write({"time_s": FIXED_DT, "event": "step", "visible": g.visible_state(), "hidden": g.hidden_state()})
    logger.close()
    rec = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert "yaw_deg" in rec["visible"]
    assert "head_center" in rec["visible"]
    assert "body_bbox" in rec["visible"]
    assert "target_pos" not in rec["visible"]
    assert "target_pos" in rec["hidden"]
    assert FOCAL_PX > 0
