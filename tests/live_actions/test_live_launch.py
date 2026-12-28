"""LIVE launch tests for Edge, Chrome and VS Code. They open and close real windows.

Opt-in, separate from the other live tests:
    $env:LCA_LIVE_ACTIONS = "1"; $env:LCA_LIVE_APPS = "1"
    .venv\\Scripts\\python.exe -m pytest -m live_actions tests\\live_actions\\test_live_launch.py

No mouse or keyboard input is sent to any application.
- isolated: the real executable with a temporary user-data directory (configured args, which callers can
  not pass). The user's profile, tabs and last VS Code session are not involved. The browsers open a page
  served by this test on 127.0.0.1, VS Code opens an empty temp folder; the window title proves it is ours.
- existing browser: the project's own configuration. Opens one more window in the running browser and
  closes exactly that window. Skipped if the browser has no window: a cold start may restore the session.
Reports hold no window titles: those can be the user's, and reports are kept in git.
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from executor import ExecutorConfig, ExecutorController, SafetyState, win32

pytestmark = [pytest.mark.live_actions,
              pytest.mark.skipif(os.environ.get("LCA_LIVE_ACTIONS") != "1" or os.environ.get("LCA_LIVE_APPS") != "1",
                                 reason="application launch tests need LCA_LIVE_ACTIONS=1 and LCA_LIVE_APPS=1")]
ROOT = Path(__file__).resolve().parents[2]
RUN_ID = time.strftime("%Y%m%d_%H%M%S")
REPORT = ROOT / "reports" / "runs" / f"phase2_live_launch_{RUN_ID}.json"
QUIET = ["--no-first-run", "--no-default-browser-check"]
ISOLATED_ARGS = {
    "edge": [*QUIET, "--inprivate"],                  # InPrivate: no automatic sign-in with the Windows account
    "chrome": QUIET,
    # trust prompt off for this throw-away instance only: it opens one empty folder, and tests never answer prompts
    "vscode": ["--disable-workspace-trust", "--disable-extensions", "--skip-welcome", "--skip-release-notes"],
}
DATA: dict = {"run_id": RUN_ID, "tests": {}}


def wait_for(pred, timeout_s, poll_s=0.05):
    end = time.monotonic() + timeout_s
    while not pred():
        if time.monotonic() >= end:
            return False
        time.sleep(poll_s)
    return True


def windows_of(ctl, app):
    """{hwnd: minimized} of every window of the app, the user's included."""
    return {w.hwnd: w.minimized for w in ctl._apps.app_windows(app)}


def processes_using(marker: str) -> list[int]:
    """Processes started with our unique temp directory on their command line."""
    assert marker.startswith("lca_") and len(marker) > 30
    cmd = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:LCA_MARK) "
           "-and $_.ProcessId -ne $PID } | ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=30,
                         env={**os.environ, "LCA_MARK": marker}).stdout
    return [int(x) for x in out.split()]


def remove_profile(folder: Path) -> dict:
    """Delete our temp directory; end processes that still use it (only those: matched by its unique name)."""
    def gone():
        shutil.rmtree(folder, ignore_errors=True)
        return not folder.exists()
    if wait_for(gone, 4, 0.25):
        return {"removed": True, "ended_processes": 0}
    pids = processes_using(folder.name)
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    return {"removed": wait_for(gone, 5, 0.25), "ended_processes": len(pids)}


@pytest.fixture(scope="module")
def ctl():
    c = ExecutorController(ExecutorConfig.load(), dry_run=False)
    c.safety.allowed_windows = set()                 # nothing may receive input
    orig_fg = win32.foreground()
    hk = c.start_hotkeys()
    try:
        assert not hk.errors, hk.errors
        yield c
    finally:
        DATA["halted_at_end"] = c.safety.state is not SafetyState.RUNNING
        if not DATA["halted_at_end"]:                # never fight a user who has taken over
            DATA["focus_restored"] = c.focus_window(orig_fg, allow_repeat=True).success
        c.close()
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        with REPORT.open("x", encoding="utf-8") as f:
            json.dump(DATA, f, ensure_ascii=False, indent=2)


@pytest.fixture(autouse=True)
def halt_guard(ctl):
    if ctl.safety.state is not SafetyState.RUNNING:
        pytest.exit("executor is halted (user takeover or stop)", returncode=3)


@pytest.fixture
def page():
    title, hits = f"LCA launch test {uuid.uuid4().hex}", []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            name = f"{title} {self.path.strip('/')}".strip()     # /second -> "<title> second"
            body = f"<!doctype html><meta charset=utf-8><title>{name}</title><p>{name}".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield title, f"http://127.0.0.1:{srv.server_port}/", hits
    srv.shutdown()
    srv.server_close()


def focus_and_close(ctl, app, hwnd, before, entry, is_ours=lambda: True):
    """Bring our new window to the front, close it, and check that the user's windows are as before."""
    assert hwnd not in before and hwnd in ctl.safety.owned_windows
    fr = ctl.focus_window(hwnd)
    entry.update(focus_ok=fr.success, focus_method=fr.data.get("method"), focus_ms=fr.duration_ms)
    assert fr.success and win32.foreground() == hwnd, fr.error_code
    assert is_ours(), "the window no longer shows our content; it is left open"
    cr = ctl.close_window(hwnd)
    entry.update(close_ok=cr.success and cr.data.get("closed", False), close_ms=cr.duration_ms)
    assert entry["close_ok"], cr.error_code
    entry["user_windows_unchanged"] = wait_for(lambda: windows_of(ctl, app) == before, 3)
    assert entry["user_windows_unchanged"], "the set or minimized state of the user's windows changed"


@pytest.mark.parametrize("app", ["edge", "chrome", "vscode"])
def test_launch_isolated(ctl, page, app):
    entry = DATA["tests"].setdefault(f"isolated_{app}", {})
    title, url, hits = page
    folder = Path(tempfile.mkdtemp(prefix=f"lca_{app}_{uuid.uuid4().hex}_"))
    if app == "vscode":
        project = folder / f"lca_project_{uuid.uuid4().hex}"
        project.mkdir()
        arg, mark = str(project), project.name
    else:
        arg, mark = url, title
    spec = ctl._apps.specs[app]
    before = windows_of(ctl, app)
    entry["user_windows"] = len(before)
    try:
        ctl._apps.specs[app] = dataclasses.replace(
            spec, args=[f"--user-data-dir={folder / 'profile'}", *ISOLATED_ARGS[app]])
        r = ctl.launch_application(app, [arg])
        entry.update(launch_ok=r.success, error_code=r.error_code, launch_ms=r.data.get("duration_ms"))
        assert r.success, r.error_code
        hwnd = r.data["hwnd"]

        def ours():
            return mark in win32.window_text(hwnd)
        t0 = time.perf_counter()
        entry["content_shown"] = wait_for(ours, 15)
        entry["content_wait_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        assert entry["content_shown"], "the new window never showed our page / folder; it is left open"
        if app != "vscode":
            assert "/" in hits
        assert ctl.is_application_running(app).data["running"]
        focus_and_close(ctl, app, hwnd, before, entry, ours)
    finally:
        ctl._apps.specs[app] = spec
        entry["cleanup"] = remove_profile(folder)
    assert entry["cleanup"]["removed"], "temp profile could not be removed"


@pytest.mark.parametrize("app", ["edge", "chrome"])
def test_url_in_a_running_browser_is_reported_as_success(ctl, page, app):
    """Second launch into the same throw-away profile: the page opens as a tab, no new window appears."""
    entry = DATA["tests"].setdefault(f"url_running_{app}", {})
    title, url, hits = page
    folder = Path(tempfile.mkdtemp(prefix=f"lca_{app}_{uuid.uuid4().hex}_"))
    spec, before = ctl._apps.specs[app], windows_of(ctl, app)
    try:
        ctl._apps.specs[app] = dataclasses.replace(
            spec, args=[f"--user-data-dir={folder / 'profile'}", *ISOLATED_ARGS[app]])
        first = ctl.launch_application(app, [url + "first"])
        assert first.success, first.error_code
        hwnd = first.data["hwnd"]
        assert wait_for(lambda: f"{title} first" in win32.window_text(hwnd), 15)
        r = ctl.launch_application(app, [url + "second"])
        entry.update(launch_ok=r.success, error_code=r.error_code, launch_ms=r.data.get("duration_ms"),
                     same_window=r.data.get("hwnd") == hwnd, reused=r.data.get("reused_window"))
        assert r.success and entry["same_window"] and entry["reused"], entry
        assert wait_for(lambda: f"{title} second" in win32.window_text(hwnd), 15)
        assert windows_of(ctl, app).keys() - before.keys() == {hwnd}
    finally:
        ctl._apps.specs[app] = spec
        hw = locals().get("hwnd")
        if hw and hw in ctl.safety.owned_windows and win32.is_window(hw):
            ctl.close_window(hw)                     # Edge may ask about closing several tabs: then cleanup ends it
        entry["cleanup"] = remove_profile(folder)
    entry["user_windows_unchanged"] = wait_for(lambda: windows_of(ctl, app) == before, 3)
    assert entry["cleanup"]["removed"] and entry["user_windows_unchanged"]


@pytest.mark.parametrize("app", ["edge", "chrome"])
def test_new_window_in_the_users_running_browser(ctl, app):
    entry = DATA["tests"].setdefault(f"existing_{app}", {})
    before = windows_of(ctl, app)
    entry["user_windows"] = len(before)
    if not before:
        entry["skipped"] = "no open window"
        pytest.skip(f"{app} has no open window: a cold start may restore the user's session")
    r = ctl.launch_application(app, launch_timeout_s=10)
    entry.update(launch_ok=r.success, error_code=r.error_code, launch_ms=r.data.get("duration_ms"))
    assert r.success, r.error_code
    focus_and_close(ctl, app, r.data["hwnd"], before, entry)
