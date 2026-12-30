"""This program's half of the same tasks: the assistant put together as the home window does it, with a browser window of its own.

    .venv\\Scripts\\python.exe scripts\\duel\\our_half.py [--tasks review ...] [--plan-only]

A REAL window is opened and operated with the real mouse: ask the owner first, keep hands off; Ctrl+Alt+Shift+S stops. The browser has
a throw-away profile; only windows of this run are closed. Needs the local model server. --plan-only opens and touches nothing.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).parent)]

from web import TASKS, Site, judge  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", default=[t[0] for t in TASKS])
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    from agent import Interpreter
    from model_client import LocalModelClient
    client, tasks, rows = LocalModelClient(), [t for t in TASKS if t[0] in a.tasks], []
    if not client.health().vision:
        print("the local model server is not running or has no vision support; nothing was done")
        return 1
    if a.plan_only:
        for t in tasks:
            p = Interpreter(client, quick=True, sees=True).interpret(f"打开 http://127.0.0.1:5000{t[2]}，然后{t[1]}")
            print(t[0], p.kind, [(s.intent, s.slots) for s in p.steps] or p.message, flush=True)
        return 0
    from executor import SafetyState
    from live_m5 import Desk
    with Site() as web:
        desk = Desk(client, web, notepad_left_open=True)
        try:
            if desk.ready:
                print(desk.ready)
                return 1
            for t in tasks:
                web.forget()
                desk.began = t0 = time.perf_counter()
                r = desk.agent.run(f"打开 {web.url}{t[2]}，然后{t[1]}")
                spent, answer = time.perf_counter() - t0, r.told or r.message
                rows.append({"task": t[0], "seconds": round(spent, 1), "calls": len(r.log), **judge(t, answer, web.opened), "answer": answer[-300:], "problem": "" if r.status in ("done", "unsure") else r.status})
                print("ok  " if rows[-1]["right"] else "MISS", rows[-1], flush=True)
                if desk.ctl.safety.state is not SafetyState.RUNNING:
                    print("ended: you took over, or it was stopped")
                    break
            for w in desk.ctl.query({"action": "list_windows", "parameters": {}}).data.get("windows", []):
                if desk.ctl.safety.state is SafetyState.RUNNING and w["hwnd"] in desk.ctl.safety.owned_windows:
                    desk.ctl.close_window(w["hwnd"])
        finally:
            desk.close()
    if a.out:
        a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"this program: {sum(r['right'] for r in rows)}/{len(tasks)}, together {sum(r['seconds'] for r in rows):.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
