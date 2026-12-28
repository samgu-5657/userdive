"""The real-time player on drawn frames of the real rules. Time is simulated: no window, no keys."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from games.catcher_player import Player, Thing, plan, see
from practice.catcher.core import FIXED_DT, HUD_HEIGHT, CatcherConfig, CatcherGame, Difficulty


def frame(g: CatcherGame) -> np.ndarray:
    """Drawn like practice/catcher/app.py draws it."""
    w, h = g.config.width, g.config.height
    im = Image.new("RGB", (w, h), "#0f172a")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, w, HUD_HEIGHT), fill="#1e293b")
    for i in g.items:
        box = (i.x - i.radius, i.y - i.radius, i.x + i.radius, i.y + i.radius)
        if i.kind == "coin":
            d.ellipse(box, fill="#facc15", outline="#fef08a", width=2)
        else:
            d.rectangle(box, fill="#64748b", outline="#cbd5e1", width=2)
    d.rectangle((g.basket_x - 52, g.basket_y - 12, g.basket_x + 52, g.basket_y + 12), fill="#38bdf8", outline="#e0f2fe", width=2)
    if g.finished:
        d.rectangle((w / 2 - 220, h / 2 - 110, w / 2 + 220, h / 2 + 110), fill="#1e293b", outline="#475569", width=2)
    return np.asarray(im)


class World:
    """Time only passes while the player looks: `every` steps of 1/60 s per look; keys act `late` steps later."""

    def __init__(self, difficulty, seed, every=2, late=2, duration=30.0):
        self.g = CatcherGame(CatcherConfig(difficulty=difficulty, seed=seed, duration_s=duration))
        self.every, self.late, self.keys, self.t = every, late, [set()] * late, 0.0
        self.now: set = set()

    def look(self):
        picture = frame(self.g)          # what is seen is as old as the steps that follow
        for _ in range(self.every):
            self.keys.append(self.now)
            self.g.step(self.keys.pop(0))
            self.t += FIXED_DT
        return picture

    def hold(self, way):
        self.now = {-1: {"left"}, 0: set(), 1: {"right"}}[way]

    def play(self):
        return Player(self.look, self.hold, clock=lambda: self.t, lag_s=self.late * FIXED_DT).play()


def test_seeing_finds_everything_where_it_is():
    for seed in range(4):
        g = CatcherGame(CatcherConfig(difficulty=Difficulty.HARD, seed=seed))
        for n in range(500):
            g.step({"right"} if n % 90 < 45 else {"left"})
            if n % 50 == 0 and not g.finished:
                s = see(frame(g))
                assert abs(s.basket - g.basket_x) <= 4 and not s.finished
                clear = [i for i in g.items if HUD_HEIGHT + 20 < i.y < g.basket_y - 40 and
                         not any(o is not i and abs(o.x - i.x) < 40 and abs(o.y - i.y) < 40 for o in g.items)]
                for i in clear:
                    assert any(q.kind == i.kind and abs(q.x - i.x) <= 5 and abs(q.y - i.y) <= 5 for q in s.things), (seed, n, i)


@pytest.mark.parametrize("things,way", [
    ([Thing("coin", 700, 300, 300)], 1), ([Thing("coin", 200, 300, 300)], -1), ([Thing("coin", 480, 300, 300)], 0),
    ([Thing("stone", 500, 420, 300)], -1), ([Thing("stone", 460, 420, 300)], 1),
    ([Thing("coin", 700, 300, 300), Thing("stone", 700, 300, 300)], 0)])
def test_first_moves(things, way):
    assert plan(480.0, things, (960, 640), 0.05, 0) == way


@pytest.mark.parametrize("difficulty,least", [(Difficulty.EASY, 0.8), (Difficulty.NORMAL, 0.7), (Difficulty.HARD, 0.55)])
def test_whole_games_from_pictures(difficulty, least):
    caught = missed = 0
    for seed in (1, 2):
        w = World(difficulty, seed, duration=20.0)
        r = w.play()
        s = w.g.summary()
        assert r.outcome == "finished", r
        assert s["end_reason"] == "time_up", s
        caught, missed = caught + s["coins_caught"], missed + s["coins_missed"]
    assert caught / (caught + missed) >= least, (caught, missed)


def test_problems_end_the_game_with_the_keys_up():
    w, held = World(Difficulty.EASY, 1), []
    r = Player(lambda: None, held.append, clock=lambda: 0.0).play()
    assert r.outcome == "stopped" and held == [0]
    r = Player(w.look, lambda way: held.append(way) or ("你接管了" if way else None), clock=lambda: w.t).play()
    assert r.why == "你接管了" and held[-1] == 0
    dark = np.zeros((640, 960, 3), np.uint8)
    assert Player(lambda: dark, held.append, clock=lambda: 0.0).play().why == "找不到篮子"


def test_the_judge_and_the_keys_of_the_live_script():
    import sys
    from pathlib import Path
    from types import SimpleNamespace as NS
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from play_catcher import Keys, judge

    g = CatcherGame(CatcherConfig(difficulty=Difficulty.NORMAL, seed=3))
    seen, steps, changes = [], [], []
    for n in range(600):
        way = 1 if n % 120 < 60 else -1
        if n % 60 == 0:
            changes.append((n / 60, way))
        g.step({"right"} if way > 0 else {"left"})
        steps.append(g.log_record({"right"} if way > 0 else {"left"}))
        if n % 2 == 0:
            seen.append((n / 60, see(frame(g))))
    r = judge(seen, changes, steps)
    assert r["seen_wrong"] <= 0.03 * r["seen_right"] and r["missed"] <= 0.03 * r["seen_right"] and abs(r["key_lag_ms"]) <= 40, r
    r = judge([(t, type(s)(s.basket, tuple(Thing("stone", q.x, q.y) for q in s.things), False, s.size)) for t, s in seen], changes, steps)
    assert r["seen_wrong"] > 100

    log = []
    ctl = NS(key_down=lambda k, **_: log.append("+" + k) or NS(success=k == "left", error_code="user_takeover"), key_up=lambda k: log.append("-" + k))
    keys = Keys(ctl)
    assert keys.hold(-1) is None and keys.hold(-1) is None and "user_takeover" in keys.hold(1) and keys.hold(0) is None
    assert log == ["+left", "-left", "+right"]
