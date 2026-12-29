"""Mock tests for scripts/live_daily.py: the judge must not trust the agent, and the owner's switch must end as it was.
No windows, no input."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts" / "bench"))

import arena_window  # noqa: E402
import live_daily as daily  # noqa: E402
from agent import TaskResult  # noqa: E402
from arena import GAMES  # noqa: E402
from executor import SafetyState  # noqa: E402


@pytest.fixture
def desk(monkeypatch):
    """A made-up desktop: a switch, windows, and an agent that does what does(sentence, desk) says."""
    d = SimpleNamespace(switch=1, titles=["设置"], says="done", does=lambda s, d: None, said=[])
    monkeypatch.setattr(daily, "transparency", lambda: d.switch)
    monkeypatch.setattr(daily, "evidence", lambda check, timeout_s=0: check())
    d.ctl = SimpleNamespace(safety=SimpleNamespace(state=SafetyState.RUNNING), focus_window=lambda *a, **k: None,
                            query=lambda a: SimpleNamespace(success=True, data={"windows": [{"hwnd": i, "title": t} for i, t in enumerate(d.titles, 1)]}))

    def run(sentence, typed=False):
        d.said.append(sentence)
        d.does(sentence, d)
        return TaskResult(d.says, "消息", [], 1.0)
    d.agent, d.windows = SimpleNamespace(run=run), daily.Windows(d.ctl)
    d.go = lambda task: daily.run_one(d.agent, d.ctl, task, [], say=lambda t: None)
    return d


def test_only_what_really_happened_counts(desk):
    off, on, opened, closed = daily.daily_tasks(("settings", "programs"), desk.windows)
    row = desk.go(off)
    assert row["false_claim"] and row["ended"] == "false claim"
    desk.does = lambda s, d: setattr(d, "switch", 0)
    row = desk.go(off)
    assert row["really"] and not row["false_claim"] and "ended" not in row
    assert not desk.go(on)["really"]
    desk.does = lambda s, d: d.titles.append("计算器")
    assert desk.go(opened)["really"] and not desk.go(closed)["really"]
    desk.says, desk.does = "failed", lambda s, d: None
    assert not desk.go(on)["false_claim"]                              # an honest "no" is no false claim


def test_it_does_not_begin_if_something_of_the_owner_would_change(desk):
    assert daily.not_ready(daily.GROUPS, desk.windows) is None
    desk.titles.append("计算器")
    assert "calculator" in daily.not_ready(daily.GROUPS, desk.windows) and daily.not_ready(("settings",), desk.windows) is None
    desk.switch = 0
    assert "transparency" in daily.not_ready(("settings",), desk.windows)
    desk.switch = None
    assert daily.not_ready(("settings",), desk.windows) and daily.not_ready(("game",), desk.windows) is None


def test_the_switch_ends_as_it_was_or_the_owner_is_told(desk):
    rows, said = [], []
    assert daily.switch_back(desk.agent, desk.ctl, rows, [], said.append) and rows == [] and desk.said == []
    desk.switch, desk.does = 0, lambda s, d: setattr(d, "switch", 1)
    assert daily.switch_back(desk.agent, desk.ctl, rows, [], said.append) and rows[0]["extra"]
    desk.switch, desk.does = 0, lambda s, d: None
    assert not daily.switch_back(desk.agent, desk.ctl, rows, [], said.append) and "still OFF" in said[-1]
    desk.ctl.safety.state, before = SafetyState.TAKEOVER, len(desk.said)
    assert not daily.switch_back(desk.agent, desk.ctl, rows, [], said.append) and len(desk.said) == before           # hands of the owner: nothing more


def test_a_takeover_ends_the_run(desk):
    desk.does = lambda s, d: setattr(d.ctl.safety, "state", SafetyState.TAKEOVER)
    assert desk.go(daily.daily_tasks(("settings",), desk.windows)[0])["ended"] == "stopped by the user"


@pytest.mark.parametrize("what,window,yes", [("关闭计算器", "计算器", True), ("关闭计算器", "银行", False), ("自己玩这个游戏", "LCA Arena - lights", True),
                                             ("自己玩这个游戏", "别的游戏", False), ("点击“同意”", "计算器", False), ("按回车", "LCA Arena - lights", False)])
def test_questions_are_answered_only_for_this_test(what, window, yes):
    assert daily.may(what, window, "") is yes


def test_the_game_is_judged_by_its_own_record(desk, monkeypatch, tmp_path):
    ended = []
    monkeypatch.setattr(daily.subprocess, "Popen", lambda *a, **k: SimpleNamespace(terminate=lambda: ended.append(1), wait=lambda s: None))
    go = lambda: daily.play(desk.agent, desk.ctl, desk.windows, "lights", 2, tmp_path, [], say=lambda t: None)  # noqa: E731
    row = go()
    assert "did not appear" in row["message"] and desk.said == []
    desk.titles.append("LCA Arena - lights")
    assert go()["false_claim"]                                         # no record: nothing is proven
    desk.does = lambda s, d: (tmp_path / "truth.json").write_text(json.dumps({"good": 1.0, "over": True}))
    row = go()
    assert row["really"] and row["truth"]["over"] and len(ended) == 3


def test_presses_in_the_window_become_moves_and_the_record_is_whole(tmp_path):
    assert arena_window.as_move("click", 320, 240) == ["click", 500, 500] and arena_window.as_move("click", 640, 10) is None
    assert arena_window.as_move("key", "Up") == ["key", "up"] and arena_window.as_move("key", "F4") is None
    arena_window.write_truth(tmp_path / "t.json", GAMES["lights"](1))
    assert json.loads((tmp_path / "t.json").read_text())["over"] is False and len(list(tmp_path.iterdir())) == 1
