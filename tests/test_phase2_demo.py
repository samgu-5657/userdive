"""Mock tests for the live path of scripts/phase2_demo.py, on the fake Notepad. No real input."""
from __future__ import annotations

import importlib.util
import threading
from pathlib import Path

import pytest

from executor import SafetyState
from executor.own_tab import OwnTab
from executor.results import ActionResult
from test_executor import env  # noqa: F401 - fixture
from test_own_tab import HWND, SECRET, rig  # noqa: F401 - fixture

_spec = importlib.util.spec_from_file_location(
    "phase2_demo", Path(__file__).resolve().parents[1] / "scripts" / "phase2_demo.py")
demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo)


@pytest.fixture
def live(rig, monkeypatch):  # noqa: F811
    env, np, ctl, tab = rig  # noqa: F811
    monkeypatch.setattr(ctl, "launch_application", lambda *a: ActionResult(
        True, "launch_application", 0.0, data={"hwnd": HWND, "shared_window": True}))
    monkeypatch.setattr(ctl, "activate_application", lambda *a: ActionResult(True, "activate_application", 0.0))
    settled = OwnTab.settled_tabs                     # the fake's tabs never change: do not wait for them
    monkeypatch.setattr(OwnTab, "settled_tabs", lambda self: settled(self, quiet_s=0.0, timeout_s=0.5))
    monkeypatch.setattr(demo, "DRAG_MS", 400)
    monkeypatch.setattr(demo, "STOP_AFTER_S", 0.1)
    return env, np, ctl, lambda stop: demo.run_live(ctl, tab.path, "marker 123", stop)


@pytest.mark.parametrize("auto_stop", [False, True])
def test_demo_completes_and_leaves_the_user_tab_alone(live, auto_stop, capsys):
    env, np, ctl, run = live  # noqa: F811
    run(auto_stop)
    assert np.tabs == [[SECRET, SECRET, True]]
    assert ctl.safety.state is SafetyState.RUNNING and not ctl.held_buttons
    out = capsys.readouterr().out
    assert SECRET not in out and ("stopped as expected" in out) is auto_stop


@pytest.mark.parametrize("auto_stop", [False, True])
@pytest.mark.parametrize("halt", ["takeover", "emergency_stop"])
def test_demo_never_resumes_after_the_user_halts_it(live, auto_stop, halt):
    env, np, ctl, run = live  # noqa: F811
    t = threading.Timer(0.05, lambda: getattr(ctl.safety, halt)("user"))
    ctl_drag = ctl.drag

    def drag(*a, **k):
        t.start()
        return ctl_drag(*a, **k)
    ctl.drag = drag
    with pytest.raises(demo.DemoFailed):
        run(auto_stop)
    assert ctl.safety.state is not SafetyState.RUNNING and len(np.tabs) == 2 and env.backend.keys() == []


def test_live_demo_refuses_when_notepad_is_running(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["phase2_demo.py", "--live"])
    monkeypatch.setattr(demo.ExecutorController, "is_application_running",
                        lambda self, app: ActionResult(True, "is_application_running", 0.0, data={"running": True}))
    monkeypatch.setattr(demo.ExecutorController, "enable_live", lambda self: pytest.fail("went live"))
    assert demo.main() == 1 and "already running" in capsys.readouterr().out
