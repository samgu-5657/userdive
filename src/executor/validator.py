"""Validation of actions before execution: schema, ranges, keys and coordinates.

Coordinates are converted to physical screen pixels (model coordinates go through
screen.coordinate_mapper), then checked to be finite, inside the virtual desktop, on an actual
monitor (not in a gap between monitors) and the process must be per-monitor DPI aware.
"""
from __future__ import annotations

import math
from typing import Any

from screen.coordinate_mapper import CoordinateError, Region, pixels_to_screen, validate_coordinates

from . import win32
from .actions import ACTIONS, Action
from .interfaces import ScreenInfo
from .keyboard import parse_key
from .results import ValidationError


class Win32ScreenInfo:
    def virtual_screen(self) -> Region:
        return Region(*win32.virtual_screen())

    def monitors(self) -> list[Region]:
        return [Region.from_ltrb(*m["rect"]) for m in win32.monitors()]

    def dpi_aware(self) -> bool:
        return win32.thread_dpi_awareness() == win32.DPI_AWARENESS_PER_MONITOR_AWARE


def _type_ok(value: Any, t) -> bool:
    types = t if isinstance(t, tuple) else (t,)
    if isinstance(value, bool):
        return bool in types
    return isinstance(value, types)


class ActionValidator:
    def __init__(self, screen: ScreenInfo, *, apps=None, max_text_length: int = 20000):
        self.screen = screen
        self.apps = apps
        self.max_text_length = max_text_length

    def validate(self, action: Action | dict) -> Action:
        act = action if isinstance(action, Action) else Action.from_dict(action)
        spec = ACTIONS.get(act.action)
        if spec is None:
            raise ValidationError(f"unknown action {act.action!r}")
        params = dict(act.parameters)
        unknown = set(params) - set(spec.params)
        if unknown:
            raise ValidationError(f"{act.action}: unknown parameters {sorted(unknown)}")
        out: dict[str, Any] = {}
        for name, ps in spec.params.items():
            if name not in params or params[name] is None:
                if ps.required:
                    raise ValidationError(f"{act.action}: missing parameter {name!r}")
                out[name] = ps.default
                continue
            v = params[name]
            if not _type_ok(v, ps.type):
                raise ValidationError(f"{act.action}.{name}: expected {ps.type}, got {type(v).__name__}")
            if isinstance(v, float) and not math.isfinite(v):
                raise ValidationError(f"{act.action}.{name}: not a finite number")
            if ps.choices is not None and v not in ps.choices:
                raise ValidationError(f"{act.action}.{name}: must be one of {ps.choices}")
            if ps.min is not None and v < ps.min or ps.max is not None and v > ps.max:
                raise ValidationError(f"{act.action}.{name}: {v} outside [{ps.min}, {ps.max}]")
            out[name] = v
        self._semantic(act.action, spec, out)
        return Action(act.action, out, act.action_id, act.source)

    # ------------------------------------------------------------ semantics
    def _semantic(self, name: str, spec, p: dict) -> None:
        if spec.pointer in ("move", "click", "scroll"):
            orig = {"x": p["x"], "y": p["y"]}
            p["x"], p["y"] = self.resolve_point(p["x"], p["y"], p["space"], p["image_size"], p["region"])
            if name == "drag":
                orig.update(end_x=p["end_x"], end_y=p["end_y"])
                p["end_x"], p["end_y"] = self.resolve_point(p["end_x"], p["end_y"], p["space"], p["image_size"],
                                                            p["region"])
            p["original"] = {**orig, "space": p["space"]}
            p["space"] = "screen"
            p["image_size"] = p["region"] = None
            if name == "scroll" and p["amount"] == 0:
                raise ValidationError("scroll.amount must not be 0")
        if name == "type_text":
            if not p["text"]:
                raise ValidationError("type_text.text must not be empty")
            if len(p["text"]) > self.max_text_length:
                raise ValidationError(f"type_text.text longer than {self.max_text_length} characters")
        if name == "screenshot" and p["region"] is not None:
            r = p["region"]
            if p["hwnd"] is not None:
                raise ValidationError("screenshot takes hwnd or region, not both")
            if not (len(r) == 4 and all(_type_ok(v, int) for v in r) and r[2] > 0 and r[3] > 0):
                raise ValidationError("screenshot.region must be [left, top, width, height] with a positive size")
        if name in ("press", "key_down", "key_up"):
            self._key(p["key"])
        if name == "hotkey":
            keys = p["keys"]
            if not 1 <= len(keys) <= 4 or not all(isinstance(k, str) for k in keys):
                raise ValidationError("hotkey.keys must be a list of 1-4 key names")
            for k in keys:
                self._key(k)
        if spec.category == "uia" and name not in ("uia_find", "uia_tree", "uia_snapshot"):
            if not any(p.get(k) for k in ("name", "automation_id", "control_type", "class_name")):
                raise ValidationError(f"{name}: locator needs name, automation_id, control_type or class_name")
        if name == "launch_application" and self.apps is not None:
            self.apps.spec(p["app_id"])
            if p["args"] is not None and not all(isinstance(a, str) for a in p["args"]):
                raise ValidationError("launch_application.args must be a list of strings")
        if name in ("find_application", "is_application_running", "activate_application") and self.apps is not None:
            self.apps.spec(p["app_id"])

    @staticmethod
    def _key(k: str) -> None:
        try:
            parse_key(k)
        except ValueError as e:
            raise ValidationError(str(e)) from None

    def resolve_point(self, x, y, space: str, image_size, region) -> tuple[int, int]:
        if space == "model_pixels":
            if not (isinstance(image_size, list) and len(image_size) == 2 and all(_type_ok(v, int) and v > 0 for v in image_size)):
                raise ValidationError("model_pixels needs image_size [width, height] of the image sent to the model")
            if not (isinstance(region, list) and len(region) == 4 and all(_type_ok(v, int) for v in region)):
                raise ValidationError("model_pixels needs region [left, top, width, height] of the screen area shown")
            iw, ih = image_size
            if not (0 <= x <= iw and 0 <= y <= ih):
                raise ValidationError(f"model point ({x}, {y}) is outside the {iw}x{ih} model image")
            try:
                x, y = pixels_to_screen(x, y, (iw, ih), Region(*region))
            except (CoordinateError, ValueError) as e:
                raise ValidationError(str(e)) from None
        return self.check_screen_point(x, y)

    def check_screen_point(self, x, y) -> tuple[int, int]:
        if not self.screen.dpi_aware():
            raise ValidationError("process is not per-monitor DPI aware; coordinates would not be physical pixels")
        try:
            ix, iy = validate_coordinates(float(x), float(y), self.screen.virtual_screen())
        except CoordinateError as e:
            raise ValidationError(f"invalid coordinate: {e}") from None
        if not any(m.contains(ix, iy) for m in self.screen.monitors()):
            raise ValidationError(f"({ix}, {iy}) is not on any monitor")
        return ix, iy
