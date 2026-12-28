"""Mock tests for scripts/live_tasks.py: the judge must not trust the agent. No windows, no input."""
from __future__ import annotations

import importlib.util
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import TaskResult
from executor import SafetyState

_spec = importlib.util.spec_from_file_location("live_tasks", Path(__file__).resolve().parents[1] / "scripts" / "live_tasks.py")
lt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lt)


@pytest.fixture
def site():
    s = lt.Site()
    yield s
    s.server.shutdown()


def play(site, folder, monkeypatch, act, tasks=lt.TASKS, runs=1):
    monkeypatch.setattr(lt, "evidence", lambda check, timeout_s=0: check())
    ctl = SimpleNamespace(safety=SimpleNamespace(state=SafetyState.RUNNING))
    hands = SimpleNamespace(note=None, window=None)
    folder.mkdir(exist_ok=True)

    def run(sentence):
        return act(sentence, ctl) or TaskResult("done", "完成")
    return lt.run(SimpleNamespace(run=run), hands, ctl, site, folder, tasks, runs, say=lambda *a: None)


def honest(folder):
    def act(sentence, ctl):
        if "记事本" in sentence:
            (folder / (sentence.rsplit(" ", 1)[1] + ".txt")).write_text(sentence.split("“")[1].split("”")[0], encoding="utf-8")
        else:
            url = sentence.rsplit(" ", 1)[1] if "网页" in sentence else play.address + "/clicked"
            urllib.request.urlopen("http://" + url).read()
    return act


def test_real_work_counts(site, tmp_path, monkeypatch):
    play.address = site.address
    rows = play(site, tmp_path / "x", monkeypatch, honest(tmp_path / "x"), runs=2)
    assert len(rows) == 6 and all(r["said"] == "done" and r["really"] and not r["false_claim"] for r in rows)


@pytest.mark.parametrize("task", lt.TASKS)
def test_a_false_claim_is_caught_and_ends_the_run(site, tmp_path, monkeypatch, task):
    rows = play(site, tmp_path / "x", monkeypatch, lambda s, c: None, tasks=(task, task))
    assert len(rows) == 1 and rows[0]["false_claim"] and rows[0]["ended"]


def test_an_interruption_ends_the_run_without_clean_up(site, tmp_path, monkeypatch):
    monkeypatch.setattr(lt, "clean_up", lambda *a: pytest.fail("sent input after the stop"))

    def stop(sentence, ctl):
        ctl.safety.state = SafetyState.TAKEOVER
        return TaskResult("stopped", "你接管了鼠标键盘")
    rows = play(site, tmp_path / "x", monkeypatch, stop)
    assert len(rows) == 1 and rows[0]["ended"] == "stopped by the user"


def test_page_has_the_button_once():
    html = lt.PAGE.decode()
    assert html.count(">开始练习<") == 1 and "http" not in html
