"""Internal action format of the agent and the parameter spec of every action.

    {"action": "click", "parameters": {"x": 800, "y": 450, "button": "left"}}

This is the executor's own format. UI-TARS keeps its native Thought/Action output; a separate
translation layer (later phase) converts parsed UI-TARS actions into these Action objects.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

NUM = (int, float)


@dataclass(frozen=True)
class ParamSpec:
    type: type | tuple
    required: bool = True
    default: Any = None
    choices: tuple | None = None
    min: float | None = None
    max: float | None = None


@dataclass(frozen=True)
class ActionSpec:
    name: str
    category: str                     # mouse | keyboard | window | app | uia | screen | file | control
    params: dict[str, ParamSpec]
    side_effect: bool                 # False = read-only, also runs in dry-run mode
    risk: str = "low"                 # low | medium | high (high = needs confirmation unless owned)
    pointer: str | None = None        # move | click | scroll | button: what the safety check inspects


P = ParamSpec
POINT = {"x": P(NUM), "y": P(NUM), "space": P(str, False, "screen", choices=("screen", "model_pixels")),
         "image_size": P(list, False), "region": P(list, False)}
BUTTON = P(str, False, "left", choices=("left", "right", "middle"))
TARGET = {"target_hwnd": P(int, False)}
HWND = {"hwnd": P(int)}
LOCATOR = {"hwnd": P(int), "name": P(str, False), "automation_id": P(str, False), "control_type": P(str, False),
           "class_name": P(str, False), "index": P(int, False, 0, min=0, max=1000),
           "search_timeout_s": P(NUM, False, 0.0, min=0, max=30)}
COMMON = {"allow_repeat": P(bool, False, False), "timeout_s": P(NUM, False, None, min=0.05, max=600)}


def _a(name, category, params, side_effect=True, risk="medium", pointer=None):
    return ActionSpec(name, category, {**params, **COMMON}, side_effect, risk, pointer)


ACTIONS: dict[str, ActionSpec] = {s.name: s for s in [
    # mouse
    _a("move", "mouse", POINT, risk="low", pointer="move"),
    _a("click", "mouse", {**POINT, "button": BUTTON, "clicks": P(int, False, 1, min=1, max=3)}, pointer="click"),
    _a("double_click", "mouse", {**POINT, "button": BUTTON}, pointer="click"),
    _a("right_click", "mouse", POINT, pointer="click"),
    _a("drag", "mouse", {**POINT, "end_x": P(NUM), "end_y": P(NUM), "button": BUTTON,
                         "duration_ms": P(int, False, 300, min=0, max=10000)}, pointer="click"),
    _a("scroll", "mouse", {**POINT, "amount": P(int, min=-50, max=50), "horizontal": P(bool, False, False),
                           "interval_ms": P(int, False, 10, min=0, max=1000)}, pointer="scroll"),
    _a("mouse_down", "mouse", {"button": BUTTON}, pointer="button"),
    _a("mouse_up", "mouse", {"button": BUTTON}, risk="low", pointer="button"),
    # keyboard
    _a("type_text", "keyboard", {"text": P(str), "interval_ms": P(int, False, 0, min=0, max=1000),
                                 "method": P(str, False, None, choices=("auto", "unicode", "paste")), **TARGET}),
    _a("press", "keyboard", {"key": P(str), "repeat": P(int, False, 1, min=1, max=50), **TARGET}),
    _a("key_down", "keyboard", {"key": P(str), **TARGET}),
    _a("key_up", "keyboard", {"key": P(str), **TARGET}, risk="low"),
    _a("hotkey", "keyboard", {"keys": P(list), **TARGET}),
    # windows
    _a("list_windows", "window", {"include_untitled": P(bool, False, False)}, side_effect=False, risk="low"),
    _a("get_active_window", "window", {}, side_effect=False, risk="low"),
    _a("get_window_bounds", "window", HWND, side_effect=False, risk="low"),
    _a("focus_window", "window", HWND, risk="low"),
    _a("minimize_window", "window", HWND, risk="low"),
    _a("maximize_window", "window", HWND, risk="low"),
    _a("restore_window", "window", HWND, risk="low"),
    _a("move_window", "window", {**HWND, "x": P(int), "y": P(int), "width": P(int, min=50, max=20000),
                                 "height": P(int, min=50, max=20000)}, risk="low"),
    _a("close_window", "window", HWND, risk="high"),
    # applications
    _a("launch_application", "app", {"app_id": P(str), "args": P(list, False, None), "wait": P(bool, False, True),
                                     "launch_timeout_s": P(NUM, False, None, min=1, max=120)}),
    _a("find_application", "app", {"app_id": P(str)}, side_effect=False, risk="low"),
    _a("is_application_running", "app", {"app_id": P(str)}, side_effect=False, risk="low"),
    _a("activate_application", "app", {"app_id": P(str)}, risk="low"),
    # UI Automation
    _a("uia_find", "uia", {"hwnd": P(int), "name": P(str, False), "automation_id": P(str, False),
                           "control_type": P(str, False), "class_name": P(str, False),
                           "max_results": P(int, False, 100, min=1, max=2000)}, side_effect=False, risk="low"),
    _a("uia_tree", "uia", {"hwnd": P(int), "max_depth": P(int, False, 5, min=0, max=30),
                           "max_nodes": P(int, False, 300, min=1, max=5000)}, side_effect=False, risk="low"),
    _a("uia_snapshot", "uia", {"hwnd": P(int), "max_elements": P(int, False, 3000, min=1, max=20000)},
       side_effect=False, risk="low"),
    _a("uia_get_state", "uia", LOCATOR, side_effect=False, risk="low"),
    _a("uia_get_text", "uia", {**LOCATOR, "max_length": P(int, False, 100000, min=1, max=10_000_000)},
       side_effect=False, risk="low"),
    _a("uia_invoke", "uia", LOCATOR),
    _a("uia_select", "uia", LOCATOR),
    _a("uia_set_value", "uia", {**LOCATOR, "value": P(str)}),
    _a("uia_focus", "uia", LOCATOR, risk="low"),
    _a("uia_click", "uia", {**LOCATOR, "button": BUTTON}),
    # screen: hwnd = the screen area of that window (whatever is visible there), region = [left, top, width, height]
    _a("screenshot", "screen", {"hwnd": P(int, False), "region": P(list, False)}, side_effect=False, risk="low"),
    # files (restricted to configured roots; no delete)
    _a("file_list", "file", {"path": P(str), "pattern": P(str, False, "*"), "limit": P(int, False, 500, min=1, max=10000)},
       side_effect=False, risk="low"),
    _a("file_find", "file", {"root": P(str), "pattern": P(str), "limit": P(int, False, 200, min=1, max=5000)},
       side_effect=False, risk="low"),
    _a("file_create_folder", "file", {"path": P(str)}),
    _a("file_copy", "file", {"src": P(str), "dst": P(str)}),
    _a("file_move", "file", {"src": P(str), "dst": P(str)}, risk="high"),
    _a("file_rename", "file", {"path": P(str), "new_name": P(str)}, risk="high"),
    _a("file_open_in_explorer", "file", {"path": P(str)}),
    # control
    _a("wait", "control", {"ms": P(int, min=0, max=60000)}, side_effect=False, risk="low"),
]}


@dataclass
class Action:
    action: str
    parameters: dict[str, Any] = field(default_factory=dict)
    action_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    source: str = "api"

    @classmethod
    def from_dict(cls, d: dict) -> "Action":
        from .results import ValidationError
        if not isinstance(d, dict):
            raise ValidationError("action must be an object")
        extra = set(d) - {"action", "parameters", "action_id", "source"}
        if extra:
            raise ValidationError(f"unknown top-level keys {sorted(extra)}")
        if not isinstance(d.get("action"), str):
            raise ValidationError("'action' must be a string")
        params = d.get("parameters", {})
        if not isinstance(params, dict):
            raise ValidationError("'parameters' must be an object")
        kw = {"action": d["action"], "parameters": dict(params), "source": d.get("source", "api")}
        if d.get("action_id"):
            kw["action_id"] = str(d["action_id"])
        return cls(**kw)

    def to_dict(self) -> dict:
        return {"action": self.action, "parameters": dict(self.parameters), "action_id": self.action_id,
                "source": self.source}
