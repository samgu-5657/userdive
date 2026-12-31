"""One running session: the executor in its own process, the agent, and the conversation with or without a microphone."""
from __future__ import annotations

import ctypes
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from agent import Agent, Approver, Hands, Interpreter, Mind, Reader, TaskResult
from agent.memory import Memory
from executor.safety import HotkeyListener, SafetyState
from executor.separate import ExecutorGone, SeparateExecutor
from games.anygame import AnyGame
from locator import Chooser, Locator, VisionGrounder, VisionOptions
from model_client import LocalModelClient
from screen.text import TextReader
from speech.conversation import Conversation

from .programs import installed
from .settings import DESKTOP, ENGINES, Settings
from .windows_settings import pages


class CannotStart(RuntimeError):
    """The message is for the user."""


class PlanOnly:
    """Stands in for the agent: shows the plan and touches nothing."""
    rest = None

    def __init__(self, agent: Agent):
        self.agent, self.past = agent, agent.past

    def think_ahead(self, text: str) -> None:
        self.agent.think_ahead(text)

    def run(self, text: str, typed: bool = False) -> TaskResult:
        plan = self.agent.understand(text, typed)
        if isinstance(plan, TaskResult):
            return plan
        self.agent._remember(text, plan, TaskResult("done", ""))
        if plan.kind == "say":
            return TaskResult("done", plan.message, told=plan.message)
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


class WholeWindow:
    """Reads all of a window, also what is scrolled out of sight. Only reads; every thread needs its own access to Windows."""

    def __init__(self):
        self._own = threading.local()

    def __call__(self, hwnd: int) -> list[dict]:
        if not hasattr(self._own, "uia"):
            from uia.automation import UIAClient
            self._own.uia = UIAClient()
        return self._own.uia.snapshot(self._own.uia.from_handle(hwnd), 6000, everything=True)


def own_range(ctl):
    """The practice range that comes with the program, if it does and this is Windows."""
    if sys.platform != "win32":
        return None
    from executor import win32
    from games.own_range import HOME, OwnRange
    return OwnRange(ctl, win32.client_rect_screen) if (HOME / "practice" / "range3d" / "app.py").exists() else None


class Session:
    def __init__(self, settings: Settings, *, live: bool, looking: VisionOptions, show: Callable[[str, str], None],
                 confirm: Callable[[str, str, str], bool], memory: Memory | None = None, remind: Callable | None = None, saying: Callable[[float], str] = lambda at: "", hush: Callable[[], None] = lambda: None):
        """Takes a second or two; raises CannotStart. live=False: only plans are shown, whatever is said or typed."""
        self.live, self.voice_problem, self.key_problem = live, "", ""
        self._show, self._acting = show, False
        self.talk = self._keys = self.range = None
        self._tmp = tempfile.TemporaryDirectory()
        # Two connections to the same model: what looks and searches is given up at a stop (Hands.give_up); understanding a
        # sentence is not, there the user may use the mouse as they like.
        self.client, self.eyes, self.texts = LocalModelClient(), LocalModelClient(), TextReader()
        approver = Approver(confirm)
        try:
            programs = {**installed(), **pages()}
            self.ctl = SeparateExecutor.start(confirm=approver, programs=programs)
        except (ExecutorGone, OSError) as e:
            raise CannotStart("操作电脑的程序没有启动成功") from e
        try:
            notes = Path(settings.notes_folder)
            hands = Hands(self.ctl, Locator(VisionGrounder(self.eyes, looking), repicker=Chooser(self.eyes, max_tokens=500, effort="low"), reader=self.texts),
                          approver, notes, reader=Reader(self.eyes), spare=DESKTOP / "LCA",
                          search_page=ENGINES[settings.engine])
            self.eyes.stop_when = hands.give_up
            hands.mind, hands.programs, hands.whole = Mind(self.eyes), programs, WholeWindow()
            agent = Agent(self.ctl, Interpreter(self.client, spoken=True, quick=True, sees=True), hands,
                          typed=Interpreter(self.client, quick=True, sees=True),
                          on_status=self._status)
            agent.interpreter.screen = agent.typed.screen = hands.glance
            hands.remind = remind if live else None
            hands.gamer = lambda window, book, **more: AnyGame(self.client, window, book, read=self.texts, **more)
            hands.range = self.range = own_range(self.ctl) if live else None
            hands.games = memory.file.parent / "games" if memory else None
            if memory:
                agent.memory, agent.context.ways = memory, memory.way
                agent.interpreter.vocabulary = agent.typed.vocabulary = memory.vocabulary
            ears = source = NoMicrophone()
            try:
                from speech.ears import Ears, EarsOnDemand
                from speech.microphone import Microphone
                folder, words, chosen = Path(settings.speech_folder), Path(self._tmp.name) / "words.txt", settings.speech_model
                if not Ears.there(folder, chosen):
                    raise StopIteration
                ears, source = EarsOnDemand(lambda: Ears(folder, words, chosen=chosen)), Microphone()      # loaded when the voice is switched on
            except (OSError, StopIteration):
                self.voice_problem = "没有找到语音模型，现在只能打字"
            except Exception as e:  # noqa: BLE001 - no microphone, a driver problem: typing still works
                self.voice_problem = f"麦克风用不了，现在只能打字（{type(e).__name__}）"
            if self.voice_problem:
                ears = source = NoMicrophone()
            self._warm_up(agent)
            if self.ctl.start_hotkeys().errors:
                raise CannotStart("急停快捷键 Ctrl+Alt+Shift+S 被别的程序占用，为了安全没有启动")
            if live:
                self.ctl.enable_live()
            self.talk = Conversation(agent if live else PlanOnly(agent), self.ctl, ears, source, source.sample_rate, show=show,
                                     hands_off=hands_off if live else lambda: None, saying=saying, hush=hush)
            if not self.voice_problem:
                self._keys = HotkeyListener([(settings.talk_key, self.talk.toggle)])
                self._keys.start()
                self._keys.ready.wait(5)
                if self._keys.errors:
                    self.key_problem = f"说话键 {settings.talk_key} 被别的程序占用，请用小球上的按钮，或在设置里换一个"
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _warm_up(agent: Agent) -> None:
        """Let the server read the long instructions now, so that the first sentence does not have to wait for it."""
        def read():
            try:
                agent.interpreter.interpret("你好")
                if agent.hands.mind:
                    agent.hands.mind.warm_up()
            except Exception:  # noqa: BLE001 - the first real sentence will tell what is wrong
                pass
        threading.Thread(target=read, daemon=True, name="warm-up").start()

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
        if self.range is not None:
            self.range.close()
        self.ctl.close()
        self.client.close()
        self.eyes.close()
        self.texts.close()
        self._tmp.cleanup()
