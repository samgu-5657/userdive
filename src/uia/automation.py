"""UI Automation client built on comtypes (UIAutomationCore.dll).

One IUIAutomation object per thread (COM apartment rules). Elements must be used on the thread
that created them. Control patterns (Invoke, Value, SelectionItem, Toggle, ExpandCollapse, Text)
are preferred over mouse clicks; the executor falls back to coordinates only if no pattern exists.
"""
from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass, field

import comtypes
import comtypes.client as cc
from _ctypes import COMError

import guard


class UIAError(Exception):
    pass


class PatternNotAvailableError(UIAError):
    pass


class ElementNotAvailableError(UIAError):
    pass


_MOD = None
_MOD_LOCK = threading.Lock()
_TLS = threading.local()


def _mod():
    global _MOD
    with _MOD_LOCK:
        if _MOD is None:
            _MOD = cc.GetModule("UIAutomationCore.dll")
    return _MOD


CONTROL_TYPES = {
    50000: "Button", 50001: "Calendar", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
    50006: "Image", 50007: "ListItem", 50008: "List", 50009: "Menu", 50010: "MenuBar", 50011: "MenuItem",
    50012: "ProgressBar", 50013: "RadioButton", 50014: "ScrollBar", 50015: "Slider", 50016: "Spinner",
    50017: "StatusBar", 50018: "Tab", 50019: "TabItem", 50020: "Text", 50021: "ToolBar", 50022: "ToolTip",
    50023: "Tree", 50024: "TreeItem", 50025: "Custom", 50026: "Group", 50027: "Thumb", 50028: "DataGrid",
    50029: "DataItem", 50030: "Document", 50031: "SplitButton", 50032: "Window", 50033: "Pane", 50034: "Header",
    50035: "HeaderItem", 50036: "Table", 50037: "TitleBar", 50038: "Separator",
}
_CT_BY_NAME = {v.lower(): k for k, v in CONTROL_TYPES.items()}
PATTERN_IDS = {"Invoke": 10000, "Selection": 10001, "Value": 10002, "RangeValue": 10003, "Scroll": 10004,
               "ExpandCollapse": 10005, "Window": 10009, "SelectionItem": 10010, "Text": 10014, "Toggle": 10015,
               "LegacyIAccessible": 10018}
PATTERN_AVAILABLE_PROPS = {"Invoke": 30031, "Value": 30043, "SelectionItem": 30036, "Selection": 30037,
                           "Text": 30040, "Toggle": 30041, "ExpandCollapse": 30028, "Scroll": 30034,
                           "RangeValue": 30033, "Window": 30044, "LegacyIAccessible": 30090}
P_NAME, P_CONTROL_TYPE, P_AUTOMATION_ID, P_CLASS_NAME = 30005, 30003, 30011, 30012
P_VALUE, P_VALUE_READONLY = 30045, 30046
P_RECT, P_ENABLED, P_OFFSCREEN = 30001, 30010, 30022
# what a control is set to: is there such a state, and what is it
P_HAS_TOGGLE, P_TOGGLE = 30041, 30086
P_HAS_SELECTED, P_SELECTED = 30036, 30079
P_HAS_RANGE, P_RANGE, P_RANGE_MIN, P_RANGE_MAX = 30033, 30047, 30049, 30050
P_HAS_VALUE, P_IS_PASSWORD = 30043, 30019
STATES = (P_HAS_TOGGLE, P_TOGGLE, P_HAS_SELECTED, P_SELECTED, P_HAS_RANGE, P_RANGE, P_RANGE_MIN, P_RANGE_MAX, P_HAS_VALUE, P_VALUE, P_IS_PASSWORD)
TREE_SCOPE = {"children": 2, "descendants": 4, "subtree": 7}


def control_type_id(ct: str | int) -> int:
    if isinstance(ct, int):
        return ct
    try:
        return _CT_BY_NAME[ct.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown control type {ct!r}") from None


@dataclass
class ElementInfo:
    name: str
    control_type: str
    control_type_id: int
    automation_id: str
    class_name: str
    rect: tuple[int, int, int, int]
    enabled: bool
    offscreen: bool
    has_focus: bool
    focusable: bool
    is_password: bool
    pid: int
    hwnd: int
    patterns: list[str] = field(default_factory=list)
    value: str | None = None
    read_only: bool | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class UIAElement:
    def __init__(self, ptr, client: "UIAClient"):
        self.ptr = ptr
        self._client = client

    def _cur(self, attr: str, default=None):
        try:
            v = getattr(self.ptr, attr)
        except (COMError, OSError, ValueError, AttributeError):
            return default
        return default if v is None else v

    def _prop(self, pid: int):
        try:
            return self.ptr.GetCurrentPropertyValue(pid)
        except (COMError, OSError, ValueError):
            return None

    @property
    def name(self) -> str:
        return self._cur("CurrentName", "") or ""

    @property
    def control_type_id(self) -> int:
        return int(self._cur("CurrentControlType", 0) or 0)

    @property
    def control_type(self) -> str:
        i = self.control_type_id
        return CONTROL_TYPES.get(i, f"Unknown({i})")

    @property
    def automation_id(self) -> str:
        return self._cur("CurrentAutomationId", "") or ""

    @property
    def class_name(self) -> str:
        return self._cur("CurrentClassName", "") or ""

    @property
    def rect(self) -> tuple[int, int, int, int]:
        r = self._cur("CurrentBoundingRectangle")
        return (int(r.left), int(r.top), int(r.right), int(r.bottom)) if r is not None else (0, 0, 0, 0)

    @property
    def enabled(self) -> bool:
        return bool(self._cur("CurrentIsEnabled", False))

    @property
    def is_password(self) -> bool:
        return bool(self._cur("CurrentIsPassword", False))

    def center(self) -> tuple[int, int]:
        l, t, r, b = self.rect
        return (l + r) // 2, (t + b) // 2

    def patterns(self) -> list[str]:
        return [n for n, pid in PATTERN_AVAILABLE_PROPS.items() if self._prop(pid)]

    def info(self) -> ElementInfo:
        pats = self.patterns()
        value = read_only = None
        if "Value" in pats:
            v = self._prop(P_VALUE)
            value = None if v is None else str(v)
            ro = self._prop(P_VALUE_READONLY)
            read_only = None if ro is None else bool(ro)
        return ElementInfo(
            name=self.name, control_type=self.control_type, control_type_id=self.control_type_id,
            automation_id=self.automation_id, class_name=self.class_name, rect=self.rect, enabled=self.enabled,
            offscreen=bool(self._cur("CurrentIsOffscreen", False)), has_focus=bool(self._cur("CurrentHasKeyboardFocus", False)),
            focusable=bool(self._cur("CurrentIsKeyboardFocusable", False)), is_password=self.is_password,
            pid=int(self._cur("CurrentProcessId", 0) or 0), hwnd=int(self._cur("CurrentNativeWindowHandle", 0) or 0),
            patterns=pats, value=value, read_only=read_only)

    def describe(self) -> str:
        return f"{self.control_type} {self.name!r} (AutomationId={self.automation_id!r})"

    # ------------------------------------------------------------ patterns
    def _pattern(self, name: str, iface: str):
        m = _mod()
        try:
            unk = self.ptr.GetCurrentPattern(PATTERN_IDS[name])
        except COMError as e:
            raise ElementNotAvailableError(f"{self.describe()}: {e}") from e
        if not unk:
            raise PatternNotAvailableError(f"{name} pattern is not supported by {self.describe()}")
        return unk.QueryInterface(getattr(m, iface))

    @staticmethod
    def _call(fn):
        try:
            return fn()
        except COMError as e:
            raise UIAError(f"UI Automation call failed: {e}") from e

    def invoke(self) -> None:
        p = self._pattern("Invoke", "IUIAutomationInvokePattern")
        guard.require()
        self._call(p.Invoke)

    def set_value(self, value: str) -> None:
        p = self._pattern("Value", "IUIAutomationValuePattern")
        if self._call(lambda: p.CurrentIsReadOnly):
            raise UIAError(f"{self.describe()} is read-only")
        guard.require()
        self._call(lambda: p.SetValue(value))

    def get_value(self) -> str | None:
        try:
            p = self._pattern("Value", "IUIAutomationValuePattern")
        except PatternNotAvailableError:
            return None
        return self._call(lambda: p.CurrentValue)

    def select(self) -> None:
        p = self._pattern("SelectionItem", "IUIAutomationSelectionItemPattern")
        guard.require()
        self._call(p.Select)

    def is_selected(self) -> bool | None:
        try:
            p = self._pattern("SelectionItem", "IUIAutomationSelectionItemPattern")
        except PatternNotAvailableError:
            return None
        return bool(self._call(lambda: p.CurrentIsSelected))

    def toggle(self) -> None:
        p = self._pattern("Toggle", "IUIAutomationTogglePattern")
        guard.require()
        self._call(p.Toggle)

    def expand(self) -> None:
        p = self._pattern("ExpandCollapse", "IUIAutomationExpandCollapsePattern")
        guard.require()
        self._call(p.Expand)

    def collapse(self) -> None:
        p = self._pattern("ExpandCollapse", "IUIAutomationExpandCollapsePattern")
        guard.require()
        self._call(p.Collapse)

    def set_focus(self) -> None:
        guard.require()
        self._call(self.ptr.SetFocus)

    def get_text(self, max_length: int = -1) -> str | None:
        try:
            p = self._pattern("Text", "IUIAutomationTextPattern")
        except PatternNotAvailableError:
            return None
        return self._call(lambda: p.DocumentRange.GetText(max_length))


def _state(e, kind: str) -> str:
    """on | off | selected | a number with its range | the value of a list or field; "" if it has none. Never a password."""
    get = e.GetCachedPropertyValue
    if get(P_HAS_TOGGLE):
        return {0: "off", 1: "on"}.get(get(P_TOGGLE), "partly on")
    if get(P_HAS_SELECTED):
        return "selected" if get(P_SELECTED) else ""
    if get(P_HAS_RANGE) and kind in ("Slider", "Spinner"):
        return f"{get(P_RANGE):g} of {get(P_RANGE_MIN):g} to {get(P_RANGE_MAX):g}"
    if get(P_HAS_VALUE) and kind in ("ComboBox", "Edit", "Slider", "Spinner") and not get(P_IS_PASSWORD):
        return str(get(P_VALUE) or "")[:60]
    return ""


class UIAClient:
    def __init__(self, transaction_timeout_ms: int = 3000, connection_timeout_ms: int = 2000):
        self.transaction_timeout_ms = transaction_timeout_ms
        self.connection_timeout_ms = connection_timeout_ms

    @property
    def raw(self):
        u = getattr(_TLS, "uia", None)
        if u is None:
            try:
                comtypes.CoInitialize()
            except OSError:
                pass
            m = _mod()
            u = None
            if hasattr(m, "CUIAutomation8") and hasattr(m, "IUIAutomation2"):
                try:
                    u = cc.CreateObject(m.CUIAutomation8, interface=m.IUIAutomation2)
                    u.TransactionTimeout = self.transaction_timeout_ms
                    u.ConnectionTimeout = self.connection_timeout_ms
                except (COMError, OSError, AttributeError):
                    u = None
            if u is None:
                u = cc.CreateObject(m.CUIAutomation, interface=m.IUIAutomation)
            _TLS.uia = u
        return u

    def _wrap(self, ptr) -> UIAElement | None:
        return UIAElement(ptr, self) if ptr else None

    def from_handle(self, hwnd: int) -> UIAElement:
        try:
            el = self._wrap(self.raw.ElementFromHandle(int(hwnd)))
        except COMError as e:
            raise ElementNotAvailableError(f"no UI Automation element for window {hwnd}: {e}") from e
        if el is None:
            raise ElementNotAvailableError(f"no UI Automation element for window {hwnd}")
        return el

    def from_point(self, x: int, y: int) -> UIAElement | None:
        try:
            return self._wrap(self.raw.ElementFromPoint(_mod().tagPOINT(int(x), int(y))))
        except COMError:
            return None

    def focused(self) -> UIAElement | None:
        try:
            return self._wrap(self.raw.GetFocusedElement())
        except COMError:
            return None

    def condition(self, *, name: str | None = None, automation_id: str | None = None,
                  control_type: str | int | None = None, class_name: str | None = None):
        u = self.raw
        conds = []
        if name is not None:
            conds.append(u.CreatePropertyCondition(P_NAME, name))
        if automation_id is not None:
            conds.append(u.CreatePropertyCondition(P_AUTOMATION_ID, str(automation_id)))
        if control_type is not None:
            conds.append(u.CreatePropertyCondition(P_CONTROL_TYPE, control_type_id(control_type)))
        if class_name is not None:
            conds.append(u.CreatePropertyCondition(P_CLASS_NAME, class_name))
        if not conds:
            return u.CreateTrueCondition()
        c = conds[0]
        for x in conds[1:]:
            c = u.CreateAndCondition(c, x)
        return c

    def find_all(self, root: UIAElement, *, name: str | None = None, automation_id: str | None = None,
                 control_type: str | int | None = None, class_name: str | None = None, max_results: int = 200,
                 scope: str = "descendants") -> list[UIAElement]:
        cond = self.condition(name=name, automation_id=automation_id, control_type=control_type, class_name=class_name)
        try:
            arr = root.ptr.FindAll(TREE_SCOPE[scope], cond)
        except COMError as e:
            raise ElementNotAvailableError(f"FindAll failed: {e}") from e
        n = arr.Length if arr else 0
        return [UIAElement(arr.GetElement(i), self) for i in range(min(n, max_results))]

    def snapshot(self, root: UIAElement, max_elements: int = 3000, *, everything: bool = False) -> list[dict]:
        """Every on-screen element below root in one cross-process call (find_all + info() needs ~12 per element).
        everything: also what is scrolled out of sight, each element marked with "visible", and what it is set to ("state")."""
        req = self.raw.CreateCacheRequest()
        for pid in (P_NAME, P_CONTROL_TYPE, P_AUTOMATION_ID, P_CLASS_NAME, P_RECT, P_ENABLED, P_OFFSCREEN, *(STATES if everything else ())):
            req.AddProperty(pid)
        try:
            arr = root.ptr.FindAllBuildCache(TREE_SCOPE["subtree"], self.raw.CreateTrueCondition(), req)
        except COMError as e:
            raise ElementNotAvailableError(f"FindAllBuildCache failed: {e}") from e
        out = []
        for i in range(min(arr.Length if arr else 0, max_elements)):
            try:
                e = arr.GetElement(i)
                r = e.CachedBoundingRectangle
                hidden = bool(e.CachedIsOffscreen)
                if (hidden and not everything) or r.right <= r.left or r.bottom <= r.top:
                    continue
                ct = int(e.CachedControlType)
                out.append({"name": e.CachedName or "", "control_type": CONTROL_TYPES.get(ct, f"Unknown({ct})"),
                            "automation_id": e.CachedAutomationId or "", "class_name": e.CachedClassName or "",
                            "rect": [int(r.left), int(r.top), int(r.right), int(r.bottom)],
                            "enabled": bool(e.CachedIsEnabled), **({"visible": not hidden, "state": _state(e, CONTROL_TYPES.get(ct, ""))} if everything else {})})
            except (COMError, OSError, ValueError):
                continue                                  # the element vanished meanwhile
        return out

    def find_first(self, root: UIAElement, *, name: str | None = None, automation_id: str | None = None,
                   control_type: str | int | None = None, class_name: str | None = None, index: int = 0,
                   timeout_s: float = 0.0, poll_s: float = 0.1) -> UIAElement | None:
        end = time.monotonic() + timeout_s
        while True:
            els = self.find_all(root, name=name, automation_id=automation_id, control_type=control_type,
                                class_name=class_name, max_results=index + 1)
            if len(els) > index:
                return els[index]
            if time.monotonic() >= end:
                return None
            guard.checkpoint()      # abort a long search if the running action was halted
            time.sleep(poll_s)

    def ancestors(self, el: UIAElement, max_levels: int = 6) -> list[UIAElement]:
        u = self.raw
        walker = u.ControlViewWalker
        root = u.GetRootElement()
        out, cur = [], el.ptr
        for _ in range(max_levels):
            try:
                parent = walker.GetParentElement(cur)
                if not parent or u.CompareElements(parent, root):
                    break
            except COMError:
                break
            out.append(UIAElement(parent, self))
            cur = parent
        return out

    def tree(self, root: UIAElement, *, max_depth: int = 5, max_nodes: int = 300) -> list[dict]:
        walker = self.raw.ControlViewWalker
        out: list[dict] = []

        def visit(ptr, depth):
            if len(out) >= max_nodes:
                return
            e = UIAElement(ptr, self)
            out.append({"depth": depth, "name": e.name, "control_type": e.control_type,
                        "automation_id": e.automation_id, "class_name": e.class_name, "rect": e.rect,
                        "enabled": e.enabled})
            if depth >= max_depth:
                return
            try:
                child = walker.GetFirstChildElement(ptr)
            except COMError:
                return
            while child and len(out) < max_nodes:
                visit(child, depth + 1)
                try:
                    child = walker.GetNextSiblingElement(child)
                except COMError:
                    break

        visit(root.ptr, 0)
        return out
