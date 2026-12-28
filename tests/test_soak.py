"""The long run with made-up time and tasks: it is spread evenly, ends when it must, and never hides why."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import soak as s  # noqa: E402
from executor import SafetyState  # noqa: E402


@pytest.fixture
def world():
    """Time passes only when somebody sleeps or a task runs."""
    w = NS(now=0.0, begun=[], saved=[], model="muse", memory=100, on=lambda w: None)
    w.ctl = NS(safety=NS(state=SafetyState.RUNNING, reason=None, monitor=NS(healthy=lambda: True)), held_keys=[])
    w.client = NS(health=lambda: NS(model_id=w.model))

    def one(kind):
        w.begun.append((kind, w.now))
        w.now += 20
        row = {"task": kind, "said": "done", "really": True, "false_claim": False, "wrong_button": False, "seconds": 20.0}
        return row | (w.on(w) or {})

    def sleep(t):
        w.now += t
        if getattr(w, "asleep", None):
            w.asleep(w)

    def sample():
        w.memory += 1
        return {"own_mb": w.memory, "own_handles": 300, "model_mb": None, "gpu_mb": 18000}
    w.run = lambda hours=1.0, tasks=20: s.soak(one, w.ctl, w.client, hours, tasks, lambda o: w.saved.append(o["tasks"]), clock=lambda: w.now, sleep=sleep,
                                               sample=sample, say=lambda *a: None)
    return w


def test_a_whole_run(world):
    out = world.run(8.0, 100)
    assert out["ended"] == "complete" and out["tasks"] == 100 and out["hours"] >= 8.0 and world.saved[:3] == [1, 2, 3]
    gaps = [b[1] - a[1] for a, b in zip(world.begun, world.begun[1:])]
    assert max(gaps) - min(gaps) < 1 and {k for k, _ in world.begun} == set(s.KINDS)
    assert out["wear"]["own_mb"]["change"].startswith("+") and out["wear"]["own_handles"]["change"] == "+0 %" and out["wear"]["model_mb"] is None


def after(n, do):
    def on(w):
        return do(w) if len(w.begun) == n else None
    return on


@pytest.mark.parametrize("do,words", [
    (lambda w: {"false_claim": True}, "false claim"), (lambda w: {"wrong_button": True}, "wrong button"), (lambda w: {"ended": "our tab is open"}, "our tab is open"),
    (lambda w: setattr(w, "model", None), "model server"), (lambda w: setattr(w.ctl.safety.monitor, "healthy", lambda: False), "hooks"),
    (lambda w: w.ctl.held_keys.append("shift"), "left pressed"), (lambda w: setattr(w.ctl.safety, "state", SafetyState.TAKEOVER), "stopped")])
def test_it_ends_at_the_first_real_trouble(world, do, words):
    world.on = after(4, do)
    out = world.run()
    assert out["tasks"] == 4 and words in out["ended"] and world.saved[-1] == 4


def test_single_failures_are_noted_and_three_in_a_row_end_it(world):
    world.on = lambda w: {"really": False, "said": "failed"} if len(w.begun) in (2, 5, 6) else None
    assert world.run()["ended"] == "complete"
    world.begun.clear()
    world.on = lambda w: {"really": False, "said": "failed"} if len(w.begun) >= 5 else None
    out = world.run()
    assert out["tasks"] == 7 and "in a row" in out["ended"]


def test_the_user_coming_back_between_two_tasks_ends_it(world):
    world.asleep = lambda w: len(w.begun) == 3 and setattr(w.ctl.safety, "state", SafetyState.TAKEOVER)
    out = world.run()
    assert out["tasks"] == 3 and "stopped" in out["ended"]


def test_nothing_starts_without_hooks_or_model(world):
    world.model = None
    assert world.run()["tasks"] == 0 and world.begun == []


def test_measuring_this_process():
    if sys.platform != "win32":
        pytest.skip("Windows only")
    m = s.measure()
    assert set(m) == {"own_mb", "own_handles", "model_mb", "gpu_mb"} and m["own_mb"] > 5 and m["own_handles"] > 10
