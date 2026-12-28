"""Play the falling-coins game (practice/catcher) in real time from pictures alone: see, look ahead, hold a key.

See: colours give the basket, the coins and the stones. Two pictures give how fast each thing falls.
Look ahead: over the next two seconds every way of moving the basket is weighed at once (dynamic programming on time
x position): a coin met is worth 1, a stone touched costs far more. Only the first move is carried out, then it looks
again. The picture is a little old when a key takes effect, so everything is first moved forward by that delay.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

COLOURS = {"basket": (0x38, 0xBD, 0xF8), "coin": (0xFA, 0xCC, 0x15), "stone": (0x64, 0x74, 0x8B)}
PANEL = (0x1E, 0x29, 0x3B)               # bar at the top, and the box with the result at the end
BAR = 48                                 # height of that bar
SPEED = 480.0                            # of the basket, pixels per second
HALF, TOP, BOTTOM = 52.0, 58.0, 34.0     # basket: half its width; its upper and lower edge above the window's bottom
RADIUS = {"coin": 14.0, "stone": 16.0}
STEP_S, HORIZON = 0.05, 44               # 24 px per step, 2.2 s
STONE_COST = 8.0


@dataclass(frozen=True)
class Thing:
    kind: str                            # coin | stone
    x: float
    y: float
    vy: float | None = None              # pixels per second, once it was seen twice


@dataclass(frozen=True)
class Scene:
    basket: float | None                 # x of its middle
    things: tuple[Thing, ...]
    finished: bool
    size: tuple[int, int]


def _blobs(mask: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Boxes (left, top, right, bottom) of connected marks in a small mask."""
    ys, xs = np.nonzero(mask)
    todo, out = set(zip(ys.tolist(), xs.tolist())), []
    while todo:
        stack = [todo.pop()]
        top = bottom = stack[0][0]
        left = right = stack[0][1]
        while stack:
            y, x = stack.pop()
            top, bottom, left, right = min(top, y), max(bottom, y), min(left, x), max(right, x)
            for near in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if near in todo:
                    todo.remove(near)
                    stack.append(near)
        out.append((left, top, right + 1, bottom + 1))
    return out


def see(picture: np.ndarray) -> Scene:
    """picture: the inside of the game window, height x width x RGB."""
    h, w = picture.shape[:2]
    k = 4                                # every 4th pixel is plenty: the smallest thing is 28 px wide
    small = picture[::k, ::k].astype(np.int16)

    def near(colour, tolerance=26):
        return (np.abs(small - np.array(colour, dtype=np.int16)) <= tolerance).all(axis=2)
    middle = near(PANEL, 8)[(h // 2 - 100) // k:(h // 2 + 100) // k, (w // 2 - 200) // k:(w // 2 + 200) // k]
    if middle.mean() > 0.6:
        return Scene(None, (), True, (w, h))
    boxes = [b for b in _blobs(near(COLOURS["basket"])) if b[2] - b[0] > 18]
    basket = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) * k / 2 if boxes else None
    things = []
    for kind in ("coin", "stone"):
        size = 2 * RADIUS[kind]
        mask = near(COLOURS[kind])
        mask[:BAR // k + 1] = False
        for left, top, right, bottom in _blobs(mask):
            if (right - left) * (bottom - top) < 6:
                continue                 # an edge, or a scrap of text
            y = bottom * k - size / 2 if top * k <= BAR + 2 * k else (top + bottom) * k / 2     # still half behind the bar
            parts = max(1, round((right - left) * k / size))                                     # two that touch
            for i in range(parts):
                things.append(Thing(kind, (left + (right - left) * (i + 0.5) / parts) * k, y))
    return Scene(basket, tuple(things), False, (w, h))


class Tracker:
    """Gives every thing its falling speed by finding it again in the next picture: same kind, same column, lower."""

    def __init__(self):
        self.last: list[tuple[Thing, float, float]] = []          # thing, first seen at (y, t)
        self.t = 0.0

    def update(self, scene: Scene, t: float) -> list[Thing]:
        new, left = [], list(self.last)
        for th in sorted(scene.things, key=lambda q: -q.y):
            best = None
            for old in left:
                o, y0, t0 = old
                if o.kind == th.kind and abs(o.x - th.x) <= 8 and -4 <= th.y - o.y <= 700 * max(t - self.t, 0.02) + 8:
                    if best is None or abs(o.x - th.x) < abs(best[0].x - th.x):
                        best = old
            if best is None:
                new.append((th, th.y, t))
                continue
            left.remove(best)
            _, y0, t0 = best
            vy = (th.y - y0) / (t - t0) if t - t0 >= 0.03 else best[0].vy
            new.append((Thing(th.kind, th.x, th.y, vy), y0, t0))
        self.last, self.t = new, t
        return [n[0] for n in new]


def plan(basket: float, things: list[Thing], size: tuple[int, int], delay_s: float, moving: int, usual_speed: float = 300.0) -> int:
    """-1 left, 0 stay, 1 right: the first move of the best way through the next seconds. basket: where it will be
    when the next key takes effect. moving: the key held now."""
    w, h = size
    move = SPEED * STEP_S
    start = min(max(basket, HALF), w - HALF)
    # positions the basket can be at, aligned so that it stands exactly on one of them now
    lowest = start - np.floor((start - HALF) / move) * move
    spots = np.arange(lowest, w - HALF + 0.01, move)
    gain = np.zeros((HORIZON + 1, len(spots)))
    upper, lower = h - TOP, h - BOTTOM
    for th in things:
        vy = min(max(th.vy or usual_speed, 60.0), 900.0)
        r = RADIUS[th.kind]
        y = th.y + vy * delay_s
        enter, leave = (upper - r - y) / vy, (lower + r - y) / vy
        if leave < 0 or enter > HORIZON * STEP_S:
            continue
        reach = np.abs(spots - th.x)
        if th.kind == "stone":
            cost = np.where(reach < HALF + r + 5, STONE_COST, np.where(reach < HALF + r + 16, 0.4, 0.0))
            for i in range(max(0, int(enter / STEP_S)), min(HORIZON, int(leave / STEP_S) + 1) + 1):
                gain[i] -= cost
        elif enter > -0.02:
            i = min(HORIZON, max(0, round(enter / STEP_S)))
            # rather with the middle than with the rim: every measurement is a few pixels off
            catch = np.interp(reach, [0.0, 25.0, HALF - 8, HALF + 6], [1.0, 0.99, 0.85, 0.0])
            gain[i] += catch * (1.0 - 0.1 * i / HORIZON)                                      # sooner is surer
    best = gain[HORIZON].copy()
    for i in range(HORIZON - 1, 0, -1):
        left = np.concatenate(([-np.inf], best[:-1]))
        right = np.concatenate((best[1:], [-np.inf]))
        best = gain[i] + np.maximum(best, np.maximum(left, right) - 0.002 - 0.004 * i / HORIZON)     # rather move early
    at = int(round((start - lowest) / move))
    options = {0: best[at], -1: best[at - 1] - 0.002 if at > 0 else -np.inf, 1: best[at + 1] - 0.002 if at + 1 < len(spots) else -np.inf}
    if moving and options[moving] >= max(options.values()) - 1e-9:
        return moving
    choice = max(options, key=options.get)
    if options[choice] == options[0] and options[0] > -0.01 and not things:                  # nothing to do: be central
        return 0 if abs(start - w / 2) < move else (1 if start < w / 2 else -1)
    return choice


@dataclass
class Played:
    outcome: str                         # finished | stopped
    why: str = ""
    seconds: float = 0.0
    looks: int = 0
    key_changes: int = 0
    gaps_ms: list[float] = field(default_factory=list, repr=False)       # time between two looks
    act_ms: list[float] = field(default_factory=list, repr=False)        # from taking the picture to the key


def coming_way(keys: list[tuple[float, int]], t: float, lag_s: float) -> float:
    """How far the basket in a picture taken at t still moves because of keys that were pressed before t.

    keys: (time, way) of every change, oldest first."""
    far, until = 0.0, t
    for when, way in reversed(keys):
        since = max(when, t - lag_s)
        far += way * max(0.0, until - since)
        until = since
        if when <= t - lag_s:
            break
    return far * SPEED


class Player:
    def __init__(self, look: Callable[[], np.ndarray | None], hold: Callable[[int], str | None], *,
                 clock: Callable[[], float] = time.perf_counter, lag_s: float = 0.010, limit_s: float = 180.0):
        """lag_s: age of a picture plus the time a key needs to take effect (5-11 ms
        were measured in the real window); the time to look and think is measured.
        look() gives the inside of the window or None. hold(-1 | 0 | 1) holds left, nothing or right and returns a
        problem or None."""
        self.look, self.hold, self.clock, self.lag_s, self.limit_s = look, hold, clock, lag_s, limit_s

    def play(self) -> Played:
        r, tracker, moving, unseen = Played("stopped"), Tracker(), 0, 0
        keys: list[tuple[float, int]] = []
        t0 = last = self.clock()

        def end(outcome: str, why: str = "") -> Played:
            self.hold(0)
            r.outcome, r.why, r.seconds = outcome, why, round(self.clock() - t0, 2)
            return r
        while self.clock() - t0 < self.limit_s:
            t = self.clock()
            picture = self.look()
            if picture is None:
                return end("stopped", "看不到游戏窗口")
            scene = see(picture)
            if scene.finished:
                return end("finished")
            r.looks += 1
            r.gaps_ms.append((t - last) * 1000)
            last = t
            if scene.basket is None:
                unseen += 1
                if unseen > 30:
                    return end("stopped", "找不到篮子")
                continue
            unseen = 0
            things = tracker.update(scene, t)
            thinking = self.clock() - t      # meanwhile the key held now stays down
            soon = scene.basket + coming_way(keys, t, self.lag_s) + moving * SPEED * thinking
            want = plan(soon, things, scene.size, self.lag_s + thinking, moving)
            if want != moving:
                problem = self.hold(want)
                if problem:
                    return end("stopped", problem)
                moving = want
                keys = [*keys[-20:], (self.clock(), want)]
                r.key_changes += 1
            r.act_ms.append((self.clock() - t) * 1000)
        return end("stopped", "超过时间上限")
