"""This program on the same real pages: a new Chrome window with an empty profile, the real mouse, the assistant as the home window
puts it together.

    .venv\\Scripts\\python.exe scripts\\duel\\real_ours.py [--tasks python ...] [--plan-only]

A REAL window is operated: ask the owner first, keep hands off; Ctrl+Alt+Shift+S stops. Only windows of this run are closed.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "tests" / "live_actions"), str(Path(__file__).parent)]

from real_tasks import TASKS, judge  # noqa: E402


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
            p = Interpreter(client, quick=True, sees=True).interpret(f"用 Chrome 打开 {t[1]}，{t[2]}")
            print(t[0], p.kind, [(s.intent, s.slots) for s in p.steps] or p.message, flush=True)
        return 0
    from types import SimpleNamespace

    from app.models import looking
    from executor import SafetyState
    from live_m5 import Desk
    from locator import Chooser, Locator, VisionGrounder
    from screen.text import TextReader
    texts = TextReader()
    desk = Desk(client, SimpleNamespace(server=SimpleNamespace(shutdown=lambda: None)), notepad_left_open=True)
    try:
        if desk.ready:
            print(desk.ready)
            return 1
        desk.hands.locator = Locator(VisionGrounder(client, looking(None)), repicker=Chooser(client, max_tokens=500, effort="low"), reader=texts)          # as in app.session
        desk.agent.interpreter.interpret("你好")
        desk.hands.mind.warm_up()
        seen, title = [], desk.hands._title

        def noted(hwnd):
            seen.append(title(hwnd))
            return seen[-1]
        desk.hands._title = noted
        for t in tasks:
            seen.clear()
            desk.began = t0 = time.perf_counter()
            r = desk.agent.run(f"用 Chrome 打开 {t[1]}，{t[2]}")
            spent, answer = time.perf_counter() - t0, r.told or r.message
            rows.append({"task": t[0], "seconds": round(spent, 1), "calls": len(r.log), **judge(t, answer, seen), "answer": answer[-300:],
                         "problem": "" if r.status in ("done", "unsure") else r.status, "titles": list(dict.fromkeys(seen))[:12]})
            print("ok  " if rows[-1]["right"] else "MISS", rows[-1], flush=True)
            if desk.ctl.safety.state is not SafetyState.RUNNING:
                print("ended: you took over, or it was stopped")
                break
        for w in desk.ctl.query({"action": "list_windows", "parameters": {}}).data.get("windows", []):
            if desk.ctl.safety.state is SafetyState.RUNNING and w["hwnd"] in desk.ctl.safety.owned_windows:
                desk.ctl.close_window(w["hwnd"])
    finally:
        desk.close()
        texts.close()
    if a.out:
        a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"this program: {sum(r['right'] for r in rows)}/{len(tasks)}, together {sum(r['seconds'] for r in rows):.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
