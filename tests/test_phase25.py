"""Phase 2.5 mock tests: input-origin classification, takeover signalling, cancel checkpoints,
write authorization and the Alt fallback. Nothing is sent to the desktop: every Win32 write
function used here is replaced by a recorder."""
from __future__ import annotations

import ctypes
import threading
import time

import pytest

import guard
import uia.automation as uia_automation
from executor import Action, AgentExecutor, ElementContext, ExecutorConfig, ExecutorController, SafetyState, win32
from executor import input_monitor as im
from executor.applications import ApplicationManager, AppSpec
from executor.clipboard import Win32Clipboard
from executor.files import FileManager
from executor.windows import WindowManager
from test_executor import FakeBackend, FakeClipboard, FakeProbe, FakeScreen, FakeUIA, FakeWindows, win

TAG = win32.AGENT_TAG


def wait_until(pred, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.002)
    return pred()


class FakeMonitor:
    def __init__(self):
        self.on_input = self.state_provider = None
        self.running = False
        self.agent_events = 0
        self.chord_state = None
        self.starts = 0

    def start(self):
        self.running, self.starts = True, self.starts + 1
        return True

    def stop(self):
        self.running = False

    def healthy(self):
        return self.running

    def chord(self):
        return self.chord_state

    def expect_move(self, x, y):
        pass

    def stats(self):
        return {}

    def physical(self, kind="mouse move"):
        self.on_input(kind)


@pytest.fixture
def rig(tmp_path):
    made: list = []

    def make(backend=None, dry_run=False, monitor=None, **cfg):
        cfg.setdefault("dedupe_window_s", 0.0)
        backend = backend or FakeBackend()
        if not hasattr(backend, "pos"):
            backend.pos = (0, 0)          # real Win32Input with a recorded SendInput: fixed fake cursor
        monitor = monitor or FakeMonitor()
        windows = FakeWindows()
        ctl = ExecutorController(ExecutorConfig(dry_run=dry_run, **cfg), input_backend=backend, screen=FakeScreen(),
                                 windows=windows, uia=FakeUIA([]), apps=ApplicationManager({}, windows),
                                 files=FileManager([tmp_path]), probe=FakeProbe(backend),
                                 clipboard=FakeClipboard([]), keyboard_language=lambda h: 0x0409,
                                 input_monitor=monitor)
        made.append(ctl)
        return ctl, backend, monitor

    yield make
    for c in made:
        c.close()


@pytest.fixture
def os_writes(monkeypatch):
    """Replace every Win32 write function with a recorder."""
    calls: list = []

    def rec(name, ret=1):
        def f(*a):
            calls.append((name,) + a)
            return ret
        return f

    def send_input(n, arr, size):
        calls.append(("SendInput", [(arr[i].type, arr[i].ki.wVk, arr[i].ki.dwFlags, arr[i].ki.dwExtraInfo,
                                     arr[i].mi.dwFlags, arr[i].mi.dwExtraInfo) for i in range(n)]))
        return n

    monkeypatch.setattr(win32.user32, "SendInput", send_input)
    for name in ("SetCursorPos", "ShowWindow", "PostMessageW", "SetWindowPos", "SetForegroundWindow",
                 "BringWindowToTop", "SwitchToThisWindow", "AttachThreadInput"):
        monkeypatch.setattr(win32.user32, name, rec(name))
    return calls


# ------------------------------------------------------------------ write authorization
def test_low_level_writes_are_refused_outside_execute(os_writes, monkeypatch, tmp_path):
    backend = win32.Win32Input()
    monkeypatch.setattr(win32, "is_window", lambda h: True)
    wm = WindowManager(backend)
    exe = tmp_path / "a.exe"
    exe.write_bytes(b"")
    launched: list = []
    apps = ApplicationManager({"a": AppSpec("a", "A", paths=[str(exe)])}, FakeWindows(),
                              popen=lambda *a, **k: launched.append(a), processes=lambda: [])
    files = FileManager([tmp_path])
    attempts = {
        "key down": lambda: backend.key_events([("vk", 0x41, True, False)]),
        "key up": lambda: backend.key_events([("vk", 0x41, False, False)]),
        "mouse": lambda: backend.mouse_button("left", True),
        "move": lambda: backend.move_abs(10, 10),
        "wheel": lambda: backend.wheel(120),
        "set_cursor_pos": lambda: win32.set_cursor_pos(1, 1),
        "focus": lambda: wm.focus_window(5),
        "minimize": lambda: wm.minimize_window(5),
        "move_window": lambda: wm.move_window(5, 0, 0, 100, 100),
        "close": lambda: wm.close_window(5),
        "launch": lambda: apps.launch_application("a", wait=False),
        "mkdir": lambda: files.create_folder(str(tmp_path / "x")),
        "clipboard": lambda: Win32Clipboard().set_text("x"),
    }
    for name, fn in attempts.items():
        with pytest.raises(guard.NotAuthorized):
            fn()
    assert os_writes == [] and launched == [] and not (tmp_path / "x").exists()


def test_uia_write_patterns_are_refused_outside_execute(monkeypatch):
    called: list = []

    class Pattern:
        CurrentIsReadOnly = False

        def __getattr__(self, name):
            return lambda *a: called.append(name)

    class Ptr:
        def SetFocus(self):
            called.append("SetFocus")

    el = uia_automation.UIAElement(Ptr(), None)
    monkeypatch.setattr(el, "_pattern", lambda name, iface: Pattern())
    monkeypatch.setattr(el, "describe", lambda: "fake")
    for fn in (el.invoke, lambda: el.set_value("x"), el.select, el.toggle, el.expand, el.collapse, el.set_focus):
        with pytest.raises(guard.NotAuthorized):
            fn()
    assert called == []


def test_release_context_can_only_release(os_writes):
    backend = win32.Win32Input()
    with guard.authorized("release"):
        backend.key_events([("vk", 0x10, False, False)])
        backend.mouse_button("left", False)
        with pytest.raises(guard.NotAuthorized):
            backend.key_events([("vk", 0x10, True, False)])
        with pytest.raises(guard.NotAuthorized):
            backend.mouse_button("left", True)
    assert [c[0] for c in os_writes] == ["SendInput", "SendInput"]


def test_halt_check_runs_at_the_choke_point(os_writes):
    def halted():
        raise RuntimeError("halted")

    with guard.authorized("execute", check=halted):
        with pytest.raises(RuntimeError):
            win32.Win32Input().key_events([("vk", 0x41, True, False)])
        win32.Win32Input().key_events([("vk", 0x41, False, False)])      # releasing still works
    assert len(os_writes) == 1


def test_controller_exposes_no_backends_and_handlers_cannot_be_called_directly(rig, os_writes):
    ctl, _, _ = rig(backend=win32.Win32Input(), dry_run=True)
    for name in ("mouse", "keyboard", "windows", "backend", "apps", "files", "clipboard"):
        assert not hasattr(ctl, name), name
    with pytest.raises(guard.NotAuthorized):
        ctl._h_press({"key": "a", "repeat": 1}, type("S", (), {"checkpoint": lambda self: None})(), None)
    assert os_writes == []


def test_live_execute_reaches_sendinput_with_agent_tag_and_read_only_handlers_cannot_write(rig, os_writes,
                                                                                           monkeypatch):
    ctl, backend, mon = rig(backend=win32.Win32Input())
    real = win32.user32.SendInput

    def seen(n, arr, size):
        mon.agent_events += n
        return real(n, arr, size)

    monkeypatch.setattr(win32.user32, "SendInput", seen)
    r = ctl.press("a")
    assert r.success, r
    sent = [e for c in os_writes if c[0] == "SendInput" for e in c[1]]
    assert len(sent) == 2 and all(e[3] == TAG for e in sent)
    os_writes.clear()
    ctl._handlers["list_windows"] = lambda p, s, a: backend.key_events([("vk", 0x41, True, False)])
    r = ctl.list_windows()
    assert not r.success and "only possible through" in r.error and os_writes == []


def test_query_and_agent_interface_are_restricted(rig):
    ctl, backend, _ = rig()
    assert ctl.query({"action": "get_active_window"}).success
    r = ctl.query({"action": "click", "parameters": {"x": 1, "y": 1}})
    assert r.error_code == "blocked" and backend.events == []
    agent = ctl.agent_interface()
    assert isinstance(agent, AgentExecutor) and agent.state() == "running"
    assert agent.execute({"action": "move", "parameters": {"x": 1, "y": 1}}).success
    for name in ("resume", "reset", "enable_live", "safety", "release_all", "_backend", "confirm"):
        assert not hasattr(agent, name), name
    agent.emergency_stop()
    assert agent.state() == "stopped"


# ------------------------------------------------------------------ classification of input origin
def monitor(**kw):
    clock = {"t": 100.0}
    signals: list = []
    m = im.InputMonitor(cursor_pos=lambda: (500, 500), clock=lambda: clock["t"], **kw)
    m.on_input = signals.append
    m.state_provider = lambda: "running"
    return m, signals, clock


def test_agent_and_foreign_injected_input_do_not_signal():
    m, signals, _ = monitor()
    m.handle_key(im.WM_KEYDOWN, 0x41, True, TAG)
    m.handle_mouse(im.WM_LBUTTONDOWN, 1, 1, True, TAG)
    m.handle_mouse(im.WM_MOUSEMOVE, 900, 900, True, TAG)
    m.handle_key(im.WM_KEYDOWN, 0x41, True, 0)
    m.handle_mouse(im.WM_MOUSEWHEEL, 1, 1, True, 123)
    assert signals == [] and m.agent_events == 3 and m.foreign_injected_events == 2


def test_foreign_injected_counts_when_configured_but_agent_never_does():
    m, signals, _ = monitor(injected_is_user=True)
    m.handle_key(im.WM_KEYDOWN, 0x41, True, 0)
    m.handle_key(im.WM_KEYDOWN, 0x42, True, TAG)
    assert signals == ["keyboard input"] and m.agent_events == 1


def test_physical_keys_signal_once_and_ignore_autorepeat_and_keyup():
    m, signals, clock = monitor()
    m.handle_key(im.WM_KEYDOWN, 0x41, False, 0)
    for _ in range(5):
        clock["t"] += 0.05
        m.handle_key(im.WM_KEYDOWN, 0x41, False, 0)
    m.handle_key(im.WM_KEYUP, 0x41, False, 0)
    assert len(signals) == 1
    m.handle_key(im.WM_SYSKEYDOWN, 0x12, False, 0)
    m.handle_key(im.WM_KEYDOWN, 0x41, False, 0)
    assert len(signals) == 3
    m.handle_key(im.WM_KEYDOWN, 0x42, False, 0)
    clock["t"] += 5                                   # key-up was missed (e.g. secure desktop)
    m.handle_key(im.WM_KEYDOWN, 0x42, False, 0)
    assert len(signals) == 5


def test_physical_mouse_threshold_buttons_and_wheel():
    m, signals, clock = monitor()
    m.handle_mouse(im.WM_MOUSEMOVE, 501, 500, False, 0)          # 1 px jitter
    m.handle_mouse(im.WM_MOUSEMOVE, 501, 501, False, 0)
    assert signals == []
    m.handle_mouse(im.WM_MOUSEMOVE, 503, 501, False, 0)          # accumulated >= 3 px from the anchor
    assert signals == ["mouse move"]
    m.handle_mouse(im.WM_LBUTTONDOWN, 503, 501, False, 0)
    m.handle_mouse(0x202, 503, 501, False, 0)                    # button up
    m.handle_mouse(im.WM_MOUSEHWHEEL, 503, 501, False, 0)
    assert signals == ["mouse move", "mouse button", "mouse wheel"]


def test_own_setcursorpos_event_is_not_a_takeover():
    m, signals, clock = monitor()
    m.expect_move(900, 900)
    m.handle_mouse(im.WM_MOUSEMOVE, 900, 900, False, 0)
    assert signals == []
    clock["t"] += 1
    m.handle_mouse(im.WM_MOUSEMOVE, 900, 900, False, 0)          # expectation expired
    assert signals == ["mouse move"]


def test_chord_remembers_state_before_first_modifier():
    m, _, clock = monitor()
    state = {"v": "running"}
    m.state_provider = lambda: state["v"]
    m.handle_key(im.WM_KEYDOWN, 0xA2, False, 0)                  # LCtrl starts the chord
    state["v"] = "takeover"                                      # ...which already halted the executor
    m.handle_key(im.WM_KEYDOWN, 0xA4, False, 0)
    m.handle_key(im.WM_KEYDOWN, 0x50, False, 0)
    assert m.chord() == "running"
    clock["t"] += 10
    assert m.chord() is None


def test_hook_structures_and_callbacks(monkeypatch):
    assert ctypes.sizeof(im.MSLLHOOKSTRUCT) == 32 and ctypes.sizeof(im.KBDLLHOOKSTRUCT) == 24
    m, signals, _ = monitor()
    passed: list = []
    m._call_next = lambda h, code, w, l: passed.append(code) or 7
    k = im.KBDLLHOOKSTRUCT(vkCode=0x41, flags=0, dwExtraInfo=0)
    assert m._key_proc(0, im.WM_KEYDOWN, ctypes.addressof(k)) == 7 and signals == ["keyboard input"]
    s = im.MSLLHOOKSTRUCT(flags=im.LLMHF_INJECTED, dwExtraInfo=TAG)
    assert m._mouse_proc(0, im.WM_LBUTTONDOWN, ctypes.addressof(s)) == 7 and m.agent_events == 1
    m.on_input = lambda kind: 1 / 0                              # a failing consumer must not block input
    s2 = im.MSLLHOOKSTRUCT(flags=0, dwExtraInfo=0)
    assert m._mouse_proc(0, im.WM_LBUTTONDOWN, ctypes.addressof(s2)) == 7 and m.errors == 1
    assert len(passed) == 3


# ------------------------------------------------------------------ takeover during actions
def test_physical_input_while_idle_releases_held_keys(rig):
    ctl, backend, mon = rig()
    assert ctl.key_down("shift").success and ctl.mouse_down().success
    mon.physical("keyboard input")
    assert wait_until(lambda: not ctl.held_keys and not ctl.held_buttons)
    assert ctl.safety.state is SafetyState.TAKEOVER
    assert ("vk", 0x10, False, False) in backend.keys() and ("button", "left", False) in backend.events
    assert ctl.click(1, 1).error_code == "user_takeover"
    assert ctl.list_windows().success


@pytest.mark.parametrize("action,params", [
    ("drag", {"x": 10, "y": 10, "end_x": 900, "end_y": 900, "duration_ms": 3000}),
    ("scroll", {"x": 10, "y": 10, "amount": 50, "interval_ms": 60}),
    ("type_text", {"text": "a" * 500, "interval_ms": 10}),
    ("type_text", {"text": "a" * 50, "interval_ms": 1000}),       # long pauses are interruptible too
    ("press", {"key": "a", "repeat": 50}),
])
def test_physical_input_interrupts_long_actions_and_releases(rig, action, params):
    class SlowBackend(FakeBackend):
        def key_events(self, ev):
            super().key_events(ev)
            time.sleep(0.01)

    ctl, backend, mon = rig(backend=SlowBackend())
    assert ctl.key_down("ctrl").success
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.execute(Action(action, dict(params)))))
    th.start()
    time.sleep(0.15)
    t0 = time.perf_counter()
    mon.physical()
    th.join(3)
    latency = time.perf_counter() - t0
    r = out["r"]
    assert not th.is_alive() and latency < 0.25, latency
    assert r.error_code == "user_takeover", r
    n = len(backend.events)
    time.sleep(0.05)
    assert len(backend.events) == n                               # nothing is sent after the interrupt
    assert wait_until(lambda: not ctl.held_keys and not ctl.held_buttons)


def test_interrupted_and_resumed_action_does_not_continue(rig):
    ctl, backend, mon = rig()
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.type_text("b" * 300, interval_ms=20)))
    th.start()
    time.sleep(0.1)
    ctl.safety.pause("test")
    ctl.safety.resume()
    th.join(3)
    assert out["r"].error_code == "cancelled", out["r"]


def test_execute_many_cancels_remaining_writes_after_interrupt_even_if_resumed(rig):
    ctl, backend, mon = rig()

    def interrupt(p, s, a):
        mon.physical()
        ctl.safety._sync_input()
        ctl.safety.resume()
        return {}

    ctl._handlers["list_windows"] = interrupt
    res = ctl.execute_many([{"action": "move", "parameters": {"x": 1, "y": 1}}, {"action": "list_windows"},
                            {"action": "click", "parameters": {"x": 2, "y": 2}},
                            {"action": "get_active_window"},
                            {"action": "press", "parameters": {"key": "a"}}], stop_on_error=False)
    assert [r.error_code for r in res] == [None, None, "cancelled", None, "cancelled"]
    assert backend.events == [("move", 1, 1)]
    assert ctl.click(3, 3).success                                # a new call outside the batch is fine


def test_releases_are_never_rejected_as_duplicates(rig):
    ctl, backend, _ = rig(dedupe_window_s=5.0)
    for _ in range(3):
        assert ctl.key_down("a", allow_repeat=True).success
        assert ctl.key_up("a").success
        assert ctl.mouse_down(allow_repeat=True).success
        assert ctl.mouse_up().success
    assert not ctl.held_keys and not ctl.held_buttons


def test_timeout_or_failure_during_a_write_releases_held_keys(rig):
    ctl, _, _ = rig()
    assert ctl.key_down("shift").success
    r = ctl.execute({"action": "type_text", "parameters": {"text": "x" * 500, "interval_ms": 10, "timeout_s": 0.1}})
    assert r.error_code == "timeout" and not ctl.held_keys


def test_live_writes_need_a_healthy_monitor(rig):
    ctl, backend, mon = rig()
    mon.running = False
    r = ctl.click(1, 1)
    assert r.error_code == "blocked" and "monitoring" in r.error and backend.events == []
    assert ctl.list_windows().success


def test_dead_hook_is_detected_by_missing_own_events(rig):
    class Counting(FakeBackend):
        sent = 0

        def key_events(self, ev):
            super().key_events(ev)
            self.sent += len(ev)

    ctl, backend, mon = rig(backend=Counting())
    assert ctl.press("a").success                                 # first write: nothing to compare yet
    r = ctl.press("b")                                            # hook never saw the two events of "a"
    assert r.error_code == "blocked" and "did not see" in r.error
    mon.agent_events += 2
    assert ctl.press("c").success


def test_pause_hotkey_uses_state_before_the_chord(rig):
    ctl, _, mon = rig()
    mon.physical("keyboard input")                                # the hotkey's own Ctrl already halted it
    ctl.safety._sync_input()
    mon.chord_state = "running"
    ctl.safety.toggle_pause()
    assert ctl.safety.state is SafetyState.TAKEOVER               # pressing "pause" does not resume
    mon.chord_state = "takeover"
    ctl.safety.toggle_pause()
    assert ctl.safety.state is SafetyState.RUNNING                # pressing it again resumes


def test_signals_while_already_halted_are_ignored(rig):
    ctl, _, mon = rig()
    mon.physical()
    ctl.safety._sync_input()
    gen = ctl.safety.halt_generation
    for _ in range(100):
        mon.physical()
    time.sleep(0.05)
    assert ctl.safety.halt_generation == gen


def test_dry_run_does_not_start_monitoring_and_enable_live_does(rig):
    ctl, _, mon = rig(dry_run=True)
    assert not mon.running
    ctl.enable_live()
    assert mon.running
    ctl.enable_dry_run()
    assert not mon.running


# ------------------------------------------------------------------ Alt fallback (six cases)
ALT = 0x12


@pytest.fixture
def alt_rig(rig, os_writes, monkeypatch):
    """Real WindowManager + real Win32Input (SendInput recorded). The other focus methods do
    nothing, so only an Alt tap can change the foreground window."""
    state = {"fg": 100}
    monkeypatch.setattr(win32, "is_window", lambda h: True)
    monkeypatch.setattr(win32, "foreground", lambda: state["fg"])
    monkeypatch.setattr(win32.user32, "IsIconic", lambda h: 0)
    monkeypatch.setattr(win32.user32, "IsWindowVisible", lambda h: 1)
    for name in ("_direct", "_attach", "_switch"):
        monkeypatch.setattr(WindowManager, name, staticmethod(lambda h: None))
    monkeypatch.setattr(WindowManager, "_wait", staticmethod(lambda pred, timeout_s, poll_s=0.02: pred()))
    ctl, backend, mon = rig(backend=win32.Win32Input())
    wm = WindowManager(backend, alt_guard=ctl._alt_fallback_allowed)
    ctl._windows = wm

    def send(n, arr, size):
        mon.agent_events += n
        os_writes.append(("alt" if arr[0].ki.wVk == ALT else "input",))
        return n

    def set_fg(h):
        if ("alt",) in os_writes:
            state["fg"] = h
        return 1

    monkeypatch.setattr(win32.user32, "SendInput", send)
    monkeypatch.setattr(win32.user32, "SetForegroundWindow", set_fg)
    probe = ctl.safety.probe
    probe.fg = win(100, "Allowed test window")
    ctl.safety.allowed_windows = {100, 200}
    return ctl, probe, state, os_writes, wm


def test_alt_1_allowed_foreground_uses_fallback(alt_rig):
    ctl, _, state, calls, _ = alt_rig
    r = ctl.focus_window(200)
    assert r.success and r.data["method"] == "alt_key" and state["fg"] == 200 and ("alt",) in calls


@pytest.mark.parametrize("case,fg", [
    ("kiro", win(100, "Kiro", "Kiro.exe")),
    ("consent", win(100, "Windows Security", "python.exe")),
    ("not allowed", win(999, "Some other window")),
])
def test_alt_2_3_4_blocked_foregrounds(alt_rig, case, fg):
    ctl, probe, state, calls, _ = alt_rig
    probe.fg = fg
    r = ctl.focus_window(200)
    assert r.error_code == "focus_failed" and ("alt",) not in calls and state["fg"] == 100, (case, r)


@pytest.mark.parametrize("halt", ["pause", "takeover"])
def test_alt_5_halted_sends_nothing(alt_rig, halt):
    ctl, _, _, calls, wm = alt_rig
    getattr(ctl.safety, halt)("test")
    r = ctl.focus_window(200)
    with guard.authorized("execute"):
        wm._alt(200)                                   # even a direct call inside an authorization
    assert not r.success and ("alt",) not in calls


def test_alt_6_no_safety_verdict_means_no_alt(alt_rig):
    ctl, probe, _, calls, wm = alt_rig
    probe.fg = None
    assert ctl._alt_fallback_allowed() is False
    for guard_fn in (None, lambda: None, lambda: 1 / 0, lambda: "yes"):
        wm.alt_guard = guard_fn
        with guard.authorized("execute"):
            wm._alt(200)
        assert ctl.focus_window(200, allow_repeat=True).error_code == "focus_failed"
    assert ("alt",) not in calls
