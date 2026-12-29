"""The executor behind a pipe: the real rules on fake input, a frozen and a dead assistant, a dead executor."""
from __future__ import annotations

import os
import secrets
import threading
import time
from multiprocessing.connection import Client, Listener

import pytest

from executor import SafetyState
from executor.safety import ElementContext
from executor.separate import ExecutorGone, Host, SeparateExecutor
from test_executor import env, win  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows only")


def until(check, timeout_s=5.0):
    end = time.monotonic() + timeout_s
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


@pytest.fixture
def pair(env):  # noqa: F811
    """A host around the real controller with fake input, in a thread, and its stand-in."""
    made = []

    def make(confirm=None, frozen_s=60.0, beat_s=0.05, **kw):
        pipe, key = r"\\.\pipe\lca-test-" + secrets.token_hex(8), secrets.token_bytes(16)
        ctl = env.make(dedupe_window_s=0.0, **kw)
        host = Host(ctl, Listener(pipe, "AF_PIPE", authkey=key), frozen_s=frozen_s)
        t = threading.Thread(target=host.run, daemon=True)
        t.start()
        far = SeparateExecutor(lambda: Client(pipe, "AF_PIPE", authkey=key), confirm=confirm, config=ctl.config, beat_s=beat_s)
        far.pipe, far.host, far.ctl, far.thread = pipe, host, ctl, t
        made.append(far)
        return far
    yield make
    for far in made:
        far.close()
        far.thread.join(5)


def test_actions_and_rules_are_those_of_the_executor(pair, env):  # noqa: F811
    far = pair()
    r = far.click(5, 5)
    assert r.success and r.action == "click" and env.backend.events and far.safety.state is SafetyState.RUNNING
    assert not far.execute({"action": "format_disk", "parameters": {}}).success
    assert not far.query({"action": "click", "parameters": {"x": 1, "y": 1}}).success                      # reading only
    env.probe.ctx = ElementContext("允许", "Button", [])
    before = len(env.backend.events)
    r = far.click(5, 5)
    assert not r.success and r.error_code == "blocked" and len(env.backend.events) == before
    assert far.safety.probe.element_context_at(1, 1).name == "允许"


def test_nothing_else_can_be_asked_for(pair):
    far = pair()
    for name in ("__class__", "_keyboard", "confirm", "close", "eval"):
        with pytest.raises(RuntimeError, match="KeyError"):
            far._call(name)
    assert far.safety.state is SafetyState.RUNNING


@pytest.mark.parametrize("says", [True, False])
def test_confirmations_are_answered_on_this_side(pair, env, says):  # noqa: F811
    asked = []
    far = pair(confirm=lambda act, reason: asked.append((act.action, reason)) or says)
    env.probe.ctx = ElementContext("删除文件", "Button", [])
    assert far.click(5, 5).success is says and len(asked) == 1 and asked[0][0] == "click"
    far.safety.confirm = lambda act, reason: 1 / 0                    # an answer that fails is a no
    assert not far.click(6, 6).success


def test_window_sets_and_states(pair):
    far = pair()
    far.safety.owned_windows.add(7)
    assert 7 in far.safety.owned_windows and 7 in far.ctl.safety.owned_windows
    far.safety.owned_windows.discard(7)
    assert list(far.safety.owned_windows) == []
    far.safety.allowed_windows = {3}
    assert far.ctl.safety.allowed_windows == {3} == far.safety.allowed_windows
    far.safety.allowed_windows = None
    far.safety.pause("x")
    assert far.safety.state is SafetyState.PAUSED and far.safety.reason == "x" and not far.click(5, 5).success
    far.safety.resume()
    far.emergency_stop("y")
    assert far.safety.state is SafetyState.STOPPED
    far.safety.reset()
    assert far.click(5, 5).success


def test_a_stop_does_not_wait_for_a_long_action(pair):
    far = pair()
    entered, go = threading.Event(), threading.Event()
    far.host._ops["execute"] = lambda a: entered.set() or go.wait(5)
    t = threading.Thread(target=lambda: far._call("execute", {}))
    t.start()
    assert entered.wait(5)
    t0 = time.monotonic()
    far.emergency_stop("now")
    assert time.monotonic() - t0 < 1.0 and far.ctl.safety.state is SafetyState.STOPPED and t.is_alive()
    go.set()
    t.join(5)


def test_a_dead_assistant_stops_and_releases_everything(pair):
    far = pair()
    assert far.key_down("a").success and far.ctl.held_keys == ["a"]
    for conn in far._all:                                             # as if the process had been killed
        conn.close()
    far.thread.join(5)
    assert not far.thread.is_alive() and far.ctl.held_keys == [] and far.ctl.safety.state is SafetyState.STOPPED


def test_a_frozen_assistant_stops_and_releases_everything(pair):
    far = pair(frozen_s=0.3, beat_s=30.0)                             # alive, but without a sign of life
    far.key_down("a")
    until(lambda: far.ctl.safety.state is SafetyState.STOPPED)
    assert far.ctl.held_keys == [] and "respond" in far.safety.reason


def test_a_dead_executor_reads_as_stopped(pair):
    far = pair()
    far._connect = lambda: (_ for _ in ()).throw(OSError())
    far._died()
    r = far.click(1, 1)
    assert not r.success and r.error_code == "emergency_stop" and far.safety.state is SafetyState.STOPPED and not far.safety.monitor.healthy()
    with pytest.raises(ExecutorGone):
        far.release_all()


def test_a_wrong_key_gets_nothing(pair):
    far = pair()
    with pytest.raises(Exception):
        Client(far.pipe, "AF_PIPE", authkey=b"wrong").send("calls")
    assert far.safety.state is SafetyState.RUNNING


def test_the_real_process_in_dry_run():
    """Starts it once for real: no hooks, no input, only reading."""
    far = SeparateExecutor.start(app_args={"edge": ["--x"]})
    try:
        assert far.process.pid != os.getpid() and far.dry_run and far.safety.state is SafetyState.RUNNING
        r = far.query({"action": "list_windows", "parameters": {}})
        assert r.success and isinstance(r.data["windows"], list)
        r = far.click(5, 5)
        assert r.dry_run or not r.success                             # never real
        shot = far.query({"action": "screenshot", "parameters": {"region": [0, 0, 40, 30]}})
        assert not shot.success or shot.data["capture"].image.size == (40, 30)
    finally:
        far.close()
    assert far.process.poll() == 0


def test_the_game_window_understands_what_the_real_executor_answers(pair, env):  # noqa: F811
    """Made-up executors once agreed with a mistake in games.window: here the real one answers, over the pipe."""
    from PIL import Image

    from games.window import Interrupted, WindowGame
    from screen.capture import Capture
    far = pair()
    far.ctl._capture = lambda region: Capture(Image.new("RGB", (region.width, region.height)), region, 0.0)
    with WindowGame(far, 1) as game:
        assert game.look().size == (800, 600) and far.ctl.safety.allowed_windows == {1}
        for move in (["click", 500, 500], ["right_click", 100, 100], ["key", "up"], ["drag", 100, 100, 200, 200], ["wait", 0.01]):
            before = len(env.backend.events)
            game.do(move)
            assert move[0] == "wait" or len(env.backend.events) > before, move
        assert ("move", 400, 300) in env.backend.events or any(300 in e and 400 in e for e in env.backend.events)
    assert far.ctl.safety.allowed_windows is None
    with pytest.raises(Interrupted, match="最前面"):
        WindowGame(far, 2).look()
