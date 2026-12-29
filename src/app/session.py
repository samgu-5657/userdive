"""One running session: the executor in its own process, the agent, and the conversation with or without a microphone."""
from __future__ import annotations

import ctypes
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

from agent import Agent, Approver, Hands, Interpreter, Reader, TaskResult
from executor.safety import HotkeyListener, SafetyState
from executor.separate import ExecutorGone, SeparateExecutor
from locator import Chooser, Locator, VisionGrounder, VisionOptions
from model_client import LocalModelClient
from speech.conversation import Conversation

from .settings import DESKTOP, Settings


class CannotStart(RuntimeError):
    """The message is for the user."""


class PlanOnly:
    """Stands in for the agent: shows the plan and touches nothing."""
    rest = None

    def __init__(self, agent: Agent):
        self.agent = agent

    def think_ahead(self, text: str) -> None:
        self.agent.think_ahead(text)

    def run(self, text: str, typed: bool = False) -> TaskResult:
        plan = self.agent.understand(text, typed)
        if isinstance(plan, TaskResult):
            return plan
        if plan.kind != "steps":
            return TaskResult("ask" if plan.kind == "ask" else "ignored" if plan.kind == "ignore" else "refused", plan.message)
        return TaskResult("done", "计划（没有执行）：" + "，然后".join(s.describe() for s in plan.steps))


class NoMicrophone:
    """Without speech models or without a microphone, typing still works."""
    sample_rate = 16000

    def start(self, callback) -> None: ...
    def stop(self) -> None: ...
    def reset(self) -> None: ...
    def feed(self, samples) -> list: return []


def hands_off(quiet_s: float = 0.6, at_most_s: float = 6.0) -> None:
    """Wait until mouse and keyboard have been left alone for a moment: the way back from a button is no takeover."""
    if sys.platform != "win32":
        return

    class Last(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]
    last, end = Last(8, 0), time.monotonic() + at_most_s
    while time.monotonic() < end:
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
        if ((ctypes.windll.kernel32.GetTickCount() - last.tick) & 0xFFFFFFFF) >= quiet_s * 1000:
            return
        time.sleep(0.05)


class Session:
    def __init__(self, settings: Settings, *, live: bool, looking: VisionOptions, show: Callable[[str, str], None],
                 confirm: Callable[[str, str, str], bool], heard_itself: Callable[[float], bool] = lambda at: False):
        """Takes a second or two; raises CannotStart. live=False: only plans are shown, whatever is said or typed."""
        self.live, self.voice_problem, self.key_problem = live, "", ""
        self._show, self._acting = show, False
        self.talk = self._keys = None
        self._tmp = tempfile.TemporaryDirectory()
        self.client = LocalModelClient()
        approver = Approver(confirm)
        try:
            self.ctl = SeparateExecutor.start(confirm=approver)
        except (ExecutorGone, OSError) as e:
            raise CannotStart("操作电脑的程序没有启动成功") from e
        try:
            notes = Path(settings.notes_folder)
            hands = Hands(self.ctl, Locator(VisionGrounder(self.client, looking), repicker=Chooser(self.client, max_tokens=500, effort="low")),
                          approver, notes, reader=Reader(self.client), spare=DESKTOP / "LCA")
            agent = Agent(self.ctl, Interpreter(self.client, spoken=True, quick=True), hands, typed=Interpreter(self.client, quick=True),
                          on_status=self._status)
            ears = source = NoMicrophone()
            try:
                from speech.ears import Ears
                from speech.microphone import Microphone
                ears, source = Ears(Path(settings.speech_folder), Path(self._tmp.name) / "words.txt"), Microphone()
            except (OSError, StopIteration):
                self.voice_problem = "没有找到语音模型，现在只能打字"
            except Exception as e:  # noqa: BLE001 - no microphone, a driver problem: typing still works
                self.voice_problem = f"麦克风用不了，现在只能打字（{type(e).__name__}）"
            if self.voice_problem:
                ears = source = NoMicrophone()
            if self.ctl.start_hotkeys().errors:
                raise CannotStart("急停快捷键 Ctrl+Alt+Shift+S 被别的程序占用，为了安全没有启动")
            if live:
                self.ctl.enable_live()
            self.talk = Conversation(agent if live else PlanOnly(agent), self.ctl, ears, source, source.sample_rate, show=show,
                                     hands_off=hands_off if live else lambda: None, heard_itself=heard_itself)
            if not self.voice_problem:
                self._keys = HotkeyListener([(settings.talk_key, self.talk.toggle)])
                self._keys.start()
                self._keys.ready.wait(5)
                if self._keys.errors:
                    self.key_problem = f"说话键 {settings.talk_key} 被别的程序占用，请用小球上的按钮，或在设置里换一个"
        except BaseException:
            self.close()
            raise

    def _status(self, step: str, state: str) -> None:
        self._acting = state == "running" and step != "理解指令"
        if state == "running":
            self._show("doing", step)

    def state(self) -> str:
        """off (microphone closed) | listening | thinking | acting | paused | gone"""
        if self.ctl.process.poll() is not None:
            return "gone"
        if self.talk.busy:
            if not self._acting:
                return "thinking"
            return "acting" if self.ctl.safety.state is SafetyState.RUNNING else "paused"
        return "paused" if self.talk.can_go_on else "listening" if self.talk.listening else "off"

    def close(self) -> None:
        if self._keys is not None:
            self._keys.stop()
        if self.talk is not None:
            self.talk.close()
        self.ctl.close()
        self.client.close()
        self._tmp.cleanup()
