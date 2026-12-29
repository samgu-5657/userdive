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
    def execute(self, a):
        p = a["parameters"]
        return self._done("move", p["x"], p["y"]) if a["action"] == "move" else self._done("wait", p["ms"])


def test_points_of_the_picture_become_points_of_the_screen():
    c = Ctl()
    rested = []
    with WindowGame(c, 7, sleep=rested.append) as g:
        assert c.safety.allowed_windows == {7} and g.look().size == (400, 300)
        for m in (["click", 500, 500], ["right_click", 0, 1000], ["drag", 0, 0, 1000, 1000], ["key", "up"], ["wait", 0.5], ["hover", 0, 0]):
            g.do(m)
    assert rested == [0.3, 0.3, 0.3]                                         # many games only take a click on what the mouse already rests on
    assert c.did == [("move", 300, 200), ("click", 300, 200), ("move", 100, 349), ("right", 100, 349), ("drag", 100, 50, 499, 349), ("press", "up"), ("wait", 500), ("move", 100, 50)] and c.safety.allowed_windows is None


def test_in_a_browser_only_the_page_is_the_game():
    c = Ctl()
    g = WindowGame(c, 7, [100, 150, 500, 350], sleep=lambda s: None)
    assert g.look().size == (400, 200)
    g.do(["click", 0, 0])
    assert c.did == [("move", 100, 150), ("click", 100, 150)]                               # never the tabs above it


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

    def play(self, rounds, **more):
        self.rounds, self.more = rounds, more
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


def test_until_it_wins_means_as_many_rounds_as_it_takes(table):
    r = table()
    for said, forever in (("打开恶魔轮盘，自己玩，直到赢为止", True), ("玩到赢再停", True), ("自己玩一局", False), ("看看谁会赢", False)):
        r.hands.do(Step("play", {"text": said}))
        assert r.made[-1].more.get("until_won", False) is forever and (r.made[-1].rounds == 50) is forever, said


def test_a_game_that_is_still_starting_is_waited_for(table, monkeypatch):
    r = table()
    views, fronts = iter([None, 5, 5, 1]), iter([0, 0, 1])
    monkeypatch.setattr(r.hands, "_in_view", lambda: next(views, 1))
    monkeypatch.setattr(r.hands, "_front", lambda: {"hwnd": next(fronts, 1)})
    now = [0.0]
    monkeypatch.setattr("agent.hands.time", SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    r.hands.just_opened = True
    assert r.hands._game_window() == 1 and now[0] >= 3


def test_the_launcher_is_not_the_game(table, monkeypatch):
    r = table()
    now = [0.0]
    monkeypatch.setattr("agent.hands.time", SimpleNamespace(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    launcher, game = {"hwnd": 5, "title": "启动中...", "process_name": "steamwebhelper.exe"}, {"hwnd": 1, "title": "扫雷", "process_name": "mines.exe"}
    top = lambda: launcher if now[0] < 9 else game  # noqa: E731
    monkeypatch.setattr(r.hands, "_read", lambda what, **k: {"windows": [top()]} if what == "list_windows" else {"window": {"hwnd": top()["hwnd"]}})
    r.hands.just_opened = True
    assert r.hands._game_window() == 1 and 12 <= now[0] < 14


def test_words_about_a_known_game_are_about_the_game(table, tmp_path):
    r = table()
    played = []
    r.hands.mind = SimpleNamespace(work=lambda hands, context: played.append("mind") or SimpleNamespace(status="done", message=""))
    r.hands.context = SimpleNamespace(words="你选一个庄家", news=[])
    r.hands.do(Step("see", {"text": "x"}))
    assert played == ["mind"]                                           # not played yet: just a window
    r.hands.do(Step("play", {"text": "自己玩"}))
    r.hands.do(Step("see", {"text": "x"}))
    assert played == ["mind"] and r.made[-1].hint == "你选一个庄家" and len(r.asked) == 1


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
