"""Work on our own document in a tabbed editor window that may also hold the user's tabs.

Windows 11 Notepad restores the previous session's tabs (possibly unsaved notes) into the window it
opens, so a file we open usually shares a window with them. The Document control always shows the
ACTIVE tab: before every write OwnTab proves that the active tab is ours (the window title names our
file and the whole text is what we last put there) and otherwise raises without sending any input.

Error messages never contain tab names or document text: those can be the user's.
Everything goes through ExecutorController.execute(), so all safety checks still apply.
"""
from __future__ import annotations

import time
from pathlib import Path

from . import win32
from .results import ActionResult


class OwnTabError(Exception):
    """The next step is not provably safe, or it failed. Nothing more was sent; the window stays open."""


def norm(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def wait_for(pred, timeout_s: float, poll_s: float = 0.05) -> bool:
    end = time.monotonic() + timeout_s
    while not pred():
        if time.monotonic() >= end:
            return False
        time.sleep(poll_s)
    return True


def _ok(r: ActionResult, what: str) -> ActionResult:
    if not r.success:
        raise OwnTabError(f"{what} failed: {r.error_code}")
    return r


class OwnTab:
    def __init__(self, ctl, hwnd: int, path: str | Path, text: str):
        """text: the exact current content of the file. Make it unique, it identifies the tab."""
        self.ctl, self.hwnd, self.path, self.text = ctl, hwnd, Path(path), text
        self.loc = {"hwnd": hwnd, "control_type": "Document"}
        self.others: list[str] = []       # the user's tabs, as found by claim()
        self.shared = True                # until claim() proves otherwise

    # ------------------------------------------------------------ identity (read-only)
    def title(self) -> str:
        return win32.window_text(self.hwnd) or ""

    def problem(self) -> str | None:
        """None if the active tab is provably ours, otherwise the reason."""
        if not self.title().lstrip("*").startswith(self.path.name + " "):
            return "the window title does not name our file"
        r = self.ctl.execute({"action": "uia_get_text", "parameters": self.loc})
        if not r.success:
            return f"document text unreadable ({r.error_code})"
        if norm(r.data.get("text")) != norm(self.text):
            return "the active document does not hold our text"
        return None

    def require(self) -> None:
        why = self.problem()
        if why:
            raise OwnTabError(f"the active tab is not provably ours: {why}")

    def tabs(self) -> list[str] | None:
        r = self.ctl.execute({"action": "uia_find", "parameters": {"hwnd": self.hwnd, "control_type": "TabItem"}})
        return [e["name"] for e in r.data["elements"]] if r.success else None

    def settled_tabs(self, quiet_s: float = 1.0, timeout_s: float = 8.0) -> list[str]:
        """Tab names once they stop changing: session restore may still be adding tabs after launch."""
        end = time.monotonic() + timeout_s
        last, since = self.tabs(), time.monotonic()
        while time.monotonic() < end:
            time.sleep(min(0.1, quiet_s))
            now = self.tabs()
            if now != last:
                last, since = now, time.monotonic()
            elif now is not None and time.monotonic() - since >= quiet_s:
                return now
        raise OwnTabError("the tabs did not settle")

    def split(self, tabs: list[str]) -> list[str]:
        """Every tab but ours. Exactly one tab must be ours."""
        rest = [t for t in tabs if not t.startswith(self.path.name)]
        if len(tabs) - len(rest) != 1:
            raise OwnTabError("could not identify exactly one tab as ours")
        return rest

    def claim(self, launch_said_shared: bool, **settle) -> None:
        """Call once after launching: record the user's tabs and prove that the active tab is ours."""
        self.others = self.split(self.settled_tabs(**settle))
        self.shared = bool(self.others) or launch_said_shared
        if self.shared:      # tabs restored after the launch check must not leave the window marked as ours
            self.ctl.safety.owned_windows.discard(self.hwnd)
        self.require()

    def check_others(self, **settle) -> None:
        if self.split(self.settled_tabs(**settle)) != self.others:
            raise OwnTabError("the user's other tabs changed")

    # ------------------------------------------------------------ actions
    def document(self) -> dict:
        r = _ok(self.ctl.execute({"action": "uia_find", "parameters": self.loc}), "finding the document")
        if r.data["count"] != 1:
            raise OwnTabError(f"expected one document control, found {r.data['count']}")
        doc = r.data["elements"][0]
        if "Value" not in doc["patterns"] or doc["read_only"] is not False:
            raise OwnTabError("the document is not editable through UI Automation")
        return doc

    def set_text(self, text: str) -> ActionResult:
        """Replace our document's text through UI Automation (no keyboard, so no IME rewriting)."""
        self.require()
        r = _ok(self.ctl.execute({"action": "uia_set_value", "parameters": {**self.loc, "value": text}}), "set_text")
        self.text = text
        self.require()                     # reads the text back
        return r

    def save(self, timeout_s: float = 5.0) -> ActionResult:
        """Ctrl+S, then verify the file on disk and the title."""
        self.require()
        r = _ok(self.ctl.hotkey("ctrl", "s", target_hwnd=self.hwnd), "save")
        if not wait_for(lambda: norm(self.path.read_text(encoding="utf-8-sig")) == norm(self.text), timeout_s):
            raise OwnTabError("the file on disk does not hold our text after saving")
        if not wait_for(lambda: not self.title().startswith("*"), timeout_s):
            raise OwnTabError("the title still shows unsaved changes")
        return r

    def confirm_close(self, act, reason: str) -> bool:
        """Confirmation handler: approves only Ctrl+W, on this window, while our saved tab is the active one."""
        p = act.parameters
        return (act.action == "hotkey" and [str(k).lower() for k in p["keys"]] == ["ctrl", "w"]
                and p.get("target_hwnd") == self.hwnd and win32.foreground() == self.hwnd
                and not self.title().startswith("*") and self.problem() is None)

    def close(self, close_timeout_s: float = 5.0, **settle) -> ActionResult:
        """Close only our (saved) tab and verify the user's tabs. The window is closed only if it is all ours."""
        self.require()
        if self.title().startswith("*"):
            raise OwnTabError("our tab has unsaved changes")
        self.check_others(**settle)
        if not self.shared:
            r = _ok(self.ctl.close_window(self.hwnd), "close_window")
            if not r.data.get("closed"):
                raise OwnTabError("the window is still open")
            return r
        old, self.ctl.safety.confirm = self.ctl.safety.confirm, self.confirm_close
        try:
            r = _ok(self.ctl.hotkey("ctrl", "w", target_hwnd=self.hwnd), "close tab")
        finally:
            self.ctl.safety.confirm = old
        if not self.others:
            if not wait_for(lambda: not win32.is_window(self.hwnd), close_timeout_s):
                raise OwnTabError("the window that held only our tab is still open")
        elif not wait_for(lambda: self.tabs() == self.others, close_timeout_s) or self.settled_tabs(**settle) != self.others:
            raise OwnTabError("after closing our tab the user's tabs are not what they were")
        return r
