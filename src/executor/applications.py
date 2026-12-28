"""Controlled application launching by app id (config/applications.toml).

Programs are started with an argument list (shell=False) from configured paths only. Callers may
add at most a URL (browsers) or an existing local file/folder path (editors); flags and arbitrary
command lines are rejected. Model output can never become a command line.
"""
from __future__ import annotations

import re
import subprocess
import time
import tomllib
import winreg
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

import guard

from . import win32
from .results import LaunchFailed, NotFound, ValidationError
from .windows import WindowInfo, WindowManager


@dataclass
class AppSpec:
    app_id: str
    name: str
    paths: list[str] = field(default_factory=list)
    app_paths_key: str | None = None          # HKLM/HKCU ...\App Paths\<key>
    process_names: list[str] = field(default_factory=list)
    window_classes: list[str] = field(default_factory=list)
    args: list[str] = field(default_factory=list)
    allow_file_arg: bool = False
    allow_url_arg: bool = False
    launch_timeout_s: float = 15.0
    tabbed: bool = False                      # app may restore/merge other documents into the same window


@dataclass
class AppInfo:
    app_id: str
    name: str
    path: str | None
    found: bool
    source: str | None
    process_names: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LaunchResult:
    app_id: str
    path: str
    pid: int | None
    hwnd: int | None
    title: str | None
    duration_ms: float
    args: list[str]
    reused_window: bool = False               # file or page opened as a tab in an already open window

    def to_dict(self) -> dict:
        return asdict(self)


def app_paths_lookup(key: str) -> str | None:
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{key}") as k:
                v = winreg.QueryValueEx(k, "")[0]
                if v:
                    return win32.expand_path(v.strip('"'))
        except OSError:
            continue
    return None


class ApplicationManager:
    def __init__(self, specs: dict[str, AppSpec], windows: WindowManager, *,
                 popen: Callable = subprocess.Popen, processes: Callable = win32.list_processes,
                 registry_lookup: Callable[[str], str | None] = app_paths_lookup):
        self.specs = specs
        self.windows = windows
        self._popen = popen
        self._processes = processes
        self._registry = registry_lookup

    @classmethod
    def load(cls, path: str | Path, windows: WindowManager | None = None, **kw) -> "ApplicationManager":
        with Path(path).open("rb") as f:
            data = tomllib.load(f)
        specs = {}
        for app_id, d in (data.get("apps") or {}).items():
            specs[app_id] = AppSpec(app_id=app_id, **d)
        return cls(specs, windows or WindowManager(), **kw)

    def app_ids(self) -> list[str]:
        return sorted(self.specs)

    def spec(self, app_id: str) -> AppSpec:
        try:
            return self.specs[app_id]
        except KeyError:
            raise ValidationError(f"unknown app_id {app_id!r}; configured: {self.app_ids()}") from None

    # ------------------------------------------------------------ queries
    def find_application(self, app_id: str) -> AppInfo:
        s = self.spec(app_id)
        for p in s.paths:
            ep = win32.expand_path(p)
            if Path(ep).is_file():
                return AppInfo(app_id, s.name, ep, True, "config", s.process_names)
        if s.app_paths_key:
            rp = self._registry(s.app_paths_key)
            if rp and Path(rp).is_file():
                return AppInfo(app_id, s.name, rp, True, "registry_app_paths", s.process_names)
        return AppInfo(app_id, s.name, None, False, None, s.process_names)

    def running_pids(self, app_id: str) -> list[int]:
        names = {n.lower() for n in self.spec(app_id).process_names}
        return [pid for pid, exe in self._processes() if exe.lower() in names]

    def is_application_running(self, app_id: str) -> bool:
        return bool(self.running_pids(app_id))

    def app_windows(self, app_id: str) -> list[WindowInfo]:
        s = self.spec(app_id)
        names = {n.lower() for n in s.process_names}
        return [w for w in self.windows.list_windows()
                if (w.process_name or "").lower() in names and (not s.window_classes or w.class_name in s.window_classes)]

    # ------------------------------------------------------------ actions
    def validate_args(self, s: AppSpec, args: list | None) -> list[str]:
        out = []
        for a in args or []:
            if not isinstance(a, str) or not a or any(c in a for c in '\r\n\x00"'):
                raise ValidationError(f"invalid argument {a!r}")
            if a.startswith("-") or a.startswith("/"):
                raise ValidationError(f"flags are not allowed ({a!r}); only a URL or an existing local path")
            if s.allow_url_arg and re.fullmatch(r"https?://[^\s<>]+", a):
                out.append(a)
                continue
            if s.allow_file_arg:
                p = Path(a)
                if p.is_absolute() and p.exists():
                    out.append(str(p.resolve()))
                    continue
            raise ValidationError(f"argument {a!r} is not allowed for {s.app_id}")
        return out

    def launch_application(self, app_id: str, args: list | None = None, *, wait: bool = True,
                           timeout_s: float | None = None, checkpoint: Callable[[], None] | None = None) -> LaunchResult:
        s = self.spec(app_id)
        info = self.find_application(app_id)
        if not info.found:
            raise LaunchFailed(f"{app_id}: executable not found (paths {s.paths}, app paths key {s.app_paths_key})")
        extra = self.validate_args(s, args)
        existing = self.app_windows(app_id)
        before = {w.hwnd for w in existing}
        titles = {w.hwnd: w.title for w in existing}
        fg_before = next((w.hwnd for w in existing if w.foreground), None)
        opens_url = any(a.startswith("http") for a in extra)
        changed_since: float | None = None
        t0 = time.perf_counter()
        guard.require()
        try:
            proc = self._popen([info.path, *s.args, *extra], cwd=str(Path(info.path).parent), shell=False,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               close_fds=True,
                               creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        except OSError as e:
            raise LaunchFailed(f"{app_id}: failed to start {info.path}: {e}") from e
        pid = getattr(proc, "pid", None)
        if not wait:
            return LaunchResult(app_id, info.path, pid, None, None, round((time.perf_counter() - t0) * 1000, 1), extra)
        want = [Path(a).name.lower() for a in extra if not a.startswith("http")]
        limit = timeout_s or s.launch_timeout_s
        while time.perf_counter() - t0 < limit:
            if checkpoint:
                checkpoint()
            wins = self.app_windows(app_id)
            new = [w for w in wins if w.hwnd not in before and w.title]
            if s.tabbed and want and not new:
                reused = [w for w in wins if w.hwnd in before and any(n in w.title.lower() for n in want)]
                if reused:
                    w = reused[0]
                    return LaunchResult(app_id, info.path, pid, w.hwnd, w.title,
                                        round((time.perf_counter() - t0) * 1000, 1), extra, reused_window=True)
            if want:
                match = [w for w in new if any(n in w.title.lower() for n in want)]
                if match:
                    new = match
                elif time.perf_counter() - t0 < 3.0:
                    new = []
            if opens_url and existing and not new:
                # A running browser opens the page as a tab of an existing window. Evidence: that window's
                # title changes (the new tab is active) or it comes to the front.
                hit = [w for w in wins if w.hwnd in before
                       and (w.title != titles[w.hwnd] or (w.foreground and w.hwnd != fg_before))]
                front = [w for w in hit if w.foreground]
                changed_since = (changed_since or time.perf_counter()) if hit else None
                # a title can also change by itself: prefer the front window, else only a single, lasting change
                if front or (len(hit) == 1 and time.perf_counter() - changed_since >= 1.5):
                    w = (front or hit)[0]
                    return LaunchResult(app_id, info.path, pid, w.hwnd, w.title,
                                        round((time.perf_counter() - t0) * 1000, 1), extra, reused_window=True)
            if new:
                w = new[0]
                return LaunchResult(app_id, info.path, pid, w.hwnd, w.title,
                                    round((time.perf_counter() - t0) * 1000, 1), extra)
            time.sleep(0.05)
        hint = "; the page may still have opened in an existing window, check before retrying" \
            if opens_url and existing else ""
        raise LaunchFailed(f"{app_id}: started (pid {pid}) but no new window appeared within {limit} s{hint}",
                           data={"pid": pid})

    def activate_application(self, app_id: str) -> tuple[WindowInfo, dict]:
        wins = self.app_windows(app_id)
        if not wins:
            raise NotFound(f"{app_id} has no open window")
        w = next((x for x in wins if not x.minimized), wins[0])
        how = self.windows.focus_window(w.hwnd)
        return self.windows.get_window(w.hwnd), how
