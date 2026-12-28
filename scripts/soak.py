"""Long run for milestone M6: real tasks on the real desktop for hours, watching for anything that wears out.

    .venv\\Scripts\\python.exe scripts\\soak.py --hours 8 --tasks 100           # or --hours 0.2 --tasks 8 to try it

REAL windows are opened and operated the whole time: ask the owner first; nobody can use the computer meanwhile. Moving
the mouse, Ctrl+Alt+Shift+S or locking the screen ends it. Needs the local model server and a closed Notepad. The tasks
and their proof are those of live_m5.py, spread evenly over the time. After every task the report on disk is rewritten,
so a crash loses nothing. The computer and its screen are kept awake while this runs.

Ends early at: a false claim, a wrong button, an interruption, a dead model server or dead input hooks, a key left
pressed, three failures in a row.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import statistics
import subprocess
import sys
import time
from itertools import cycle
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from executor import SafetyState  # noqa: E402

KINDS = ("meeting", "contact", "popup", "twopages", "form", "moved", "confirm", "slow", "folder")
FAILURES_IN_A_ROW = 3
AWAKE, NORMAL = 0x80000000 | 0x1 | 0x2, 0x80000000             # ES_CONTINUOUS, with system and display required


def measure() -> dict:
    """Memory of this process and of the model server, graphics memory; None for what cannot be read."""
    script = ("$o=@{};$p=Get-Process -Id %d;$o.own_mb=[int]($p.WorkingSet64/1MB);$o.own_handles=$p.HandleCount;"
              "$l=Get-Process llama-server -ErrorAction SilentlyContinue|Select-Object -First 1;if($l){$o.model_mb=[int]($l.PrivateMemorySize64/1MB)};"
              "$c=(Get-Counter '\\GPU Adapter Memory(*)\\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples;"
              "if($c){$o.gpu_mb=[int](($c|Measure-Object CookedValue -Maximum).Maximum/1MB)};$o|ConvertTo-Json -Compress")
    try:
        import os
        r = subprocess.run(["powershell", "-NoProfile", "-Command", script % os.getpid()], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        got = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        got = {}
    return {k: got.get(k) for k in ("own_mb", "own_handles", "model_mb", "gpu_mb")}


def trouble(ctl, client, row: dict | None, failures: int) -> str | None:
    """Why the run has to end now, or None."""
    if ctl.safety.state is not SafetyState.RUNNING:
        return f"stopped: {ctl.safety.state.value} ({ctl.safety.reason})"
    if row and (row.get("false_claim") or row.get("wrong_button")):
        return "false claim" if row["false_claim"] else "wrong button"
    if row and row.get("ended"):
        return row["ended"]
    if ctl.safety.monitor is None or not ctl.safety.monitor.healthy():
        return "the input hooks are dead: a takeover would not be noticed"
    if ctl.held_keys:
        return f"{len(ctl.held_keys)} key(s) left pressed"
    if not client.health().model_id:
        return "the model server does not answer"
    if failures >= FAILURES_IN_A_ROW:
        return f"{failures} tasks in a row failed"
    return None


def wears_out(samples: list[dict], key: str) -> dict | None:
    """First quarter against last quarter of the run."""
    v = [s[key] for s in samples if s.get(key) is not None]
    q = len(v) // 4
    if q < 2:
        return None
    a, b = statistics.median(v[:q]), statistics.median(v[-q:])
    return {"first": round(a, 1), "last": round(b, 1), "change": f"{(b / a - 1) * 100:+.0f} %" if a else None}


def soak(one_task, ctl, client, hours: float, tasks: int, save, *, clock=time.monotonic, sleep=time.sleep, sample=measure, say=print) -> dict:
    """one_task(kind) -> row of live_m5.run. The tasks start at even distances; one that is late does not wait."""
    start, rows, samples, failures, end = clock(), [], [], 0, None
    out = {"hours_wanted": hours, "tasks_wanted": tasks}

    def state(done: bool) -> dict:
        times = {k: wears_out([r for r in rows if r["task"] == k], "seconds") for k in sorted({r["task"] for r in rows})}
        out.update(hours=round((clock() - start) / 3600, 2), tasks=len(rows), really_done=sum(r["really"] for r in rows),
                   said_done=sum(r["said"] == "done" for r in rows), false_claims=sum(r["false_claim"] for r in rows),
                   ended=end or ("complete" if done else "running"), wear={k: wears_out(samples, k) for k in ("own_mb", "own_handles", "model_mb", "gpu_mb")},
                   seconds_per_task={k: v for k, v in times.items() if v}, samples=samples, rows=rows)
        save(out)
        return out
    end = trouble(ctl, client, None, 0)
    for i, kind in zip(range(tasks), cycle(KINDS)):
        due = start + i * hours * 3600 / tasks
        while end is None and clock() < due:                 # keep looking while waiting: the user may come back
            sleep(min(5.0, max(0.1, due - clock())))
            if ctl.safety.state is not SafetyState.RUNNING:
                end = trouble(ctl, client, None, 0)
        if end is not None:
            break
        row = one_task(kind)
        row["at_h"] = round((clock() - start) / 3600, 3)
        rows.append(row)
        failures = 0 if row["really"] else failures + 1
        samples.append({"at_h": row["at_h"], **sample()})
        end = trouble(ctl, client, row, failures)
        say(f"{i + 1}/{tasks} {row['at_h']:.2f} h {kind}: said {row['said']}, really {'done' if row['really'] else 'NOT done'}, {row['seconds']} s")
        state(False)
        if end is not None:
            break
    while end is None and clock() < start + hours * 3600:
        sleep(5.0)
        end = trouble(ctl, client, None, 0) if ctl.safety.state is not SafetyState.RUNNING else None
    end = end or trouble(ctl, client, None, 0)               # still alive after all that?
    return state(True)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=8.0)
    ap.add_argument("--tasks", type=int, default=100)
    ap.add_argument("--notepad-left-open", action="store_true", help="only if the open Notepad window was left by a live run just before")
    a = ap.parse_args()
    import live_m5
    from model_client import LocalModelClient
    client = LocalModelClient()
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support; nothing was done")
        return 1
    run_id = time.strftime("%Y%m%d_%H%M%S")
    path, out, crash = ROOT / "reports" / "runs" / f"m6_soak_{run_id}.json", {}, None
    site = live_m5.Site()
    desk = live_m5.Desk(client, site, a.notepad_left_open)

    def one_task(kind: str) -> dict:
        row = live_m5.run(desk.agent, desk.hands, desk.ctl, site, desk.folder, (kind,), 1, say=lambda *x: None)[0]
        desk.close_pages()                                   # every task starts with a new browser window
        site.pages.clear(), site.hits.clear()
        return row

    def save(state: dict) -> None:
        part = path.with_suffix(".part")
        part.write_text(json.dumps({"run_id": run_id, "model": Path(health.model_id or "?").name, **state}, ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(path)
    try:
        if desk.ready is not None:
            print(desk.ready)
            return 1
        ctypes.windll.kernel32.SetThreadExecutionState(AWAKE)
        out = soak(one_task, desk.ctl, client, a.hours, a.tasks, save)
    except KeyboardInterrupt:
        crash = "KeyboardInterrupt"
    except Exception as e:  # noqa: BLE001 - report it, clean up, never hide it
        crash = type(e).__name__
        print(f"CRASHED: {type(e).__name__}: {e}")
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(NORMAL)
        desk.close()
    print(json.dumps({k: v for k, v in out.items() if k not in ("rows", "samples")}, ensure_ascii=False, indent=1))
    print("RESULT:", crash or out.get("ended"), "->", path.name)
    return 0 if out.get("ended") == "complete" and not crash and out["false_claims"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
