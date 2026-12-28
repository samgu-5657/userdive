"""Mock tests for milestone M1: slow even user movement, URLs in a running browser, screenshots."""
from __future__ import annotations

import json

import pytest

import guard
from executor import input_monitor as im
from executor.applications import ApplicationManager, AppSpec
from executor.results import LaunchFailed
from executor.win32 import AGENT_TAG
from screen import capture as cap
from screen.coordinate_mapper import CoordinateError, Region
from test_executor import FakeWindows, env, win  # noqa: F401 - env is a fixture


# ------------------------------------------------------------------ slow, even movement during agent moves
class Cursor:
    """A cursor moved by the agent and by the user, reported to the monitor like the low-level hook does."""

    def __init__(self, **kw):
        self.pos, self.t, self.signals = (500, 500), 100.0, []
        self.mon = im.InputMonitor(cursor_pos=lambda: self.pos, clock=lambda: self.t, **kw)
        self.mon.on_input = self.signals.append

    def agent(self, dx, dy):
        self.pos = (self.pos[0] + dx, self.pos[1] + dy)
        self.mon.handle_mouse(im.WM_MOUSEMOVE, *self.pos, True, AGENT_TAG)

    def user(self, dx, dy):
        new = (self.pos[0] + dx, self.pos[1] + dy)          # the hook runs before the cursor moves
        self.mon.handle_mouse(im.WM_MOUSEMOVE, *new, False, 0)
        self.pos = new


@pytest.mark.parametrize("step_s", [0.016, 0.1, 0.4])
def test_one_pixel_between_agent_moves_adds_up(step_s):
    c = Cursor()
    for i in range(1, 4):
        c.agent(7, 4)
        c.t += step_s
        c.user(1, 0)
        assert len(c.signals) == (i == 3)                    # exactly at 3 px


def test_agent_moves_and_jitter_alone_never_signal():
    c = Cursor()
    for i in range(400):
        c.agent(9, -5)
        c.t += 0.016
        c.user(*[(1, 0), (0, 1), (-1, 0), (0, -1)][i % 4])   # vibration cancels out
    assert c.signals == []


def test_movement_is_forgotten_after_a_pause():
    c = Cursor()
    for _ in range(10):
        c.user(1, 0)
        c.user(1, 0)
        c.agent(5, 5)
        c.t += 0.6
    assert c.signals == []


def test_own_cursor_correction_keeps_what_the_user_moved():
    c = Cursor()
    for i in range(3):
        c.user(1, 0)
        if i < 2:
            c.mon.expect_move(700 + i, 700)
            c.mon.handle_mouse(im.WM_MOUSEMOVE, 700 + i, 700, False, 0)
            c.pos = (700 + i, 700)
    assert c.signals == ["mouse move"]


# ------------------------------------------------------------------ URL while the browser is running
@pytest.fixture
def browser(tmp_path):
    exe = tmp_path / "b.exe"
    exe.write_bytes(b"")
    wm = FakeWindows()

    def w(hwnd, title, fg=False):
        x = win(hwnd, title, "b.exe")
        x.foreground = fg
        return x
    wm.known = {1: w(1, "editor", True), 10: w(10, "mail"), 11: w(11, "video 0:01")}
    wm.known[1].process_name = "other.exe"

    def go(on_start, timeout_s=3.0, args=("http://127.0.0.1/",)):
        am = ApplicationManager({"b": AppSpec("b", "B", paths=[str(exe)], process_names=["b.exe"], allow_url_arg=True)},
                                wm, popen=lambda *a, **k: (on_start(), type("P", (), {"pid": 1}))[1],
                                processes=lambda: [])
        with guard.authorized("execute"):
            return am.launch_application("b", list(args), timeout_s=timeout_s)
    return wm, w, go


def test_url_opens_as_a_tab_of_the_front_window(browser):
    wm, w, go = browser

    def start():
        wm.known[1].foreground = False
        wm.known[10] = w(10, "our page", True)
        wm.known[11] = w(11, "video 0:02")                   # changes by itself, stays in the background
    r = go(start)
    assert (r.hwnd, r.title, r.reused_window) == (10, "our page", True) and r.duration_ms < 1000


def test_url_tab_without_focus_needs_a_single_lasting_change(browser):
    wm, w, go = browser
    r = go(lambda: wm.known.update({10: w(10, "our page")}))
    assert r.hwnd == 10 and r.reused_window and r.duration_ms >= 1400
    with pytest.raises(LaunchFailed, match="check before retrying"):    # two candidates: do not guess
        go(lambda: wm.known.update({10: w(10, "our page 2"), 11: w(11, "video 0:09")}), timeout_s=2.0)


def test_url_in_a_new_window_is_still_a_new_window(browser):
    wm, w, go = browser
    r = go(lambda: wm.known.update({12: w(12, "our page", True)}))
    assert r.hwnd == 12 and not r.reused_window


def test_no_evidence_is_a_failure_and_no_url_ignores_title_changes(browser):
    wm, w, go = browser
    with pytest.raises(LaunchFailed, match="check before retrying"):
        go(lambda: None, timeout_s=0.3)
    with pytest.raises(LaunchFailed):
        go(lambda: wm.known.update({10: w(10, "changed", True)}), timeout_s=0.3, args=())


def test_reused_browser_window_is_not_owned(env, browser):  # noqa: F811
    wm, w, go = browser
    ctl = env.make()
    r = go(lambda: wm.known.update({10: w(10, "our page", True)}))
    ctl._apps.launch_application = lambda *a, **k: r
    ctl._apps.specs["b"] = AppSpec("b", "B", allow_url_arg=True)
    res = ctl.launch_application("b", ["http://127.0.0.1/"])
    assert res.success and res.data["shared_window"] and 10 not in ctl.safety.owned_windows


# ------------------------------------------------------------------ screenshots
class FakeMss:
    """Every pixel encodes its own screen position: blue = x, green = y (mod 256)."""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def grab(self, m):
        class Shot:
            size = (m["width"], m["height"])
            bgra = b"".join(bytes([(m["left"] + x) % 256, (m["top"] + y) % 256, 7, 0])
                            for y in range(m["height"]) for x in range(m["width"]))
        return Shot


@pytest.fixture
def shoot(monkeypatch):
    monkeypatch.setattr(cap, "virtual_screen", lambda: Region(-100, 0, 300, 80))
    return lambda region=None: cap.capture(region, grabber=FakeMss)


def test_capture_pixels_map_back_to_the_screen(shoot):
    c = shoot(Region(-20, 10, 40, 30))
    r, g, b = c.image.getpixel((25, 4))
    assert (r, g, b) == (7, 14, 5) and c.to_screen(25, 4) == (5, 14)
    assert c.to_screen(50, 8, (80, 60)) == (5, 14)            # a copy resized 2x for the model


def test_capture_is_clipped_and_refuses_off_screen(shoot):
    assert shoot(Region(150, 60, 500, 500)).region == Region(150, 60, 50, 20)
    assert shoot().region == Region(-100, 0, 300, 80)
    with pytest.raises(CoordinateError):
        shoot(Region(900, 900, 10, 10))


def test_screenshot_action_is_read_only_and_never_leaks_pixels(env, shoot):  # noqa: F811
    ctl = env.make()
    ctl._capture = shoot
    ctl.safety.pause("test")
    r = ctl.query({"action": "screenshot", "parameters": {"region": [0, 0, 20, 10]}})
    assert r.success and r.data["capture"].image.size == (20, 10)
    text = json.dumps(r.to_dict())
    assert json.loads(text)["data"]["capture"]["region"] == [0, 0, 20, 10] and "Image" not in text + repr(r)
    assert all(row.data == {} for rows in ctl.metrics._rows.values() for row in rows)
    ctl.emergency_stop()
    assert ctl.screenshot().error_code == "emergency_stop"


def test_screenshot_parameters(env, shoot):  # noqa: F811
    ctl = env.make()
    ctl._capture = shoot
    assert ctl.screenshot(hwnd=1).data["capture"].region == Region(0, 0, 200, 80)      # frame clipped to the screen
    for bad in ({"region": [0, 0, 0, 5]}, {"region": [1, 2, 3]}, {"region": [0, 0, 5.5, 5]},
                {"hwnd": 1, "region": [0, 0, 5, 5]}):
        assert ctl.screenshot(**bad).error_code == "validation_error"
    assert ctl.screenshot(region=[900, 900, 5, 5]).error_code == "input_failed"
    env.windows.known[1].minimized = True
    assert ctl.screenshot(hwnd=1).error_code == "input_failed"
