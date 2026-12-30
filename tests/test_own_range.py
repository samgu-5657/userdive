"""The practice range opened and played by the assistant. The game's own rules run in memory; no window, no mouse."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from agent import Step
from executor.safety import SafetyState
from games.own_range import MEANT, SIZE, OwnRange, Wish, number, wish
from practice.range3d.app import build_parser
from practice.range3d.core import PointerLockController, SpeedPreset
from test_agent import env, rig, steps  # noqa: F401 - fixtures
from test_aim_player import Range
from test_separate import pair  # noqa: F401 - fixture


@pytest.mark.parametrize("said,expected", [
    ("打靶场", Wish()), ("打开练习靶场打30个人头", Wish(30)), ("练枪，打二十个，快一点", Wish(20, "fast")), ("打靶场，会移动的，十五个", Wish(15, "medium", True)),
    ("打人头，慢一点，别太难", Wish(30, "slow")), ("赶快打开靶场", Wish()), ("打 50 个人头，不要移动", Wish(50)), ("打一百个人头", Wish(100)), ("打 9999 个人头", Wish(100))])
def test_what_is_wished_for(said, expected):
    assert MEANT.search(said) and wish(said) == expected


def test_numbers_in_words():
    assert [number(t) for t in ("三十个", "十个", "二十五个", "两个", "一百二十个", "很多")] == [30, 10, 25, 2, 120, None]


def test_in_the_free_mode_nothing_ever_moves_the_cursor():
    did = []
    p = PointerLockController(SimpleNamespace(set_cursor_hidden=lambda h: did.append(h), warp_to_center=lambda x, y: did.append((x, y))), free=True)
    assert p.on_motion(1, 1) == (0, 0) and p.engage((640, 444))
    assert p.on_motion(700, 440) == (60, -4) and p.on_motion(690, 440) == (-10, 0)
    p.on_focus_out()
    assert p.on_motion(0, 0) == (0, 0) and did == []
    assert build_parser().parse_args(["--free-cursor"]).free_cursor and not build_parser().parse_args([]).free_cursor


class World:
    """The executor and the window in one: what is clicked and moved goes into the game's own rules."""

    def __init__(self):
        self.safety = SimpleNamespace(state=SafetyState.RUNNING, allowed_windows=None)
        self.game = self.record = self.args = None
        self.t, self.pos, self.front, self.closed, self.allowed, self.outside = 0.0, None, 7, 0, [], 0
        self.looks = {True: 0, False: 0}

    def open(self, args):
        self.args = a = build_parser().parse_args(args)
        self.sim = Range(count=a.count, speed=SpeedPreset(a.speed), move=a.move, sens=a.sens, seed=5)
        self.pointer, self.record, self.game = PointerLockController(SimpleNamespace(), free=a.free_cursor), a.log, None
        return SimpleNamespace(terminate=lambda: setattr(self, "closed", self.closed + 1), wait=lambda s: 0)

    def sleep(self, s):
        self.t += s
        if self.game:
            self.sim.sleep(s)
            if self.game.phase == "ended":
                with open(self.record, "w", encoding="utf-8") as f:
                    f.write(json.dumps({"event": "summary", **self.game.summary()}) + "\n")

    def query(self, a):
        if a["action"] == "list_windows":
            return SimpleNamespace(success=True, data={"windows": [{"hwnd": 7, "title": "LCA Range - 假人靶场"}] if self.args else []})
        if a["action"] == "get_active_window":
            return SimpleNamespace(success=True, data={"window": {"hwnd": self.front}})
        whole = a["parameters"]["region"] == [100, 50, *SIZE]
        assert self.safety.allowed_windows == {7} and (whole or a["parameters"]["region"] == [100 + 440, 50 + 230, 400, 260])
        self.looks[whole] += 1
        img = Image.new("RGB", SIZE, (30, 41, 59)) if self.game is None or self.game.phase == "ended" else self.sim.draw(self.sim.late[0])
        self.sleep(0.03 if whole else 0.008)                           # the way through the pipe, measured
        return SimpleNamespace(success=True, data={"capture": SimpleNamespace(image=img if whole else img.crop((440, 230, 840, 490)))})

    def _to(self, x, y):
        self.outside += not (100 <= x < 100 + SIZE[0] and 50 <= y < 50 + SIZE[1])
        self.pos = (x - 100, y - 50)
        dx, dy = self.pointer.on_motion(*self.pos)
        if self.game:
            self.sim.turn(dx, dy)

    def execute(self, a):
        assert a["action"] == "move"
        self._to(a["parameters"]["x"], a["parameters"]["y"])
        return SimpleNamespace(success=True)

    def click(self, x, y, **k):
        self._to(x, y)
        if self.game is None:
            assert self.pos == (640, 444)                              # on the start button
            self.pointer.engage(self.pos)
            self.game = self.sim.game
        else:
            self.sim.fire = True
        return SimpleNamespace(success=True, error_code=None)

    def focus_window(self, hwnd, **k): self.allowed.append(self.safety.allowed_windows)

    def range(self):
        return OwnRange(self, lambda hwnd: (100, 50, 100 + SIZE[0], 50 + SIZE[1]), self.open, sleep=self.sleep, clock=lambda: self.t)


@pytest.mark.parametrize("w,least", [(Wish(12), 11), (Wish(12, "fast", True), 11)])
def test_a_whole_round(w, least):
    world = World()
    r = world.range()
    status, what = r.play(w)
    s = world.game.summary()
    assert status == "done" and s["headshot_knockdowns"] >= least and what == f"12 个人头打中 {s['headshot_knockdowns']} 个，开了 {s['shots_fired']} 枪"
    assert world.looks[False] >= s["count"] and Path(world.record).parent.exists()
    assert world.args.free_cursor and world.outside == 0 and world.allowed == [{7}] and world.safety.allowed_windows is None
    assert world.closed == 0                                           # the result stays on the screen
    r.close()
    assert world.closed == 1 and not Path(world.record).parent.exists()


def test_it_stops_at_once_and_says_so():
    world = World()
    real = world.click

    def click(x, y, **k):                                              # the user takes over with the first shot
        world.safety.state = SafetyState.TAKEOVER if world.game else SafetyState.RUNNING
        return real(x, y, **k)
    world.click = click
    status, what = world.range().play(Wish(12))
    assert status == "failed" and "没有打完" in what and "中断" in what and world.closed == 1 and world.safety.allowed_windows is None


def test_another_window_in_front_gets_nothing():
    world = World()
    world.front = 99
    assert world.range().play(Wish(5))[0] == "failed" and world.pos is None


def test_the_real_executor_understands_it(pair, env):  # noqa: F811
    from screen.capture import Capture
    far, looks = pair(), []

    def capture(region):
        looks.append(1)
        size = (region.width, region.height)
        img = Image.new("RGB", size, (30, 41, 59) if len(looks) > 8 else (15, 23, 42))
        if len(looks) <= 8 and size == SIZE:
            img.paste((249, 115, 22), (900, 340, 920, 360))
        return Capture(img, region, 0.0)
    far.ctl._capture = capture
    r = OwnRange(far, lambda hwnd: (0, 0, *SIZE))
    far.safety.allowed_windows = {1}
    why, shots = r._shoot(1, Wish(1))
    assert why == "打完了" and env.backend.events and len(looks) > 8, (why, shots, env.backend.events[:4])


# ------------------------------------------------------------------ from the sentence to the range
def test_a_sentence_opens_the_range_and_nothing_else(rig):  # noqa: F811
    r, played = rig([]), []
    r.hands.range = SimpleNamespace(play=lambda w: played.append(w) or ("done", "20 个人头打中 19 个，开了 21 枪"), open=lambda args: played.append(args), close=lambda: None)
    r.hands.gamer = lambda *a, **k: pytest.fail("this is not a game to be thought about")
    out = r.hands.do(Step("play", {"text": "打靶场，快速，20个人头"}))
    assert out.status == "done" and "打中 19 个" in out.message and played == [Wish(20, "fast")] and r.asked == []
    r.hands.coming = (Step("play", {"text": "打靶场"}),)
    assert r.hands.do(Step("open_app", {"app": "练习靶场"})).status == "done" and len(played) == 1
    r.hands.coming = ()
    assert r.hands.do(Step("open_app", {"app": "练习靶场"})).status == "done" and played[-1] == []       # the user wants to shoot
    for said, theirs in (("打开靶场让我自己打", True), ("开靶场，我来自己打", True), ("我想让你自己打靶场", False)):
        played.clear()
        r.hands.do(Step("play", {"text": said}))
        assert played == ([[]] if theirs else [Wish()]), said
    r.hands.gamer = None
    assert r.hands.do(Step("play", {"text": "帮我打 valorant 的靶场"})).status == "failed" and len(played) == 1


def test_the_package_brings_the_range():
    import re
    pack = (Path(__file__).resolve().parents[1] / "packaging" / "pack.py").read_text(encoding="utf-8")
    assert re.search(r'tracked\("src", "config", "practice/range3d"\)', pack)
