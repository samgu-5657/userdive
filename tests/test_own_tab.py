"""Mock tests for OwnTab: a fake Notepad whose single Document shows the active tab. No real input."""
from __future__ import annotations

import pytest

import executor.own_tab as own_tab
from executor import Action
from executor.own_tab import OwnTab, OwnTabError
from test_executor import FakeElement, FakeUIA, env, win  # noqa: F401 - env is a fixture

HWND, SECRET = 1, "user secret"
FAST = {"quiet_s": 0.0, "timeout_s": 0.5}


class Notepad(FakeUIA):
    """Tabs are [name, text, dirty]. Reacts to the key events the executor sends."""

    def __init__(self, path, backend):
        self.path, self.tabs = path, [[SECRET, SECRET, True], [path.name, path.read_text(), False]]
        self.active, self.open, self.on_close = 1, True, lambda: None
        inner = backend.key_events
        ctrl = [False]

        def key_events(ev):
            inner(ev)
            for _, code, down, *_rest in ev:
                if code == 0x11:
                    ctrl[0] = down
                elif down and ctrl[0] and code == 0x53:
                    t = self.tabs[self.active]
                    t[2] = False
                    if t[0] == path.name:
                        path.write_text(t[1], encoding="utf-8")
                elif down and ctrl[0] and code == 0x57:
                    self.tabs.pop(self.active)
                    self.active, self.open = 0, bool(self.tabs)
                    self.on_close()
        backend.key_events = key_events

    def title(self):
        name, _, dirty = self.tabs[self.active]
        return f"{'*' if dirty else ''}{name} - Notepad"

    @property
    def elements(self):
        np, t = self, self.tabs[self.active]

        class Doc(FakeElement):
            def set_value(self, v):
                t[1], t[2] = v, True

            def get_value(self):
                return t[1]
        assert np.open
        return [Doc("editor", "Document", patterns=("Value", "Text"))] + [
            FakeElement(f"{n}. {'modified' if d else 'saved'}", "TabItem") for n, _, d in self.tabs]


@pytest.fixture
def rig(env, tmp_path, monkeypatch):  # noqa: F811
    path = tmp_path / "lca_x.txt"
    path.write_text("marker 123")
    np = Notepad(path, env.backend)
    env.probe.fg = env.probe.at = win(HWND, "x", "Notepad.exe")
    monkeypatch.setattr(own_tab.win32, "window_text", lambda h: np.title())
    monkeypatch.setattr(own_tab.win32, "foreground", lambda: env.probe.fg.hwnd)
    monkeypatch.setattr(own_tab.win32, "is_window", lambda h: np.open)
    ctl = env.make(uia=np, dedupe_window_s=0.0)
    return env, np, ctl, OwnTab(ctl, HWND, path, "marker 123")


def refused(fn, env):
    before = len(env.backend.events)
    with pytest.raises(OwnTabError) as e:
        fn()
    assert SECRET not in str(e.value) and len(env.backend.events) == before


def test_write_save_and_close_touch_only_our_tab(rig):
    env, np, ctl, tab = rig
    ctl.safety.owned_windows.add(HWND)                 # launch saw one tab, the user's came later
    tab.claim(False, **FAST)
    assert tab.shared and len(tab.others) == 1 and HWND not in ctl.safety.owned_windows
    tab.set_text("第二行 中文\n")
    tab.save()
    assert tab.path.read_text(encoding="utf-8") == "第二行 中文\n"
    tab.close(**FAST)
    assert np.tabs == [[SECRET, SECRET, True]] and ctl.safety.confirm is None


@pytest.mark.parametrize("step", ["claim", "set_text", "save", "close"])
def test_nothing_is_sent_when_the_user_tab_is_active(rig, step):
    env, np, ctl, tab = rig
    if step != "claim":
        tab.claim(True, **FAST)
    np.active = 0
    refused({"claim": lambda: tab.claim(True, **FAST), "set_text": lambda: tab.set_text("x"),
             "save": tab.save, "close": lambda: tab.close(**FAST)}[step], env)
    assert np.tabs[0] == [SECRET, SECRET, True]


def test_same_name_but_other_text_is_not_ours(rig):
    env, np, ctl, tab = rig
    np.tabs[1][1] = SECRET
    refused(lambda: tab.set_text("x"), env)
    assert np.tabs[1][1] == SECRET


def test_unsaved_or_changed_tabs_are_not_closed(rig):
    env, np, ctl, tab = rig
    tab.claim(True, **FAST)
    tab.set_text("new")
    refused(lambda: tab.close(**FAST), env)
    tab.save()
    np.tabs.insert(0, ["another", SECRET, False])
    np.active = 2
    refused(lambda: tab.close(**FAST), env)
    assert len(np.tabs) == 3


def test_ambiguous_tab_names_are_refused(rig):
    env, np, ctl, tab = rig
    np.tabs[0][0] = tab.path.name
    refused(lambda: tab.claim(True, **FAST), env)


def test_closing_reports_a_lost_user_tab(rig):
    env, np, ctl, tab = rig
    np.tabs.insert(0, ["another", SECRET, False])
    np.active = 2
    tab.claim(True, **FAST)
    np.on_close = lambda: np.tabs.pop()
    with pytest.raises(OwnTabError):
        tab.close(close_timeout_s=0.2, **FAST)


def test_window_with_only_our_tab_is_closed_as_a_window(rig):
    env, np, ctl, tab = rig
    np.tabs.pop(0)
    np.active = 0
    ctl.safety.owned_windows.add(HWND)
    tab.claim(False, **FAST)
    tab.close(**FAST)
    assert not tab.shared and ("close", HWND) in env.windows.calls and env.backend.keys() == []


def test_confirmation_covers_only_ctrl_w_on_our_saved_active_tab(rig):
    env, np, ctl, tab = rig

    def ask(keys=("ctrl", "w"), hwnd=HWND, action="hotkey"):
        return tab.confirm_close(Action(action, {"keys": list(keys), "target_hwnd": hwnd}), "")
    assert ask()
    assert not ask(("ctrl", "shift", "w")) and not ask(hwnd=2) and not ask(action="close_window")
    np.tabs[1][2] = True
    assert not ask()                                   # unsaved
    np.tabs[1][2], np.active = False, 0
    assert not ask()                                   # the user's tab
    np.active, env.probe.fg = 1, win(2)
    assert not ask()                                   # another window in front
