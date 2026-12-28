"""Mock tests for the executor: no real input is ever sent (fake backend / probe / windows / UIA)."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

import guard
from executor import Action, AppSpec, ElementContext, ExecutorConfig, ExecutorController, WindowInfo
from executor.applications import ApplicationManager
from executor.files import FileManager
from executor.keyboard import Keyboard, parse_combo, parse_key
from executor.mouse import Mouse
from executor.results import NotFound
from executor.validator import ActionValidator
from executor.safety import SafetyState, parse_hotkey
from screen.coordinate_mapper import Region
from uia import ElementInfo, PatternNotAvailableError


# ------------------------------------------------------------------ fakes
class FakeBackend:
    def __init__(self):
        self.events: list = []
        self.pos = (0, 0)

    def move_abs(self, x, y):
        self.events.append(("move", x, y))
        self.pos = (x, y)
        return self.pos

    def mouse_button(self, b, down):
        self.events.append(("button", b, down))

    def wheel(self, delta, horizontal=False):
        self.events.append(("wheel", delta, horizontal))

    def key_events(self, ev):
        self.events.append(("keys", list(ev)))

    def cursor_pos(self):
        return self.pos

    def keys(self):
        return [e for kind, *rest in self.events if kind == "keys" for e in rest[0]]


class FakeScreen:
    def __init__(self, monitors=None, dpi=True):
        self.mons = monitors or [Region(0, 0, 2560, 1440)]
        self.dpi = dpi

    def virtual_screen(self):
        return Region.from_ltrb(min(m.left for m in self.mons), min(m.top for m in self.mons),
                                max(m.right for m in self.mons), max(m.bottom for m in self.mons))

    def monitors(self):
        return self.mons

    def dpi_aware(self):
        return self.dpi


def win(hwnd=1, title="Test window", proc="python.exe", cls="TestClass"):
    return WindowInfo(hwnd, title, cls, 100 + hwnd, proc, None, (0, 0, 800, 600), (0, 0, 800, 600), True, False,
                      False, False, True)


class FakeProbe:
    def __init__(self, backend):
        self.backend = backend
        self.fg = win()
        self.at = win()
        self.ctx = ElementContext("OK", "Button", ["Test window"])
        self.password = False

    def cursor_pos(self):
        return self.backend.pos

    def foreground(self):
        return self.fg

    def window_at(self, x, y):
        return self.at

    def element_context_at(self, x, y):
        return self.ctx

    def focused_is_password(self):
        return self.password

    def visible_windows(self):
        return [self.fg]


class FakeWindows:
    def __init__(self):
        self.known = {1: win(1), 2: win(2, "Other")}
        self.calls = []

    def get_window(self, hwnd):
        if hwnd not in self.known:
            raise NotFound(f"window {hwnd} does not exist")
        return self.known[hwnd]

    def list_windows(self, **kw):
        return list(self.known.values())

    def get_active_window(self):
        return self.known[1]

    def get_window_bounds(self, hwnd):
        return {"hwnd": hwnd, "rect": self.get_window(hwnd).rect}

    def focus_window(self, hwnd):
        self.get_window(hwnd)
        self.calls.append(("focus", hwnd))
        return {"method": "fake"}

    def close_window(self, hwnd):
        self.calls.append(("close", hwnd))
        self.known.pop(hwnd, None)
        return {"closed": True}

    def minimize_window(self, hwnd):
        self.calls.append(("min", hwnd))
        return {"minimized": True}

    maximize_window = restore_window = minimize_window


class FakeElement:
    def __init__(self, name, control_type="Button", automation_id="", patterns=("Invoke",), enabled=True,
                 rect=(100, 100, 200, 140), password=False):
        self.name, self.control_type, self.automation_id = name, control_type, automation_id
        self._patterns, self.enabled, self.rect, self.is_password = list(patterns), enabled, rect, password
        self.calls, self.value, self.selected = [], "", False

    def center(self):
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2

    def describe(self):
        return f"{self.control_type} {self.name!r}"

    def info(self):
        return ElementInfo(self.name, self.control_type, 0, self.automation_id, "", self.rect, self.enabled, False,
                           False, True, self.is_password, 1, 0, list(self._patterns), self.value, False)

    def _need(self, p):
        if p not in self._patterns:
            raise PatternNotAvailableError(f"{p} not supported")

    def invoke(self):
        self._need("Invoke")
        self.calls.append("invoke")

    def toggle(self):
        self._need("Toggle")
        self.calls.append("toggle")

    def select(self):
        self._need("SelectionItem")
        self.selected = True
        self.calls.append("select")

    def is_selected(self):
        return self.selected

    def set_value(self, v):
        self._need("Value")
        self.value = v

    def get_value(self):
        return self.value

    def get_text(self, n=-1):
        return None

    def set_focus(self):
        self.calls.append("focus")


class FakeUIA:
    def __init__(self, elements):
        self.elements = elements

    def from_handle(self, hwnd):
        return "root"

    def find_all(self, root, *, name=None, automation_id=None, control_type=None, class_name=None, max_results=200):
        return [e for e in self.elements if (name is None or e.name == name)
                and (automation_id is None or e.automation_id == automation_id)
                and (control_type is None or e.control_type.lower() == control_type.lower())][:max_results]

    def find_first(self, root, *, index=0, timeout_s=0.0, **kw):
        els = self.find_all(root, **kw)
        return els[index] if len(els) > index else None

    def ancestors(self, el, n=6):
        return [FakeElement("Test window", "Window")]


class FakeClipboard:
    def __init__(self, log, complete=True):
        self.log, self.complete, self.text = log, complete, "user data"

    def snapshot(self):
        from executor.clipboard import ClipboardSnapshot
        self.log.append(("snapshot",))
        return ClipboardSnapshot([(13, self.text.encode("utf-16-le"))], self.complete, [] if self.complete else [2])

    def set_text(self, t):
        self.log.append(("set_text", t))
        self.text = t

    def restore(self, snap):
        self.log.append(("restore",))
        self.text = snap.formats[0][1].decode("utf-16-le")


@pytest.fixture
def env(tmp_path):
    backend = FakeBackend()
    probe = FakeProbe(backend)
    windows = FakeWindows()
    elements = [FakeElement("Click Me", automation_id="102"),
                FakeElement("Allow", automation_id="104"),
                FakeElement("Always deny"),
                FakeElement("Delete file"),
                FakeElement("Name", "Edit", "101", patterns=("Value",)),
                FakeElement("Item 005", "ListItem", patterns=("SelectionItem",)),
                FakeElement("Canvas", "Pane", patterns=())]
    confirm = {"answer": None}
    clip_log: list = []
    state = {"lang": 0x0409, "clip_complete": True}

    def make(dry_run=False, confirm_fn=None, uia=None, **cfg):
        cfg.setdefault("dedupe_window_s", 0.3)
        cfg.setdefault("paste_restore_delay_s", 0.0)
        apps = ApplicationManager({}, windows)
        return ExecutorController(ExecutorConfig(dry_run=dry_run, **cfg), input_backend=backend, screen=FakeScreen(),
                                  windows=windows, uia=uia or FakeUIA(elements), apps=apps,
                                  files=FileManager([tmp_path]), probe=probe, confirm=confirm_fn,
                                  clipboard=FakeClipboard(clip_log, state["clip_complete"]),
                                  keyboard_language=lambda h: state["lang"])

    class E:
        pass

    e = E()
    e.clip_log, e.state = clip_log, state
    e.backend, e.probe, e.windows, e.elements, e.make, e.tmp, e.confirm = backend, probe, windows, elements, make, tmp_path, confirm
    return e


# ------------------------------------------------------------------ format / validation
def test_result_format_matches_spec(env):
    r = env.make().click(800, 450).to_dict()
    assert {"success", "action", "duration_ms", "error"} <= set(r)
    assert r["success"] is True and r["action"] == "click" and r["error"] is None and r["duration_ms"] >= 0


def test_execute_accepts_internal_json_format(env):
    ctl = env.make()
    r = ctl.execute({"action": "click", "parameters": {"x": 800, "y": 450, "button": "left"}})
    assert r.success
    assert env.backend.events == [("move", 800, 450), ("button", "left", True), ("button", "left", False)]


@pytest.mark.parametrize("bad", [
    {"action": "explode", "parameters": {}},
    {"action": "click", "parameters": {"x": 1}},
    {"action": "click", "parameters": {"x": 1, "y": 2, "colour": "red"}},
    {"action": "click", "parameters": {"x": True, "y": 2}},
    {"action": "click", "parameters": {"x": float("nan"), "y": 2}},
    {"action": "click", "parameters": {"x": 2560, "y": 10}},
    {"action": "click", "parameters": {"x": -1, "y": 10}},
    {"action": "click", "parameters": {"x": 1, "y": 2, "button": "side"}},
    {"action": "scroll", "parameters": {"x": 1, "y": 2, "amount": 0}},
    {"action": "scroll", "parameters": {"x": 1, "y": 2, "amount": 500}},
    {"action": "press", "parameters": {"key": "hyperkey"}},
    {"action": "hotkey", "parameters": {"keys": ["ctrl", "alt", "shift", "win", "x"]}},
    {"action": "type_text", "parameters": {"text": ""}},
    {"action": "uia_invoke", "parameters": {"hwnd": 1}},
    {"action": "click", "parameters": {"x": 10, "y": 10}, "extra": 1},
    {"action": "click", "parameters": {"x": 10, "y": 10, "space": "model_pixels"}},
    {"action": "click", "parameters": {"x": 2000, "y": 10, "space": "model_pixels", "image_size": [1708, 952],
                                       "region": [0, 0, 2560, 1440]}},
])
def test_invalid_actions_are_rejected_without_input(env, bad):
    r = env.make().execute(bad)
    assert not r.success and r.error_code == "validation_error", r
    assert env.backend.events == []


def test_model_pixels_converted_with_coordinate_mapper(env):
    # calibration: UI-TARS (252,12) on a 1708x952 input of the 2560x1440 screen -> Help menu (377.7, 18.2)
    r = env.make().execute({"action": "click", "parameters": {
        "x": 252, "y": 12, "space": "model_pixels", "image_size": [1708, 952], "region": [0, 0, 2560, 1440]}})
    assert r.success and env.backend.events[0] == ("move", 378, 18)


def test_point_between_monitors_and_dpi_unaware_rejected():
    v = ActionValidator(FakeScreen([Region(0, 0, 1920, 1080), Region(1920, 200, 1920, 1080)]))
    assert v.check_screen_point(1919, 0) == (1919, 0)
    with pytest.raises(Exception, match="not on any monitor"):
        v.check_screen_point(2000, 100)        # inside the bounding box, but in the gap above monitor 2
    with pytest.raises(Exception, match="DPI"):
        ActionValidator(FakeScreen(dpi=False)).check_screen_point(10, 10)


def test_negative_origin_monitor_is_valid():
    v = ActionValidator(FakeScreen([Region(-1920, 0, 1920, 1080), Region(0, 0, 2560, 1440)]))
    assert v.check_screen_point(-1900, 500) == (-1900, 500)


# ------------------------------------------------------------------ dry run
def test_dry_run_is_default_and_sends_nothing(env, tmp_path):
    ctl = ExecutorController(ExecutorConfig(), input_backend=env.backend, screen=FakeScreen(), windows=env.windows,
                             uia=FakeUIA(env.elements), apps=ApplicationManager({}, env.windows),
                             files=FileManager([tmp_path]), probe=env.probe)
    assert ctl.dry_run
    assert ctl.close_window(1).error_code == "confirmation_required"   # dry-run reports what would be needed
    ctl.safety.owned_windows.add(1)
    results = [ctl.click(10, 10), ctl.type_text("hello"), ctl.hotkey("ctrl", "s"), ctl.scroll(5, 5, -3),
               ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": 1, "name": "Click Me"}}),
               ctl.close_window(1), ctl.focus_window(1)]
    assert all(r.success and r.dry_run for r in results), results
    assert env.backend.events == [] and env.windows.calls == [] and env.elements[0].calls == []
    assert results[4].data["element"]["name"] == "Click Me"
    # read-only actions really run in dry-run mode
    assert ctl.get_active_window().data["window"]["hwnd"] == 1


def test_dry_run_still_reports_safety_blocks(env):
    ctl = env.make(dry_run=True)
    env.probe.ctx = ElementContext("Always allow", "Button", [])
    assert ctl.click(10, 10).error_code == "blocked"
    r = ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": 1, "name": "Allow"}})
    assert r.error_code == "blocked"


# ------------------------------------------------------------------ mouse / keyboard primitives
def test_mouse_primitives_event_sequences():
    b = FakeBackend()
    m = Mouse(b, click_interval_s=0)
    m.double_click(5, 6)
    assert b.events == [("move", 5, 6)] + [("button", "left", True), ("button", "left", False)] * 2
    b.events.clear()
    m.scroll(1, 2, -3)
    assert b.events == [("move", 1, 2)] + [("wheel", -120, False)] * 3
    b.events.clear()
    m.drag(0, 0, 100, 50, duration_s=0.05)
    assert b.events[1] == ("button", "left", True) and b.events[-1] == ("button", "left", False)
    assert ("move", 100, 50) in b.events and not m.held_buttons


def test_type_text_unicode_newline_tab_and_surrogates():
    b = FakeBackend()
    kb = Keyboard(b)
    assert kb.type_text("a中\n\t😀") == 5
    batches = [e[1] for e in b.events]
    assert batches[0] == [("unicode", ord("a"), True, False), ("unicode", ord("a"), False, False)]
    assert batches[1] == [("unicode", 0x4E2D, True, False), ("unicode", 0x4E2D, False, False)]
    assert batches[2] == [("vk", 0x0D, True, False), ("vk", 0x0D, False, False)]
    assert batches[3] == [("vk", 0x09, True, False), ("vk", 0x09, False, False)]
    assert [u for k, u, d, _ in batches[4]] == [0xD83D, 0xDE00, 0xD83D, 0xDE00]


def test_hotkey_order_and_release_on_error():
    b = FakeBackend()
    kb = Keyboard(b)
    kb.hotkey("ctrl", "shift", "s")
    seq = [(c, d) for c, d in [(e[1], e[2]) for e in b.keys()]]
    assert seq == [(0x11, True), (0x10, True), (0x53, True), (0x53, False), (0x10, False), (0x11, False)]
    b.events.clear()
    calls = {"n": 0}

    def cp():
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        kb.hotkey("ctrl", "c", checkpoint=cp)
    assert [(e[1], e[2]) for e in b.keys()] == [(0x11, True), (0x11, False)] and kb.held_keys == []


def test_key_parsing():
    assert parse_key("Enter").vk == 0x0D and parse_key("esc").vk == 0x1B and parse_key("F5").vk == 0x74
    assert parse_key("left").extended and parse_key("a").vk == 0x41 and parse_key("7").vk == 0x37
    assert parse_key("?").shift is True
    assert parse_combo("ctrl c") == ["ctrl", "c"] and parse_combo("Ctrl+Shift+S") == ["ctrl", "shift", "s"]
    assert parse_hotkey("ctrl+alt+shift+s") == (0x2 | 0x1 | 0x4, 0x53)
    with pytest.raises(ValueError):
        parse_key("中")


def test_type_text_default_is_unicode_even_with_cjk_layout(env):
    env.state["lang"] = 0x0804
    r = env.make().type_text("中文")
    assert r.success and r.data["method"] == "unicode" and env.clip_log == []


def test_auto_method_pastes_for_cjk_ime_and_restores_clipboard(env):
    env.state["lang"] = 0x0804
    r = env.make(text_input_method="auto").type_text("第二行：中文，标点。")
    assert r.success and r.data["method"] == "paste" and r.data["clipboard_restored"]
    assert env.clip_log == [("snapshot",), ("set_text", "第二行：中文，标点。"), ("restore",)]
    keys = [(e[1], e[2]) for e in env.backend.keys()]
    assert keys == [(0x11, True), (0x56, True), (0x56, False), (0x11, False)]       # ctrl+v
    env.state["lang"] = 0x0409
    assert env.make(text_input_method="auto").type_text("abc", allow_repeat=True).data["method"] == "unicode"


def test_paste_refuses_when_clipboard_cannot_be_restored(env):
    env.state["clip_complete"] = False
    r = env.make().type_text("x", method="paste")
    assert r.error_code == "input_failed" and ("set_text", "x") not in env.clip_log and env.backend.events == []


def test_launch_into_window_with_other_tabs_is_not_owned(env, tmp_path):
    exe = tmp_path / "np.exe"
    exe.write_bytes(b"")
    doc = tmp_path / "t.txt"
    doc.write_text("")

    def popen(argv, **kw):
        env.windows.known[66] = win(66, "t.txt - Notepad", "np.exe")
        return type("P", (), {"pid": 1})()

    tabs = [FakeElement("user notes.txt", "TabItem"), FakeElement("t.txt", "TabItem")]
    ctl = env.make(uia=FakeUIA(tabs))
    ctl._apps = ApplicationManager({"np": AppSpec("np", "Np", paths=[str(exe)], process_names=["np.exe"],
                                                 allow_file_arg=True, tabbed=True)}, env.windows, popen=popen,
                                  processes=lambda: [])
    ctl._validator.apps = ctl._apps
    r = ctl.launch_application("np", [str(doc)])
    assert r.success and r.data["shared_window"] and r.data["tabs"] == ["user notes.txt", "t.txt"]
    assert 66 not in ctl.safety.owned_windows
    assert ctl.close_window(66).error_code == "confirmation_required"


def test_press_shifted_punctuation_is_one_atomic_batch(env):
    ctl = env.make()
    assert ctl.press("?").success
    batch = env.backend.events[-1][1]
    assert batch[0] == ("vk", 0x10, True, False) and batch[-1] == ("vk", 0x10, False, False) and len(batch) == 4


# ------------------------------------------------------------------ safety policy
def test_protected_process_blocks_pointer_and_keyboard(env):
    ctl = env.make()
    env.probe.at = win(5, "Untitled (Workspace) - Kiro", "Kiro.exe")
    assert ctl.click(10, 10).error_code == "blocked"
    env.probe.fg = win(5, "Untitled (Workspace) - Kiro", "Kiro.exe")
    assert ctl.type_text("x").error_code == "blocked"
    assert env.backend.events == []


@pytest.mark.parametrize("name", ["Allow", "Always allow", "Always deny", "Deny", "允许", "始终允许", "拒绝",
                                  "Approve", "Run anyway"])
def test_permission_controls_are_never_clicked(env, name):
    calls = []
    ctl = env.make(confirm_fn=lambda a, r: calls.append(r) or True)   # even with a "yes" confirmer
    env.probe.ctx = ElementContext(name, "Button", [])
    r = ctl.click(10, 10)
    assert r.error_code == "blocked" and env.backend.events == [] and calls == []


def test_controls_inside_permission_prompt_blocked(env):
    ctl = env.make()
    env.probe.ctx = ElementContext("Continue", "Button", ["Your approval is required to continue"])
    assert ctl.click(10, 10).error_code == "blocked"


def test_destructive_controls_need_confirmation(env):
    env.probe.ctx = ElementContext("Delete file", "Button", [])
    assert env.make().click(10, 10).error_code == "confirmation_required"
    assert env.make(confirm_fn=lambda a, r: False).click(11, 10).error_code == "blocked"
    assert env.make(confirm_fn=lambda a, r: True).click(12, 10).success


def test_consent_window_in_foreground_blocks_all_input(env):
    ctl = env.make()
    env.probe.fg = win(9, "用户帐户控制", "consent.exe")
    for r in (ctl.click(10, 10), ctl.type_text("x"), ctl.press("enter")):
        assert r.error_code == "blocked"
    env.probe.fg = win(9, "Windows Security", "CredentialUIBroker.exe", "Credential Dialog Xaml Host")
    assert ctl.press("enter", allow_repeat=True).error_code == "blocked"


def test_blocked_and_confirm_hotkeys(env):
    ctl = env.make()
    assert ctl.hotkey("win", "r").error_code == "blocked"
    assert ctl.hotkey("alt", "F4").error_code == "confirmation_required"
    env.make(confirm_fn=lambda a, r: True)
    ctl2 = env.make(confirm_fn=lambda a, r: True)
    assert ctl2.hotkey("alt", "f4").success
    ctl2.safety.owned_windows.add(1)            # own window: closing it does not need confirmation
    assert env.make().hotkey("ctrl", "s").success


def test_target_window_and_allowlist(env):
    ctl = env.make()
    assert ctl.type_text("x", target_hwnd=2).error_code == "blocked"     # foreground is hwnd 1
    assert ctl.type_text("y", target_hwnd=1).success
    ctl.safety.allowed_windows = {2}
    assert ctl.click(10, 10).error_code == "blocked"


def test_password_field_blocks_typing(env):
    env.probe.password = True
    assert env.make().type_text("secret").error_code == "blocked"


def test_close_window_needs_confirmation_unless_owned(env):
    ctl = env.make()
    assert ctl.close_window(2).error_code == "confirmation_required"
    ctl.safety.owned_windows.add(2)
    assert ctl.close_window(2).success and ("close", 2) in env.windows.calls


# ------------------------------------------------------------------ stop / pause / takeover / timeout / dedupe
def test_emergency_stop_interrupts_typing_and_releases_keys(env):
    ctl = env.make()
    ctl.key_down("shift")
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.type_text("x" * 400, interval_ms=5)))
    th.start()
    time.sleep(0.15)
    ctl.emergency_stop("test")
    th.join(3)
    r = out["r"]
    assert r.error_code == "emergency_stop" and ctl.safety.state is SafetyState.STOPPED
    typed = sum(1 for e in env.backend.keys() if e[0] == "unicode" and e[2])
    assert 0 < typed < 400
    assert ("vk", 0x10, False, False) in env.backend.keys() and ctl.held_keys == []
    assert ctl.click(1, 1).error_code == "emergency_stop"
    ctl.safety.reset()
    assert ctl.click(1, 1).success


def test_pause_resume_and_takeover_detection(env):
    ctl = env.make()
    assert ctl.click(100, 100).success
    env.backend.pos = (600, 400)                        # the user moved the mouse
    r = ctl.click(101, 100)
    assert r.error_code == "user_takeover" and ctl.safety.state is SafetyState.TAKEOVER
    assert ctl.type_text("x").error_code == "user_takeover"
    ctl.safety.resume()
    assert ctl.click(102, 100).success
    ctl.safety.pause("user")
    assert ctl.click(103, 100).error_code == "paused"
    ctl.safety.resume()
    assert ctl.click(104, 100).success


def test_action_timeout(env):
    r = env.make().execute({"action": "wait", "parameters": {"ms": 2000, "timeout_s": 0.1}})
    assert r.error_code == "timeout" and r.duration_ms < 1000


def test_duplicate_actions_rejected(env):
    ctl = env.make()
    assert ctl.click(10, 10).success
    assert ctl.click(10, 10).error_code == "duplicate_action"
    assert ctl.click(10, 10, allow_repeat=True).success
    a = Action("move", {"x": 5, "y": 5})
    assert ctl.execute(a).success
    assert ctl.execute(a).error_code == "duplicate_action"       # same action id


# ------------------------------------------------------------------ UIA actions
def test_uia_invoke_set_value_select_and_state(env):
    ctl = env.make()
    r = ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": 1, "name": "Click Me"}})
    assert r.success and env.elements[0].calls == ["invoke"] and env.backend.events == []
    r = ctl.execute({"action": "uia_set_value", "parameters": {"hwnd": 1, "automation_id": "101", "value": "你好"}})
    assert r.success and r.data["value"] == "你好"
    r = ctl.execute({"action": "uia_select", "parameters": {"hwnd": 1, "name": "Item 005"}})
    assert r.success and r.data["selected"] is True
    st = ctl.execute({"action": "uia_get_state", "parameters": {"hwnd": 1, "automation_id": "101"}})
    assert st.success and st.data["element"]["enabled"] and "Value" in st.data["element"]["patterns"]
    nf = ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": 1, "name": "Missing"}})
    assert nf.error_code == "not_found"
    pu = ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": 1, "name": "Name"}})
    assert pu.error_code == "pattern_unavailable"


def test_uia_protected_elements_blocked(env):
    ctl = env.make(confirm_fn=lambda a, r: True)
    for name in ("Allow", "Always deny"):
        for action in ("uia_invoke", "uia_click", "uia_focus"):
            r = ctl.execute({"action": action, "parameters": {"hwnd": 1, "name": name}})
            assert r.error_code == "blocked", (name, action, r)
    assert env.elements[1].calls == [] and env.elements[2].calls == []


def test_uia_click_falls_back_to_mouse_only_without_patterns(env):
    ctl = env.make()
    r = ctl.execute({"action": "uia_click", "parameters": {"hwnd": 1, "name": "Click Me"}})
    assert r.data["method"] == "invoke" and env.backend.events == []
    r = ctl.execute({"action": "uia_click", "parameters": {"hwnd": 1, "name": "Canvas", "control_type": "Pane"}})
    assert r.success and r.data["method"] == "mouse" and env.backend.events[0] == ("move", 150, 120)


# ------------------------------------------------------------------ windows / apps / files
def test_window_actions(env):
    ctl = env.make()
    assert ctl.list_windows().data["count"] == 2
    assert ctl.get_window_bounds(1).data["rect"] == (0, 0, 800, 600)
    assert ctl.focus_window(2).success and ("focus", 2) in env.windows.calls
    assert ctl.focus_window(99).error_code == "not_found"
    assert ctl.minimize_window(1).success


def test_application_manager_launch_and_arg_validation(tmp_path):
    exe = tmp_path / "fakeapp.exe"
    exe.write_bytes(b"")
    doc = tmp_path / "doc.txt"
    doc.write_text("x")
    wm = FakeWindows()
    launched = []

    class Proc:
        pid = 4242

    def popen(argv, **kw):
        launched.append((argv, kw))
        wm.known[77] = win(77, "doc.txt - Fake", "fakeapp.exe")
        return Proc()

    spec = AppSpec("fake", "Fake", paths=[str(exe)], process_names=["fakeapp.exe"], allow_file_arg=True)
    am = ApplicationManager({"fake": spec}, wm, popen=popen, processes=lambda: [(4242, "FakeApp.exe")])
    assert am.find_application("fake").found and am.is_application_running("fake")
    with guard.authorized("execute"):
        r = am.launch_application("fake", [str(doc)])
    assert r.hwnd == 77 and r.pid == 4242 and launched[0][0] == [str(exe), str(doc.resolve())]
    assert launched[0][1]["shell"] is False
    for bad in (["--remote-debugging-port=9222"], ["/c", "calc"], ["C:/does/not/exist.txt"],
                ["https://example.com"], ["notepad & calc"]):
        with pytest.raises(Exception):
            am.validate_args(spec, bad)
    with pytest.raises(Exception, match="unknown app_id"):
        am.find_application("powershell")


def test_launch_registers_owned_window(env, tmp_path):
    exe = tmp_path / "fakeapp.exe"
    exe.write_bytes(b"")

    def popen(argv, **kw):
        env.windows.known[55] = win(55, "Fake", "fakeapp.exe")
        return type("P", (), {"pid": 1})()

    ctl = env.make()
    ctl._apps = ApplicationManager({"fake": AppSpec("fake", "Fake", paths=[str(exe)], process_names=["fakeapp.exe"])},
                                  env.windows, popen=popen, processes=lambda: [])
    ctl._validator.apps = ctl._apps
    r = ctl.launch_application("fake")
    assert r.success and r.data["hwnd"] == 55 and 55 in ctl.safety.owned_windows
    assert ctl.launch_application("cmd").error_code == "validation_error"


def test_real_application_config_has_required_apps():
    cfg = ExecutorConfig.load()
    am = ApplicationManager.load(cfg.applications_config)
    assert {"notepad", "edge", "chrome", "vscode"} <= set(am.app_ids())


def test_file_manager_is_confined_to_roots(env):
    ctl = env.make(confirm_fn=lambda a, r: True)
    root = env.tmp
    (root / "a.txt").write_text("hello")
    assert ctl.execute({"action": "file_create_folder", "parameters": {"path": str(root / "sub")}}).success
    assert ctl.execute({"action": "file_copy", "parameters": {"src": str(root / "a.txt"),
                                                              "dst": str(root / "sub" / "a.txt")}}).success
    dup = ctl.execute({"action": "file_copy", "parameters": {"src": str(root / "a.txt"),
                                                             "dst": str(root / "sub" / "a.txt"), "allow_repeat": True}})
    assert dup.error_code == "validation_error"
    lst = ctl.execute({"action": "file_list", "parameters": {"path": str(root)}})
    assert {e["name"] for e in lst.data["entries"]} == {"a.txt", "sub"}
    outside = ctl.execute({"action": "file_list", "parameters": {"path": str(root.parent)}})
    assert outside.error_code == "blocked"
    trav = ctl.execute({"action": "file_list", "parameters": {"path": str(root / ".." / "..")}})
    assert trav.error_code == "blocked"
    assert env.make().execute({"action": "file_rename", "parameters": {
        "path": str(root / "a.txt"), "new_name": "b.txt"}}).error_code == "confirmation_required"
    assert ctl.execute({"action": "file_rename", "parameters": {"path": str(root / "a.txt"),
                                                                "new_name": "b.txt"}}).success
    assert (root / "b.txt").exists()
    assert "file_delete" not in {a for a in __import__("executor").ACTIONS}


def test_metrics_summary(env):
    ctl = env.make()
    ctl.click(1, 1)
    ctl.click(2, 2)
    ctl.hotkey("win", "r")
    ctl.execute({"action": "click", "parameters": {"x": -5, "y": 1}})
    s = ctl.metrics.summary()
    assert s["actions"]["click"]["succeeded"] == 2 and s["actions"]["click"]["blocked"] == 1
    assert s["actions"]["hotkey"]["blocked"] == 1 and s["failure_rate"] == 0.0


def test_internal_errors_become_structured_results(env):
    ctl = env.make()

    def boom(*a):
        raise RuntimeError("kaboom")

    ctl._handlers["move"] = boom
    r = ctl.move_to(1, 1)
    assert not r.success and r.error_code == "internal_error" and "kaboom" in r.error


# ------------------------------------------------------------------ Phase 2 fixes: halt semantics
def test_pause_and_takeover_release_held_keys_and_buttons(env):
    for halt in ("pause", "takeover"):
        ctl = env.make()
        env.backend.events.clear()
        assert ctl.key_down("ctrl", allow_repeat=True).success
        assert ctl.mouse_down("left", allow_repeat=True).success
        assert ctl.held_keys == ["ctrl"] and ctl.held_buttons == {"left"}
        getattr(ctl.safety, halt)("test")
        assert ("vk", 0x11, False, False) in env.backend.keys(), halt
        assert ("button", "left", False) in env.backend.events, halt
        assert ctl.held_keys == [] and ctl.held_buttons == set()
        ctl.safety.resume()


def test_read_only_actions_allowed_while_paused_writes_refused(env):
    ctl = env.make()
    (env.tmp / "f.txt").write_text("x")
    for halt, code in (("pause", "paused"), ("takeover", "user_takeover")):
        getattr(ctl.safety, halt)("test")
        reads = [ctl.list_windows(), ctl.get_active_window(), ctl.get_window_bounds(1),
                 ctl.execute({"action": "uia_find", "parameters": {"hwnd": 1, "control_type": "Button"}}),
                 ctl.execute({"action": "uia_get_state", "parameters": {"hwnd": 1, "automation_id": "101"}}),
                 ctl.execute({"action": "file_list", "parameters": {"path": str(env.tmp)}})]
        assert all(r.success for r in reads), (halt, [r.error for r in reads if not r.success])
        env.backend.events.clear()
        writes = [ctl.click(5, 5, allow_repeat=True), ctl.type_text("x", allow_repeat=True),
                  ctl.hotkey("ctrl", "s", allow_repeat=True), ctl.focus_window(2, allow_repeat=True),
                  ctl.execute({"action": "uia_invoke", "parameters": {"hwnd": 1, "name": "Click Me",
                                                                      "allow_repeat": True}}),
                  ctl.execute({"action": "file_create_folder", "parameters": {"path": str(env.tmp / halt)}})]
        assert [r.error_code for r in writes] == [code] * len(writes), (halt, [r.error_code for r in writes])
        assert env.backend.events == [] and env.elements[0].calls == [] and not (env.tmp / halt).exists()
        ctl.safety.resume()


def test_read_only_after_emergency_stop_follows_config(env):
    ctl = env.make()
    ctl.emergency_stop("test")
    assert ctl.list_windows().error_code == "emergency_stop"          # default: everything refused
    ctl2 = env.make(read_only_while_stopped=True)
    ctl2.emergency_stop("test")
    assert ctl2.list_windows().success and ctl2.click(1, 1).error_code == "emergency_stop"
    ctl3 = env.make(read_only_while_paused=False)
    ctl3.safety.pause("test")
    assert ctl3.list_windows().error_code == "paused"


def test_takeover_detected_while_typing_long_text(env):
    ctl = env.make()
    assert ctl.key_down("shift").success
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("r", ctl.type_text("y" * 400, interval_ms=5)))
    th.start()
    time.sleep(0.15)
    env.backend.pos = (900, 700)                      # the user grabs the mouse mid-typing
    th.join(3)
    r = out["r"]
    typed = sum(1 for e in env.backend.keys() if e[0] == "unicode" and e[2])
    assert r.error_code == "user_takeover" and ctl.safety.state is SafetyState.TAKEOVER, r
    assert 0 < typed < 400
    assert ("vk", 0x10, False, False) in env.backend.keys() and ctl.held_keys == []


def test_typing_without_mouse_movement_is_not_a_takeover(env):
    env.backend.pos = (10, 10)
    r = env.make().type_text("z" * 50, interval_ms=1)
    assert r.success and r.data["chars"] == 50


def test_alt_focus_fallback_is_guarded(env):
    from executor.windows import WindowManager
    b = FakeBackend()
    assert WindowManager(b).alt_guard is None              # no guard -> Alt fallback is never used
    blocked = WindowManager(b, alt_guard=lambda: False)
    blocked._alt(0)
    assert b.events == []
    ctl = env.make()
    assert ctl._alt_fallback_allowed() is True
    env.probe.fg = win(5, "Untitled (Workspace) - Kiro", "Kiro.exe")
    assert ctl._alt_fallback_allowed() is False            # never tap Alt into a protected window
    env.probe.fg = win(9, "用户帐户控制", "consent.exe")
    assert ctl._alt_fallback_allowed() is False
    env.probe.fg = win()
    ctl.safety.allowed_windows = {42}
    assert ctl._alt_fallback_allowed() is False            # foreground not in the allowlist
    ctl.safety.allowed_windows = None
    ctl.safety.pause("test")
    assert ctl._alt_fallback_allowed() is False
    ctl.safety.resume()
    assert env.make(dry_run=True)._alt_fallback_allowed() is False


def test_real_window_manager_gets_the_guard(tmp_path):
    ctl = ExecutorController(ExecutorConfig(), input_backend=FakeBackend(), screen=FakeScreen(),
                             apps=ApplicationManager({}, FakeWindows()), files=FileManager([tmp_path]),
                             probe=FakeProbe(FakeBackend()))
    assert ctl._windows.alt_guard is not None and ctl._windows.alt_guard() is False   # dry-run by default
