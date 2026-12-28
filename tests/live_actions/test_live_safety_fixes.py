"""LIVE verification of the Phase 2 safety fixes on dedicated test windows only.

    $env:LCA_LIVE_ACTIONS = "1"; .venv\\Scripts\\python.exe -m pytest -x -m live_actions tests\\live_actions\\test_live_safety_fixes.py

Never launches or closes Notepad and never uses the clipboard. Every live controller has an allowlist
of test-window handles. "User moved the mouse" is simulated with SetCursorPos. Each run writes its own
report to reports/runs/. Run with -x: any failure (e.g. a real takeover) stops all further input.
"""
from __future__ import annotations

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
from executor import AppSpec, ExecutorConfig, ExecutorController, SafetyState, win32
from executor.applications import ApplicationManager

pytestmark = [pytest.mark.live_actions,
              pytest.mark.skipif(os.environ.get("LCA_LIVE_ACTIONS") != "1",
                                 reason="live action tests need LCA_LIVE_ACTIONS=1")]
ROOT = Path(__file__).resolve().parents[2]
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
REPORT = ROOT / "reports" / "runs" / f"phase2_live_safety_fixes_{RUN_ID}.json"
WINDOW_APP = Path(__file__).with_name("win32_test_window.py")
VK_LBUTTON, VK_SHIFT, VK_CONTROL, VK_MENU, VK_F13 = 0x01, 0x10, 0x11, 0x12, 0x7C
DATA: dict = {"run_id": RUN_ID, "tests": {}}


def ev(name: str, **kw) -> None:
    DATA["tests"].setdefault(name, {}).update(kw)


def wait_for(pred, timeout=2.0, poll=0.01):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = pred()
        if v:
            return v
        time.sleep(poll)
    return pred()


def center(rect):
    return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def title_counts(hwnd):
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", win32.window_text(hwnd))}


def held() -> dict:
    return {k: win32.key_is_down(vk) for k, vk in (("lbutton", VK_LBUTTON), ("shift", VK_SHIFT),
                                                   ("ctrl", VK_CONTROL), ("alt", VK_MENU), ("f13", VK_F13))}


def clipboard_seq() -> int:
    return ctypes.windll.user32.GetClipboardSequenceNumber()


def inject_hotkey(vk: int) -> None:
    """Press Ctrl+Alt+Shift+<vk> the way a user would (global hotkey path)."""
    sim_input.hotkey(vk)


def start_window(*args: str):
    proc = subprocess.Popen([sys.executable, str(WINDOW_APP), *args], stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline()
    assert line.startswith("READY"), line
    return proc, {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}


def stop_window(proc, hwnd) -> None:
    if win32.is_window(hwnd):
        win32.user32.PostMessageW(hwnd, win32.WM_CLOSE, 0, 0)
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


class SpyBackend:
    """Records key events instead of sending them."""

    def __init__(self):
        self.events: list = []

    def key_events(self, ev_):
        self.events.append(list(ev_))


class Env:
    pass


@pytest.fixture(scope="module")
def env():
    e = Env()
    orig_fg, orig_cursor, seq0 = win32.foreground(), win32.cursor_pos(), clipboard_seq()
    proc, h = start_window()
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=False)
    assert ctl.config.text_input_method == "unicode"           # clipboard input stays off
    ctl.safety.allowed_windows = {h["hwnd"]}
    ctl.safety.owned_windows.add(h["hwnd"])
    hk = ctl.start_hotkeys()
    DATA["hotkeys"] = {"registered": [c for c, _ in hk.registered.values()], "errors": hk.errors}
    DATA["original_foreground"] = {"hwnd": orig_fg, "title": win32.window_text(orig_fg)}
    DATA["text_input_method"] = ctl.config.text_input_method
    e.ctl, e.h, e.orig_fg = ctl, h, orig_fg
    e.rects = {k: win32.window_rect(v) for k, v in h.items()}
    l, t, r, b = win32.client_rect_screen(h["hwnd"])
    e.empty = (r - 120, t + 250)                               # blank client area of the test window
    t0 = time.perf_counter()
    yield e
    ctl.release_all()
    halted = ctl.safety.state is not SafetyState.RUNNING
    DATA["unexpected_halt_at_end"] = halted
    if not halted:                                             # never fight a user who has taken over
        try:
            assert ctl.focus_window(orig_fg, allow_repeat=True).success   # while our window is still in front
        except Exception as ex:  # noqa: BLE001
            DATA["restore_error"] = str(ex)
        sim_input.move_cursor(*orig_cursor)
    stop_window(proc, h["hwnd"])
    ctl.close()
    time.sleep(0.1)
    DATA["restored_foreground"] = win32.foreground() == orig_fg
    DATA["foreground_at_end"] = win32.window_text(win32.foreground())
    DATA["held_at_end"] = held()
    DATA["clipboard_unchanged"] = clipboard_seq() == seq0
    DATA["suite_seconds"] = round(time.perf_counter() - t0, 2)
    DATA["metrics"] = ctl.metrics.summary()
    DATA["safety_events"] = ctl.safety.events[-60:]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("x", encoding="utf-8") as f:              # "x": never overwrite a report
        f.write(json.dumps(DATA, ensure_ascii=False, indent=2, default=str))


@pytest.fixture(autouse=True)
def halt_guard(env, request):
    if env.ctl.safety.state is not SafetyState.RUNNING:
        pytest.exit("executor is halted (user takeover or stop): no further input", returncode=3)
    t0 = time.perf_counter()
    yield
    ev(request.node.name, seconds=round(time.perf_counter() - t0, 3))


def test_00_focus_test_window(env, request):
    r = env.ctl.focus_window(env.h["hwnd"])
    assert r.success and win32.foreground() == env.h["hwnd"], r
    ev(request.node.name, method=r.data["method"], ms=r.duration_ms)


def _hold(env, key: str):
    ctl = env.ctl
    assert ctl.move_to(*env.empty, allow_repeat=True).success
    assert ctl.key_down(key, target_hwnd=env.h["hwnd"], allow_repeat=True).success
    assert ctl.mouse_down("left", allow_repeat=True).success
    before = wait_for(lambda: held()["lbutton"] and held()[key] and held())
    assert before and before["lbutton"] and before[key], held()
    return before


def test_01_pause_releases_keys_and_buttons(env, request):
    before = _hold(env, "shift")
    env.ctl.safety.pause("live test")
    wait_for(lambda: not any(held().values()))
    after = held()
    refused = env.ctl.click(*env.empty, allow_repeat=True)
    env.ctl.safety.resume()
    assert not any(after.values()), after
    assert refused.error_code == "paused"
    ev(request.node.name, held_before=before, held_after=after, next_write=refused.error_code)


def test_02_detected_takeover_releases_keys_and_buttons(env, request):
    before = _hold(env, "shift")
    x, y = env.empty
    sim_input.move_cursor(x + 60, y + 30)                       # simulated user movement
    r = env.ctl.move_to(x, y, allow_repeat=True)
    wait_for(lambda: not any(held().values()))
    after = held()
    env.ctl.safety.resume()
    assert r.error_code == "user_takeover" and not any(after.values()), (r, after)
    ev(request.node.name, held_before=before, held_after=after, detected_by=r.error_code, ms=r.duration_ms)


def test_03_pause_hotkey_releases_and_resumes(env, request):
    assert "ctrl+alt+shift+p" in DATA["hotkeys"]["registered"], DATA["hotkeys"]
    before = _hold(env, "f13")                                 # f13: not touched by the hotkey itself
    t0 = time.perf_counter()
    inject_hotkey(0x50)
    assert wait_for(lambda: env.ctl.safety.state is SafetyState.TAKEOVER)
    latency = time.perf_counter() - t0
    wait_for(lambda: not any(held().values()))
    after = held()
    inject_hotkey(0x50)
    resumed = bool(wait_for(lambda: env.ctl.safety.state is SafetyState.RUNNING))
    assert not after["lbutton"] and not after["f13"] and resumed, (after, env.ctl.safety.state)
    ev(request.node.name, held_before=before, held_after=after, latency_s=round(latency, 4), resumed=resumed)


def test_04_emergency_stop_releases_and_refuses_everything(env, request):
    before = _hold(env, "f13")
    t0 = time.perf_counter()
    inject_hotkey(0x53)
    assert wait_for(lambda: env.ctl.safety.state is SafetyState.STOPPED)
    latency = time.perf_counter() - t0
    wait_for(lambda: not any(held().values()))
    after = held()
    write = env.ctl.click(*env.empty, allow_repeat=True).error_code
    read = env.ctl.list_windows().error_code                   # default: reads refused after a stop
    env.ctl.safety.reset()
    assert not after["lbutton"] and not after["f13"], after
    assert write == read == "emergency_stop"
    ev(request.node.name, held_before=before, held_after=after, latency_s=round(latency, 4), write=write, read=read)


@pytest.mark.parametrize("halt,code", [("pause", "paused"), ("takeover", "user_takeover")])
def test_05_reads_work_and_writes_are_refused_while_halted(env, request, halt, code):
    ctl, h = env.ctl, env.h
    hwnd = h["hwnd"]
    folder = ROOT / "reports" / "runs" / f"_must_not_exist_{RUN_ID}_{halt}"
    launched: list = []
    real_popen, ctl._apps._popen = ctl._apps._popen, lambda *a, **k: launched.append(a)   # never really launch
    getattr(ctl.safety, halt)("live test")
    try:
        def x(action, **p):
            return ctl.execute({"action": action, "parameters": p})

        reads = {
            "list_windows": ctl.list_windows(), "get_active_window": ctl.get_active_window(),
            "get_window_bounds": ctl.get_window_bounds(hwnd),
            "uia_find": x("uia_find", hwnd=hwnd, control_type="Button"),
            "uia_tree": x("uia_tree", hwnd=hwnd, max_depth=2),
            "uia_get_state": x("uia_get_state", hwnd=hwnd, automation_id="101"),
            "uia_get_text": x("uia_get_text", hwnd=hwnd, automation_id="101"),
            "find_application": ctl.find_application("edge"),
            "is_application_running": ctl.is_application_running("edge"),
            "file_list": x("file_list", path=str(ROOT / "config")),
            "file_find": x("file_find", root=str(ROOT / "config"), pattern="*.toml"),
        }
        before = (win32.cursor_pos(), win32.foreground(), title_counts(hwnd), win32.get_control_text(h["edit"]))
        bx, by = center(env.rects["button"])
        writes = {
            "move": ctl.move_to(bx, by), "click": ctl.click(bx, by), "type_text": ctl.type_text("nope"),
            "press": ctl.press("enter"), "hotkey": ctl.hotkey("ctrl", "a"), "scroll": ctl.scroll(bx, by, -3),
            "mouse_down": ctl.mouse_down("left"), "key_down": ctl.key_down("shift"),
            "focus_window": ctl.focus_window(hwnd), "minimize_window": ctl.minimize_window(hwnd),
            "close_window": ctl.close_window(hwnd),
            "uia_invoke": x("uia_invoke", hwnd=hwnd, name="Click Me"),
            "uia_set_value": x("uia_set_value", hwnd=hwnd, automation_id="101", value="nope"),
            "uia_click": x("uia_click", hwnd=hwnd, name="Click Me"),
            "file_create_folder": x("file_create_folder", path=str(folder)),
            "launch_application": ctl.launch_application("edge"),
        }
        time.sleep(0.2)
        after = (win32.cursor_pos(), win32.foreground(), title_counts(hwnd), win32.get_control_text(h["edit"]))
    finally:
        ctl.safety.resume()
        ctl._apps._popen = real_popen
    ev(request.node.name,
       reads={k: {"success": r.success, "ms": r.duration_ms, "error": r.error} for k, r in reads.items()},
       writes={k: r.error_code for k, r in writes.items()}, desktop_unchanged=before == after,
       launch_calls=len(launched), folder_created=folder.exists())
    assert all(r.success for r in reads.values()), {k: r.error for k, r in reads.items() if not r.success}
    assert {r.error_code for r in writes.values()} == {code}, {k: r.error_code for k, r in writes.items()}
    assert before == after and not launched and not folder.exists() and not any(held().values())


def test_06_takeover_detected_during_long_typing(env, request):
    ctl, h = env.ctl, env.h
    assert ctl.execute({"action": "uia_set_value",
                        "parameters": {"hwnd": h["hwnd"], "automation_id": "101", "value": ""}}).success
    ex, ey = center(env.rects["edit"])
    assert ctl.click(ex, ey, allow_repeat=True).success
    control = ctl.type_text("no mouse movement 0123456789 ", interval_ms=2, target_hwnd=h["hwnd"])
    assert control.success, control                            # negative control: no false takeover
    assert ctl.execute({"action": "uia_set_value", "parameters": {
        "hwnd": h["hwnd"], "automation_id": "101", "value": "", "allow_repeat": True}}).success
    assert ctl.click(ex, ey, allow_repeat=True).success
    assert ctl.key_down("f13", target_hwnd=h["hwnd"], allow_repeat=True).success
    text = "abcdefghij" * 40
    out: dict = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.type_text(text, interval_ms=10,
                                                                           target_hwnd=h["hwnd"])))
    th.start()
    time.sleep(0.5)
    t0 = time.perf_counter()
    sim_input.move_cursor(ex + 150, ey + 120)                   # simulated user movement during typing
    th.join(8)
    latency = time.perf_counter() - t0
    r = out["r"]
    time.sleep(0.2)
    typed = len(win32.get_control_text(h["edit"]) or "")
    state, after = ctl.safety.state, held()
    refused = ctl.click(ex, ey, allow_repeat=True).error_code
    ctl.safety.resume()
    ev(request.node.name, result=r.error_code, typed=typed, of=len(text), stop_latency_s=round(latency, 4),
       held_after=after, next_write=refused, control_chars=control.data["chars"])
    assert r.error_code == "user_takeover" and state is SafetyState.TAKEOVER, r
    assert 0 < typed < len(text) and not any(after.values()) and refused == "user_takeover"


def test_07_dry_run_has_no_real_effect(env, request):
    h = env.h
    hwnd = h["hwnd"]
    dry = ExecutorController(ExecutorConfig.load())
    assert dry.dry_run
    dry.safety.owned_windows.add(hwnd)
    launched: list = []
    dry._apps._popen = lambda *a, **k: launched.append(a)
    folder = ROOT / "reports" / "runs" / f"_must_not_exist_{RUN_ID}_dry"
    snap = lambda: (win32.cursor_pos(), win32.foreground(), title_counts(hwnd),  # noqa: E731
                    win32.get_control_text(h["edit"]), win32.is_window(hwnd), clipboard_seq(), held())
    before = snap()
    bx, by = center(env.rects["button"])

    def x(action, **p):
        return dry.execute({"action": action, "parameters": p})

    results = {
        "click": dry.click(bx, by), "mouse_down": dry.mouse_down("left"), "key_down": dry.key_down("shift"),
        "type_text": dry.type_text("dry"), "hotkey": dry.hotkey("ctrl", "a"), "scroll": dry.scroll(bx, by, -3),
        "minimize_window": dry.minimize_window(hwnd), "close_window": dry.close_window(hwnd),
        "uia_invoke": x("uia_invoke", hwnd=hwnd, name="Click Me"),
        "uia_set_value": x("uia_set_value", hwnd=hwnd, automation_id="101", value="dry"),
        "file_create_folder": x("file_create_folder", path=str(folder)),
        "launch_application": dry.launch_application("edge"),
    }
    time.sleep(0.2)
    after = snap()
    ev(request.node.name, results={k: {"success": r.success, "dry_run": r.dry_run, "error": r.error}
                                   for k, r in results.items()},
       desktop_unchanged=before == after, launch_calls=len(launched), folder_created=folder.exists())
    assert all(r.success and r.dry_run for r in results.values()), results
    assert before == after and not launched and not folder.exists()


def test_08_window_with_other_tabs_is_not_owned(env, request):
    """Stand-in for a tabbed app (no Notepad): our own window with a native tab control."""
    ctl = env.ctl
    pyw = Path(sys.executable).with_name("pythonw.exe")
    real_apps = ctl._apps
    others = lambda: [w for w in ctl._windows.find_windows(class_name="LCATestWindow")  # noqa: E731
                      if w.hwnd != env.h["hwnd"]]
    out = {}
    try:
        for tabs in (2, 1):
            spec = AppSpec("lca_tabs", "LCA tabs", paths=[str(pyw)], args=[str(WINDOW_APP), "--tabs", str(tabs)],
                           process_names=["pythonw.exe"], window_classes=["LCATestWindow"], tabbed=True)
            ctl._apps = ctl._validator.apps = ApplicationManager({"lca_tabs": spec}, ctl._windows)
            r = ctl.launch_application("lca_tabs", allow_repeat=True)
            assert r.success, r
            hwnd = r.data["hwnd"]
            owned = hwnd in ctl.safety.owned_windows
            c = ctl.close_window(hwnd, allow_repeat=True)
            out[tabs] = {"tabs_seen": r.data.get("tabs"), "shared_window": r.data["shared_window"], "owned": owned,
                         "close": c.error_code or ("closed" if c.data.get("closed") else "not closed"),
                         "still_open": win32.is_window(hwnd), "launch_ms": r.data["duration_ms"]}
            for w in others():
                win32.user32.PostMessageW(w.hwnd, win32.WM_CLOSE, 0, 0)
            assert wait_for(lambda: not others(), 5)
    finally:
        ctl._apps = ctl._validator.apps = real_apps
        for w in others():
            win32.user32.PostMessageW(w.hwnd, win32.WM_CLOSE, 0, 0)
    ev(request.node.name, cases=out)
    assert out[2]["shared_window"] and not out[2]["owned"] and out[2]["close"] == "confirmation_required"
    assert out[2]["still_open"] and len(out[2]["tabs_seen"]) == 2
    assert not out[1]["shared_window"] and out[1]["owned"] and out[1]["close"] == "closed"


def test_09_security_prompt_window_blocks_input_and_alt(env, request):
    """Our own window titled like a security prompt (a real UAC prompt cannot be tested)."""
    ctl = env.ctl
    proc, h2 = start_window("--title", "Windows Security")
    spy = SpyBackend()
    try:
        ctl.safety.allowed_windows = {env.h["hwnd"], h2["hwnd"]}    # so only the consent check can block
        if win32.foreground() != h2["hwnd"]:
            assert ctl.focus_window(h2["hwnd"], allow_repeat=True).success
        assert win32.foreground() == h2["hwnd"]
        guard = ctl._alt_fallback_allowed()
        real_backend, ctl._windows.backend = ctl._windows.backend, spy
        ctl._windows._alt(env.h["hwnd"])
        ctl._windows.backend = real_backend
        bx, by = center(win32.window_rect(h2["button"]))
        res = {"click": ctl.click(bx, by, allow_repeat=True), "type_text": ctl.type_text("nope"),
               "press": ctl.press("enter", allow_repeat=True),
               "uia_invoke": ctl.execute({"action": "uia_invoke",
                                          "parameters": {"hwnd": h2["hwnd"], "name": "Click Me",
                                                         "allow_repeat": True}})}
        text = win32.get_control_text(h2["edit"])
        title = win32.window_text(h2["hwnd"])
    finally:
        ctl.safety.allowed_windows = {env.h["hwnd"]}
        stop_window(proc, h2["hwnd"])
    ev(request.node.name, alt_allowed=guard, alt_events_sent=len(spy.events),
       results={k: {"code": r.error_code, "error": r.error} for k, r in res.items()},
       edit_text=text, title_unchanged=title == "Windows Security")
    assert guard is False and spy.events == []
    assert all(r.error_code == "blocked" and "consent" in r.error for r in res.values()), res
    assert text == "" and title == "Windows Security"
    assert ctl.focus_window(env.h["hwnd"], allow_repeat=True).success


def test_10_no_alt_into_protected_window_and_focus_from_background(env, request):
    dry = ExecutorController(ExecutorConfig.load())            # dry-run: cannot send anything
    with protected_window(env.ctl, dry) as protected:
        _check_protected_window(env, request, dry, protected)


def _check_protected_window(env, request, dry, protected):
    ctl, hwnd = env.ctl, env.h["hwnd"]
    to_protected = ctl.focus_window(protected)
    assert to_protected.success and win32.foreground() == protected, to_protected
    spy = SpyBackend()
    try:
        ctl.safety.allowed_windows = None                      # so only the protected-process rule can block
        guard_protected = ctl._alt_fallback_allowed()
        real_backend, ctl._windows.backend = ctl._windows.backend, spy
        ctl._windows._alt(hwnd)
        ctl._windows.backend = real_backend
        still_protected = win32.foreground() == protected
        px, py = center(win32.client_rect_screen(protected))
        dry_click = dry.click(px, py)
    finally:
        ctl.safety.allowed_windows = {hwnd}
    # Real focus switch while a protected window is in front (the Alt fallback must stay unused).
    back = ctl.focus_window(hwnd, allow_repeat=True)
    ev(request.node.name, to_protected_method=to_protected.data.get("method"), alt_allowed_with_protected_front=guard_protected,
       alt_events_sent=len(spy.events), dry_click_on_protected=dry_click.error_code,
       dry_click_error=dry_click.error, focus_back={"success": back.success, "method": back.data.get("method"),
                                                    "error": back.error, "ms": back.duration_ms})
    assert guard_protected is False and spy.events == [] and still_protected
    assert back.success and win32.foreground() == hwnd, back
    allowed_on_test_window = ctl._alt_fallback_allowed()
    ctl.safety.pause("live test")
    allowed_while_paused = ctl._alt_fallback_allowed()
    ctl.safety.resume()
    ev(request.node.name, alt_allowed_with_test_window_front=allowed_on_test_window,
       alt_allowed_while_paused=allowed_while_paused)
    assert allowed_on_test_window is True and allowed_while_paused is False
