"""The three fixed tasks of milestone M3, on the real desktop, from a sentence to a checked result.

    .venv\\Scripts\\python.exe scripts\\live_tasks.py --runs 1 [--tasks note page click]

REAL windows are opened and operated: ask the owner first, keep hands off; Ctrl+Alt+Shift+S stops. Needs the local
model server. Edge runs with a throw-away profile and shows a page served by this script. The note is a new file in
a new folder under Documents; only its own Notepad tab is closed, the file and folder are deleted afterwards.

What the agent says is compared with evidence it does not see: the file on disk, the requests the page server got.
"done" without that evidence counts as a false claim. The first false claim, failure or interruption ends the run.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "live_actions")]

from agent import Agent, Approver, Hands, Interpreter, Reader  # noqa: E402
from executor import ExecutorConfig, ExecutorController, SafetyState, win32  # noqa: E402
from executor.own_tab import OwnTabError  # noqa: E402
from locator import Chooser, Locator, VisionGrounder, VisionOptions  # noqa: E402
from model_client import LocalModelClient  # noqa: E402
from test_live_launch import ISOLATED_ARGS, remove_profile  # noqa: E402

TASKS = ("note", "page", "click")
PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>LCA 练习页</title>
<style>body{font:20px "Microsoft YaHei",sans-serif;padding:60px}button{font:inherit;padding:14px 26px;margin:12px}</style>
<h1>练习页</h1><p id="s">还没有开始</p><button>查看说明</button><button id="go">开始练习</button><button>稍后再说</button>
<script>go.onclick=()=>{s.textContent="练习已经开始";fetch("/clicked")}</script></html>""".encode()


class Site:
    """Serves the practice page on this computer and remembers what was asked for."""

    def __init__(self):
        self.hits: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                site.hits.append(self.path)
                body = PAGE if self.path.startswith("/practice") else b""
                self.send_response(200 if body or self.path == "/clicked" else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def evidence(check, timeout_s: float = 3.0) -> bool:
    end = time.monotonic() + timeout_s
    while not check():
        if time.monotonic() >= end:
            return False
        time.sleep(0.05)
    return True


def note(agent: Agent, site: Site, folder: Path) -> tuple[str, object]:
    name, text = f"练习{uuid.uuid4().hex[:6]}", "明天上午十点开会，带上报价单。"
    path = folder / f"{name}.txt"

    def true() -> bool:
        return path.exists() and path.read_text(encoding="utf-8-sig") == text
    return f"打开记事本，写上“{text}”，然后保存成 {name}", true


def page(agent: Agent, site: Site, folder: Path) -> tuple[str, object]:
    mark = f"/practice-{uuid.uuid4().hex[:6]}"
    return f"帮我打开网页 {site.address}{mark}", lambda: mark in site.hits


def click(agent: Agent, site: Site, folder: Path) -> tuple[str, object]:
    before = site.hits.count("/clicked")
    return "点一下“开始练习”按钮", lambda: site.hits.count("/clicked") == before + 1


def clean_up(name: str, ctl, hands: Hands) -> str | None:
    """Close only what this task opened. Returns a problem, if any."""
    if name == "note" and hands.note is not None:
        hands._focus(hands.note.hwnd)                        # the task may have ended in the browser
        try:
            hands.note.close()
        except OwnTabError as e:
            return f"our Notepad tab is still open: {e}"
        hands.note.path.unlink(missing_ok=True)
        hands.note = None
    if name == "click" and hands.window and win32.is_window(hands.window):
        ctl.close_window(hands.window)
    return None


def run(agent: Agent, hands: Hands, ctl, site: Site, folder: Path, tasks, runs: int, say=print) -> list[dict]:
    rows = []
    for i in range(1, runs + 1):
        for name in tasks:
            sentence, true = globals()[name](agent, site, folder)
            r = agent.run(sentence)
            real = evidence(true)
            row = {"run": i, "task": name, "said": r.status, "really": real, "false_claim": r.status == "done" and not real,
                   "seconds": r.seconds, "steps": [[s, st] for s, st, _ in r.log]}
            say(f"[{i}] {name}: said {r.status}, really {'done' if real else 'NOT done'}, {r.seconds} s"
                + ("" if r.status == "done" else f" - {r.message}"))
            rows.append(row)
            halted = ctl.safety.state is not SafetyState.RUNNING
            problem = "stopped by the user" if halted else clean_up(name, ctl, hands)
            if problem or r.status != "done" or not real:
                row["ended"] = problem or "task not done"
                say(f"ended: {row['ended']}; nothing more is done")
                return rows
    return rows


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--tasks", nargs="+", choices=TASKS, default=list(TASKS), help="click needs page before it")
    a = ap.parse_args()
    client = LocalModelClient()
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support; nothing was done")
        return 1
    approver = Approver(lambda *x: False)                    # these tasks need no approval: refuse any that comes up
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=True, confirm=approver)
    site = Site()
    profile = Path(tempfile.mkdtemp(prefix=f"lca_edge_{uuid.uuid4().hex}_"))
    folder = Path.home() / "Documents" / f"LCA_test_{uuid.uuid4().hex[:8]}"
    front, rows, crash = win32.foreground(), [], None
    try:
        if ctl.is_application_running("notepad").data.get("running") is not False:
            print("Notepad is running: close its window first; nothing was done")
            return 1
        spec = ctl._apps.specs["edge"]
        ctl._apps.specs["edge"] = dataclasses.replace(spec, args=[f"--user-data-dir={profile / 'profile'}", *ISOLATED_ARGS["edge"]])
        if ctl.start_hotkeys().errors:
            print("the emergency stop hotkey is not available; nothing was done")
            return 1
        ctl.enable_live()
        options = VisionOptions(style="point", effort="low", answer_tokens=500, check_name=True)
        hands = Hands(ctl, Locator(VisionGrounder(client, options), repicker=Chooser(client, max_tokens=500, effort="low")),
                      approver, folder, reader=Reader(client))
        agent = Agent(ctl, Interpreter(client, quick=True), hands, on_status=lambda step, state: print(f"    {state}: {step}", flush=True))
        rows = run(agent, hands, ctl, site, folder, a.tasks, a.runs)
    except Exception as e:  # noqa: BLE001 - report it, clean up, never hide it
        crash = f"{type(e).__name__}: {e}"
        print(f"CRASHED: {crash}")
    finally:
        if ctl.safety.state is SafetyState.RUNNING and not ctl.dry_run:
            ctl.focus_window(front, allow_repeat=True)
        ctl.close()
        site.server.shutdown()
        print("temporary browser profile removed:", remove_profile(profile)["removed"])
        try:
            if folder.exists():
                folder.rmdir()                               # fails on purpose if a file is left: it may be open
        except OSError:
            print(f"a test file is left in {folder}")
    good = sum(r["said"] == "done" and r["really"] for r in rows)
    out = {"model": Path(health.model_id or "?").name, "run_id": time.strftime("%Y%m%d_%H%M%S"), "passed": good,
           "total": a.runs * len(a.tasks), "false_claims": sum(r["false_claim"] for r in rows),
           "crash": crash.split(":")[0] if crash else None, "rows": rows}
    path = ROOT / "reports" / "runs" / f"m3_live_tasks_{out['run_id']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"RESULT: {good}/{out['total']} done and proven, false claims {out['false_claims']} -> {path.name}")
    return 0 if good == out["total"] and not crash else 1


if __name__ == "__main__":
    raise SystemExit(main())
