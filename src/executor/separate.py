"""The executor in a process of its own, and a stand-in for it with the same interface.

Why: the emergency stop, the detection of the user's mouse and keyboard, and letting go of keys must work even if the
assistant hangs or dies. They live in the executor's process; the assistant only sends requests from a closed list.
- The assistant dies: everything is stopped and released, and the executor ends.
- The assistant freezes (no sign of life for FROZEN_S): everything is stopped and released.
- The executor dies: every further action fails, and the state reads STOPPED.

What it is not: a cage for hostile code. A program running as the same Windows user could send input by itself.

The two talk over a named pipe on this computer. Its name is random and both sides must know a random key, which is
passed on the standard input of the new process.
"""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
import threading
import time
from multiprocessing.connection import Client, Connection, Listener
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import guard

from .actions import ACTIONS, Action
from .applications import AppSpec
from .config import ExecutorConfig
from .controller import ExecutorController
from .results import ActionResult, ErrorCode
from .safety import SafetyState

FROZEN_S = 15.0                          # no sign of life for so long: the assistant hangs
BEAT_S = 1.0
START_S = 30.0
ANSWER_S = 180.0                         # a confirmation dialog closes itself long before


# ------------------------------------------------------------ the executor's side
def _operations(ctl) -> dict[str, Callable]:
    """Everything that can be asked for. Whatever is not listed here does not exist for the assistant."""
    s = ctl.safety

    def windows(what: str, hwnd: int | None = None):
        if what == "add":
            s.owned_windows.add(hwnd)
        elif what == "discard":
            s.owned_windows.discard(hwnd)
        elif what == "clear":
            s.owned_windows.clear()
        return set(s.owned_windows)

    def allow(hwnds):
        s.allowed_windows = None if hwnds is None else set(hwnds)
    return {
        "execute": ctl.execute, "query": ctl.query, "state": lambda: (s.state, s.reason), "dry_run": lambda: ctl.dry_run,
        "held": lambda: (list(ctl.held_keys), list(ctl.held_buttons)), "release_all": ctl.release_all, "emergency_stop": ctl.emergency_stop,
        "pause": s.pause, "takeover": s.takeover, "resume": s.resume, "reset": s.reset, "enable_live": ctl.enable_live,
        "enable_dry_run": ctl.enable_dry_run, "start_hotkeys": lambda: list(ctl.start_hotkeys().errors), "owned_windows": windows,
        "get_allowed": lambda: s.allowed_windows, "set_allowed": allow, "at": lambda x, y: s.probe.element_context_at(x, y),
        "hooks_healthy": lambda: s.monitor is not None and s.monitor.healthy()}


class Host:
    def __init__(self, ctl, listener: Listener, *, frozen_s: float = FROZEN_S, clock: Callable[[], float] = time.monotonic):
        self.ctl, self.listener, self.frozen_s, self.clock = ctl, listener, frozen_s, clock
        self.gone = threading.Event()
        self._ops = _operations(ctl)
        self._ask: Connection | None = None
        self._ask_lock = threading.Lock()
        self._last_beat: float | None = None
        ctl.safety.confirm = self._confirm

    def _confirm(self, act, reason: str) -> bool:
        """Asked by the executor before a risky action. No assistant, no answer, any error: no."""
        with self._ask_lock:
            try:
                if self._ask is None:
                    return False
                self._ask.send((act, reason))
                return self._ask.poll(ANSWER_S) and self._ask.recv() is True
            except (OSError, EOFError):
                return False

    def _serve(self, conn: Connection) -> None:
        try:
            role = conn.recv()
            if role == "questions":
                self._ask = conn
                return
            if role == "life":
                self._last_beat = self.clock()
                while True:
                    conn.recv()
                    self._last_beat = self.clock()
            while True:
                name, args, kwargs = conn.recv()
                try:
                    answer = (True, self._ops[name](*args, **kwargs))
                except Exception as e:  # noqa: BLE001 - goes back to the caller; the executor stays up
                    answer = (False, f"{type(e).__name__}: {e}")
                conn.send(answer)
        except (EOFError, OSError):
            if self._last_beat is not None and role == "life":
                self._stop("the assistant is gone")
                self.gone.set()

    def _stop(self, why: str) -> None:
        self.ctl.emergency_stop(why)
        self.ctl.release_all()

    def watch(self) -> None:
        """One look at the signs of life."""
        if self._last_beat is not None and self.clock() - self._last_beat > self.frozen_s and self.ctl.safety.state is SafetyState.RUNNING:
            self._stop("the assistant does not respond")

    def run(self) -> None:
        def accept():
            while not self.gone.is_set():
                try:
                    conn = self.listener.accept()
                except Exception:  # noqa: BLE001 - a wrong key or a broken pipe: that caller gets nothing
                    if self.gone.is_set():
                        return
                    time.sleep(0.01)
                    continue
                threading.Thread(target=self._serve, args=(conn,), daemon=True).start()
        threading.Thread(target=accept, daemon=True).start()
        began = self.clock()
        while not self.gone.wait(0.25):
            self.watch()
            if self._last_beat is None and self.clock() - began > START_S:
                break                    # started, but nobody came
        self.ctl.close()


def main() -> int:
    """The new process. Its standard input says which pipe, which key, live or not, and extra program arguments."""
    import json
    import dataclasses
    told = json.loads(sys.stdin.readline())
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=True)
    for app, args in told["app_args"].items():               # e.g. a throw-away browser profile for tests
        ctl._apps.specs[app] = dataclasses.replace(ctl._apps.specs[app], args=args)
    # pages of the Windows settings; those about security, accounts, permissions and resetting never
    ms_settings = re.compile(r"ms-settings:(?!.*(defender|recovery|sign|develop|remote|account|user|privacy|activation|workplace|encrypt))[a-z-]+")
    for app, more in told.get("programs", {}).items():       # from the Start menu; opened by Windows itself, nothing else can be passed
        fits = len(more["args"]) == 1 and (more["args"][0].startswith("shell:AppsFolder\\") or ms_settings.fullmatch(more["args"][0]))
        if app not in ctl._apps.specs and fits:
            ctl._apps.specs[app] = AppSpec(app, more["name"], [r"%SystemRoot%\explorer.exe"], args=more["args"])
    with Listener(told["pipe"], "AF_PIPE" if os.name == "nt" else None, authkey=bytes.fromhex(told["key"])) as listener:
        print("ready", flush=True)
        Host(ctl, listener).run()
    return 0


# ------------------------------------------------------------ the assistant's side
class ExecutorGone(ConnectionError):
    """The executor's process has ended."""


class _Windows:
    """The set of windows the executor opened itself, kept over there."""

    def __init__(self, call):
        self._call = call

    def __contains__(self, hwnd) -> bool:
        return hwnd in self._call("owned_windows", "get")

    def __iter__(self):
        return iter(self._call("owned_windows", "get"))

    def add(self, hwnd: int) -> None:
        self._call("owned_windows", "add", hwnd)

    def discard(self, hwnd: int) -> None:
        self._call("owned_windows", "discard", hwnd)

    def clear(self) -> None:
        self._call("owned_windows", "clear")


class _Safety:
    def __init__(self, call, confirm):
        self._call, self.confirm = call, confirm             # confirm stays here: it may show a dialog
        self.owned_windows = _Windows(call)
        self.probe = SimpleNamespace(element_context_at=lambda x, y: call("at", x, y))
        self.monitor = SimpleNamespace(healthy=self._healthy)

    def _healthy(self) -> bool:
        try:
            return self._call("hooks_healthy")
        except ExecutorGone:
            return False

    @property
    def state(self) -> SafetyState:
        try:
            return self._call("state")[0]
        except ExecutorGone:
            return SafetyState.STOPPED

    @property
    def reason(self) -> str | None:
        try:
            return self._call("state")[1]
        except ExecutorGone:
            return "the executor has ended"

    @property
    def dry_run(self) -> bool:
        return self._call("dry_run")

    @property
    def allowed_windows(self) -> set[int] | None:
        return self._call("get_allowed")

    @allowed_windows.setter
    def allowed_windows(self, hwnds) -> None:
        self._call("set_allowed", None if hwnds is None else set(hwnds))

    def pause(self, reason: str = "paused") -> None:
        self._call("pause", reason)

    def takeover(self, reason: str = "user takeover") -> None:
        self._call("takeover", reason)

    def emergency_stop(self, reason: str = "emergency stop") -> None:
        self._call("emergency_stop", reason)

    def resume(self) -> None:
        self._call("resume")

    def reset(self) -> None:
        self._call("reset")


class SeparateExecutor:
    """Used like ExecutorController. The shortcuts (click, hotkey, launch_application, ...) are the same functions."""

    def __init__(self, connect: Callable[[], Connection], *, confirm=None, config: ExecutorConfig | None = None, process=None, beat_s: float = BEAT_S):
        self._connect, self.process = connect, process
        self.config = config or ExecutorConfig.load()
        self._local, self._all, self._dead = threading.local(), [], threading.Event()
        self._held: list[str] = []       # keys that were down after the last answer
        self.safety = _Safety(self._call, confirm)
        life, questions = self._open("life"), self._open("questions")
        threading.Thread(target=self._beat, args=(life, beat_s), daemon=True, name="executor-life").start()
        threading.Thread(target=self._answer, args=(questions,), daemon=True, name="executor-questions").start()

    @classmethod
    def start(cls, *, confirm=None, app_args: dict[str, list[str]] | None = None,
              programs: dict[str, dict] | None = None) -> "SeparateExecutor":
        """programs: id -> {name, args}: what else may be opened, see app.programs."""
        import json
        pipe = (r"\\.\pipe\lca-executor-" if os.name == "nt" else "/tmp/lca-executor-") + secrets.token_hex(16)
        key = secrets.token_bytes(32)
        src = str(Path(__file__).resolve().parents[1])
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, (src, os.environ.get("PYTHONPATH"))))}
        p = subprocess.Popen([sys.executable, "-m", "executor.separate"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        p.stdin.write(json.dumps({"pipe": pipe, "key": key.hex(), "app_args": app_args or {}, "programs": programs or {}}) + "\n")
        p.stdin.flush()
        if p.stdout.readline().strip() != "ready":
            p.kill()
            raise ExecutorGone("the executor process did not start")
        return cls(lambda: Client(pipe, "AF_PIPE" if os.name == "nt" else None, authkey=key), confirm=confirm, process=p)

    # ------------------------------------------------------------ talking
    def _open(self, role: str) -> Connection:
        conn = self._connect()
        conn.send(role)
        self._all.append(conn)
        return conn

    def _call(self, name: str, *args, **kwargs):
        """Every thread has its own line, so a stop never waits behind a long action."""
        if self._dead.is_set():
            raise ExecutorGone("the executor process has ended")
        try:
            conn = getattr(self._local, "conn", None)
            if conn is None:
                conn = self._local.conn = self._open("calls")
            conn.send((name, args, kwargs))
            ok, value = conn.recv()
        except (OSError, EOFError) as e:
            self._died()
            raise ExecutorGone("the executor process has ended") from e
        if not ok:
            raise RuntimeError(value)
        return value

    def _beat(self, conn: Connection, every: float) -> None:
        try:
            while not self._dead.wait(every):
                conn.send(1)
        except OSError:
            self._died()

    def _answer(self, conn: Connection) -> None:
        try:
            while True:
                act, reason = conn.recv()
                try:
                    yes = bool(self.safety.confirm and self.safety.confirm(act, reason))
                except Exception:  # noqa: BLE001 - an answer that fails is a no
                    yes = False
                conn.send(yes)
        except (OSError, EOFError):
            pass

    def _died(self) -> None:
        if self._dead.is_set():
            return
        self._dead.set()
        if self._held and os.name == "nt":                   # it cannot let go of them any more
            from .keyboard import Keyboard
            from .win32 import Win32Input
            with guard.authorized("release"):
                board = Keyboard(Win32Input())
                for k in self._held:
                    try:
                        board.key_up(k)
                    except Exception:  # noqa: BLE001 - try the other keys too
                        pass
        self._held = []

    # ------------------------------------------------------------ the interface of ExecutorController
    def execute(self, action: Action | dict) -> ActionResult:
        name = action.action if isinstance(action, Action) else str((action or {}).get("action"))
        try:
            r = self._call("execute", action)
        except ExecutorGone as e:
            return ActionResult(False, name, 0.0, error=str(e), error_code=ErrorCode.EMERGENCY_STOP.value)
        if name in ("key_down", "key_up"):
            self._held = list(r.data.get("held", self._held))
        return r

    def query(self, action: Action | dict) -> ActionResult:
        name = action.action if isinstance(action, Action) else str((action or {}).get("action"))
        try:
            return self._call("query", action)
        except ExecutorGone as e:
            return ActionResult(False, name, 0.0, error=str(e), error_code=ErrorCode.EMERGENCY_STOP.value)

    def _do(self, action: str, **params) -> ActionResult:
        return self.execute(Action(action, {k: v for k, v in params.items() if v is not None}))

    @property
    def dry_run(self) -> bool:
        return self._call("dry_run")

    @property
    def held_keys(self) -> list[str]:
        return self._call("held")[0]

    @property
    def held_buttons(self) -> set[str]:
        return set(self._call("held")[1])

    def release_all(self) -> None:
        self._call("release_all")

    def emergency_stop(self, reason: str = "emergency stop (api)") -> None:
        self._call("emergency_stop", reason)

    def enable_live(self) -> None:
        self._call("enable_live")

    def enable_dry_run(self) -> None:
        self._call("enable_dry_run")

    def start_hotkeys(self):
        return SimpleNamespace(errors=self._call("start_hotkeys"))

    def close(self) -> None:
        """Hanging up is enough: the other side lets go of everything and ends."""
        self._dead.set()
        for conn in self._all:
            try:
                conn.close()
            except OSError:
                pass
        if self.process is not None:
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()


for _name in ACTIONS:                    # click, scroll, hotkey, focus_window, ...: they only build an Action for _do()
    if hasattr(ExecutorController, _name):
        setattr(SeparateExecutor, _name, vars(ExecutorController)[_name])


if __name__ == "__main__":
    raise SystemExit(main())
