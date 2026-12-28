"""LIVE Phase 2.5 tests with SIMULATED user input (no person involved). Dedicated test windows only.

The real low-level hooks are installed. "User" input is injected by sim_input and only counts as
user input while the monitor's injected_is_user switch is on, so these tests verify the hook ->
takeover -> release path, NOT detection of physical hardware (see scripts/manual_takeover_check.py).

Do not touch mouse or keyboard while it runs. Each run writes its own report to reports/runs/.
"""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import sim_input
from protected_window import protected_window
from executor import Action, ExecutorConfig, ExecutorController, SafetyState, win32

pytestmark = [pytest.mark.live_actions,
              pytest.mark.skipif(os.environ.get("LCA_LIVE_ACTIONS") != "1",
                                 reason="live action tests need LCA_LIVE_ACTIONS=1")]
ROOT = Path(__file__).resolve().parents[2]
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
REPORT = ROOT / "reports" / "runs" / f"phase25_live_takeover_sim_{RUN_ID}.json"
WINDOW_APP = Path(__file__).with_name("win32_test_window.py")
VK = {"lbutton": 0x01, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "f13": 0x7C}
DATA: dict = {"run_id": RUN_ID, "input_source": "SIMULATED (injected events)", "tests": {}}


def ev(name, **kw):
    DATA["tests"].setdefault(name, {}).update(kw)


def wait_for(pred, timeout=2.0, poll=0.005):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(poll)
    return bool(pred())


def held():
    return {k: win32.key_is_down(v) for k, v in VK.items()}


def center(rect):
    return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def start_window(*args):
    proc = subprocess.Popen([sys.executable, str(WINDOW_APP), *args], stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline()
    assert line.startswith("READY"), line
    return proc, {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}


def stop_window(proc, hwnd):
    if win32.is_window(hwnd):
        win32.user32.PostMessageW(hwnd, win32.WM_CLOSE, 0, 0)
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


class Env:
    pass


@pytest.fixture(scope="module")
def env():
    e = Env()
    orig_fg, orig_cursor = win32.foreground(), win32.cursor_pos()
    proc_a, a = start_window()
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=False)
    ctl.safety.allowed_windows = {a["hwnd"]}
    ctl.safety.owned_windows.add(a["hwnd"])
    hk = ctl.start_hotkeys()
    DATA["hotkeys"] = {"registered": [c for c, _ in hk.registered.values()], "errors": hk.errors}
    e.ctl, e.a, e.orig_fg, e.mon = ctl, a, orig_fg, ctl.safety.monitor
    e.rect = lambda k: win32.window_rect(a[k])
    l, t, r, b = win32.client_rect_screen(a["hwnd"])
    e.empty = (r - 120, t + 250)
    yield e
    e.mon.injected_is_user = False
    ctl.release_all()
    if ctl.safety.state is SafetyState.RUNNING:
        ctl.focus_window(orig_fg, allow_repeat=True)
        sim_input.move_cursor(*orig_cursor)
    stop_window(proc_a, a["hwnd"])
    DATA["monitor"] = e.mon.stats()
    DATA["held_at_end"] = held()
    DATA["foreground_restored"] = win32.foreground() == orig_fg
    DATA["safety_events"] = ctl.safety.events[-60:]
    DATA["metrics"] = ctl.metrics.summary()
    ctl.close()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("x", encoding="utf-8") as f:
        f.write(json.dumps(DATA, ensure_ascii=False, indent=2, default=str))


@pytest.fixture(autouse=True)
def clean(env):
    if env.ctl.safety.state is not SafetyState.RUNNING:
        pytest.exit("executor is halted unexpectedly (real user input?): no further input", returncode=3)
    env.mon.injected_is_user = False
    yield
    env.mon.injected_is_user = False


def focus_a(env):
    assert env.ctl.focus_window(env.a["hwnd"], allow_repeat=True).success


def test_00_hooks_installed(env, request):
    assert env.mon.healthy(), env.mon.stats()
    focus_a(env)
    ev(request.node.name, stats=env.mon.stats())


def test_01_own_input_is_not_a_takeover(env, request):
    ctl, a = env.ctl, env.a
    before = env.mon.stats()
    ex, ey = center(env.rect("edit"))
    l, t, r, b = env.rect("list")
    results = [ctl.move_to(*env.empty, allow_repeat=True), ctl.click(ex, ey, allow_repeat=True),
               ctl.type_text("agent input 0123 中文", target_hwnd=a["hwnd"]),
               ctl.hotkey("shift", "home"), ctl.press("delete"),
               ctl.drag(l + 20, t + 20, l + 200, t + 80, duration_ms=300),
               ctl.scroll(l + 50, t + 50, -5, interval_ms=20),
               ctl.key_down("f13"), ctl.key_up("f13")]
    time.sleep(0.2)
    after = env.mon.stats()
    ev(request.node.name, results=[(x.action, x.success, x.error_code) for x in results], before=before, after=after,
       state=ctl.safety.state.value)
    assert all(x.success for x in results), [x.error for x in results if not x.success]
    assert after["agent_events"] > before["agent_events"]
    assert after["physical_events"] == before["physical_events"], "something was classified as user input"
    assert ctl.safety.state is SafetyState.RUNNING


def test_02_record_how_setcursorpos_is_seen(env, request):
    """Diagnostic: does SetCursorPos reach the hook, and flagged how? (No pass/fail on the answer.)"""
    before = env.mon.stats()
    x, y = env.empty
    sim_input.move_cursor(x + 40, y + 40)
    time.sleep(0.2)
    after = env.mon.stats()
    ev(request.node.name, physical_delta=after["physical_events"] - before["physical_events"],
       foreign_delta=after["foreign_injected_events"] - before["foreign_injected_events"])
    env.ctl.safety.resume()
    env.ctl.safety.note_cursor(win32.cursor_pos())
    env.ctl.move_to(x, y, allow_repeat=True)


def test_03_foreign_injected_input_is_ignored_by_default(env, request):
    before = env.mon.stats()
    sim_input.nudge_mouse()
    sim_input.tap(VK["shift"])
    time.sleep(0.2)
    after = env.mon.stats()
    ev(request.node.name, foreign_delta=after["foreign_injected_events"] - before["foreign_injected_events"])
    assert env.ctl.safety.state is SafetyState.RUNNING
    assert after["foreign_injected_events"] > before["foreign_injected_events"]
    env.ctl.safety.note_cursor(win32.cursor_pos())     # the nudge moved the cursor on purpose


def _long_actions(env):
    l, t, r, b = env.rect("list")
    return {
        "drag": Action("drag", {"x": l + 10, "y": t + 10, "end_x": l + 300, "end_y": t + 200,
                                "duration_ms": 5000, "allow_repeat": True}),
        "scroll": Action("scroll", {"x": l + 50, "y": t + 50, "amount": -50, "interval_ms": 100,
                                    "allow_repeat": True}),
        "type_text": Action("type_text", {"text": "x" * 400, "interval_ms": 20, "allow_repeat": True}),
    }


@pytest.mark.parametrize("name,source", [("drag", "mouse"), ("drag", "key"), ("scroll", "mouse"),
                                         ("scroll", "key"), ("type_text", "mouse"), ("type_text", "key")])
def test_04_simulated_user_input_interrupts_long_action(env, request, name, source):
    ctl = env.ctl
    focus_a(env)
    if name == "type_text":
        assert ctl.click(*center(env.rect("edit")), allow_repeat=True).success
    else:
        assert ctl.move_to(*env.empty, allow_repeat=True).success
    assert ctl.key_down("f13", allow_repeat=True).success
    action = _long_actions(env)[name]
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.execute(action)))
    th.start()
    time.sleep(0.4)
    env.mon.injected_is_user = True
    env.mon.clear_marks()
    t0 = time.perf_counter()
    if source == "mouse":
        sim_input.nudge_mouse(60, 40)
    else:
        sim_input.tap(VK["shift"])
    th.join(8)
    latency = time.perf_counter() - t0
    env.mon.injected_is_user = False
    wait_for(lambda: not any(held().values()))
    r, after = out["r"], held()
    write = ctl.click(*env.empty, allow_repeat=True).error_code
    read = ctl.list_windows().success
    ctl.safety.resume()
    ev(request.node.name, result=r.error_code, interrupt_latency_s=round(latency, 4), held_after=after,
       next_write=write, read_ok=read)
    assert r.error_code == "user_takeover" and not any(after.values()), (r, after)
    assert write == "user_takeover" and read and latency < 0.5


def test_04b_slow_even_movement_during_drag_is_detected(env, request):
    """1 px per 20 ms while the agent moves the cursor every 16 ms (was never detected before M1)."""
    ctl = env.ctl
    focus_a(env)
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.execute(_long_actions(env)["drag"])))
    th.start()
    time.sleep(0.4)
    env.mon.injected_is_user = True
    env.mon.clear_marks()
    t0, sent = time.perf_counter(), 0
    while th.is_alive() and sent < 100:
        sim_input.nudge_mouse(1, 0)
        sent += 1
        th.join(0.02)
    latency = time.perf_counter() - t0
    env.mon.injected_is_user = False
    th.join(8)
    r, after = out["r"], held()
    ctl.safety.resume()
    ev(request.node.name, result=r.error_code, px_sent=sent, latency_s=round(latency, 4), held_after=after)
    assert r.error_code == "user_takeover" and sent <= 15 and not any(after.values()), (r.error_code, sent, after)


def test_05_idle_simulated_input_releases_held_key_and_button(env, request):
    ctl = env.ctl
    focus_a(env)
    assert ctl.move_to(*env.empty, allow_repeat=True).success
    assert ctl.key_down("shift", allow_repeat=True).success and ctl.mouse_down(allow_repeat=True).success
    before = held()
    env.mon.injected_is_user = True
    t0 = time.perf_counter()
    sim_input.tap(0x7E)                                  # F15: harmless
    released = wait_for(lambda: not held()["shift"] and not held()["lbutton"])
    latency = time.perf_counter() - t0
    env.mon.injected_is_user = False
    state = ctl.safety.state
    ctl.safety.resume()
    ev(request.node.name, held_before=before, released=released, latency_s=round(latency, 4), state=state.value)
    assert before["shift"] and before["lbutton"] and released and state is SafetyState.TAKEOVER


def test_06_execute_many_is_cancelled_even_after_resume(env, request):
    ctl = env.ctl
    focus_a(env)
    assert ctl.click(*center(env.rect("edit")), allow_repeat=True).success
    env.mon.injected_is_user = True

    def user_then_resume():
        time.sleep(0.3)
        sim_input.tap(0x7E)
        wait_for(lambda: ctl.safety.state is SafetyState.TAKEOVER)
        ctl.safety.resume()

    th = threading.Thread(target=user_then_resume)
    th.start()
    res = ctl.execute_many([{"action": "wait", "parameters": {"ms": 800}},
                            {"action": "type_text", "parameters": {"text": "must not appear"}},
                            {"action": "list_windows"}], stop_on_error=False)
    th.join()
    codes = [r.error_code for r in res]
    ev(request.node.name, codes=codes, edit_text=win32.get_control_text(env.a["edit"]))
    assert codes[1] == "cancelled" and res[2].success
    assert "must not appear" not in (win32.get_control_text(env.a["edit"]) or "")


def test_07_pause_hotkey_with_keys_counted_as_user_input(env, request):
    """The hotkey's own key presses trigger a takeover first; the toggle must not resume it."""
    ctl = env.ctl
    focus_a(env)
    env.mon.injected_is_user = True
    sim_input.hotkey(0x50)
    time.sleep(0.4)
    first = ctl.safety.state
    time.sleep(1.6)                                      # beyond the auto-repeat window
    sim_input.hotkey(0x50)
    time.sleep(0.4)
    second = ctl.safety.state
    env.mon.injected_is_user = False
    ctl.safety.resume()
    ev(request.node.name, after_first=first.value, after_second=second.value)
    assert first is SafetyState.TAKEOVER and second is SafetyState.RUNNING


def test_08_emergency_stop_hotkey_releases(env, request):
    ctl = env.ctl
    focus_a(env)
    assert ctl.move_to(*env.empty, allow_repeat=True).success
    assert ctl.key_down("f13", allow_repeat=True).success and ctl.mouse_down(allow_repeat=True).success
    sim_input.hotkey(0x53)
    stopped = wait_for(lambda: ctl.safety.state is SafetyState.STOPPED)
    wait_for(lambda: not held()["f13"] and not held()["lbutton"])
    after = held()
    ctl.safety.reset()
    ev(request.node.name, stopped=stopped, held_after=after)
    assert stopped and not after["f13"] and not after["lbutton"]


# ------------------------------------------------------------------ Alt fallback, really sending Alt
@pytest.fixture
def two_windows(env):
    ctl = env.ctl
    focus_a(env)
    proc_b, b = start_window()
    ctl.safety.allowed_windows = {env.a["hwnd"], b["hwnd"]}

    def alt_only(on: bool):
        """Disable the other focus methods (instance overrides) so only Alt can move the focus."""
        for name in ("_direct", "_attach", "_switch"):
            if on:
                ctl._windows.__dict__[name] = lambda h: None
            else:
                ctl._windows.__dict__.pop(name, None)

    yield env, b, alt_only
    alt_only(False)
    ctl.safety.allowed_windows = {env.a["hwnd"]}
    stop_window(proc_b, b["hwnd"])
    focus_a(env)


def _attempt(env, hwnd):
    sent = env.ctl._backend.sent
    r = env.ctl.focus_window(hwnd, allow_repeat=True)
    return {"success": r.success, "code": r.error_code, "method": r.data.get("method"),
            "events_sent": env.ctl._backend.sent - sent, "foreground_is_target": win32.foreground() == hwnd}


def test_09_alt_allowed_foreground(two_windows, request):
    env, b, alt_only = two_windows
    focus_a(env)
    alt_only(True)
    res = _attempt(env, b["hwnd"])
    ev(request.node.name, **res)
    assert res["method"] == "alt_key" and res["events_sent"] == 2 and res["foreground_is_target"], res


@pytest.mark.parametrize("case", ["protected_app", "security_window", "not_allowed", "paused", "takeover", "no_guard"])
def test_10_alt_refused(two_windows, request, case):
    env, b, alt_only = two_windows
    ctl = env.ctl
    a = env.a["hwnd"]
    extra = None
    target = b["hwnd"]
    stack = contextlib.ExitStack()
    try:
        if case == "protected_app":
            hwnd = stack.enter_context(protected_window(ctl))
            ctl.safety.allowed_windows = None
            assert ctl.focus_window(hwnd, allow_repeat=True).success
        elif case == "security_window":
            extra = start_window("--title", "Windows Security")
            ctl.safety.allowed_windows = {a, b["hwnd"], extra[1]["hwnd"]}
            assert ctl.focus_window(extra[1]["hwnd"], allow_repeat=True).success
        elif case == "not_allowed":
            assert ctl.focus_window(b["hwnd"], allow_repeat=True).success
            ctl.safety.allowed_windows = {a}             # the foreground window (B) is not allowed
            target = a
        else:
            focus_a(env)
        alt_only(True)
        if case == "paused":
            ctl.safety.pause("test")
        if case == "takeover":
            ctl.safety.takeover("test")
        if case == "no_guard":
            monkey_guard, ctl._windows.alt_guard = ctl._windows.alt_guard, None
        res = _attempt(env, target)
    finally:
        if case == "no_guard" and ctl._windows.alt_guard is None:
            ctl._windows.alt_guard = monkey_guard
        if ctl.safety.state is not SafetyState.RUNNING and case in ("paused", "takeover"):
            ctl.safety.resume()
        alt_only(False)
        ctl.safety.allowed_windows = {a, b["hwnd"]}
        if extra:
            stop_window(extra[0], extra[1]["hwnd"])
        stack.close()
    ev(request.node.name, **res)
    assert res["events_sent"] == 0 and not res["success"], res
