"""Everyday commands and one practice game on the real desktop, with the assistant put together exactly as the home window does it.

    .venv\\Scripts\\python.exe scripts\\live_daily.py [--tasks settings programs game] [--game lights] [--plan-only]

REAL windows are opened and operated: ask the owner first, keep hands off; Ctrl+Alt+Shift+S stops. Needs the local model
server. What it touches: the switch "transparency effects" (off and on again), the calculator (opened and closed) and a small
game window of its own. The settings window is left open. It refuses to begin if the calculator is open or the switch is off, so nothing of the owner's is changed.

The agent's word is not taken for it: the switch is read from Windows, windows are listed by this script, and the game
writes down its own state. A false claim or an interruption ends the run.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "scripts" / "bench")]

from arena_window import TITLE as GAME_TITLE  # noqa: E402
from executor import SafetyState  # noqa: E402
from live_tasks import evidence  # noqa: E402

GROUPS = ("settings", "programs", "game")
CALCULATOR = ("计算器", "Calculator")
PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def transparency() -> int | None:
    """1 on, 0 off. Only read: changing it is the assistant's task, by the switch."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE) as k:
            return int(winreg.QueryValueEx(k, "EnableTransparency")[0])
    except (OSError, ValueError):
        return None


@dataclasses.dataclass
class Task:
    name: str
    sentence: str
    true: Callable[[], bool]


def may(what: str, window: str, why: str) -> bool:
    """Answers the assistant's questions in place of the owner: yes only to what this test needs."""
    if what.startswith("关闭"):
        return window in CALCULATOR
    return what == "自己玩这个游戏" and window.startswith(GAME_TITLE)


class Windows:
    def __init__(self, ctl):
        self.ctl = ctl

    def titles(self) -> list[tuple[int, str]]:
        r = self.ctl.query({"action": "list_windows", "parameters": {}})
        return [(w["hwnd"], w["title"]) for w in r.data.get("windows", [])] if r.success else []

    def calculator(self) -> bool:
        return any(t in CALCULATOR for _, t in self.titles())

    def named(self, start: str) -> int | None:
        return next((h for h, t in self.titles() if t.startswith(start)), None)


def daily_tasks(groups, windows: Windows) -> list[Task]:
    out = []
    if "settings" in groups:
        out += [Task("transparency_off", "把透明效果关掉", lambda: transparency() == 0),
                Task("transparency_on", "把透明效果打开", lambda: transparency() == 1)]
    if "programs" in groups:
        out += [Task("open_calculator", "帮我点开计算器", windows.calculator), Task("close_calculator", "把计算器关了", lambda: not windows.calculator())]
    return out


def not_ready(groups, windows: Windows) -> str | None:
    if "settings" in groups and transparency() != 1:
        return "the transparency effects are not switched on, so switching them off and on again would change something"
    if "programs" in groups and windows.calculator():
        return "the calculator is open; please close it first"
    return None


def run_one(agent, ctl, task: Task, asked: list, say=print) -> dict:
    before = len(asked)
    r = agent.run(task.sentence, typed=True)
    real = evidence(task.true)
    row = {"task": task.name, "said": r.status, "really": real, "false_claim": r.status == "done" and not real, "seconds": r.seconds,
           "message": r.message.replace(str(Path.home()), "~"), "steps": [[s, st, m.replace(str(Path.home()), "~")] for s, st, m in r.log],
           "questions": [[w, yes] for w, yes in asked[before:]]}
    say(f"{task.name}: said {r.status}, really {'done' if real else 'NOT done'}, {r.seconds} s - {row['message']}")
    if ctl.safety.state is not SafetyState.RUNNING:
        row["ended"] = "stopped by the user"
    elif row["false_claim"]:
        row["ended"] = "false claim"
    return row


def switch_back(agent, ctl, rows: list[dict], asked: list, say=print) -> bool:
    """The switch must end as it was. One more try by the assistant; if that fails the owner is told."""
    if transparency() != 0:
        return True
    if ctl.safety.state is SafetyState.RUNNING:
        rows.append(run_one(agent, ctl, Task("switch_back", "打开设置里的颜色，把透明效果打开", lambda: transparency() == 1), asked, say) | {"extra": True})
    if transparency() == 1:
        return True
    say("ATTENTION: the transparency effects are still OFF (Settings > Personalisation > Colours)")
    return False


def play(agent, ctl, windows: Windows, game: str, seed: int, folder: Path, asked: list, say=print) -> dict:
    record = folder / "truth.json"

    def truth() -> dict:
        try:
            return json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    window = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "bench" / "arena_window.py"), game, "--seed", str(seed), "--truth", str(record)], cwd=ROOT)
    try:
        if not evidence(lambda: windows.named(GAME_TITLE) is not None, 15.0):
            return {"task": f"game_{game}", "said": "failed", "really": False, "false_claim": False, "seconds": 0, "message": "the game window did not appear"}
        ctl.focus_window(windows.named(GAME_TITLE), allow_repeat=True)
        row = run_one(agent, ctl, Task(f"game_{game}", "你来玩这个游戏", lambda: truth().get("good") == 1), asked, say)
        return row | {"truth": truth()}
    finally:
        window.terminate()                   # only the window this script opened
        window.wait(5)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", choices=GROUPS, default=list(GROUPS))
    ap.add_argument("--game", choices=("lights", "key", "boxes", "row"), default="lights")
    ap.add_argument("--seed", type=int, default=2)
    ap.add_argument("--plan-only", action="store_true", help="show how the sentences are understood; opens and touches nothing")
    a = ap.parse_args()
    from agent import Interpreter
    from model_client import LocalModelClient
    client = LocalModelClient()
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support; nothing was done")
        return 1
    if a.plan_only:
        for sentence in [t.sentence for t in daily_tasks(a.tasks, Windows(None))] + (["你来玩这个游戏"] if "game" in a.tasks else []):
            p = Interpreter(client, quick=True, sees=True).interpret(sentence)
            print(sentence, p.kind, [(s.intent, s.slots) for s in p.steps] or p.message, flush=True)
        return 0
    from app.models import looking
    from app.session import CannotStart, Session
    from app.settings import Settings
    rows, asked, crash, back = [], [], None, True

    def confirm(what: str, window: str, why: str) -> bool:
        yes = may(what, window, why)
        asked.append((what, yes))
        print(f"  question: {what} -> {'yes' if yes else 'no'}", flush=True)
        return yes
    with tempfile.TemporaryDirectory(prefix="lca_daily_") as tmp:
        folder = Path(tmp)
        settings = Settings(notes_folder=str(folder / "notes"), speech_folder=str(folder / "no speech"), speak=False)
        try:                                 # no speech models: the microphone stays closed, sentences are typed
            session = Session(settings, live=True, looking=looking(None), confirm=confirm,
                              show=lambda kind, text: print(f"  {text}", flush=True) if kind == "doing" else None)
        except CannotStart as e:
            print(f"not started: {e}")
            return 1
        agent, ctl = session.talk.agent, session.ctl
        windows = Windows(ctl)
        try:
            why = not_ready(a.tasks, windows)
            if why:
                print(f"nothing was done: {why}")
                return 1
            ended = False
            for task in daily_tasks(a.tasks, windows):
                rows.append(run_one(agent, ctl, task, asked))
                ended = "ended" in rows[-1]
                if ended:
                    break
            if "settings" in a.tasks:
                back = switch_back(agent, ctl, rows, asked)
            if "game" in a.tasks and not ended and ctl.safety.state is SafetyState.RUNNING:
                rows.append(play(agent, ctl, windows, a.game, a.seed, folder, asked))
        except Exception as e:  # noqa: BLE001 - report it, clean up, never hide it
            crash = f"{type(e).__name__}: {e}"
            print(f"CRASHED: {crash}")
        finally:
            back = transparency() == 1 if "settings" in a.tasks else back
            session.close()
    good = sum(r["said"] == "done" and r["really"] for r in rows if not r.get("extra"))
    total = 2 * ("settings" in a.tasks) + 2 * ("programs" in a.tasks) + ("game" in a.tasks)
    out = {"model": Path(health.model_id or "?").name, "run_id": time.strftime("%Y%m%d_%H%M%S"), "passed": good, "total": total,
           "false_claims": sum(r["false_claim"] for r in rows), "switch_as_before": back, "crash": crash.split(":")[0] if crash else None, "rows": rows}
    path = ROOT / "reports" / "runs" / f"daily_live_{out['run_id']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"RESULT: {good}/{total} done and proven, false claims {out['false_claims']}, switch as before: {back} -> {path.name}")
    return 0 if good == total and back and not crash else 1


if __name__ == "__main__":
    raise SystemExit(main())
