"""Pure-Python 3D perspective projection, ray-hit physics, pointer-lock logic, and logger for LCA Range.

This module intentionally does not import tkinter. The only cursor-warping call lives
in ``app.py`` and is gated by :class:`PointerLockController`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import math
from pathlib import Path
import random
from typing import Any, Protocol

WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 720
CENTER_X = WINDOW_WIDTH // 2
CENTER_Y = WINDOW_HEIGHT // 2
FIXED_DT = 1.0 / 60.0

HFOV_DEG = 103.0
FOCAL_PX = (WINDOW_WIDTH * 0.5) / math.tan(math.radians(HFOV_DEG * 0.5))
PITCH_LIMIT_DEG = 60.0
EYE_POS: tuple[float, float, float] = (0.0, 1.56, 0.0)

DUMMY_TOTAL_HEIGHT = 1.80
HEAD_DIAMETER = 0.24
HEAD_RADIUS = HEAD_DIAMETER * 0.5
HEAD_CENTER_Y = DUMMY_TOTAL_HEIGHT - HEAD_RADIUS  # 1.68 m
BODY_HEIGHT = DUMMY_TOTAL_HEIGHT - HEAD_DIAMETER  # 1.56 m
BODY_WIDTH = 0.50
BODY_DEPTH = 0.28
BODY_HITS_REQUIRED = 3

SPAWN_ANGLE_LIMIT_DEG = 45.0
SPAWN_DIST_MIN = 8.0
SPAWN_DIST_MAX = 30.0
RESPAWN_DELAY_S = 0.5
FIRE_COOLDOWN_S = 0.15
MOVE_SPEED_MIN = 1.5
MOVE_SPEED_MAX = 3.0
DEFAULT_SENS_DEG_PER_PX = 0.05
DEFAULT_TARGET_COUNT = 30
MAX_BOT_STEP_DEG = 6.0


class SpeedPreset(str, Enum):
    """Target lifetime presets."""

    SLOW = "slow"
    MEDIUM = "medium"
    FAST = "fast"


SPEED_DURATION_S: dict[SpeedPreset, float] = {
    SpeedPreset.SLOW: 3.0,
    SpeedPreset.MEDIUM: 1.5,
    SpeedPreset.FAST: 0.8,
}

SPEED_LABELS_ZH: dict[SpeedPreset, str] = {
    SpeedPreset.SLOW: "慢速（3.0s）",
    SpeedPreset.MEDIUM: "中速（1.5s）",
    SpeedPreset.FAST: "快速（0.8s）",
}

Vec3 = tuple[float, float, float]


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _normalize(v: Vec3) -> Vec3:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length <= 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def camera_basis(yaw_deg: float, pitch_deg: float) -> tuple[Vec3, Vec3, Vec3]:
    """Return orthonormal ``(forward, right, up)`` vectors in world space.

    World convention: +X right, +Y up, +Z forward (yaw=0, pitch=0).
    Positive yaw rotates right (clockwise viewed from above); positive pitch looks up.
    """
    yaw = math.radians(yaw_deg)
    pitch = math.radians(pitch_deg)
    sy, cy = math.sin(yaw), math.cos(yaw)
    sp, cp = math.sin(pitch), math.cos(pitch)
    fwd: Vec3 = (sy * cp, sp, cy * cp)
    right: Vec3 = (cy, 0.0, -sy)
    up: Vec3 = (-sy * sp, cp, -cy * sp)
    return fwd, right, up


def project_point(
    point: Vec3,
    yaw_deg: float,
    pitch_deg: float,
    *,
    width: int = WINDOW_WIDTH,
    height: int = WINDOW_HEIGHT,
) -> tuple[float, float, float] | None:
    """Project a 3D world point to ``(screen_x, screen_y, depth_z)`` or ``None`` if behind camera."""
    fwd, right, up = camera_basis(yaw_deg, pitch_deg)
    v = _sub(point, EYE_POS)
    cz = _dot(v, fwd)
    if cz <= 0.05:
        return None
    cx = _dot(v, right)
    cy = _dot(v, up)
    sx = width * 0.5 + (cx / cz) * FOCAL_PX
    sy = height * 0.5 - (cy / cz) * FOCAL_PX
    return (sx, sy, cz)


def unproject_screen(
    sx: float,
    sy: float,
    yaw_deg: float,
    pitch_deg: float,
    *,
    width: int = WINDOW_WIDTH,
    height: int = WINDOW_HEIGHT,
) -> Vec3:
    """Return a unit world-space ray direction through screen pixel ``(sx, sy)``."""
    fwd, right, up = camera_basis(yaw_deg, pitch_deg)
    dx = (sx - width * 0.5) / FOCAL_PX
    dy = (height * 0.5 - sy) / FOCAL_PX
    wx = right[0] * dx + up[0] * dy + fwd[0]
    wy = right[1] * dx + up[1] * dy + fwd[1]
    wz = right[2] * dx + up[2] * dy + fwd[2]
    return _normalize((wx, wy, wz))


def ray_hits_sphere(origin: Vec3, direction: Vec3, center: Vec3, radius: float) -> bool:
    """Return True if ray ``origin + t * direction`` (t > 0) intersects the sphere."""
    oc = _sub(origin, center)
    b = _dot(oc, direction)
    c = _dot(oc, oc) - radius * radius
    disc = b * b - c
    if disc < 0.0:
        return False
    sq = math.sqrt(disc)
    return (-b - sq) > 0.0 or (-b + sq) > 0.0


def _dummy_basis(tx: float, tz: float) -> tuple[Vec3, Vec3, Vec3]:
    """Local basis ``(tangent_right, up, radial_out)`` for a dummy facing the origin."""
    dist = math.hypot(tx, tz)
    if dist <= 1e-9:
        rad: Vec3 = (0.0, 0.0, 1.0)
    else:
        rad = (tx / dist, 0.0, tz / dist)
    tan: Vec3 = (rad[2], 0.0, -rad[0])
    up: Vec3 = (0.0, 1.0, 0.0)
    return tan, up, rad


def ray_hits_oriented_box(
    origin: Vec3,
    direction: Vec3,
    center: Vec3,
    axes: tuple[Vec3, Vec3, Vec3],
    half_extents: Vec3,
) -> bool:
    """Slab-method ray vs oriented bounding box intersection (t > 0)."""
    diff = _sub(origin, center)
    t_min = 0.0
    t_max = float("inf")
    for axis, half in zip(axes, half_extents):
        o = _dot(diff, axis)
        d = _dot(direction, axis)
        if abs(d) < 1e-9:
            if o < -half or o > half:
                return False
            continue
        t1 = (-half - o) / d
        t2 = (half - o) / d
        if t1 > t2:
            t1, t2 = t2, t1
        t_min = max(t_min, t1)
        t_max = min(t_max, t2)
        if t_min > t_max:
            return False
    return t_max > 0.0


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


def compute_layout(phase: str) -> dict[str, Rect]:
    """Return clickable UI button regions for the current phase."""
    if phase == "start":
        return {"btn_start": Rect(520, 410, 240, 68)}
    if phase == "paused":
        return {
            "btn_resume": Rect(520, 340, 240, 62),
            "btn_quit": Rect(520, 424, 240, 62),
        }
    if phase == "ended":
        return {"btn_replay": Rect(520, 470, 240, 68)}
    return {}


@dataclass(frozen=True)
class RangeConfig:
    """Configuration for one 3D dummy range session."""

    count: int = DEFAULT_TARGET_COUNT
    speed: SpeedPreset = SpeedPreset.MEDIUM
    move: bool = False
    sens: float = DEFAULT_SENS_DEG_PER_PX
    seed: int = 42

    def __post_init__(self) -> None:
        if not isinstance(self.speed, SpeedPreset):
            object.__setattr__(self, "speed", SpeedPreset(self.speed))
        if self.count < 1:
            raise ValueError(f"count must be >= 1, got {self.count}")
        if self.sens <= 0:
            raise ValueError(f"sens must be positive, got {self.sens}")


@dataclass
class DummyTarget:
    """One active 3D target dummy standing on the ground plane y = 0."""

    index: int
    angle_deg: float
    distance: float
    move_dir: float  # -1.0 or +1.0
    move_speed: float
    next_turn_time_s: float
    age_s: float = 0.0
    body_hits: int = 0

    def world_xz(self) -> tuple[float, float]:
        rad = math.radians(self.angle_deg)
        return (math.sin(rad) * self.distance, math.cos(rad) * self.distance)

    def head_center(self) -> Vec3:
        x, z = self.world_xz()
        return (x, HEAD_CENTER_Y, z)

    def body_center(self) -> Vec3:
        x, z = self.world_xz()
        return (x, BODY_HEIGHT * 0.5, z)

    def body_corners(self) -> list[Vec3]:
        tx, tz = self.world_xz()
        tan, up, rad = _dummy_basis(tx, tz)
        cx, cy, cz = self.body_center()
        hx, hy, hz = BODY_WIDTH * 0.5, BODY_HEIGHT * 0.5, BODY_DEPTH * 0.5
        corners: list[Vec3] = []
        for sx in (-hx, hx):
            for sy in (-hy, hy):
                for sz in (-hz, hz):
                    corners.append(
                        (
                            cx + tan[0] * sx + up[0] * sy + rad[0] * sz,
                            cy + tan[1] * sx + up[1] * sy + rad[1] * sz,
                            cz + tan[2] * sx + up[2] * sy + rad[2] * sz,
                        )
                    )
        return corners


class PointerLockAdapter(Protocol):
    """Minimal UI interface for hiding/showing the cursor and warping to center."""

    def set_cursor_hidden(self, hidden: bool) -> None: ...

    def warp_to_center(self, cx: int, cy: int) -> None: ...


class PointerLockController:
    """Pure state controller for safe FPS pointer locking.

    Ensures:
    - Warping back to center is NEVER counted as player mouse movement.
    - Losing window focus, pausing, or ending the match immediately unlocks and
      shows the cursor.
    """

    def __init__(
        self,
        adapter: PointerLockAdapter,
        *,
        center_x: int = CENTER_X,
        center_y: int = CENTER_Y,
        free: bool = False,
    ) -> None:
        self.free = free  # never warps: the view follows the cursor from where the match began
        self.last: tuple[float, float] | None = None
        self.adapter = adapter
        self.center_x = center_x
        self.center_y = center_y
        self.focused = True
        self.locked = False
        self.expecting_warp = False

    def engage(self, at: tuple[float, float] | None = None) -> bool:
        """Lock and hide cursor if window currently has focus. ``at``: where the cursor is (free mode)."""
        if not self.focused:
            self.release()
            return False
        if self.free:
            self.locked, self.last = True, at
            return True
        if not self.locked:
            self.locked = True
            self.adapter.set_cursor_hidden(True)
        self.expecting_warp = True
        self.adapter.warp_to_center(self.center_x, self.center_y)
        return True

    def release(self) -> None:
        """Unlock and restore visible cursor immediately."""
        was_locked = self.locked
        self.locked = False
        self.expecting_warp = False
        if was_locked and not self.free:
            self.adapter.set_cursor_hidden(False)

    def on_focus_in(self) -> None:
        self.focused = True

    def on_focus_out(self) -> None:
        """Immediately release lock whenever window loses focus."""
        self.focused = False
        self.release()

    def on_motion(self, x: float, y: float) -> tuple[float, float]:
        """Return ``(dx, dy)`` player delta pixels; ignores synthetic warp events."""
        if not self.locked or not self.focused:
            return (0.0, 0.0)
        if self.free:
            before, self.last = self.last or (x, y), (x, y)
            return (x - before[0], y - before[1])
        if self.expecting_warp and abs(x - self.center_x) <= 1.0 and abs(y - self.center_y) <= 1.0:
            self.expecting_warp = False
            return (0.0, 0.0)
        dx = x - self.center_x
        dy = y - self.center_y
        if dx == 0.0 and dy == 0.0:
            return (0.0, 0.0)
        self.expecting_warp = True
        self.adapter.warp_to_center(self.center_x, self.center_y)
        return (dx, dy)


class RangeGame:
    """Deterministic fixed-timestep 3D dummy target range."""

    def __init__(self, config: RangeConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self.lifetime_s = SPEED_DURATION_S[config.speed]
        self.phase = "start"  # "start" | "playing" | "paused" | "ended"
        self.yaw_deg = 0.0
        self.pitch_deg = 0.0
        self.elapsed_s = 0.0
        self.step_index = 0
        self.cooldown_s = 0.0
        self.respawn_timer_s = 0.0
        self.spawned_count = 0
        self.target: DummyTarget | None = None
        self.knockdowns = 0
        self.headshot_knockdowns = 0
        self.timeouts = 0
        self.shots_fired = 0
        self.shots_hit = 0
        self.ttk_list: list[float] = []
        self.last_fired = False
        self.last_hit: str | None = None
        self.last_hit_flash_s = 0.0

    def start(self) -> None:
        """Reset and start a session deterministically using ``config.seed``."""
        self._rng = random.Random(self.config.seed)
        self.phase = "playing"
        self.yaw_deg = 0.0
        self.pitch_deg = 0.0
        self.elapsed_s = 0.0
        self.step_index = 0
        self.cooldown_s = 0.0
        self.respawn_timer_s = 0.0
        self.spawned_count = 0
        self.target = None
        self.knockdowns = 0
        self.headshot_knockdowns = 0
        self.timeouts = 0
        self.shots_fired = 0
        self.shots_hit = 0
        self.ttk_list = []
        self.last_fired = False
        self.last_hit = None
        self.last_hit_flash_s = 0.0
        self._spawn_next_target()

    def restart(self) -> None:
        """Start a new match using ``seed + 1``."""
        self.config = RangeConfig(
            count=self.config.count,
            speed=self.config.speed,
            move=self.config.move,
            sens=self.config.sens,
            seed=self.config.seed + 1,
        )
        self.start()

    def pause(self) -> None:
        if self.phase == "playing":
            self.phase = "paused"

    def resume(self) -> None:
        if self.phase == "paused":
            self.phase = "playing"

    def _spawn_next_target(self) -> None:
        if self.spawned_count >= self.config.count:
            self.phase = "ended"
            self.target = None
            return
        self.spawned_count += 1
        angle = self._rng.uniform(-SPAWN_ANGLE_LIMIT_DEG, SPAWN_ANGLE_LIMIT_DEG)
        dist = self._rng.uniform(SPAWN_DIST_MIN, SPAWN_DIST_MAX)
        move_dir = -1.0 if self._rng.random() < 0.5 else 1.0
        move_speed = self._rng.uniform(MOVE_SPEED_MIN, MOVE_SPEED_MAX) if self.config.move else 0.0
        next_turn = self.elapsed_s + self._rng.uniform(0.35, 1.0)
        self.target = DummyTarget(
            index=self.spawned_count,
            angle_deg=angle,
            distance=dist,
            move_dir=move_dir,
            move_speed=move_speed,
            next_turn_time_s=next_turn,
        )

    def apply_mouse_delta(self, dx: float, dy: float) -> None:
        """Rotate view by mouse delta pixels using ``config.sens``."""
        self.apply_angle_delta(dx * self.config.sens, -dy * self.config.sens)

    def apply_angle_delta(self, dyaw_deg: float, dpitch_deg: float) -> None:
        """Rotate view directly in degrees, clamping pitch to [-60, +60]."""
        self.yaw_deg += dyaw_deg
        # Keep yaw normalized to [-180, 180]
        self.yaw_deg = ((self.yaw_deg + 180.0) % 360.0) - 180.0
        self.pitch_deg = max(-PITCH_LIMIT_DEG, min(PITCH_LIMIT_DEG, self.pitch_deg + dpitch_deg))

    def _check_hit(self) -> str | None:
        """Test center crosshair 3D ray against active dummy; head takes priority."""
        if self.target is None:
            return None
        direction = unproject_screen(CENTER_X, CENTER_Y, self.yaw_deg, self.pitch_deg)
        # Head priority
        if ray_hits_sphere(EYE_POS, direction, self.target.head_center(), HEAD_RADIUS):
            return "head"
        tx, tz = self.target.world_xz()
        axes = _dummy_basis(tx, tz)
        half = (BODY_WIDTH * 0.5, BODY_HEIGHT * 0.5, BODY_DEPTH * 0.5)
        if ray_hits_oriented_box(EYE_POS, direction, self.target.body_center(), axes, half):
            return "body"
        return None

    def step(self, *, fire: bool = False, dyaw_deg: float = 0.0, dpitch_deg: float = 0.0) -> None:
        """Advance simulation by one fixed step (1/60 s)."""
        self.last_fired = False
        self.last_hit = None
        if self.phase != "playing":
            return

        if dyaw_deg != 0.0 or dpitch_deg != 0.0:
            self.apply_angle_delta(dyaw_deg, dpitch_deg)

        self.step_index += 1
        self.elapsed_s = self.step_index * FIXED_DT
        self.cooldown_s = max(0.0, self.cooldown_s - FIXED_DT)
        self.last_hit_flash_s = max(0.0, self.last_hit_flash_s - FIXED_DT)

        if self.target is not None:
            self.target.age_s += FIXED_DT
            if self.config.move and self.target.move_speed > 0.0:
                if self.elapsed_s >= self.target.next_turn_time_s:
                    self.target.move_dir *= -1.0
                    self.target.move_speed = self._rng.uniform(MOVE_SPEED_MIN, MOVE_SPEED_MAX)
                    self.target.next_turn_time_s = self.elapsed_s + self._rng.uniform(0.35, 1.0)
                ang_speed_deg = math.degrees(self.target.move_speed / max(1.0, self.target.distance))
                next_ang = self.target.angle_deg + self.target.move_dir * ang_speed_deg * FIXED_DT
                if next_ang > SPAWN_ANGLE_LIMIT_DEG:
                    next_ang = SPAWN_ANGLE_LIMIT_DEG
                    self.target.move_dir = -1.0
                elif next_ang < -SPAWN_ANGLE_LIMIT_DEG:
                    next_ang = -SPAWN_ANGLE_LIMIT_DEG
                    self.target.move_dir = 1.0
                self.target.angle_deg = next_ang

        # Process shot (with cooldown)
        if fire and self.cooldown_s <= 1e-9:
            self.cooldown_s = FIRE_COOLDOWN_S
            self.last_fired = True
            self.shots_fired += 1
            hit = self._check_hit()
            self.last_hit = hit
            if hit is not None and self.target is not None:
                self.shots_hit += 1
                self.last_hit_flash_s = 0.14
                if hit == "head":
                    self.knockdowns += 1
                    self.headshot_knockdowns += 1
                    self.ttk_list.append(self.target.age_s)
                    self.target = None
                    self.respawn_timer_s = RESPAWN_DELAY_S
                else:
                    self.target.body_hits += 1
                    if self.target.body_hits >= BODY_HITS_REQUIRED:
                        self.knockdowns += 1
                        self.ttk_list.append(self.target.age_s)
                        self.target = None
                        self.respawn_timer_s = RESPAWN_DELAY_S

        # Check target timeout
        if self.target is not None and self.target.age_s >= self.lifetime_s:
            self.timeouts += 1
            self.target = None
            self.respawn_timer_s = RESPAWN_DELAY_S

        # Handle respawn delay
        if self.target is None and self.phase == "playing":
            self.respawn_timer_s -= FIXED_DT
            if self.respawn_timer_s <= 1e-9:
                self._spawn_next_target()

    def projected_target(
        self,
        *,
        origin_x: int = 0,
        origin_y: int = 0,
    ) -> tuple[bool, list[float] | None, float | None, list[float] | None]:
        """Return ``(visible, head_center, head_radius_px, body_bbox)`` in screen pixels."""
        if self.target is None:
            return (False, None, None, None)

        head_proj = project_point(self.target.head_center(), self.yaw_deg, self.pitch_deg)
        head_center: list[float] | None = None
        head_radius_px: float | None = None
        if head_proj is not None:
            hx, hy, hz = head_proj
            r_px = (HEAD_RADIUS / hz) * FOCAL_PX
            if -r_px <= hx <= WINDOW_WIDTH + r_px and -r_px <= hy <= WINDOW_HEIGHT + r_px:
                head_center = [round(origin_x + hx, 2), round(origin_y + hy, 2)]
                head_radius_px = round(r_px, 2)

        xs: list[float] = []
        ys: list[float] = []
        for corner in self.target.body_corners():
            p = project_point(corner, self.yaw_deg, self.pitch_deg)
            if p is not None:
                xs.append(p[0])
                ys.append(p[1])
        body_bbox: list[float] | None = None
        if xs and ys:
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            if x1 >= 0.0 and x0 <= WINDOW_WIDTH and y1 >= 0.0 and y0 <= WINDOW_HEIGHT:
                body_bbox = [
                    round(origin_x + max(0.0, x0), 2),
                    round(origin_y + max(0.0, y0), 2),
                    round(origin_x + min(float(WINDOW_WIDTH), x1), 2),
                    round(origin_y + min(float(WINDOW_HEIGHT), y1), 2),
                ]

        vis = head_center is not None or body_bbox is not None
        return (vis, head_center, head_radius_px, body_bbox)

    def visible_state(self, *, origin_x: int = 0, origin_y: int = 0) -> dict[str, Any]:
        """Build pure dict of everything visible on screen (no 3D position or turn schedule)."""
        vis, head_center, head_r, body_bbox = self.projected_target(origin_x=origin_x, origin_y=origin_y)
        remain = max(0.0, self.lifetime_s - self.target.age_s) if self.target is not None else 0.0
        layout = compute_layout(self.phase)
        return {
            "phase": self.phase,
            "yaw_deg": round(self.yaw_deg, 4),
            "pitch_deg": round(self.pitch_deg, 4),
            "target_present": self.target is not None,
            "target_visible": vis,
            "head_center": head_center,
            "head_radius_px": head_r,
            "body_bbox": body_bbox,
            "fired": self.last_fired,
            "hit": self.last_hit,
            "target_index": self.spawned_count,
            "target_total": self.config.count,
            "knockdowns": self.knockdowns,
            "time_remaining_s": round(remain, 4),
            "clickable": {k: r.to_dict(origin_x, origin_y) for k, r in layout.items()},
        }

    def hidden_state(self) -> dict[str, Any]:
        """Return hidden 3D position and motion schedule of the active dummy."""
        if self.target is None:
            return {"target_pos": None, "move_dir": None, "move_speed": None, "next_turn_time_s": None}
        tx, tz = self.target.world_xz()
        return {
            "target_pos": [round(tx, 4), round(HEAD_CENTER_Y, 4), round(tz, 4)],
            "distance": round(self.target.distance, 4),
            "angle_deg": round(self.target.angle_deg, 4),
            "move_dir": self.target.move_dir,
            "move_speed": round(self.target.move_speed, 4),
            "next_turn_time_s": round(self.target.next_turn_time_s, 4),
            "body_hits": self.target.body_hits,
        }

    def summary(self) -> dict[str, Any]:
        """Return end-of-session summary statistics."""
        knockdown_rate = self.knockdowns / self.config.count if self.config.count > 0 else 0.0
        headshot_rate = self.headshot_knockdowns / self.knockdowns if self.knockdowns > 0 else 0.0
        accuracy = self.shots_hit / self.shots_fired if self.shots_fired > 0 else 0.0
        avg_ttk = sum(self.ttk_list) / len(self.ttk_list) if self.ttk_list else 0.0
        return {
            "seed": self.config.seed,
            "speed": self.config.speed.value,
            "move": self.config.move,
            "count": self.config.count,
            "knockdowns": self.knockdowns,
            "headshot_knockdowns": self.headshot_knockdowns,
            "timeouts": self.timeouts,
            "shots_fired": self.shots_fired,
            "shots_hit": self.shots_hit,
            "knockdown_rate": round(knockdown_rate, 4),
            "headshot_rate": round(headshot_rate, 4),
            "accuracy": round(accuracy, 4),
            "avg_ttk_s": round(avg_ttk, 4),
        }


class SimplePlayer:
    """Seat-isolated aim bot reading only ``visible`` dicts, max 6 deg per step."""

    def __init__(self, max_step_deg: float = MAX_BOT_STEP_DEG) -> None:
        self.max_step_deg = max_step_deg
        self._scan_dir = 1.0

    def choose(self, view: dict[str, Any]) -> tuple[float, float, bool]:
        """Return ``(dyaw_deg, dpitch_deg, fire)`` using only screen-space info in ``view``."""
        assert isinstance(view, dict), "SimplePlayer must only receive a visible-state dict"
        head = view.get("head_center")
        if head is None:
            if not view.get("target_present", False):
                # Re-center pitch/yaw smoothly while waiting for the next target.
                dyaw = max(-self.max_step_deg, min(self.max_step_deg, -float(view.get("yaw_deg", 0.0))))
                dpitch = max(-self.max_step_deg, min(self.max_step_deg, -float(view.get("pitch_deg", 0.0))))
                return (dyaw, dpitch, False)
            # Target is active but off-screen: sweep horizontally across the +/-45 deg range.
            yaw = float(view.get("yaw_deg", 0.0))
            if yaw > 35.0:
                self._scan_dir = -1.0
            elif yaw < -35.0:
                self._scan_dir = 1.0
            dpitch = max(-self.max_step_deg, min(self.max_step_deg, -float(view.get("pitch_deg", 0.0))))
            return (self._scan_dir * self.max_step_deg, dpitch, False)
        hx, hy = float(head[0]), float(head[1])
        r_px = float(view.get("head_radius_px") or 4.0)
        ex = hx - CENTER_X
        ey = hy - CENTER_Y
        pitch_rad = math.radians(float(view.get("pitch_deg", 0.0)))
        cos_p = max(0.35, math.cos(pitch_rad))
        dyaw = math.degrees(math.atan2(ex, FOCAL_PX)) / cos_p
        dpitch = math.degrees(math.atan2(-ey, FOCAL_PX))
        dyaw = max(-self.max_step_deg, min(self.max_step_deg, dyaw))
        dpitch = max(-self.max_step_deg, min(self.max_step_deg, dpitch))
        fire = math.hypot(ex, ey) <= max(2.0, r_px * 0.85)
        return (dyaw, dpitch, fire)


def run_headless_session(config: RangeConfig, player: SimplePlayer | None = None) -> dict[str, Any]:
    """Run one complete 3D range session without UI using SimplePlayer."""
    bot = player if player is not None else SimplePlayer()
    game = RangeGame(config)
    game.start()
    steps = 0
    max_steps = int(config.count * (SPEED_DURATION_S[config.speed] + RESPAWN_DELAY_S + 1.0) / FIXED_DT) + 120
    while game.phase == "playing":
        steps += 1
        if steps > max_steps:
            raise RuntimeError("Range session did not terminate in expected steps")
        dyaw, dpitch, fire = bot.choose(game.visible_state())
        game.step(fire=fire, dyaw_deg=dyaw, dpitch_deg=dpitch)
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
