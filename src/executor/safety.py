"""Safety controller: dry-run, emergency stop, pause / user takeover, timeouts, duplicate
suppression, protected processes, consent prompts and protected controls.

The checks do not rely on model output: they inspect what is actually on screen (window under
the point, its process, the UI Automation element and its ancestors) right before acting.
Permission/consent controls (Allow, Deny, 允许, 拒绝, ...) are never actuated automatically, not
even with a confirmation handler, because a vision model has confused "Always deny" with
"Always allow" before.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable

from . import win32
from .actions import Action, ActionSpec
from .config import ExecutorConfig
from .interfaces import SafetyProbe
from .keyboard import combo_key, parse_combo, parse_key
from .results import (ActionTimeout, Cancelled, ConfirmationRequired, DuplicateAction, EmergencyStopped, NotFound,
                      Paused, SafetyBlocked, TakeoverDetected)

ConfirmFn = Callable[[Action, str], bool]


class SafetyState(str, Enum):
    RUNNING = "running"
    PAUSED = "paused"
    TAKEOVER = "takeover"
    STOPPED = "stopped"


@dataclass
class ElementContext:
    name: str
    control_type: str
    ancestors: list[str] = field(default_factory=list)


def _rx(patterns: list[str]) -> re.Pattern | None:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.I) if patterns else None


class ActionScope:
    """Per-action guard, polled by long-running actions between input events.

    spec: the action being run; halts are applied with the same read-only / write rules as at the start.
    watch_cursor: cursor position at the start of an action that never moves the mouse itself
                  (keyboard actions). If the cursor moves during the action, the user has taken over.

    A write action is also aborted if a halt happened and was already resumed while it ran: an
    interrupted action never continues.
    """

    def __init__(self, safety: "SafetyController", timeout_s: float, *, spec: ActionSpec | None = None,
                 watch_cursor: tuple[int, int] | None = None):
        self.safety = safety
        self.timeout_s = timeout_s
        self.deadline = time.monotonic() + timeout_s
        self.spec = spec
        self.watch_cursor = watch_cursor
        self.generation = safety.halt_generation

    def checkpoint(self) -> None:
        if self.spec is None:
            self.safety.raise_if_halted()
        else:
            self.safety.check_halt(self.spec)
        if (self.spec is None or self.spec.side_effect) and self.safety.halt_generation != self.generation:
            raise Cancelled("execution was interrupted while this action was running")
        if self.watch_cursor is not None and self.safety.probe is not None:
            pos = self.safety.probe.cursor_pos()
            if math.dist(pos, self.watch_cursor) > self.safety.config.takeover_tolerance_px:
                msg = f"mouse moved by the user from {self.watch_cursor} to {pos} during the action"
                self.safety.takeover(msg)
                raise TakeoverDetected(msg + "; executor paused")
        if time.monotonic() > self.deadline:
            raise ActionTimeout(f"action exceeded its timeout of {self.timeout_s} s")


# ---------------------------------------------------------------- real desktop probe
class DesktopProbe:
    def __init__(self, windows, uia_factory: Callable, backend):
        self.windows = windows
        self._uia = uia_factory
        self.backend = backend

    def cursor_pos(self) -> tuple[int, int]:
        return self.backend.cursor_pos()

    def _win(self, hwnd: int):
        if not hwnd:
            return None
        try:
            return self.windows.get_window(hwnd)
        except NotFound:
            return None

    def foreground(self):
        return self._win(win32.foreground())

    def window_at(self, x: int, y: int):
        return self._win(win32.root_window_at(x, y))

    def element_context_at(self, x: int, y: int) -> ElementContext | None:
        try:
            uia = self._uia()
            el = uia.from_point(x, y)
            if el is None:
                return None
            return ElementContext(el.name, el.control_type, [a.name for a in uia.ancestors(el, 6) if a.name])
        except Exception:  # noqa: BLE001 - UIA unavailable for this app: window/process checks still apply
            return None

    def focused_is_password(self) -> bool:
        try:
            el = self._uia().focused()
            return bool(el and el.is_password)
        except Exception:  # noqa: BLE001
            return False

    def visible_windows(self) -> list:
        return self.windows.list_windows()


# ---------------------------------------------------------------- global hotkeys
_MODS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
_MOD_NORM = {"lctrl": "ctrl", "rctrl": "ctrl", "lshift": "shift", "rshift": "shift", "lalt": "alt", "ralt": "alt",
             "rwin": "win"}


def parse_hotkey(combo: str) -> tuple[int, int]:
    mods, vk = 0, None
    for k in parse_combo(combo):
        base = _MOD_NORM.get(k, k)
        if base in _MODS:
            mods |= _MODS[base]
        elif vk is None:
            vk = parse_key(k).vk
        else:
            raise ValueError(f"hotkey {combo!r} has more than one non-modifier key")
    if vk is None:
        raise ValueError(f"hotkey {combo!r} has no non-modifier key")
    return mods, vk


class HotkeyListener(threading.Thread):
    """RegisterHotKey on a dedicated thread with its own message loop."""

    def __init__(self, bindings: list[tuple[str, Callable[[], None]]]):
        super().__init__(daemon=True, name="executor-hotkeys")
        self.bindings = bindings
        self.ready = threading.Event()
        self.registered: dict[int, tuple[str, Callable]] = {}
        self.errors: dict[str, str] = {}
        self.fired: list[tuple[str, float]] = []
        self._tid: int | None = None

    def run(self) -> None:
        u32 = win32.user32
        self._tid = win32.kernel32.GetCurrentThreadId()
        msg = wt.MSG()
        u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # create the message queue
        for i, (combo, fn) in enumerate(self.bindings, start=1):
            try:
                mods, vk = parse_hotkey(combo)
            except ValueError as e:
                self.errors[combo] = str(e)
                continue
            if u32.RegisterHotKey(None, i, mods | 0x4000, vk):  # MOD_NOREPEAT
                self.registered[i] = (combo, fn)
            else:
                self.errors[combo] = f"RegisterHotKey failed (error {ctypes.get_last_error()}); already in use?"
        self.ready.set()
        try:
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == win32.WM_HOTKEY and msg.wParam in self.registered:
                    combo, fn = self.registered[msg.wParam]
                    self.fired.append((combo, time.time()))
                    try:
                        fn()
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            for i in self.registered:
                u32.UnregisterHotKey(None, i)

    def stop(self) -> None:
        if self._tid:
            win32.user32.PostThreadMessageW(self._tid, win32.WM_QUIT, 0, 0)
        self.join(2)


# ---------------------------------------------------------------- controller
class SafetyController:
    def __init__(self, config: ExecutorConfig, probe: SafetyProbe | None, *, dry_run: bool = True,
                 confirm: ConfirmFn | None = None):
        self.config = config
        self.probe = probe
        self.confirm = confirm
        self._dry_run = dry_run
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._state = SafetyState.RUNNING
        self._reason: str | None = None
        self._stop_hooks: list[Callable[[], None]] = []   # run on emergency stop only
        self._halt_hooks: list[Callable[[], None]] = []   # run on emergency stop, pause and takeover
        self._recent: OrderedDict[str, float] = OrderedDict()
        self._seen_ids: OrderedDict[str, None] = OrderedDict()
        self._last_cursor: tuple[int, int] | None = None
        self._hotkeys: HotkeyListener | None = None
        self.halt_generation = 0                      # +1 on every pause / takeover / stop
        self.monitor = None                           # InputMonitor (physical user input)
        self.require_monitor = False                  # True: live writes need a healthy monitor
        self.backend = None                           # input backend, for the hook health check
        self._hb_sent = self._hb_seen = 0
        self._user_input = threading.Event()          # set by the hook thread, consumed here
        self._user_input_kind: str | None = None
        self._dispatcher: threading.Thread | None = None
        self._closing = False
        self.owned_windows: set[int] = set()          # windows this executor opened (may close them)
        self.allowed_windows: set[int] | None = None  # optional allowlist for all input (tests)
        self.events: list[dict] = []                   # audit trail of state changes
        self._protected = {p.lower() for p in config.protected_processes}
        self._consent_classes = set(config.consent_window_classes)
        self._consent_titles = _rx(config.consent_window_titles)
        self._perm = _rx(config.permission_patterns)
        self._destructive = _rx(config.destructive_patterns)
        self._perm_ctx = _rx(config.permission_context_patterns)
        self._blocked_combos = {combo_key(parse_combo(c)) for c in config.blocked_hotkeys}
        self._confirm_combos = {combo_key(parse_combo(c)) for c in config.confirm_hotkeys}

    # ------------------------------------------------------------ mode / state
    @property
    def dry_run(self) -> bool:
        return self._dry_run

    def enable_live(self) -> None:
        self._dry_run = False
        self._log("live_enabled")

    def enable_dry_run(self) -> None:
        self._dry_run = True
        self._log("dry_run_enabled")

    @property
    def state(self) -> SafetyState:
        return self._state

    @property
    def reason(self) -> str | None:
        return self._reason

    def add_stop_hook(self, fn: Callable[[], None]) -> None:
        self._stop_hooks.append(fn)

    def add_halt_hook(self, fn: Callable[[], None]) -> None:
        """Called whenever execution halts (emergency stop, pause, takeover), e.g. to release held keys."""
        self._halt_hooks.append(fn)

    @staticmethod
    def _run_hooks(hooks: list[Callable[[], None]]) -> None:
        for fn in hooks:
            try:
                fn()
            except Exception:  # noqa: BLE001 - a failing hook must not prevent the others
                pass

    def emergency_stop(self, reason: str = "emergency stop") -> None:
        self._stop.set()
        with self._lock:
            self._state, self._reason = SafetyState.STOPPED, reason
            self.halt_generation += 1
        self._log("emergency_stop", reason)
        self._run_hooks(self._halt_hooks)
        self._run_hooks(self._stop_hooks)

    def pause(self, reason: str = "paused") -> None:
        with self._lock:
            if self._state is SafetyState.RUNNING:
                self._state, self._reason = SafetyState.PAUSED, reason
            self.halt_generation += 1
        self._log("pause", reason)
        self._run_hooks(self._halt_hooks)

    def takeover(self, reason: str = "user takeover") -> None:
        with self._lock:
            if self._state is not SafetyState.STOPPED:
                self._state, self._reason = SafetyState.TAKEOVER, reason
            self.halt_generation += 1
        self._log("takeover", reason)
        self._run_hooks(self._halt_hooks)

    def toggle_pause(self) -> None:
        """Pause hotkey. Pressing the hotkey's own keys already counts as user input, so what matters
        is the state *before* the key chord began: running -> stay halted; halted -> resume."""
        self._sync_input()
        before = self.monitor.chord() if self.monitor is not None else None
        before = before or self._state.value
        if before == SafetyState.RUNNING.value:
            self.takeover("pause hotkey")
        elif self._state in (SafetyState.PAUSED, SafetyState.TAKEOVER):
            self.resume()

    def resume(self) -> None:
        with self._lock:
            self._user_input.clear()
            if self._state in (SafetyState.PAUSED, SafetyState.TAKEOVER):
                self._state, self._reason = SafetyState.RUNNING, None
                self._last_cursor = None
        self._log("resume")

    def reset(self) -> None:
        """Clear an emergency stop (explicit user decision)."""
        self._stop.clear()
        with self._lock:
            self._user_input.clear()
            self._state, self._reason = SafetyState.RUNNING, None
            self._last_cursor = None
        self._log("reset")

    # ------------------------------------------------------------ physical user input
    def signal_user_input(self, kind: str) -> None:
        """Called from the hook thread: only sets a flag (no locks, no I/O, no UIA)."""
        if self._state is SafetyState.RUNNING:
            self._user_input_kind = kind
            self._user_input.set()

    def _sync_input(self) -> None:
        if not self._user_input.is_set():
            return
        with self._lock:
            if not self._user_input.is_set():
                return
            self._user_input.clear()
            kind = self._user_input_kind
        self.takeover(f"physical {kind}")

    def _dispatch(self) -> None:
        while True:
            self._user_input.wait()
            if self._closing:
                return
            self._sync_input()          # releases held keys even when no action is running
            time.sleep(0.001)

    def attach_monitor(self, monitor) -> None:
        self.monitor = monitor
        monitor.on_input = self.signal_user_input
        monitor.state_provider = lambda: self._state.value

    def start_monitoring(self) -> bool:
        if self.monitor is None:
            return False
        ok = self.monitor.start()
        self._hb_sent = getattr(self.backend, "sent", 0)
        self._hb_seen = self.monitor.agent_events
        if self._dispatcher is None or not self._dispatcher.is_alive():
            self._closing = False
            self._dispatcher = threading.Thread(target=self._dispatch, daemon=True, name="executor-takeover")
            self._dispatcher.start()
        self._log("input_monitor", "started" if ok else "FAILED to install hooks")
        return ok

    def stop_monitoring(self) -> None:
        self._closing = True
        self._user_input.set()
        if self._dispatcher is not None:
            self._dispatcher.join(1)
            self._dispatcher = None
        self._user_input.clear()
        if self.monitor is not None:
            self.monitor.stop()

    def _check_monitor(self) -> None:
        """Fail closed: no live writes if physical input cannot be observed."""
        m = self.monitor
        if m is None or not m.healthy():
            raise SafetyBlocked("user input monitoring is not running; live write actions are refused")
        sent = getattr(self.backend, "sent", 0)
        if sent > self._hb_sent:
            end = time.monotonic() + 0.1
            while m.agent_events == self._hb_seen and time.monotonic() < end:
                time.sleep(0.005)
            if m.agent_events == self._hb_seen:
                raise SafetyBlocked("the input hooks did not see our own last input (removed by Windows, or an "
                                    "elevated window is in front); live write actions are refused")
        self._hb_sent, self._hb_seen = sent, m.agent_events

    def raise_if_halted(self) -> None:
        self._sync_input()
        if self._stop.is_set():
            raise EmergencyStopped(f"executor stopped: {self._reason}")
        st = self._state
        if st is SafetyState.PAUSED:
            raise Paused(f"executor paused: {self._reason}")
        if st is SafetyState.TAKEOVER:
            raise TakeoverDetected(f"user has taken over: {self._reason}")

    def check_halt(self, spec: ActionSpec) -> None:
        """Write actions are always refused while halted. Read-only actions (spec.side_effect False)
        stay available while paused / taken over / stopped unless the config disables that."""
        if spec.side_effect:
            self.raise_if_halted()
            return
        self._sync_input()
        if self._stop.is_set():
            if not self.config.read_only_while_stopped:
                self.raise_if_halted()
        elif self._state in (SafetyState.PAUSED, SafetyState.TAKEOVER):
            if not self.config.read_only_while_paused:
                self.raise_if_halted()

    def _log(self, event: str, detail: str | None = None) -> None:
        self.events.append({"t": time.time(), "event": event, "detail": detail})
        del self.events[:-200]

    # ------------------------------------------------------------ hotkeys
    def start_hotkeys(self) -> HotkeyListener:
        if self._hotkeys is None:
            self._hotkeys = HotkeyListener([
                (self.config.emergency_stop_hotkey, lambda: self.emergency_stop("emergency stop hotkey")),
                (self.config.pause_hotkey, self.toggle_pause)])
            self._hotkeys.start()
            self._hotkeys.ready.wait(2)
        return self._hotkeys

    def stop_hotkeys(self) -> None:
        if self._hotkeys is not None:
            self._hotkeys.stop()
            self._hotkeys = None

    # ------------------------------------------------------------ per action
    def begin(self, act: Action, spec: ActionSpec, timeout_s: float,
              batch_generation: int | None = None) -> ActionScope:
        self.check_halt(spec)
        if spec.side_effect:
            if batch_generation is not None and batch_generation != self.halt_generation:
                raise Cancelled("the batch was interrupted earlier; remaining write actions are cancelled")
            if not self._dry_run and self.require_monitor:
                self._check_monitor()
        now = time.monotonic()
        with self._lock:
            if act.action_id in self._seen_ids:
                raise DuplicateAction(f"action id {act.action_id} was already executed")
            self._seen_ids[act.action_id] = None
            while len(self._seen_ids) > 5000:
                self._seen_ids.popitem(last=False)
            # releases (key_up / mouse_up) are never treated as duplicates: refusing one leaves a key stuck
            if spec.side_effect and act.action not in ("key_up", "mouse_up") and not act.parameters.get("allow_repeat"):
                fp = json.dumps({"a": act.action, "p": {k: v for k, v in act.parameters.items()
                                                        if k not in ("allow_repeat", "timeout_s", "original")}},
                                sort_keys=True, default=str)
                last = self._recent.get(fp)
                if last is not None and now - last < self.config.dedupe_window_s:
                    raise DuplicateAction(f"identical {act.action} repeated within {self.config.dedupe_window_s} s "
                                          "(set allow_repeat=true if intended)")
                self._recent[fp] = now
                while len(self._recent) > 500:
                    self._recent.popitem(last=False)
        if (not self._dry_run and self.config.takeover_detection and spec.category in ("mouse", "keyboard")
                and self._last_cursor is not None and self.probe is not None):
            pos = self.probe.cursor_pos()
            if math.dist(pos, self._last_cursor) > self.config.takeover_tolerance_px:
                self.takeover(f"mouse moved by the user from {self._last_cursor} to {pos}")
                raise TakeoverDetected(f"mouse moved by the user from {self._last_cursor} to {pos}; executor paused")
        watch = None
        if (not self._dry_run and self.config.takeover_detection and spec.side_effect
                and spec.category == "keyboard" and self.probe is not None):
            watch = tuple(self.probe.cursor_pos())   # keyboard actions never move the cursor themselves
        return ActionScope(self, timeout_s, spec=spec, watch_cursor=watch)

    def note_cursor(self, pos: tuple[int, int]) -> None:
        self._last_cursor = tuple(pos)

    # ------------------------------------------------------------ assessment
    def assess(self, act: Action, spec: ActionSpec) -> str:
        """Raise SafetyBlocked / ConfirmationRequired, else return the risk level."""
        self.check_halt(spec)
        if not spec.side_effect or self.probe is None:
            return spec.risk
        p = act.parameters
        if spec.category in ("mouse", "keyboard", "uia"):
            fg = self.probe.foreground()
            if fg is not None and self.is_consent_window(fg) and act.action not in ("mouse_up", "key_up"):
                raise SafetyBlocked(f"a security/consent prompt is in the foreground ({fg.title!r}); "
                                    "automatic input is not allowed")
        if spec.pointer in ("click", "scroll"):
            pts = [(p["x"], p["y"])] + ([(p["end_x"], p["end_y"])] if act.action == "drag" else [])
            for x, y in pts:
                self.check_pointer_target(x, y, deep=spec.pointer == "click", act=act)
        elif spec.pointer == "button" and act.action == "mouse_down":
            x, y = self.probe.cursor_pos()
            self.check_pointer_target(x, y, deep=True, act=act)
        if spec.category == "keyboard" and act.action != "key_up":
            fg = self.probe.foreground()
            self.check_input_window(fg)
            tgt = p.get("target_hwnd")
            if tgt is not None and fg.hwnd != tgt:
                raise SafetyBlocked(f"foreground window {fg.hwnd} ({fg.title!r}) is not the target window {tgt}")
            if act.action == "hotkey":
                ck = combo_key(p["keys"])
                if ck in self._blocked_combos:
                    raise SafetyBlocked(f"hotkey {'+'.join(p['keys'])} is blocked by policy")
                if ck in self._confirm_combos and fg.hwnd not in self.owned_windows:
                    self._confirm(act, f"hotkey {'+'.join(p['keys'])} may close or delete something")
            if act.action == "type_text" and self.probe.focused_is_password():
                raise SafetyBlocked("the focused control is a password field; typing into it is not allowed")
        if act.action == "close_window" and p["hwnd"] not in self.owned_windows:
            self._confirm(act, f"close window {p['hwnd']} that this executor did not open")
        if act.action in ("file_move", "file_rename"):
            self._confirm(act, f"{act.action} changes existing files")
        return spec.risk

    def is_consent_window(self, win) -> bool:
        if win is None:
            return False
        if win.class_name in self._consent_classes:
            return True
        return bool(self._consent_titles and self._consent_titles.search(win.title or ""))

    def check_input_window(self, win) -> None:
        if win is None:
            raise SafetyBlocked("no target window")
        if self.is_consent_window(win):
            raise SafetyBlocked(f"window {win.title!r} is a security/consent prompt; automatic input is not allowed")
        if (win.process_name or "").lower() in self._protected:
            raise SafetyBlocked(f"input to {win.process_name} ({win.title!r}) is protected by policy")
        if self.allowed_windows is not None and win.hwnd not in self.allowed_windows:
            raise SafetyBlocked(f"window {win.hwnd} ({win.title!r}) is not in the allowed window set")

    def check_pointer_target(self, x: int, y: int, *, deep: bool, act: Action | None = None) -> None:
        win = self.probe.window_at(x, y)
        self.check_input_window(win)
        if deep:
            ctx = self.probe.element_context_at(x, y)
            if ctx is not None:
                self.check_element(ctx.name, ctx.ancestors, win, act)

    def check_element(self, name: str, ancestors: list[str], win=None, act: Action | None = None) -> None:
        if name and self._perm and self._perm.search(name):
            raise SafetyBlocked(f"control {name!r} looks like a permission/consent control; it is never "
                                "actuated automatically")
        for text in list(ancestors) + ([win.title] if win is not None else []):
            if text and self._perm_ctx and self._perm_ctx.search(text):
                raise SafetyBlocked(f"control {name!r} is inside a permission/approval prompt ({text!r})")
        if name and self._destructive and self._destructive.search(name):
            self._confirm(act, f"control {name!r} looks destructive or sends data")

    def _confirm(self, act: Action | None, reason: str) -> None:
        if self.confirm is None:
            raise ConfirmationRequired(f"{reason}; user confirmation required and no confirmation handler is set")
        if not self.confirm(act, reason):
            raise SafetyBlocked(f"user declined: {reason}")
