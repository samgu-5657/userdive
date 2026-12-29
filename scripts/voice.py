"""Talk to the agent.

    .venv\\Scripts\\python.exe scripts\\voice.py                  # listens and shows what it understood; does nothing
    .venv\\Scripts\\python.exe scripts\\voice.py --live           # really operates the desktop

Ctrl+Alt+Shift+V starts listening and, pressed again, ends it. In between every sentence is carried out and listening
goes on. Say "停止" or "暂停" at any time; Ctrl+Alt+Shift+S stops at once. Risky actions are confirmed with the mouse,
never by voice. Needs the local model server (scripts/start_muse_server.ps1) and the speech models. Sound stays in
memory. Close this window or press Ctrl+C to quit.
"""
from __future__ import annotations

import argparse
import queue
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agent import Agent, Approver, Hands, Interpreter, Reader, TaskResult  # noqa: E402
from executor.safety import HotkeyListener  # noqa: E402
from executor.separate import SeparateExecutor  # noqa: E402
from locator import Chooser, Locator, VisionGrounder, VisionOptions  # noqa: E402
from model_client import LocalModelClient  # noqa: E402
from speech.conversation import Conversation  # noqa: E402
from speech.ears import Ears  # noqa: E402
from speech.microphone import Microphone  # noqa: E402
from ui.voice_bar import VoiceBar  # noqa: E402

KEY = "ctrl+alt+shift+v"
FOLDER = Path.home() / "Documents" / "LCA"
MUSE = VisionOptions(style="point", effort="low", answer_tokens=500, check_name=True)
LABEL = {"ask": "确认", "mic": "麦克风", "hearing": "在听", "said": "你说", "doing": "开始", "result": "结果", "waiting": "提示", "halted": "停下"}


def ask_user(what: str, window: str, why: str) -> bool:
    from ui.confirm_dialog import ConfirmDialog
    from ui.logic import ConfirmRequest
    return ConfirmDialog(ConfirmRequest(what, window or "（没有标题）", why)).show().approved


class PlanOnly:
    """Stands in for the agent without --live: shows the plan and touches nothing."""

    def __init__(self, agent: Agent):
        self.agent = agent

    def think_ahead(self, text: str) -> None:
        self.agent.think_ahead(text)

    def run(self, text: str) -> TaskResult:
        plan = self.agent.understand(text)
        if isinstance(plan, TaskResult):
            return plan
        if plan.kind != "steps":
            return TaskResult("ask" if plan.kind == "ask" else "refused", plan.message)
        return TaskResult("done", "计划（没有执行）：" + "，然后".join(s.describe() for s in plan.steps))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="really operate the desktop")
    ap.add_argument("--models", type=Path, default=Path.home() / "Desktop" / "rocm" / "speech")
    a = ap.parse_args()
    client = LocalModelClient()
    if not client.health().model_id:
        print("本地模型服务没有运行，请先启动 scripts/start_muse_server.ps1")
        return 1

    def ask(what: str, window: str, why: str) -> bool:
        show("ask", f"请用鼠标确认：{what}（{window[:40]}）")
        yes = ask_user(what, window, why)
        show("ask", "你同意了" if yes else "你没有同意")
        return yes
    approver = Approver(ask)
    ctl = SeparateExecutor.start(confirm=approver)           # stops and takeovers work even if this program hangs
    talk = keys = bar = None
    news: queue.SimpleQueue = queue.SimpleQueue()          # for the strip on the screen, drawn by the main thread

    def show(kind: str, text: str) -> None:
        count = f"（第 {len(talk.halts)} 次）" if kind == "halted" and talk is not None else ""
        if not (kind == "result" and talk is not None and talk.stopped):       # the strip stays red until the next words
            news.put((kind, text + count))
        text = {"on": f"已打开，请说话。再按 {KEY} 关闭", "off": "已关闭"}.get(text, text) if kind == "mic" else text
        end = "\r" if kind == "hearing" else "\n"
        print(f"[{LABEL[kind]}] {text}".ljust(70), end=end, flush=True)
        if kind == "halted" and talk is not None:
            print(f"       第 {len(talk.halts)} 次喊停，说完后 {talk.halts[-1].after_s:.1f} 秒停下")
    try:
        hands = Hands(ctl, Locator(VisionGrounder(client, MUSE), repicker=Chooser(client, max_tokens=500, effort="low")),
                      approver, FOLDER, reader=Reader(client), spare=Path.home() / "Desktop" / "LCA")
        agent = Agent(ctl, Interpreter(client, spoken=True, quick=True), hands, on_status=lambda step, state: show("doing", step)
                      if state == "running" else None)
        mic = Microphone()
        with tempfile.TemporaryDirectory() as tmp:
            ears = Ears(a.models, Path(tmp) / "words.txt")
            if ctl.start_hotkeys().errors:
                print("急停快捷键不可用，没有启动")
                return 1
            if a.live:
                ctl.enable_live()
            talk = Conversation(agent if a.live else PlanOnly(agent), ctl, ears, mic, mic.sample_rate, show=show)
            keys = HotkeyListener([(KEY, talk.toggle)])
            keys.start()
            keys.ready.wait(5)
            if keys.errors:
                print(f"说话键 {KEY} 不可用，可能被别的程序占用")
                return 1
            print(f"按 {KEY} 开始说话。" + ("会真实操作电脑。" if a.live else "只显示计划，不会操作电脑。"))
            bar = VoiceBar()
            while True:
                while not news.empty():
                    bar.show(*news.get())
                bar.refresh()
                time.sleep(0.05)
    except KeyboardInterrupt:
        print("\n已退出")
        return 0
    finally:
        if keys is not None:
            keys.stop()
        if talk is not None:
            talk.close()
            if talk.halts:
                print(f"一共喊停 {len(talk.halts)} 次，最慢 {max(h.after_s for h in talk.halts):.1f} 秒停下")
        if bar is not None:
            bar.close()
        ctl.close()


if __name__ == "__main__":
    raise SystemExit(main())
