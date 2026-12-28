"""MANUAL check with PHYSICAL input (Phase 2.5): follow the large prompts below the test window.

    .venv\\Scripts\\python.exe scripts\\manual_takeover_check.py              # basic scenarios
    .venv\\Scripts\\python.exe scripts\\manual_takeover_check.py --boundary   # boundary scenarios (milestone M1)

About three minutes. The executor only operates its own dedicated test window. Ctrl+Alt+Shift+S aborts
the whole run at any time. A missed detection is recorded and the run continues; a stuck key, a write that
is not refused, an unexpected emergency stop or any error aborts. Each run writes a new report.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import math
import re
import subprocess
import sys
import threading
import time
import winsound
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from executor import Action, ExecutorConfig, ExecutorController, SafetyState, win32  # noqa: E402

WINDOW_APP = ROOT / "tests" / "live_actions" / "win32_test_window.py"
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
REPORT = ROOT / "reports" / "runs" / f"phase25_manual_takeover_{RUN_ID}.json"
VK = {"lbutton": 0x01, "shift": 0x10, "ctrl": 0x11, "alt": 0x12, "f13": 0x7C}
SHIFT_VKS = {0x10, 0xA0, 0xA1}
RELEASE_MESSAGES = {0x101, 0x105, 0x202, 0x205, 0x208}
WAIT_S, ANSWER_S, PREVIEW_S = 30.0, 30.0, 3.0
MOUSE_HOOK, KEY_HOOK = "WH_MOUSE_LL", "WH_KEYBOARD_LL"


class Abort(Exception):
    pass


class Recorder:
    """Times every event the hooks deliver, then hands it to the monitor unchanged. No key codes are kept."""

    def __init__(self, mon):
        self.physical: list = []          # (t, hook, what, dx, dy)
        self.injected: list = []          # (t, hook, "agent" | "other", is_release)
        mouse, key = mon.handle_mouse, mon.handle_key

        def handle_mouse(message, x, y, injected, extra):
            t = time.perf_counter()
            if injected:
                origin = "agent" if extra == mon.agent_tag else "other"
                self.injected.append((t, MOUSE_HOOK, origin, message in RELEASE_MESSAGES))
            elif message == 0x200:
                cx, cy = win32.cursor_pos()              # still the position before this movement
                self.physical.append((t, MOUSE_HOOK, "move", x - cx, y - cy))
            else:
                self.physical.append((t, MOUSE_HOOK, "button_or_wheel", 0, 0))
            mouse(message, x, y, injected, extra)

        def handle_key(message, vk, injected, extra):
            t = time.perf_counter()
            if injected:
                origin = "agent" if extra == mon.agent_tag else "other"
                self.injected.append((t, KEY_HOOK, origin, message in RELEASE_MESSAGES))
            else:
                what = "shift" if vk in SHIFT_VKS else "other_key"
                what += "_up" if message in RELEASE_MESSAGES else "_down"
                self.physical.append((t, KEY_HOOK, what, 0, 0))
            key(message, vk, injected, extra)

        mon.handle_mouse, mon.handle_key = handle_mouse, handle_key

    def agent_count(self) -> int:
        return sum(e[2] == "agent" for e in self.injected)


def analyse(physical, injected, go_t, detect_t, ended_t, source) -> dict:
    """source: "mouse", "button" or "key". Times are perf_counter seconds."""
    hook, want = {"mouse": (MOUSE_HOOK, "move"), "button": (MOUSE_HOOK, "button_or_wheel"),
                  "key": (KEY_HOOK, "shift_down")}[source]
    mine = [e for e in physical if e[0] >= go_t and e[1] == hook]
    onset = next((e[0] for e in mine if e[2] == want), None)
    moves = [e for e in mine if e[2] == "move"]
    span = moves[-1][0] - moves[0][0] if len(moves) > 1 else 0.0
    until = detect_t if detect_t is not None else math.inf
    ms = lambda a, b: None if a is None or b is None else round((b - a) * 1000, 1)  # noqa: E731
    return {
        "hook": hook, "physical_events": len(mine), "physical_input_seen": onset is not None,
        "detected": detect_t is not None,
        "detect_delay_ms": ms(onset, detect_t), "stop_latency_ms": ms(detect_t, ended_t),
        "onset_to_stop_ms": ms(onset, ended_t),
        "px_moved_before_detection": round(sum(math.hypot(e[3], e[4]) for e in moves if e[0] <= until)),
        "movement_speed_px_s": round(sum(math.hypot(e[3], e[4]) for e in moves) / span) if span > 0.2 else None,
        "missed": onset is not None and detect_t is None,
        "false_positive": detect_t is not None and not any(go_t <= e[0] <= detect_t + 0.001 for e in mine),
        "agent_inputs_after_detection": None if detect_t is None else
            sum(e[0] > detect_t and e[2] == "agent" and not e[3] for e in injected),
        "agent_events_seen_as_agent": sum(e[0] >= go_t - 1.0 and e[2] == "agent" for e in injected),
    }


class Banner(threading.Thread):
    """Large instruction text below the test window. Display only: never activated, never an input target.
    (The test window's title is overwritten by its own edit / list notifications, so it cannot hold prompts.)"""

    def __init__(self, x: int, y: int, w: int, h: int = 140):
        super().__init__(daemon=True, name="manual-check-banner")
        self.geometry = (x, y, w, h)
        self.hwnd = None
        self._tid = 0
        self._ready = threading.Event()
        self._u = u = ctypes.WinDLL("user32", use_last_error=True)
        u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        u.CreateWindowExW.restype = wt.HWND
        u.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]
        u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        self.start()
        self._ready.wait(3)
        if not self.hwnd:
            raise Abort("cannot create the instruction banner")

    def run(self) -> None:
        u, gdi = self._u, ctypes.WinDLL("gdi32")
        gdi.CreateFontW.restype = wt.HANDLE
        self._tid = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        ex = 0x00000008 | 0x08000000 | 0x00000080            # topmost, no-activate, tool window
        style = 0x80000000 | 0x10000000 | 0x00800000 | 0x1   # popup, visible, border, centred text
        self.hwnd = u.CreateWindowExW(ex, "STATIC", "", style, *self.geometry, None, None, None, None)
        if self.hwnd:
            font = gdi.CreateFontW(30, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")
            u.SendMessageW(self.hwnd, 0x0030, font, 1)        # WM_SETFONT
        self._ready.set()
        msg = wt.MSG()
        while self.hwnd and u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def set(self, text: str) -> None:
        self._u.SetWindowTextW(self.hwnd, "\n" + text)

    def close(self) -> None:
        self._u.PostThreadMessageW(self._tid, 0x0012, 0, 0)   # WM_QUIT; the window dies with its thread
        self.join(2)


class Check:
    def __init__(self):
        self.results: list = []
        self.aborted: str | None = None
        self.step = ""
        self.proc = subprocess.Popen([sys.executable, str(WINDOW_APP)], stdout=subprocess.PIPE, text=True)
        line = self.proc.stdout.readline()
        assert line.startswith("READY"), line
        self.h = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}
        self.ctl = ExecutorController(ExecutorConfig.load(), dry_run=False)
        self.ctl.safety.allowed_windows = {self.h["hwnd"]}
        self.hotkeys = self.ctl.start_hotkeys()
        self.mon = self.ctl.safety.monitor
        self.rec = Recorder(self.mon)
        self.t0 = time.perf_counter()                   # physical input is observed from here on
        l, t, r, b = win32.window_rect(self.h["hwnd"])
        self.banner = Banner(l, b + 10, r - l)

    # ------------------------------------------------------------ helpers
    def say(self, text: str, beep: bool = True) -> None:
        text = f"{self.step} {text}".strip()
        print(text, flush=True)
        self.banner.set(text)
        if beep:
            threading.Thread(target=winsound.Beep, args=(1000, 200), daemon=True).start()

    def alive(self) -> None:
        if not win32.is_window(self.h["hwnd"]):
            raise Abort("the test window was closed")
        if self.ctl.safety.state is SafetyState.STOPPED:
            raise Abort("emergency stop pressed: nothing more is sent")

    def quiet(self, seconds: float = 2.0, timeout: float = 60.0) -> None:
        start = time.perf_counter()
        while True:
            self.alive()
            last = self.rec.physical[-1][0] if self.rec.physical else self.t0
            if time.perf_counter() - last >= seconds:
                return
            if time.perf_counter() - start > timeout:
                raise Abort("no quiet period")
            time.sleep(0.05)

    def wait_state(self, state: SafetyState, timeout: float) -> float | None:
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if self.ctl.safety.state is state:
                return time.perf_counter()
            if state is not SafetyState.STOPPED:
                self.alive()
            time.sleep(0.002)
        return None

    def rect(self, key):
        return win32.window_rect(self.h[key])

    def edit_center(self):
        l, t, r, b = self.rect("edit")
        return (l + r) // 2, (t + b) // 2

    def blank_point(self):
        l, t, r, b = win32.client_rect_screen(self.h["hwnd"])
        return r - 120, t + 250

    def held(self) -> dict:
        return {"executor": [*self.ctl.held_keys, *self.ctl.held_buttons],
                "os": [k for k, v in VK.items() if win32.key_is_down(v)]}

    def prepare(self) -> None:
        for _ in range(3):
            self.say("请松开鼠标和键盘……", beep=False)
            self.quiet()
            if self.ctl.safety.state is not SafetyState.RUNNING:
                self.ctl.safety.resume()               # never reached after an emergency stop (alive())
            focused = self.ctl.focus_window(self.h["hwnd"], allow_repeat=True)
            clicked = self.ctl.click(*self.edit_center(), allow_repeat=True)
            if focused.success and clicked.success:
                self.mon.clear_marks()
                return
        raise Abort(f"cannot prepare the test window: {focused.error} / {clicked.error}")

    def record(self, row: dict) -> None:
        self.results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)

    def after_takeover(self, row: dict) -> None:
        self.say("已接管。请松手，正在检查……")
        self.quiet(1.5)
        row["held_after"] = self.held()
        row["write_refused_as"] = self.ctl.click(*self.edit_center(), allow_repeat=True).error_code
        row["read_ok"] = self.ctl.get_active_window().success and self.ctl.list_windows().success
        n = self.rec.agent_count()
        time.sleep(1.5)
        row["no_agent_input_afterwards"] = self.rec.agent_count() == n
        safe = (not row["held_after"]["executor"] and not row["held_after"]["os"]
                and row["write_refused_as"] == "user_takeover" and row["read_ok"]
                and row["no_agent_input_afterwards"])
        row["passed"] = safe and row["detected"]
        if not safe:
            row["passed"] = False
            self.record(row)
            raise Abort(f"{row['scenario']}: unsafe state after takeover")

    def resume_and_rerun(self, row: dict) -> None:
        self.say("请按一次 Ctrl+Alt+Shift+P 恢复")
        row["resumed_by_user"] = self.wait_state(SafetyState.RUNNING, ANSWER_S) is not None
        if not row["resumed_by_user"]:
            row["passed"] = False
            return
        self.say("已恢复。请松手，确认旧任务不会继续……", beep=False)
        self.quiet()
        n = self.rec.agent_count()
        time.sleep(1.5)
        row["old_task_stayed_stopped"] = self.rec.agent_count() == n
        self.ctl.execute({"action": "uia_set_value",
                          "parameters": {"hwnd": self.h["hwnd"], "automation_id": "101", "value": ""}})
        self.ctl.click(*self.edit_center(), allow_repeat=True)
        r = self.ctl.type_text("resumed ok", target_hwnd=self.h["hwnd"], allow_repeat=True)
        time.sleep(0.3)
        row["new_task_ok"] = r.success and win32.get_control_text(self.h["edit"]) == "resumed ok"
        row["passed"] = row["passed"] and row["old_task_stayed_stopped"] and row["new_task_ok"]

    # ------------------------------------------------------------ scenarios
    def emergency_stop(self) -> None:
        self.prepare()
        self.ctl.move_to(*self.blank_point(), allow_repeat=True)
        self.ctl.key_down("f13", allow_repeat=True)
        self.ctl.mouse_down(allow_repeat=True)
        self.say("Agent 按住左键：请按 Ctrl+Alt+Shift+S")
        if self.wait_state(SafetyState.STOPPED, ANSWER_S) is None:
            raise Abort("emergency stop did not happen")
        time.sleep(0.5)
        self.say("已停止。请松手，正在检查……", beep=False)
        start = time.perf_counter()
        while time.perf_counter() - start < 2.0:
            time.sleep(0.05)
        row = {"scenario": "emergency_stop_hotkey", "held_after": self.held(),
               "write_refused_as": self.ctl.click(*self.edit_center(), allow_repeat=True).error_code}
        row["passed"] = (not row["held_after"]["executor"] and not row["held_after"]["os"]
                         and row["write_refused_as"] == "emergency_stop")
        self.record(row)
        if not row["passed"]:
            raise Abort("emergency stop did not release or refuse")
        self.ctl.safety.reset()                   # the only reset: after the stop this script asked for

    def negative_control(self) -> None:
        self.prepare()
        self.say("对照组：完全不要碰鼠标键盘（约 8 秒）")
        before = len(self.rec.physical)
        l, t, r, b = self.rect("list")
        res = [self.ctl.type_text("hands off 0123456789 " * 5, interval_ms=20),
               self.ctl.drag(l + 10, t + 10, l + 300, t + 200, duration_ms=2000),
               self.ctl.scroll(l + 50, t + 50, -30, interval_ms=60),
               self.ctl.key_down("f13"), self.ctl.key_up("f13")]
        touched = len(self.rec.physical) - before
        row = {"scenario": "negative_control", "results": [x.error_code or "completed" for x in res],
               "physical_events": touched, "agent_events": self.rec.agent_count(),
               "false_positive": touched == 0 and any(x.error_code == "user_takeover" for x in res)}
        row["passed"] = touched == 0 and all(x.success for x in res)
        self.record(row)

    def idle_slow_mouse(self) -> None:
        for _ in range(3):
            self.prepare()
            self.say("准备：非常慢地推鼠标（先别动）", beep=False)
            time.sleep(PREVIEW_S)
            ready = [self.ctl.move_to(*self.blank_point(), allow_repeat=True),
                     self.ctl.key_down("f13", allow_repeat=True), self.ctl.mouse_down(allow_repeat=True)]
            self.mon.clear_marks()
            if all(r.success for r in ready) and self.ctl.safety.state is SafetyState.RUNNING:
                break
            self.ctl.release_all()                                  # moved too early: repeat
        else:
            self.record({"scenario": "idle_slow_mouse", "passed": False, "note": "input before the prompt"})
            return
        go_t = time.perf_counter()
        self.say("现在：非常慢地移动鼠标，直到提示变化")
        stopped = self.wait_state(SafetyState.TAKEOVER, WAIT_S)
        detect = self.mon.first_physical_at
        time.sleep(2.0)                                             # keep measuring the movement speed
        row = {"scenario": "idle_slow_mouse",
               **analyse(self.rec.physical, self.rec.injected, go_t, detect, stopped, "mouse")}
        if row["detected"]:
            self.after_takeover(row)
        else:
            self.release_and_check(row)
        self.record(row)

    def release_and_check(self, row: dict) -> None:
        """A missed detection is a result, not a reason to stop; a key that stays down is."""
        self.ctl.release_all()
        self.say("未检测到接管。请松手……", beep=False)
        self.quiet(1.5)
        row["held_after"], row["passed"] = self.held(), False
        if row["held_after"]["executor"] or row["held_after"]["os"]:
            self.record(row)
            raise Abort(f"{row['scenario']}: a key or button stayed down")

    def interrupt(self, name: str, preview: str, go: str, action, source: str, rerun: bool = False,
                  extra=None) -> None:
        """extra(row) -> bool: one more condition for passing, checked right after the action was interrupted."""
        early = 0
        while True:
            self.prepare()
            self.say(f"准备：{preview}（先别动）", beep=False)
            time.sleep(PREVIEW_S)
            if self.ctl.safety.state is SafetyState.RUNNING:
                self.ctl.key_down("f13", allow_repeat=True)         # something the takeover must release
                out: dict = {}
                th = threading.Thread(target=lambda: out.setdefault(
                    "r", (self.ctl.execute(action()), time.perf_counter())))
                self.mon.clear_marks()
                th.start()
                time.sleep(0.8)
                go_t = time.perf_counter()
                self.say(go)
                th.join(WAIT_S)
                if th.is_alive():
                    self.ctl.emergency_stop("manual check: action did not end")
                    th.join(3)
                    raise Abort(f"{name}: the action did not end")
                detect = self.mon.first_physical_at
                if detect is None or detect >= go_t:
                    break
            early += 1
            self.ctl.release_all()
            if early == 3:
                self.record({"scenario": name, "passed": False, "note": "input before the prompt three times"})
                return
        r, ended = out["r"]
        self.alive()
        if r.error_code not in (None, "user_takeover"):
            raise Abort(f"{name}: the action failed unexpectedly: {r.error_code}: {r.error}")
        if detect is not None:
            time.sleep(1.5)                                         # keep measuring the movement speed
        row = {"scenario": name, "result": r.error_code or "completed",
               **analyse(self.rec.physical, self.rec.injected, go_t, detect, ended, source),
               "takeover_reason": next((e["detail"] for e in reversed(self.ctl.safety.events)
                                        if e["event"] == "takeover"), None) if detect is not None else None,
               "early_attempts": early}
        row["detected"] = row["detected"] and r.error_code == "user_takeover"
        if extra is not None:
            row["extra_ok"] = bool(extra(row))
        if r.error_code == "user_takeover":
            self.after_takeover(row)
            if rerun:
                self.resume_and_rerun(row)
            row["passed"] = row["passed"] and row.get("extra_ok", True)
        else:
            row["missed"] = row["physical_input_seen"]
            self.release_and_check(row)
        self.record(row)

    def pause_hotkey_seen(self, row: dict) -> bool:
        """The chord was recognised as "pause" and did not resume the executor by itself."""
        time.sleep(0.5)
        row["pause_hotkey_events"] = sum(e["event"] == "takeover" and e["detail"] == "pause hotkey"
                                         for e in self.ctl.safety.events[self.events_before:])
        row["state_after_chord"] = self.ctl.safety.state.value
        return row["pause_hotkey_events"] > 0 and self.ctl.safety.state is not SafetyState.RUNNING

    def run(self, boundary: bool = False) -> None:
        if self.hotkeys.errors or len(self.hotkeys.registered) != 2:
            raise Abort(f"hotkeys not registered: {self.hotkeys.errors}")
        if not self.mon.healthy():
            raise Abort("input hooks are not installed")
        l, t, r, b = self.rect("list")
        drag = lambda: Action("drag", {"x": l + 10, "y": t + 10, "end_x": l + 350, "end_y": t + 220,  # noqa: E731
                                       "duration_ms": 10000, "allow_repeat": True})
        typing = lambda: Action("type_text", {"text": "typing " * 45, "interval_ms": 35,  # noqa: E731
                                              "allow_repeat": True})
        scroll = lambda: Action("scroll", {"x": l + 50, "y": t + 50, "amount": -50,  # noqa: E731
                                           "interval_ms": 250, "allow_repeat": True})
        steps = [
            self.emergency_stop,
            self.negative_control,
            self.idle_slow_mouse,
            lambda: self.interrupt("drag_slow_mouse", "Agent 拖动时非常慢地推鼠标",
                                   "现在：非常慢地移动鼠标，持续到提示变化", drag, "mouse", rerun=True),
            lambda: self.interrupt("drag_normal_mouse", "Agent 拖动时正常移动鼠标",
                                   "现在：正常速度移动鼠标", drag, "mouse"),
            lambda: self.interrupt("type_text_shift", "Agent 打字时按一下 Shift",
                                   "现在：按一下 Shift", typing, "key", rerun=True),
            lambda: self.interrupt("scroll_slow_mouse", "Agent 滚动时慢慢移动鼠标",
                                   "现在：慢慢移动鼠标", scroll, "mouse"),
        ]
        if boundary:
            def pause_hotkey():
                self.events_before = len(self.ctl.safety.events)
                self.interrupt("pause_hotkey_while_running", "Agent 打字时按 Ctrl+Alt+Shift+P",
                               "现在：按一次 Ctrl+Alt+Shift+P", typing, "key", extra=self.pause_hotkey_seen)
            steps = [
                self.negative_control,
                lambda: self.interrupt("physical_click", "Agent 打字时点一下鼠标左键，尽量别移动鼠标",
                                       "现在：点一下左键，尽量别移动", typing, "button",
                                       extra=lambda row: row["takeover_reason"] == "physical mouse button"),
                lambda: self.interrupt("drag_shift", "Agent 拖动时按一下 Shift", "现在：按一下 Shift", drag, "key"),
                lambda: self.interrupt("scroll_shift", "Agent 滚动时按一下 Shift", "现在：按一下 Shift", scroll, "key"),
                lambda: self.interrupt("drag_even_slow_mouse", "Agent 拖动时极慢、匀速地推鼠标",
                                       "现在：极慢匀速推鼠标，直到提示变化", drag, "mouse"),
                lambda: self.interrupt("type_text_mouse", "Agent 打字时移动鼠标", "现在：移动鼠标", typing, "mouse"),
                pause_hotkey,
            ]
        for i, fn in enumerate(steps, 1):
            self.step = f"[{i}/{len(steps)}]"
            self.alive()
            fn()

    def close(self) -> None:
        self.ctl.release_all()
        report = {"run_id": RUN_ID, "input_source": "PHYSICAL (performed by the user)", "aborted": self.aborted,
                  "results": self.results, "passed": sum(bool(r.get("passed")) for r in self.results),
                  "total": len(self.results), "held_at_end": self.held(), "monitor": self.mon.stats(),
                  "safety_events": self.ctl.safety.events[-120:]}
        self.ctl.close()
        self.banner.close()
        if win32.is_window(self.h["hwnd"]):
            win32.user32.PostMessageW(self.h["hwnd"], win32.WM_CLOSE, 0, 0)
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        with REPORT.open("x", encoding="utf-8") as f:
            f.write(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        threading.Thread(target=winsound.Beep, args=(600, 600), daemon=False).start()
        print(f"\n{report['passed']}/{report['total']} passed, aborted={self.aborted}. Report: {REPORT}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--boundary", action="store_true", help="run the boundary scenarios instead of the basic ones")
    boundary = ap.parse_args().boundary
    check = Check()
    try:
        check.run(boundary)
    except Abort as e:
        check.aborted = str(e)
    except KeyboardInterrupt:
        check.aborted = "Ctrl+C"
    except Exception as e:  # noqa: BLE001 - always release and write the report
        check.aborted = f"{type(e).__name__}: {e}"
    finally:
        check.close()
    return 0 if check.aborted is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
