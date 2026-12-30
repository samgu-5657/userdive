"""The fast aiming player on the practice range, played in memory: pictures drawn with Pillow, time that does not really pass."""
from __future__ import annotations

import copy
import random
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from games.aim_player import AimPlayer, Turn, find_head
from practice.range3d.core import FIXED_DT, FOCAL_PX, HEAD_RADIUS, RangeConfig, RangeGame, SpeedPreset, project_point

ORANGE, EDGE = (249, 115, 22), (255, 237, 213)


class Range:
    """The range with a clock of its own. A picture is late by one step and a look takes 12 ms, about as on the real screen."""

    def __init__(self, **config):
        self.game, self.t, self.done, self.fire = RangeGame(RangeConfig(**config)), 0.0, 0.0, False
        self.game.start()
        self.late = [self.now()] * 2
        self.gone = False

    def sleep(self, s: float) -> None:
        self.t += s
        while self.done + FIXED_DT <= self.t:
            self.done += FIXED_DT
            self.game.step(fire=self.fire)
            self.fire = False
            self.late = [self.late[1], self.now()]

    def now(self) -> SimpleNamespace:
        g = self.game
        return SimpleNamespace(target=copy.copy(g.target), yaw_deg=g.yaw_deg, pitch_deg=g.pitch_deg, last_hit_flash_s=g.last_hit_flash_s)

    @staticmethod
    def draw(g) -> Image.Image:
        img = Image.new("RGB", (1280, 720), "#0f172a")
        d = ImageDraw.Draw(img)
        if g.target is not None:
            ps = [project_point(c, g.yaw_deg, g.pitch_deg) for c in g.target.body_corners()]
            if all(ps):
                d.rectangle((min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps)), fill="#38bdf8", outline="#e0f2fe", width=2)
            h = project_point(g.target.head_center(), g.yaw_deg, g.pitch_deg)
            if h:
                r = max(2.0, HEAD_RADIUS / h[2] * FOCAL_PX)
                d.ellipse((h[0] - r, h[1] - r, h[0] + r, h[1] + r), fill="#facc15" if g.last_hit_flash_s > 0 else ORANGE, outline=EDGE, width=2)
        for a in ((630, 360, 637, 360), (643, 360, 650, 360), (640, 350, 640, 357), (640, 363, 640, 370)):
            d.line(a, fill="#22c55e", width=2)
        d.rectangle((0, 0, 1280, 54), fill="#0b1220")
        return img

    def look(self):
        self.sleep(0.012)
        return None if self.gone else np.asarray(self.draw(self.late[0]))

    def turn(self, dx: int, dy: int) -> bool:
        self.sleep(0.004)
        self.game.apply_mouse_delta(dx, dy)
        return True

    def shoot(self) -> bool:
        self.sleep(0.004)
        self.fire = True
        return True

    def play(self, seconds=200):
        p = AimPlayer(self.look, self.turn, self.shoot, ORANGE, edge=EDGE, over=lambda picture: self.game.phase == "ended", sleep=self.sleep, clock=lambda: self.t)
        return p, p.play(seconds)


def test_a_head_is_found_and_other_things_are_not():
    img = Image.new("RGB", (1280, 720), "#0f172a")
    assert find_head(np.asarray(img), ORANGE) is None
    d = ImageDraw.Draw(img)
    d.rectangle((300, 300, 340, 420), fill="#38bdf8")
    d.ellipse((900, 200, 930, 230), fill=ORANGE)
    h = find_head(np.asarray(img), ORANGE)
    assert abs(h.x - 275) <= 2 and abs(h.y + 145) <= 2 and 14 <= h.r <= 17


def test_a_head_far_away_is_mostly_outline():
    """As Windows draws it at 28 m: on the real screen all six heads beyond 25 m were missed because of this."""
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[300:306, 700:706] = EDGE
    assert find_head(img, ORANGE, EDGE) is None                        # an outline without a head
    img[302:304, 702] = ORANGE
    h = find_head(img, ORANGE, EDGE)
    assert find_head(img, ORANGE) is None and abs(h.x - 63) <= 0.5 and abs(h.y + 57) <= 0.5


def test_the_turn_is_measured_not_known():
    t = Turn(1280)
    x = 400.0
    for _ in range(6):                       # a mouse that needs three steps for one point
        steps, _ = t.steps(x, 0)
        after = t.focal * np.tan(np.arctan2(x, t.focal) - steps / 3 / t.focal)
        t.learn(steps, x, after)
        x = float(after) if abs(after) > 30 else 400.0
    assert t.per_px == pytest.approx(3, rel=0.02)
    t.learn(3, 100, 99), t.learn(50, 100, 140)
    assert t.per_px == pytest.approx(3, rel=0.02)                      # tiny turns and impossible ones teach nothing


@pytest.mark.parametrize("speed,sens,least", [(SpeedPreset.SLOW, 0.05, 10), (SpeedPreset.MEDIUM, 0.05, 9), (SpeedPreset.MEDIUM, 0.12, 9), (SpeedPreset.FAST, 0.05, 8)])
def test_heads_in_memory(speed, sens, least):
    r = Range(count=10, speed=speed, sens=sens, seed=random.Random(3).randrange(1000))
    p, out = r.play()
    s = r.game.summary()
    assert out.why == "over" and s["headshot_knockdowns"] >= least, (s, out)


def test_heads_that_move_are_led():
    r = Range(count=12, speed=SpeedPreset.MEDIUM, move=True, seed=7)
    p, out = r.play()
    s = r.game.summary()
    assert p.moving and s["headshot_knockdowns"] >= 11, (s, out)


def test_it_stops_when_the_window_is_gone():
    r = Range(count=30, speed=SpeedPreset.MEDIUM, seed=1)
    r.gone = True
    assert r.play()[1].why == "stopped"


def test_only_the_middle_of_the_range_is_known_to_the_safety_check():
    import sys
    from pathlib import Path
    sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
    from play_range import put_back_by_the_game

    from executor import SafetyState
    noted = []
    safety = SimpleNamespace(state=SafetyState.RUNNING, note_cursor=noted.append)
    assert put_back_by_the_game(safety, (700, 401), (700, 400)) and noted == [(700, 401)]
    for pos in ((702, 400), (700, 390), (0, 0)):
        assert not put_back_by_the_game(safety, pos, (700, 400))
    safety.state = SafetyState.TAKEOVER                                # once the user has taken over, nothing brings it back
    assert not put_back_by_the_game(safety, (700, 400), (700, 400)) and len(noted) == 1
    from play_range import wait_until_put_back
    safety.state = SafetyState.RUNNING
    places = iter([(742, 400), (742, 400), (700, 400)])
    assert wait_until_put_back(safety, (700, 400), where=lambda: next(places)) and noted[-1] == (700, 400)
    assert not wait_until_put_back(safety, (700, 400), where=lambda: (742, 400), at_most_s=0.01) and len(noted) == 2
