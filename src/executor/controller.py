"""ExecutorController: the single entry point that validates, safety-checks and executes actions.

    ctl = ExecutorController()            # dry-run by default: nothing touches the desktop
    ctl.enable_live()                     # real input only after an explicit call
    ctl.click(800, 450)                   # -> ActionResult
    ctl.execute({"action": "hotkey", "parameters": {"keys": ["ctrl", "s"]}})

Write path:  validator -> safety controller -> takeover check (input hooks) -> authorization (guard)
             -> handler. Mouse, keyboard, window, app, file and UIA write functions refuse to run
             without that authorization. Read-only actions are also available through query().

No LLM is involved: every action is a plain function call.
"""
from __future__ import annotations

import atexit
import dataclasses
import statistics
import threading
import time
import weakref
from collections import defaultdict
from typing import Any, Callable

import guard
from mss.exception import ScreenShotError
from screen.capture import Capture, capture
from screen.coordinate_mapper import CoordinateError, Region
from uia import ElementNotAvailableError, PatternNotAvailableError, UIAClient, UIAError

from . import win32
from .actions import ACTIONS, Action
from .applications import ApplicationManager
from .clipboard import Win32Clipboard
from .config import ExecutorConfig
from .files import FileManager
from .input_monitor import InputMonitor
from .keyboard import Keyboard
from .mouse import Mouse, sleep_checked
from .results import (ActionResult, ErrorCode, ExecutorError, InputFailed, NotFound, SafetyBlocked)
from .safety import ConfirmFn, DesktopProbe, SafetyController
from .validator import ActionValidator, Win32ScreenInfo
from .win32 import Win32Input
from .windows import WindowManager


class ExecutionMetrics:
    def __init__(self) -> None:
        self._rows: dict[str, list[ActionResult]] = defaultdict(list)
        self._lock = threading.Lock()

    def record(self, r: ActionResult) -> None:
        with self._lock:
            self._rows[r.action].append(dataclasses.replace(r, data={}))   # never keep results (screenshots) alive

    def summary(self) -> dict[str, Any]:
        with self._lock:
            rows = {k: list(v) for k, v in self._rows.items()}
        out: dict[str, Any] = {"actions": {}}
        executed = failed = 0
        for name, rs in sorted(rows.items()):
            real = [r for r in rs if r.success and not r.dry_run]
            fails = [r for r in rs if not r.success and not r.blocked]
            d = sorted(r.duration_ms for r in real)
            out["actions"][name] = {
                "count": len(rs), "succeeded": len(real), "dry_run": sum(r.dry_run and r.success for r in rs),
                "blocked": sum(r.blocked for r in rs), "failed": len(fails),
                "mean_ms": round(statistics.fmean(d), 3) if d else None,
                "p50_ms": round(statistics.median(d), 3) if d else None,
                "p95_ms": round(d[min(len(d) - 1, int(0.95 * len(d)))], 3) if d else None,
                "max_ms": round(d[-1], 3) if d else None,
                "errors": sorted({r.error_code for r in rs if r.error_code})}
            executed += len(real) + len(fails)
            failed += len(fails)
        out["executed"] = executed
        out["failed"] = failed
        out["failure_rate"] = round(failed / executed, 4) if executed else None
        return out


def _release_at_exit(ref: "weakref.ref[ExecutorController]") -> None:
    ctl = ref()
    if ctl is not None:
        ctl.release_all()


class ExecutorController:
    def __init__(self, config: ExecutorConfig | None = None, *, dry_run: bool | None = None,
                 input_backend=None, screen=None, windows=None, uia=None, apps=None, files=None, probe=None,
                 confirm: ConfirmFn | None = None, clipboard=None,
                 keyboard_language: Callable[[int | None], int] | None = None, input_monitor=None,
                 screen_capture: Callable[[Region | None], Capture] | None = None):
        cfg = config or ExecutorConfig.load()
        if dry_run is not None:
            cfg = dataclasses.replace(cfg, dry_run=dry_run)
        self.config = cfg
        self._backend = input_backend or Win32Input()
        io_lock = threading.RLock()               # shared by mouse and keyboard, see mouse.py
        self._mouse = Mouse(self._backend, lock=io_lock)
        self._keyboard = Keyboard(self._backend, lock=io_lock)
        self.screen = screen or Win32ScreenInfo()
        self._windows = windows or WindowManager(self._backend, alt_fallback=cfg.focus_alt_fallback,
                                                 alt_guard=self._alt_fallback_allowed)
        self._uia = uia
        self._apps = apps or ApplicationManager.load(cfg.applications_config, self._windows)
        self._files = files or FileManager(cfg.file_roots)
        self.safety = SafetyController(cfg, probe or DesktopProbe(self._windows, lambda: self._uia_client,
                                                                  self._backend),
                                       dry_run=cfg.dry_run, confirm=confirm)
        self.safety.add_halt_hook(self.release_all)   # stop, pause and takeover all release held keys/buttons
        real_input = isinstance(self._backend, Win32Input)
        if input_monitor is None and real_input and cfg.takeover_detection:
            input_monitor = InputMonitor(injected_is_user=cfg.injected_input_is_user,
                                         move_threshold_px=cfg.takeover_tolerance_px)
        self.safety.backend = self._backend
        if input_monitor is not None:
            self.safety.attach_monitor(input_monitor)
            if real_input:
                self._backend.before_set_cursor = input_monitor.expect_move
        # live writes through the real input path are refused unless the hooks are healthy
        self.safety.require_monitor = cfg.takeover_detection and (real_input or input_monitor is not None)
        self._validator = ActionValidator(self.screen, apps=self._apps, max_text_length=cfg.max_text_length)
        self.metrics = ExecutionMetrics()
        self._capture = screen_capture or capture
        self._clipboard = clipboard or Win32Clipboard()
        self._keyboard_language = keyboard_language or win32.keyboard_language
        self._exec_lock = threading.Lock()
        self._handlers = {name: getattr(self, f"_h_{name}") for name in ACTIONS}
        self._atexit_registered = False
        if not cfg.dry_run:
            self._go_live()

    # ------------------------------------------------------------ lifecycle / mode
    @property
    def _uia_client(self) -> UIAClient:
        if self._uia is None:
            self._uia = UIAClient(self.config.uia_transaction_timeout_ms)
        return self._uia

    @property
    def dry_run(self) -> bool:
        return self.safety.dry_run

    @property
    def held_keys(self) -> list[str]:
        return self._keyboard.held_keys

    @property
    def held_buttons(self) -> set[str]:
        return self._mouse.held_buttons

    def _go_live(self) -> None:
        self.safety.start_monitoring()
        if not self._atexit_registered:           # never leave a key down when the program exits
            atexit.register(_release_at_exit, weakref.ref(self))
            self._atexit_registered = True

    def enable_live(self) -> None:
        self.safety.enable_live()
        self._go_live()

    def enable_dry_run(self) -> None:
        self.release_all()
        self.safety.enable_dry_run()
        self.safety.stop_monitoring()

    def emergency_stop(self, reason: str = "emergency stop (api)") -> None:
        self.safety.emergency_stop(reason)

    def start_hotkeys(self):
        return self.safety.start_hotkeys()

    def close(self) -> None:
        self.safety.stop_hotkeys()
        self.release_all()
        self.safety.stop_monitoring()

    def release_all(self) -> None:
        """Let go of every key and button the executor holds. Can only release, never press."""
        with guard.authorized("release"):
            self._keyboard.release_all()
            self._mouse.release_all()

    def _alt_fallback_allowed(self) -> bool:
        """The focus fallback taps Alt into whatever window is in front. Only allow it when that
        window may receive input at all (not protected, not a consent prompt, in the allowlist)
        and the executor is live and running. Any doubt or error means no."""
        if self.safety.dry_run:
            return False
        try:
            self.safety.raise_if_halted()
            self.safety.check_input_window(self.safety.probe.foreground() if self.safety.probe else None)
        except Exception:  # noqa: BLE001 - no safety verdict means refuse
            return False
        return True

    # ------------------------------------------------------------ execution
    def execute(self, action: Action | dict, *, _batch_generation: int | None = None) -> ActionResult:
        t0 = time.perf_counter()
        name = action.action if isinstance(action, Action) else str((action or {}).get("action"))
        act_id = action.action_id if isinstance(action, Action) else (action or {}).get("action_id")
        risk = None
        writing = False
        try:
            act = self._validator.validate(action)
            act_id = act.action_id
            spec = ACTIONS[act.action]
            risk = self.safety.assess(act, spec)
            timeout = act.parameters.get("timeout_s") or self.config.action_timeout_s
            with self._exec_lock:
                scope = self.safety.begin(act, spec, timeout, _batch_generation)
                if self.safety.dry_run and spec.side_effect:
                    data = {"would_execute": act.to_dict()}
                    if spec.category == "uia":
                        el = self._locate(act.parameters)
                        self._guard_element(el, act)
                        data["element"] = el.info().to_dict()
                    res = ActionResult(True, act.action, 0.0, dry_run=True, risk=risk, action_id=act_id, data=data)
                else:
                    if spec.side_effect:
                        writing = True
                        with guard.authorized("execute", check=scope.checkpoint):
                            data = self._handlers[act.action](act.parameters, scope, act) or {}
                    else:                           # read-only: no write authorization at all
                        data = self._handlers[act.action](act.parameters, scope, act) or {}
                    res = ActionResult(True, act.action, 0.0, dry_run=False, risk=risk, action_id=act_id, data=data)
        except ExecutorError as e:
            res = ActionResult(False, name, 0.0, error=str(e), error_code=e.code.value, risk=risk,
                               action_id=act_id, dry_run=self.safety.dry_run, data=e.data)
        except PatternNotAvailableError as e:
            res = ActionResult(False, name, 0.0, error=str(e), error_code=ErrorCode.PATTERN_UNAVAILABLE.value,
                               risk=risk, action_id=act_id, dry_run=self.safety.dry_run)
        except (ElementNotAvailableError, UIAError) as e:
            res = ActionResult(False, name, 0.0, error=str(e), error_code=ErrorCode.INPUT_FAILED.value,
                               risk=risk, action_id=act_id, dry_run=self.safety.dry_run)
        except OSError as e:
            res = ActionResult(False, name, 0.0, error=f"{type(e).__name__}: {e}",
                               error_code=ErrorCode.INPUT_FAILED.value, risk=risk, action_id=act_id,
                               dry_run=self.safety.dry_run)
        except Exception as e:  # noqa: BLE001 - the executor must always return a structured result
            res = ActionResult(False, name, 0.0, error=f"{type(e).__name__}: {e}",
                               error_code=ErrorCode.INTERNAL.value, risk=risk, action_id=act_id,
                               dry_run=self.safety.dry_run)
        if writing and not res.success:
            self.release_all()                  # an interrupted or failed write leaves nothing held
        res.duration_ms = round((time.perf_counter() - t0) * 1000, 3)
        self.metrics.record(res)
        return res

    def execute_many(self, actions: list[Action | dict], *, stop_on_error: bool = True) -> list[ActionResult]:
        """Run actions in order. If execution is halted at any point during the batch, the remaining
        write actions are refused even if the halt has been resumed in the meantime."""
        generation = self.safety.halt_generation
        out = []
        for a in actions:
            r = self.execute(a, _batch_generation=generation)
            out.append(r)
            if stop_on_error and not r.success:
                break
        return out

    def query(self, action: Action | dict) -> ActionResult:
        """Read-only interface: refuses anything that could change the desktop."""
        name = action.action if isinstance(action, Action) else str((action or {}).get("action"))
        spec = ACTIONS.get(name)
        if spec is None or spec.side_effect:
            return ActionResult(False, name, 0.0, error="query() only runs read-only actions",
                                error_code=ErrorCode.BLOCKED.value, dry_run=self.safety.dry_run)
        return self.execute(action)

    def agent_interface(self) -> "AgentExecutor":
        return AgentExecutor(self)

    def _do(self, action: str, **params) -> ActionResult:
        return self.execute(Action(action, {k: v for k, v in params.items() if v is not None}))

    # ------------------------------------------------------------ convenience API (all return ActionResult)
    def move_to(self, x, y, **kw): return self._do("move", x=x, y=y, **kw)
    def click(self, x, y, button="left", **kw): return self._do("click", x=x, y=y, button=button, **kw)
    def double_click(self, x, y, button="left", **kw): return self._do("double_click", x=x, y=y, button=button, **kw)
    def right_click(self, x, y, **kw): return self._do("right_click", x=x, y=y, **kw)
    def drag(self, start_x, start_y, end_x, end_y, **kw):
        return self._do("drag", x=start_x, y=start_y, end_x=end_x, end_y=end_y, **kw)
    def scroll(self, x, y, amount, **kw): return self._do("scroll", x=x, y=y, amount=amount, **kw)
    def mouse_down(self, button="left", **kw): return self._do("mouse_down", button=button, **kw)
    def mouse_up(self, button="left", **kw): return self._do("mouse_up", button=button, **kw)
    def type_text(self, text, **kw): return self._do("type_text", text=text, **kw)
    def press(self, key, **kw): return self._do("press", key=key, **kw)
    def key_down(self, key, **kw): return self._do("key_down", key=key, **kw)
    def key_up(self, key, **kw): return self._do("key_up", key=key, **kw)
    def hotkey(self, *keys, **kw): return self._do("hotkey", keys=list(keys), **kw)
    def list_windows(self, **kw): return self._do("list_windows", **kw)
    def get_active_window(self): return self._do("get_active_window")
    def focus_window(self, hwnd, **kw): return self._do("focus_window", hwnd=hwnd, **kw)
    def minimize_window(self, hwnd, **kw): return self._do("minimize_window", hwnd=hwnd, **kw)
    def maximize_window(self, hwnd, **kw): return self._do("maximize_window", hwnd=hwnd, **kw)
    def restore_window(self, hwnd, **kw): return self._do("restore_window", hwnd=hwnd, **kw)
    def close_window(self, hwnd, **kw): return self._do("close_window", hwnd=hwnd, **kw)
    def get_window_bounds(self, hwnd): return self._do("get_window_bounds", hwnd=hwnd)
    def screenshot(self, **kw): return self._do("screenshot", **kw)
    def launch_application(self, app_id, args=None, **kw): return self._do("launch_application", app_id=app_id, args=args, **kw)
    def find_application(self, app_id): return self._do("find_application", app_id=app_id)
    def is_application_running(self, app_id): return self._do("is_application_running", app_id=app_id)
    def activate_application(self, app_id, **kw): return self._do("activate_application", app_id=app_id, **kw)

    # ------------------------------------------------------------ handlers: mouse
    def _moved(self, pos) -> dict:
        self.safety.note_cursor(pos)
        return {"position": list(pos)}

    def _h_move(self, p, s, a):
        return self._moved(self._mouse.move_to(p["x"], p["y"]))

    def _h_click(self, p, s, a):
        return self._moved(self._mouse.click(p["x"], p["y"], p["button"], p["clicks"], checkpoint=s.checkpoint))

    def _h_double_click(self, p, s, a):
        return self._moved(self._mouse.double_click(p["x"], p["y"], p["button"], checkpoint=s.checkpoint))

    def _h_right_click(self, p, s, a):
        return self._moved(self._mouse.right_click(p["x"], p["y"], checkpoint=s.checkpoint))

    def _h_drag(self, p, s, a):
        return self._moved(self._mouse.drag(p["x"], p["y"], p["end_x"], p["end_y"], p["button"],
                                            p["duration_ms"] / 1000, checkpoint=s.checkpoint))

    def _h_scroll(self, p, s, a):
        return self._moved(self._mouse.scroll(p["x"], p["y"], p["amount"], p["horizontal"], checkpoint=s.checkpoint,
                                              interval_s=p["interval_ms"] / 1000))

    def _h_mouse_down(self, p, s, a):
        self._mouse.mouse_down(p["button"])
        return self._moved(self._mouse.position())

    def _h_mouse_up(self, p, s, a):
        self._mouse.mouse_up(p["button"])
        return self._moved(self._mouse.position())

    # ------------------------------------------------------------ handlers: keyboard
    def _h_type_text(self, p, s, a):
        method = p["method"] or self.config.text_input_method
        lang = self._keyboard_language(p.get("target_hwnd"))
        if method == "auto":
            method = "paste" if lang in self.config.ime_languages else "unicode"
        if method == "paste":
            return {**self._paste_text(p["text"], s), "method": "paste", "keyboard_language": hex(lang)}
        interval = p["interval_ms"] / 1000 if p["interval_ms"] else self.config.type_interval_s
        return {"chars": self._keyboard.type_text(p["text"], interval, checkpoint=s.checkpoint), "method": "unicode",
                "keyboard_language": hex(lang)}

    def _paste_text(self, text: str, scope) -> dict:
        """IME-safe text input: save clipboard -> put text -> Ctrl+V -> restore clipboard."""
        snap = self._clipboard.snapshot()
        if not snap.complete and not self.config.allow_clipboard_overwrite:
            raise InputFailed(f"the clipboard holds data that cannot be saved and restored (formats {snap.skipped}); "
                              "not pasting. Use method='unicode' or set allow_clipboard_overwrite")
        scope.checkpoint()
        self._clipboard.set_text(text)
        try:
            self._keyboard.hotkey("ctrl", "v", checkpoint=scope.checkpoint)
            sleep_checked(self.config.paste_restore_delay_s, scope.checkpoint)   # target reads asynchronously
        finally:
            self._clipboard.restore(snap)
        return {"chars": len(text), "clipboard_restored": True, "clipboard_formats_saved": len(snap.formats)}

    def _h_press(self, p, s, a):
        self._keyboard.press(p["key"], p["repeat"], checkpoint=s.checkpoint)
        return {"key": p["key"], "repeat": p["repeat"]}

    def _h_key_down(self, p, s, a):
        self._keyboard.key_down(p["key"])
        return {"held": self._keyboard.held_keys}

    def _h_key_up(self, p, s, a):
        self._keyboard.key_up(p["key"])
        return {"held": self._keyboard.held_keys}

    def _h_hotkey(self, p, s, a):
        self._keyboard.hotkey(*p["keys"], checkpoint=s.checkpoint)
        return {"keys": p["keys"]}

    # ------------------------------------------------------------ handlers: windows
    def _h_list_windows(self, p, s, a):
        ws = self._windows.list_windows(include_untitled=p["include_untitled"])
        return {"windows": [w.to_dict() for w in ws], "count": len(ws)}

    def _h_get_active_window(self, p, s, a):
        w = self._windows.get_active_window()
        return {"window": w.to_dict() if w else None}

    def _h_get_window_bounds(self, p, s, a):
        return self._windows.get_window_bounds(p["hwnd"])

    def _h_focus_window(self, p, s, a):
        return self._windows.focus_window(p["hwnd"])

    def _h_minimize_window(self, p, s, a):
        return self._windows.minimize_window(p["hwnd"])

    def _h_maximize_window(self, p, s, a):
        return self._windows.maximize_window(p["hwnd"])

    def _h_restore_window(self, p, s, a):
        return self._windows.restore_window(p["hwnd"])

    def _h_move_window(self, p, s, a):
        return self._windows.move_window(p["hwnd"], p["x"], p["y"], p["width"], p["height"])

    def _h_close_window(self, p, s, a):
        r = self._windows.close_window(p["hwnd"])
        if r.get("closed"):
            self.safety.owned_windows.discard(p["hwnd"])
        return r

    # ------------------------------------------------------------ handlers: applications
    def _h_launch_application(self, p, s, a):
        r = self._apps.launch_application(p["app_id"], p["args"], wait=p["wait"], timeout_s=p["launch_timeout_s"],
                                          checkpoint=s.checkpoint)
        data = r.to_dict()
        shared = r.reused_window
        if r.hwnd and self._apps.spec(p["app_id"]).tabbed:
            try:
                tabs = [e.name for e in self._uia_client.find_all(
                    self._uia_client.from_handle(r.hwnd), control_type="TabItem", max_results=500)]
            except Exception:  # noqa: BLE001 - cannot inspect: treat the window as shared
                tabs = None
            data["tabs"] = tabs
            shared = shared or tabs is None or len(tabs) > 1
        data["shared_window"] = shared
        if r.hwnd and not shared:
            # only a window that contains nothing but what we opened counts as ours (closable without asking)
            self.safety.owned_windows.add(r.hwnd)
        return data

    def _h_find_application(self, p, s, a):
        return self._apps.find_application(p["app_id"]).to_dict()

    def _h_is_application_running(self, p, s, a):
        pids = self._apps.running_pids(p["app_id"])
        return {"running": bool(pids), "pids": pids}

    def _h_activate_application(self, p, s, a):
        w, how = self._apps.activate_application(p["app_id"])
        return {"window": w.to_dict(), **how}

    # ------------------------------------------------------------ handlers: UI Automation
    def _locate(self, p):
        root = self._uia_client.from_handle(p["hwnd"])
        el = self._uia_client.find_first(root, name=p.get("name"), automation_id=p.get("automation_id"),
                                         control_type=p.get("control_type"), class_name=p.get("class_name"),
                                         index=p.get("index", 0), timeout_s=p.get("search_timeout_s") or 0.0)
        if el is None:
            crit = {k: p.get(k) for k in ("name", "automation_id", "control_type", "class_name") if p.get(k)}
            raise NotFound(f"no UI element matching {crit} in window {p['hwnd']}")
        return el

    def _guard_element(self, el, act: Action) -> None:
        p = act.parameters
        try:
            win = self._windows.get_window(p["hwnd"])
        except NotFound:
            win = None
        self.safety.check_input_window(win)
        self.safety.check_element(el.name, [x.name for x in self._uia_client.ancestors(el, 6) if x.name], win, act)

    def _h_uia_find(self, p, s, a):
        root = self._uia_client.from_handle(p["hwnd"])
        els = self._uia_client.find_all(root, name=p["name"], automation_id=p["automation_id"],
                                        control_type=p["control_type"], class_name=p["class_name"],
                                        max_results=p["max_results"])
        return {"elements": [e.info().to_dict() for e in els], "count": len(els)}

    def _h_uia_tree(self, p, s, a):
        nodes = self._uia_client.tree(self._uia_client.from_handle(p["hwnd"]), max_depth=p["max_depth"],
                                      max_nodes=p["max_nodes"])
        return {"nodes": nodes, "count": len(nodes)}

    def _h_uia_snapshot(self, p, s, a):
        els = self._uia_client.snapshot(self._uia_client.from_handle(p["hwnd"]), p["max_elements"])
        return {"elements": els, "count": len(els)}

    def _h_uia_get_state(self, p, s, a):
        return {"element": self._locate(p).info().to_dict()}

    def _h_uia_get_text(self, p, s, a):
        el = self._locate(p)
        text = el.get_text(p["max_length"])
        return {"text": text if text is not None else el.get_value()}

    def _enabled(self, el) -> None:
        if not el.enabled:
            raise InputFailed(f"{el.describe()} is disabled")

    def _h_uia_invoke(self, p, s, a):
        el = self._locate(p)
        self._guard_element(el, a)
        self._enabled(el)
        el.invoke()
        return {"element": el.describe(), "method": "invoke"}

    def _h_uia_select(self, p, s, a):
        el = self._locate(p)
        self._guard_element(el, a)
        self._enabled(el)
        el.select()
        return {"element": el.describe(), "selected": el.is_selected()}

    def _h_uia_set_value(self, p, s, a):
        el = self._locate(p)
        self._guard_element(el, a)
        if el.is_password:
            raise SafetyBlocked("refusing to set the value of a password field")
        self._enabled(el)
        el.set_value(p["value"])
        return {"element": el.describe(), "value": el.get_value()}

    def _h_uia_focus(self, p, s, a):
        el = self._locate(p)
        self._guard_element(el, a)   # focusing "Allow" and pressing Enter must be blocked as well
        el.set_focus()
        return {"element": el.describe()}

    def _h_uia_click(self, p, s, a):
        """Prefer UI Automation patterns; fall back to a validated, safety-checked mouse click."""
        el = self._locate(p)
        self._guard_element(el, a)
        self._enabled(el)
        if p["button"] == "left":
            for method, fn in (("invoke", el.invoke), ("toggle", el.toggle), ("select", el.select)):
                try:
                    fn()
                    return {"element": el.describe(), "method": method}
                except PatternNotAvailableError:
                    continue
        x, y = self._validator.check_screen_point(*el.center())
        self.safety.check_pointer_target(x, y, deep=True, act=a)
        pos = self._mouse.click(x, y, p["button"], checkpoint=s.checkpoint)
        self._moved(pos)
        return {"element": el.describe(), "method": "mouse", "position": list(pos)}

    # ------------------------------------------------------------ handlers: screen
    def _h_screenshot(self, p, s, a):
        region = None
        if p["hwnd"] is not None:
            w = self._windows.get_window(p["hwnd"])
            if w.minimized:
                raise InputFailed(f"window {p['hwnd']} is minimized; there is nothing to capture")
            region = Region.from_ltrb(*w.frame)
        elif p["region"] is not None:
            region = Region(*p["region"])
        try:
            return {"capture": self._capture(region)}
        except (CoordinateError, ValueError, ScreenShotError) as e:
            raise InputFailed(f"screenshot failed: {e}") from e

    # ------------------------------------------------------------ handlers: files
    def _h_file_list(self, p, s, a):
        return {"entries": self._files.list_dir(p["path"], p["pattern"], p["limit"])}

    def _h_file_find(self, p, s, a):
        return {"entries": self._files.find_files(p["root"], p["pattern"], p["limit"])}

    def _h_file_create_folder(self, p, s, a):
        return self._files.create_folder(p["path"])

    def _h_file_copy(self, p, s, a):
        return self._files.copy(p["src"], p["dst"])

    def _h_file_move(self, p, s, a):
        return self._files.move(p["src"], p["dst"])

    def _h_file_rename(self, p, s, a):
        return self._files.rename(p["path"], p["new_name"])

    def _h_file_open_in_explorer(self, p, s, a):
        return self._files.open_in_explorer(p["path"])

    # ------------------------------------------------------------ handlers: control
    def _h_wait(self, p, s, a):
        sleep_checked(p["ms"] / 1000, s.checkpoint)
        return {"waited_ms": p["ms"]}


class AgentExecutor:
    """What a later agent loop is given: actions in, results out, and an emergency stop.
    It offers no resume / reset / enable_live, no confirmation handler, no safety settings and no
    backends."""

    __slots__ = ("execute", "execute_many", "query", "emergency_stop", "state")

    def __init__(self, ctl: ExecutorController):
        def execute(action: Action | dict) -> ActionResult:
            return ctl.execute(action)

        def execute_many(actions: list, *, stop_on_error: bool = True) -> list[ActionResult]:
            return ctl.execute_many(actions, stop_on_error=stop_on_error)

        def query(action: Action | dict) -> ActionResult:
            return ctl.query(action)

        def emergency_stop(reason: str = "stopped by the agent") -> None:
            ctl.emergency_stop(reason)

        def state() -> str:
            return ctl.safety.state.value

        self.execute, self.execute_many, self.query = execute, execute_many, query
        self.emergency_stop, self.state = emergency_stop, state
