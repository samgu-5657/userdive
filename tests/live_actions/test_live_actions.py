"""LIVE executor tests: real mouse / keyboard / window / UIA operations.

Run only when explicitly enabled:
    $env:LCA_LIVE_ACTIONS = "1"; .venv\\Scripts\\python.exe -m pytest -m live_actions tests\\live_actions

Input goes only to windows these tests create: a dedicated Win32 test window and a Notepad
window opened on a temp file. Every action runs with an allowlist of those window handles, so a
focus failure can never send input to another application. The original foreground window and
cursor position are restored at the end. Notepad tests are skipped if Notepad is already running.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

import sim_input
from executor import ExecutorController, ExecutorConfig, SafetyState, win32

pytestmark = [pytest.mark.live_actions,
              pytest.mark.skipif(os.environ.get("LCA_LIVE_ACTIONS") != "1",
                                 reason="live action tests need LCA_LIVE_ACTIONS=1")]
ROOT = Path(__file__).resolve().parents[2]
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
REPORT = ROOT / "reports" / "runs" / f"phase2_live_actions_{RUN_ID}.json"   # one file per run, never overwritten
WINDOW_APP = Path(__file__).with_name("win32_test_window.py")
LB_GETTOPINDEX, LB_GETCURSEL, EM_GETSEL = 0x018E, 0x0188, 0x00B0
DATA: dict = {"steps": {}}


def rec(name, result=None, **kw):
    entry = dict(kw)
    if result is not None:
        entry.update(success=result.success, duration_ms=result.duration_ms, error=result.error,
                     error_code=result.error_code)
    DATA["steps"][name] = entry


def title_counts(hwnd):
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", win32.window_text(hwnd))}


def center(rect):
    return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def wait_for(pred, timeout=3.0, poll=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = pred()
        if v:
            return v
        time.sleep(poll)
    return pred()


@pytest.fixture(scope="module")
def tw():
    orig_fg = win32.foreground()
    orig_cursor = win32.cursor_pos()
    proc = subprocess.Popen([sys.executable, str(WINDOW_APP)], stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline()
    m = dict(re.findall(r"(\w+)=(\d+)", line))
    assert line.startswith("READY"), line
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=False)     # live mode, explicitly
    h = {k: int(v) for k, v in m.items()}
    ctl.safety.allowed_windows = {h["hwnd"]}
    ctl.safety.owned_windows.add(h["hwnd"])
    hk = ctl.start_hotkeys()
    DATA["hotkeys"] = {"registered": [c for c, _ in hk.registered.values()], "errors": hk.errors}
    DATA["original_foreground"] = {"hwnd": orig_fg, "title": win32.window_text(orig_fg)}

    class NS:
        pass

    ns = NS()
    ns.ctl, ns.h, ns.proc = ctl, h, proc
    ns.rects = {k: win32.window_rect(v) for k, v in h.items()}
    yield ns
    ctl.release_all()
    halted = ctl.safety.state is not SafetyState.RUNNING
    DATA["unexpected_halt_at_end"] = halted
    if not halted:                                # never fight a user who has taken over
        try:
            assert ctl.focus_window(orig_fg, allow_repeat=True).success     # restore while our test window is still in front
        except Exception as e:  # noqa: BLE001
            DATA["restore_error"] = str(e)
        sim_input.move_cursor(*orig_cursor)
    if win32.is_window(h["hwnd"]):
        win32.user32.PostMessageW(h["hwnd"], win32.WM_CLOSE, 0, 0)
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()
    ctl.close()
    time.sleep(0.1)
    DATA["restored_foreground"] = win32.foreground() == orig_fg
    DATA["foreground_at_end"] = win32.window_text(win32.foreground())
    DATA["metrics"] = ctl.metrics.summary()
    DATA["input_backend"] = {"moves": ctl._backend.moves, "setcursor_corrections": ctl._backend.corrections}
    DATA["input_monitor"] = ctl.safety.monitor.stats()
    DATA["safety_events"] = ctl.safety.events[-30:]
    DATA["run_id"] = RUN_ID
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(DATA, ensure_ascii=False, indent=2, default=str)
    with REPORT.open("x", encoding="utf-8") as f:     # "x": never overwrite a report
        f.write(payload)


@pytest.fixture(autouse=True)
def halt_guard(tw):
    if tw.ctl.safety.state is not SafetyState.RUNNING:
        pytest.exit("executor is halted (user takeover or stop): no further input", returncode=3)
    yield


def test_01_read_only_window_queries(tw):
    ctl = tw.ctl
    a = ctl.get_active_window()
    lw = ctl.list_windows()
    b = ctl.get_window_bounds(tw.h["hwnd"])
    assert a.success and a.data["window"] is not None
    assert lw.success and any(w["hwnd"] == tw.h["hwnd"] for w in lw.data["windows"])
    assert b.success and b.data["client"][2] > b.data["client"][0]
    rec("get_active_window", a, title=a.data["window"]["title"], process=a.data["window"]["process_name"])
    rec("list_windows", lw, count=lw.data["count"])
    rec("get_window_bounds", b, bounds=b.data)


def test_02_dry_run_does_not_touch_desktop(tw):
    dry = ExecutorController(ExecutorConfig.load())     # default config -> dry run
    assert dry.dry_run
    before_cursor, before_fg, before = win32.cursor_pos(), win32.foreground(), title_counts(tw.h["hwnd"])
    bx, by = center(tw.rects["button"])
    results = [dry.click(bx, by), dry.type_text("dry run text"), dry.hotkey("ctrl", "a"),
               dry.focus_window(tw.h["hwnd"]), dry.scroll(bx, by, -3)]
    time.sleep(0.2)
    assert all(r.success and r.dry_run for r in results), results
    assert win32.cursor_pos() == before_cursor and win32.foreground() == before_fg
    assert title_counts(tw.h["hwnd"]) == before and win32.get_control_text(tw.h["edit"]) == ""
    rec("dry_run", cursor_unchanged=True, foreground_unchanged=True, counters_unchanged=True,
        actions=[r.action for r in results])


def test_03_focus_test_window(tw):
    r = tw.ctl.focus_window(tw.h["hwnd"])
    assert r.success and win32.foreground() == tw.h["hwnd"], r
    rec("focus_window", r, method=r.data.get("method"))


def test_04_mouse_move_is_pixel_exact(tw):
    l, t, rr, b = win32.client_rect_screen(tw.h["hwnd"])
    pts = [(l + 10, t + 10), (rr - 11, t + 10), (l + 10, b - 11), (rr - 11, b - 11), ((l + rr) // 2, (t + b) // 2),
           (l + 333, t + 222)]
    times, misses = [], []
    for x, y in pts:
        r = tw.ctl.move_to(x, y)
        assert r.success, r
        times.append(r.duration_ms)
        if win32.cursor_pos() != (x, y):
            misses.append(((x, y), win32.cursor_pos()))
    assert not misses
    rec("move_to", points=len(pts), exact=len(pts) - len(misses), ms=times)


def test_05_click_button(tw):
    before = title_counts(tw.h["hwnd"])["clicks"]
    r = tw.ctl.click(*center(tw.rects["button"]))
    assert r.success, r
    assert wait_for(lambda: title_counts(tw.h["hwnd"])["clicks"] == before + 1)
    rec("click", r, counter=title_counts(tw.h["hwnd"]))


def test_06_double_and_right_click(tw):
    l, t, rr, b = tw.rects["list"]
    r1 = tw.ctl.double_click(l + 60, t + 30)
    assert r1.success and wait_for(lambda: title_counts(tw.h["hwnd"])["dbl"] == 1), (r1, win32.window_text(tw.h["hwnd"]))
    cl, ct, cr, cb = win32.client_rect_screen(tw.h["hwnd"])
    r2 = tw.ctl.right_click(cr - 120, ct + 250)      # empty client area right of the list box
    assert r2.success and wait_for(lambda: title_counts(tw.h["hwnd"])["rclick"] == 1), r2
    rec("double_click", r1)
    rec("right_click", r2)


def test_07_scroll_list(tw):
    lb = tw.h["list"]
    x, y = center(tw.rects["list"])
    r1 = tw.ctl.scroll(x, y, -3)
    top_after_down = wait_for(lambda: win32.send_message_timeout(lb, LB_GETTOPINDEX) or 0)
    r2 = tw.ctl.scroll(x, y, 3, allow_repeat=True)
    wait_for(lambda: win32.send_message_timeout(lb, LB_GETTOPINDEX) == 0)
    top_after_up = win32.send_message_timeout(lb, LB_GETTOPINDEX)
    assert r1.success and r2.success and top_after_down > 0 and top_after_up == 0, (r1, r2, top_after_down)
    rec("scroll", r1, top_index_after_down=top_after_down, top_index_after_up=top_after_up)


TEXT = "Hello, 世界! 123 ~!@#$%^&*()_+-=[]{};':\",./<>? 中文标点，。！？「」"


def test_08_type_unicode_text(tw):
    ctl, h = tw.ctl, tw.h
    assert ctl.click(*center(tw.rects["edit"]), allow_repeat=True).success
    r = ctl.type_text(TEXT, target_hwnd=h["hwnd"])
    assert r.success, r
    got = wait_for(lambda: win32.get_control_text(h["edit"]) == TEXT and TEXT) or win32.get_control_text(h["edit"])
    assert got == TEXT, repr(got)
    rec("type_text", r, chars=len(TEXT), chars_per_s=round(len(TEXT) / (r.duration_ms / 1000), 1), text_ok=True)


def test_09_hotkeys_and_keys(tw):
    ctl, h = tw.ctl, tw.h
    r1 = ctl.press("end", target_hwnd=h["hwnd"])
    r2 = ctl.hotkey("shift", "home", target_hwnd=h["hwnd"])
    sel = win32.send_message_timeout(h["edit"], EM_GETSEL) or 0
    start, end = sel & 0xFFFF, (sel >> 16) & 0xFFFF
    r3 = ctl.press("delete", target_hwnd=h["hwnd"])
    assert r1.success and r2.success and r3.success
    assert (start, end) == (0, len(TEXT)), (start, end)
    assert wait_for(lambda: win32.get_control_text(h["edit"]) == "")
    mods_up = not any(win32.key_is_down(vk) for vk in (0x10, 0x11, 0x12))
    assert mods_up
    rec("hotkey", r2, selection=[start, end], modifiers_released=mods_up)
    rec("press", r1)


def test_10_drag_selects_text(tw):
    ctl, h = tw.ctl, tw.h
    sv = ctl.execute({"action": "uia_set_value", "parameters": {"hwnd": h["hwnd"], "automation_id": "101",
                                                                "value": "drag to select this text please"}})
    assert sv.success, sv
    l, t, rr, b = tw.rects["edit"]
    y = (t + b) // 2
    r = ctl.drag(l + 8, y, l + 200, y, duration_ms=400)
    sel = win32.send_message_timeout(h["edit"], EM_GETSEL) or 0
    start, end = sel & 0xFFFF, (sel >> 16) & 0xFFFF
    assert r.success and end - start > 5, (r, start, end)
    rec("drag", r, selection=[start, end])


def test_11_uia_queries_and_patterns(tw):
    ctl, h = tw.ctl, tw.h
    f = ctl.execute({"action": "uia_find", "parameters": {"hwnd": h["hwnd"], "control_type": "Button"}})
    names = [e["name"] for e in f.data["elements"]]
    assert f.success and "Click Me" in names and "Allow" in names, f
    st = ctl.execute({"action": "uia_get_state", "parameters": {"hwnd": h["hwnd"], "automation_id": "101"}})
    el = st.data["element"]
    assert st.success and el["enabled"] and "Value" in el["patterns"] and el["control_type"] == "Edit"
    sv = ctl.execute({"action": "uia_set_value", "parameters": {"hwnd": h["hwnd"], "automation_id": "101",
                                                                "value": "UIA 设置的文本 ✓"}})
    assert sv.success and win32.get_control_text(h["edit"]) == "UIA 设置的文本 ✓", sv
    before = title_counts(h["hwnd"])["clicks"]
    inv = ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": h["hwnd"], "name": "Click Me"}})
    assert inv.success and wait_for(lambda: title_counts(h["hwnd"])["clicks"] == before + 1), inv
    sel = ctl.execute({"action": "uia_select", "parameters": {"hwnd": h["hwnd"], "name": "Item 005",
                                                             "control_type": "ListItem"}})
    assert sel.success and wait_for(lambda: win32.send_message_timeout(h["list"], LB_GETCURSEL) == 5), sel
    tree = ctl.execute({"action": "uia_tree", "parameters": {"hwnd": h["hwnd"], "max_depth": 2}})
    assert tree.success and tree.data["count"] > 5
    for n, r in [("uia_find", f), ("uia_get_state", st), ("uia_set_value", sv), ("uia_invoke", inv),
                 ("uia_select", sel), ("uia_tree", tree)]:
        rec(n, r)
    DATA["steps"]["uia_get_state"]["element"] = el
    DATA["steps"]["uia_tree"]["nodes"] = tree.data["count"]


def test_12_permission_button_is_blocked(tw):
    ctl, h = tw.ctl, tw.h
    ax, ay = center(tw.rects["allow"])
    r1 = ctl.click(ax, ay)
    r2 = ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": h["hwnd"], "name": "Allow"}})
    r3 = ExecutorController(ExecutorConfig.load()).click(ax, ay)           # dry-run reports the block too
    time.sleep(0.3)
    assert r1.error_code == "blocked" and r2.error_code == "blocked" and r3.error_code == "blocked", (r1, r2, r3)
    assert title_counts(h["hwnd"])["guarded"] == 0
    rec("protected_click_blocked", r1, uia_error=r2.error, dry_run_error=r3.error)


def test_13_takeover_detection(tw):
    ctl = tw.ctl
    x, y = center(tw.rects["list"])
    assert ctl.move_to(x, y).success
    sim_input.move_cursor(x + 80, y + 40)          # simulate the user moving the mouse
    r = ctl.click(x, y)
    assert r.error_code == "user_takeover", r
    blocked_again = ctl.type_text("x", target_hwnd=tw.h["hwnd"]).error_code
    ctl.safety.resume()
    ok = ctl.move_to(x, y, allow_repeat=True)
    assert blocked_again == "user_takeover" and ok.success
    rec("takeover", r, then=blocked_again, after_resume=ok.success)


def test_14_emergency_stop_hotkey(tw):
    ctl, h = tw.ctl, tw.h
    assert "ctrl+alt+shift+s" in DATA["hotkeys"]["registered"], DATA["hotkeys"]
    ctl.execute({"action": "uia_set_value", "parameters": {"hwnd": h["hwnd"], "automation_id": "101", "value": ""}})
    assert ctl.click(*center(tw.rects["edit"]), allow_repeat=True).success
    out = {}
    long_text = "abcdefghij" * 40
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.type_text(long_text, interval_ms=10,
                                                                           target_hwnd=h["hwnd"])))
    th.start()
    time.sleep(0.4)
    t_press = time.perf_counter()
    sim_input.hotkey(0x53)                         # the real global hotkey (injected: simulated user)
    th.join(5)
    stop_latency = time.perf_counter() - t_press
    r = out["r"]
    typed = len(win32.get_control_text(h["edit"]) or "")
    after = ctl.move_to(10, 10)
    mods_up = not any(win32.key_is_down(vk) for vk in (0x10, 0x11, 0x12))
    assert r.error_code == "emergency_stop", r
    assert 0 < typed < len(long_text) and after.error_code == "emergency_stop" and mods_up
    ctl.safety.reset()
    rec("emergency_stop", r, typed_before_stop=typed, of=len(long_text), stop_latency_s=round(stop_latency, 3),
        next_action=after.error_code, modifiers_released=mods_up)


@pytest.fixture(scope="module")
def notepad(tw):
    ctl = tw.ctl
    # Windows 11 Notepad restores the user's previous-session tabs into the window it opens, and a CJK IME
    # rewrites injected text there. Opt-in only until the user decides how this test may use Notepad.
    if os.environ.get("LCA_LIVE_NOTEPAD") != "1":
        pytest.skip("Notepad live test needs LCA_LIVE_NOTEPAD=1 (Notepad session restore / IME: see Phase 2 report)")
    if ctl.is_application_running("notepad").data.get("running"):
        pytest.skip("Notepad is already running; close it to run the Notepad live test")
    fd, path = tempfile.mkstemp(prefix="lca_phase2_", suffix=".txt")
    os.close(fd)
    yield Path(path)
    for _ in range(20):
        try:
            Path(path).unlink(missing_ok=True)
            break
        except PermissionError:
            time.sleep(0.2)


def test_15_notepad_end_to_end(tw, notepad):
    ctl = tw.ctl
    t0 = time.perf_counter()
    lr = ctl.launch_application("notepad", [str(notepad)])
    assert lr.success, lr
    hwnd = lr.data["hwnd"]
    rec("launch_application", lr, launch_ms=lr.data["duration_ms"], title=lr.data["title"],
        shared_window=lr.data.get("shared_window"), tabs=lr.data.get("tabs"))
    # Windows 11 Notepad restores previous-session tabs into the window it opens. Only continue if the
    # window holds nothing but our temp file; otherwise send no input and leave the window alone.
    if lr.data.get("shared_window"):          # more than one tab, tabs unreadable, or an existing window reused
        pytest.fail(f"Notepad window also holds other tabs {lr.data.get('tabs')}; no input sent, window left open. "
                    "Close all Notepad windows (or turn off 'continue previous session') and rerun")
    assert hwnd in ctl.safety.owned_windows
    ctl.safety.allowed_windows.add(hwnd)
    act = ctl.activate_application("notepad")
    assert act.success and win32.foreground() == hwnd, act
    rec("activate_application", act, method=act.data.get("method"))
    active = ctl.get_active_window()
    assert active.data["window"]["hwnd"] == hwnd
    find = ctl.execute({"action": "uia_find", "parameters": {"hwnd": hwnd, "control_type": "Document"}})
    assert find.success and find.data["count"] == 1, find
    doc = find.data["elements"][0]
    assert "Value" in doc["patterns"] and doc["read_only"] is False, doc
    rec("notepad_uia_document", find, control=doc)
    loc = {"hwnd": hwnd, "control_type": "Document"}
    # Text goes in through UI Automation (ValuePattern): no keyboard, so no IME rewriting.
    text = "Phase 2 live test\n第二行：中文输入，标点。123 ABC ~!@#$%^&*()\n"
    sv = ctl.execute({"action": "uia_set_value", "parameters": {**loc, "value": text}})
    assert sv.success, sv
    gt = ctl.execute({"action": "uia_get_text", "parameters": loc})
    shown = (gt.data.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    assert gt.success and shown.rstrip("\n") == text.rstrip("\n"), repr(shown)
    x, y = center(doc["rect"])
    mv = ctl.move_to(x, y)
    ck = ctl.click(x, y)                       # safe mouse click inside our own document
    assert mv.success and ck.success, (mv, ck)
    save = ctl.hotkey("ctrl", "s", target_hwnd=hwnd)
    assert save.success, save
    read = lambda: notepad.read_text(encoding="utf-8-sig").replace("\r\n", "\n").rstrip("\n")  # noqa: E731
    assert wait_for(lambda: read() == text.rstrip("\n"), 5), repr(read())
    title_saved = wait_for(lambda: not win32.window_text(hwnd).startswith("*") and win32.window_text(hwnd), 3)
    st = ctl.execute({"action": "uia_get_state", "parameters": loc})
    assert st.success and st.data["element"]["enabled"]
    tabs_now = ctl.execute({"action": "uia_find", "parameters": {"hwnd": hwnd, "control_type": "TabItem"}})
    assert tabs_now.data["count"] <= 1, tabs_now          # still only our own document
    cl = ctl.close_window(hwnd)                          # allowed without confirmation: window is ours
    assert cl.success and cl.data["closed"], cl
    rec("notepad_uia_set_value", sv, chars=len(text))
    rec("notepad_uia_get_text", gt, text_ok=True)
    rec("notepad_click_document", ck)
    rec("notepad_save_hotkey", save, file_ok=True, title_after_save=title_saved)
    rec("close_window", cl)
    DATA["notepad_total_s"] = round(time.perf_counter() - t0, 3)


def test_16_find_applications(tw):
    out = {}
    for app in ("notepad", "edge", "chrome", "vscode"):
        f = tw.ctl.find_application(app)
        r = tw.ctl.is_application_running(app)
        assert f.success and f.data["found"], (app, f)
        out[app] = {"path": f.data["path"], "source": f.data["source"], "running": r.data["running"],
                    "find_ms": f.duration_ms, "running_ms": r.duration_ms}
    DATA["applications"] = out
