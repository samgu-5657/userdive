"""Fast reflexes for shooting ranges seen through the eyes of the player: finds the head of a target in the picture, turns
there with the mouse, shoots once the crosshair is on it. No language model: a look, a turn and a shot take a fraction of a second.

How far the view turns per step of the mouse is not known beforehand and not written down anywhere: it is measured from the
player's own first turns. For offline practice only: games with other people or anti-cheat programs are refused (games.window.ONLINE).
"""
from __future__ import annotations

import math
import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

SMALLEST = 3                                 # points of the head's colour; fewer are noise
WAIT_S = 0.045                               # until a turn or a new target shows in the picture
LAG_S = 0.035                                # a picture is that old, and a shot that late, together
SLOWEST = 14                                 # points of the picture per second; below that it is noise
STEP = 560                                   # the farthest single movement of the mouse, so that it stays inside the window


@dataclass(frozen=True)
class Head:
    x: float                                 # from the crosshair, to the right
    y: float                                 # from the crosshair, down
    r: float


def find_head(picture: np.ndarray, colour: tuple[int, int, int], edge: tuple[int, int, int] | None = None, near: int = 45) -> Head | None:
    """The largest spot of this colour. picture: height x width x RGB; the crosshair is in the middle.
    edge: the colour of its outline. Of a head far away little more than that is left: from 25 m on two to four points of the head itself."""
    def spot(p: np.ndarray) -> np.ndarray:
        p = p.astype(np.int16)
        mask = np.abs(p - np.array(colour, dtype=np.int16)).max(2) <= near
        if edge is not None and mask.any():                  # an outline alone is no head
            mask |= np.abs(p - np.array(edge, dtype=np.int16)).max(2) <= 12
        return mask
    mask, step = spot(picture[::2, ::2]), 2
    if int(mask.sum()) < 12:
        mask, step = spot(picture), 1
    ys, xs = np.nonzero(mask)
    if len(xs) < SMALLEST:
        return None
    x, y = float(np.median(xs)), float(np.median(ys))                          # one target at a time; the median shrugs off stray points
    close = (np.abs(xs - x) < 60) & (np.abs(ys - y) < 60)
    xs, ys = xs[close], ys[close]
    if len(xs) < SMALLEST:
        return None
    wide, high = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    h, w = picture.shape[:2]
    return Head((xs.min() + wide / 2) * step - w / 2, (ys.min() + high / 2) * step - h / 2, max(1.0, max(wide, high) * step / 2))


class Turn:
    """How many steps of the mouse a point beside the crosshair is away. Starts with a guess and measures itself."""

    def __init__(self, width: int, guess: float = 1.0):
        self.focal = width / 2 / math.tan(math.radians(50))  # of a common wide view; errors only matter at the edge and are corrected by the next look
        self.per_px, self.seen = guess, deque(maxlen=9)
        self._from: tuple[float, float] | None = None

    def flat(self, x: float) -> float:
        """The angle of a point, in points near the crosshair: a turn moves things at the edge faster than in the middle."""
        return self.focal * math.atan2(x, self.focal)

    def steps(self, x: float, y: float) -> tuple[int, int]:
        return round(self.flat(x) * self.per_px), round(self.flat(y) * self.per_px)

    def learn(self, moved: int, before: float, after: float) -> None:
        """The mouse went so far, the target from before to after. Only clear turns teach something."""
        shift = self.flat(before) - self.flat(after)
        if abs(moved) >= 12 and abs(shift) >= 8 and moved * shift > 0:
            self.seen.append(moved / shift)
            self.per_px = statistics.median(self.seen)


@dataclass
class Result:
    shots: int = 0
    turns: int = 0
    looks: int = 0
    why: str = ""
    seconds: float = 0.0
    aim_ms: list[float] = field(default_factory=list)        # from seeing a target to the shot


class AimPlayer:
    """look() -> picture of the inside of the window or None if the game is over or gone; turn(dx, dy) moves the mouse; shoot()."""

    def __init__(self, look: Callable[[], np.ndarray | None], turn: Callable[[int, int], bool], shoot: Callable[[], bool], colour: tuple[int, int, int], *,
                 edge: tuple[int, int, int] | None = None, close: Callable[[], np.ndarray | None] | None = None, width: int = 1280, over: Callable[[np.ndarray], bool] = lambda picture: False, lag: float = LAG_S,
                 sleep=time.sleep, clock=time.perf_counter):
        self.look, self.turn, self.shoot, self.colour, self.edge = look, turn, shoot, colour, edge
        self.over, self.sleep, self.clock = over, sleep, clock
        self.close = close                                   # looks only at the surroundings of the crosshair: much faster
        self.lag, self.moving, self.speeds = lag, False, deque(maxlen=4)       # moving: the targets do not stand still
        self.gain, self.turned = Turn(width), 0              # turned: steps to the right since the start

    def play(self, seconds: float) -> Result:
        out, start, first_seen, missing = Result(), self.clock(), None, 0
        last: tuple[int, int, Head] | None = None            # the turn just made and where the target was before it
        track: list[tuple[float, float]] = []                # (time, place in the picture) while the view stands still
        fired_at: Head | None = None
        beside = False                                       # the target should be near the crosshair now
        chased = 0                                           # small corrections in a row
        while self.clock() - start < seconds:
            taken, near = self.clock(), self.close is not None and beside
            picture, beside = self.close() if near else self.look(), False
            out.looks += 1
            if picture is None:
                out.why = "stopped"
                break
            if not near and self.over(picture):
                out.why = "over"
                break
            head = find_head(picture, self.colour, self.edge)
            if head is None and near:                        # not there any more: the whole picture again
                continue
            if head is None:
                last, first_seen, fired_at, chased, missing = None, None, None, 0, missing + 1
                track.clear()
                if missing > 14 and abs(self.turned) > 60:   # nothing in view: targets may stand on the other side of the middle
                    back = max(-STEP, min(STEP, -self.turned))
                    if not self._move(back, 0, out):
                        break
                    missing = 8
                self.sleep(0.008)
                continue
            missing, now, beside = 0, self.clock(), True     # whatever comes next: it will be near the crosshair
            first_seen = first_seen or now
            if last is not None:
                self.gain.learn(last[0], last[2].x, head.x)
                last = None
            if fired_at is not None:                         # still there after a shot that should have hit: it does not stand still
                self.moving, fired_at = True, None
            off = math.hypot(head.x, head.y)
            if max(1.0, 0.55 * head.r) < off <= 40 and chased >= 2:  # corrected twice and still beside it: it runs away
                self.moving, chased = True, 0
            if self.moving and off <= max(40.0, 6 * head.r):
                track.append((taken, self.gain.flat(head.x)))
                if len(track) < 3 or track[-1][0] - track[0][0] < 0.03:
                    self.sleep(0.004)
                    continue
                speed = float(np.polyfit([t for t, _ in track[-5:]], [p for _, p in track[-5:]], 1)[0])
                self.speeds.append(abs(speed))
                self.moving = max(self.speeds) > SLOWEST     # they stand still after all
                ahead = speed * self.gain.per_px * (self.clock() - taken + self.lag) if abs(speed) > SLOWEST else 0.0
                dx, dy = self.gain.steps(head.x, head.y)
                if (round(dx + ahead) or dy) and not self._move(round(dx + ahead), dy, out):
                    break
                track.clear()
            elif off > max(1.0, 0.55 * head.r):
                dx, dy = self.gain.steps(head.x, head.y)
                dx, dy = max(-STEP, min(STEP, dx)), max(-300, min(300, dy))
                if dx == dy == 0:
                    dx, dy = (int(math.copysign(1, head.x)), 0) if abs(head.x) > abs(head.y) else (0, int(math.copysign(1, head.y)))
                if not self._move(dx, dy, out):
                    break
                last, chased = (dx, dy, head), chased + 1 if off <= 40 else 0
                track.clear()
                self.sleep(WAIT_S)
                continue
            if not self.shoot():
                out.why = "stopped"
                break
            out.shots += 1
            out.aim_ms.append((now - first_seen) * 1000)
            fired_at = head
            beside = False
            self.sleep(0.12)                                 # the hit has to show before the next look
        out.why, out.seconds = out.why or "time is up", round(self.clock() - start, 2)
        return out

    def _move(self, dx: int, dy: int, out: Result) -> bool:
        if not self.turn(dx, dy):
            out.why = "stopped"
            return False
        self.turned += dx
        out.turns += 1
        return True
