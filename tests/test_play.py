"""From "you play it" to moves in a window. The window is made up; nothing is really pressed."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from PIL import Image

from agent import Step
from agent.plan import parse_plan, review
from executor.safety import SafetyState
from games.anygame import load
from games.window import ONLINE, Interrupted, WindowGame
from test_agent import env, rig, steps  # noqa: F401 - fixtures


class Ctl:
    """An executor that only writes down."""

    def __init__(self, ok=True):
        self.did, self.front, self.ok = [], 7, ok
        self.safety = SimpleNamespace(state=SafetyState.RUNNING, allowed_windows=None)

    def query(self, a):
        if a["action"] == "get_active_window":
            return SimpleNamespace(success=True, data={"window": {"hwnd": self.front}})
        return SimpleNamespace(success=True, data={"capture": SimpleNamespace(image=Image.new("RGB", (400, 300)), region=SimpleNamespace(left=100, top=50))})

    def _done(self, *a):
        self.did.append(a)
        return SimpleNamespace(success=self.ok, error="no")

    def click(self, x, y, **k): return self._done("click", x, y)
    def right_click(self, x, y, **k): return self._done("right", x, y)
    def drag(self, *p, **k): return self._done("drag", *p)
    def press(self, key, **k): return self._done("press", key)
    def execute(self, a): return self._done("wait", a["parameters"]["ms"])


def test_points_of_the_picture_become_points_of_the_screen():
    c = Ctl()
    with WindowGame(c, 7) as g:
        assert c.safety.allowed_windows == {7} and g.look().size == (400, 300)
        for m in (["click", 500, 500], ["right_click", 0, 1000], ["drag", 0, 0, 1000, 1000], ["key", "up"], ["wait", 0.5]):
            g.do(m)
    assert c.did == [("click", 300, 200), ("right", 100, 349), ("drag", 100, 50, 499, 349), ("press", "up"), ("wait", 500)] and c.safety.allowed_windows is None


def test_in_a_browser_only_the_page_is_the_game():
    c = Ctl()
    g = WindowGame(c, 7, [100, 150, 500, 350])
    assert g.look().size == (400, 200)
    g.do(["click", 0, 0])
    assert c.did == [("click", 100, 150)]                               # never the tabs above it


def test_it_ends_when_the_window_or_the_control_is_gone():
    c = Ctl()
    c.front = 8
    with pytest.raises(Interrupted, match="最前面"):
        WindowGame(c, 7).do(["key", "up"])
    c.front, c.safety.state = 7, SafetyState.TAKEOVER
    with pytest.raises(Interrupted, match="中断"):
        WindowGame(c, 7).look()
    assert c.did == []
    with pytest.raises(Interrupted, match="没有按下去"):
        WindowGame(Ctl(ok=False), 7).do(["key", "up"])


@pytest.mark.parametrize("name,online", [("VALORANT", True), ("皇室战争", True), ("Counter-Strike 2", True), ("Liar's Bar", True), ("Buckshot Roulette", False),
                                         ("恶魔轮盘", False), ("2048 - Microsoft Edge", False), ("LCA Minesweeper", False), ("Trust me", False)])
def test_online_games_are_known(name, online):
    assert bool(ONLINE.search(name)) == online


class Gamer:
    def __init__(self, book, how="over", results=("won",), kind="turns", moves=9, fails=None):
        self.book, self.how, self.results, self.kind, self.count, self.fails = book, how, list(results), kind, moves, fails

    def learn(self, hint):
        self.hint, self.book.name, self.book.kind = hint, "扫雷", self.kind

    def play(self, rounds):
        self.rounds = rounds
        if self.fails:
            raise self.fails
        self.book.add("lessons", "先点角落")
        return self.how


@pytest.fixture
def table(rig, monkeypatch, tmp_path):  # noqa: F811
    def make(title="扫雷", process="mines.exe", says=True, **how):
        r = rig([], says=says)
        real = r.ctl.execute
        seen = [{"hwnd": 1, "title": title, "pid": 5, "process_name": process, "class_name": "x", "minimized": False}]
        monkeypatch.setattr(r.ctl, "query", lambda a: SimpleNamespace(success=True, data={"windows": seen}) if a["action"] == "list_windows" else real(a))
        r.made = []
        r.hands.gamer = lambda window, book, **more: r.made.append(Gamer(book, **how)) or r.made[-1]
        r.hands.games = tmp_path / "games"
        return r
    return make


def test_the_user_is_asked_once_per_game_and_the_notebook_is_kept(table, tmp_path):
    r = table()
    out = r.hands.do(Step("play", {"text": "玩三局"}))
    assert out.status == "done" and "赢" in out.message and "先点角落" in out.message, out
    assert r.made[0].rounds == 3 and r.made[0].hint == "玩三局" and len(r.asked) == 1 and "单机" in r.asked[0][2]
    assert load(tmp_path / "games", "扫雷").agreed and load(tmp_path / "games", "扫雷").lessons == ["先点角落"]
    assert r.hands.do(Step("play")).status == "done" and len(r.asked) == 1 and r.made[1].rounds == 1


def test_a_no_and_online_games_start_nothing(table):
    r = table(says=False)
    assert "没有同意" in r.hands.do(Step("play")).message and r.made == []
    r = table(title="VALORANT")
    assert "封号" in r.hands.do(Step("play")).message and r.made == [] and r.asked == []
    r = table(title="无名", process="League of Legends.exe")
    assert r.hands.do(Step("play")).status == "failed" and r.made == []


def test_how_it_ended_is_told_honestly(table):
    assert "跟不上" in table(kind="live").hands.do(Step("play")).message
    out = table(how="nowhere", results=()).hands.do(Step("play"))
    assert out.status == "unsure" and "没有反应" in out.message
    out = table(fails=Interrupted("已被你中断")).hands.do(Step("play"))
    assert out.status == "failed" and out.message == "被你中断，玩了 9 步"                     # so that "go on" plays on
    r = table(fails=Interrupted("x"))
    r.hands.do(Step("play"))
    assert r.ctl.safety.allowed_windows is None


def test_the_plan_knows_playing():
    p = parse_plan('{"steps":[["open_app","扫雷"],["play","玩两局"]]}')
    assert [s.intent for s in p.steps] == ["open_app", "play"] and p.steps[1].slots == {"text": "玩两局"}
    assert parse_plan('{"steps":[["play"]]}').steps[0].slots == {}


@pytest.mark.parametrize("text,plan,becomes", [
    ("搜索 BBC", '[["see"]]', "search"), ("帮我搜一下明天的天气", '[["see"]]', "search"), ("搜索框里写点东西", '[["see"]]', "see"), ("搜索结果里点第一个", '[["see"]]', "see"),
    ("点开 BBC", '[["see"]]', "see"), ("打开设置里的蓝牙", '[["settings","蓝牙"]]', "settings"), ("打开蓝牙设置", '[["settings","蓝牙"]]', "settings"),
    ("把蓝牙关了", '[["settings","蓝牙"]]', "settings see")])
def test_rules_that_hold_whatever_the_model_says(text, plan, becomes):
    assert " ".join(s.intent for s in review(text, parse_plan('{"steps":%s}' % plan)).steps) == becomes
