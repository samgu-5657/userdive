"""Give the agent a command in text. Without a command it asks for one after the other.

    .venv\\Scripts\\python.exe scripts\\agent.py "打开记事本，写上明天开会，保存"          # shows the plan only
    .venv\\Scripts\\python.exe scripts\\agent.py --live "打开记事本，写上明天开会，保存"   # really does it

Needs the local model server (scripts/start_muse_server.ps1). While a task runs, keep your hands off mouse and
keyboard: touching them stops the task. Ctrl+Alt+Shift+S stops at once. Risky actions ask first, default is no.
Exit code: 0 only if every step was done and verified.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent import Agent, Approver, Hands, Interpreter, Reader, TaskResult  # noqa: E402
from executor import SafetyState  # noqa: E402
from executor.separate import SeparateExecutor  # noqa: E402
from locator import Chooser, Locator, VisionGrounder, VisionOptions  # noqa: E402
from model_client import LocalModelClient  # noqa: E402

FOLDER = Path.home() / "Documents" / "LCA"
MUSE = VisionOptions(style="point", effort="low", answer_tokens=500, check_name=True)


def ask_user(what: str, window: str, why: str) -> bool:
    from ui.confirm_dialog import ConfirmDialog
    from ui.logic import ConfirmRequest
    return ConfirmDialog(ConfirmRequest(what, window or "（没有标题）", why)).show().approved


def ready(ctl) -> bool:
    """Typing the next command is not a takeover to be protected from; a stop or pause key needs a clear yes."""
    s = ctl.safety
    if s.state is SafetyState.RUNNING:
        return True
    if not (s.state is SafetyState.TAKEOVER and (s.reason or "").startswith("physical")):
        if input("你按过停止或暂停键。输入“继续”再往下做：").strip() != "继续":
            return False
    s.reset() if s.state is SafetyState.STOPPED else s.resume()
    return True


def conversation(ctl, agent, live: bool) -> int:
    if live:
        if ctl.start_hotkeys().errors:
            print("急停快捷键不可用，没有启动")
            return 1
        ctl.enable_live()
    print("输入要做的事，按回车。它做事时请别碰鼠标键盘。直接按回车退出。" if live else "只显示计划，不会操作电脑。直接按回车退出。")
    question = None
    while True:
        try:
            text = input("\n你想做什么？ ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if not text:
            return 0
        if question:
            text, question = f"{question}（补充：{text}）", None
        if not live:
            plan = agent.understand(text)
            print(plan.message if isinstance(plan, TaskResult) or plan.kind != "steps" else "计划：" + "，然后".join(s.describe() for s in plan.steps))
            continue
        time.sleep(0.3)                      # let go of the Enter key
        if not ready(ctl):
            continue
        r = agent.run(text)
        question = text if r.status == "ask" else None
        print(f"结果（{r.seconds} 秒）：{r.message}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("command", nargs="?")
    ap.add_argument("--live", action="store_true", help="really operate the desktop")
    a = ap.parse_args()
    client = LocalModelClient()
    interpreter = Interpreter(client, quick=True)
    approver = Approver(ask_user)
    ctl = SeparateExecutor.start(confirm=approver)           # stops and takeovers work even if this program hangs
    try:
        hands = Hands(ctl, Locator(VisionGrounder(client, MUSE), repicker=Chooser(client, max_tokens=500, effort="low")),
                      approver, FOLDER, reader=Reader(client), spare=Path.home() / "Desktop" / "LCA")
        agent = Agent(ctl, interpreter, hands, on_status=lambda step, state: print(f"[{state}] {step}", flush=True))
        if a.command is None:
            return conversation(ctl, agent, a.live)
        if not a.live:
            plan = agent.understand(a.command)
            if isinstance(plan, TaskResult):
                print(plan.message)
                return 1
            print(plan.message or "计划：")
            for i, s in enumerate(plan.steps, 1):
                print(f"  {i}. {s.describe()}")
            print("只显示计划，没有执行。加 --live 才会真的操作。")
            return 0
        if ctl.start_hotkeys().errors:
            print("急停快捷键不可用，没有执行")
            return 1
        ctl.enable_live()
        r = agent.run(a.command)
        print(f"结果（{r.seconds} 秒）：{r.message}")
        return 0 if r.status == "done" else 1
    finally:
        ctl.close()


if __name__ == "__main__":
    raise SystemExit(main())
