"""app.main.Desk with its windows in another process."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

import app.main as main
from app import settings as store
from app.server import ModelServer

from . import PROTOCOL, ready, views
from .wire import Wire

LONGEST_COMMAND = 2000
CHANGEABLE = ("start_model", "strip", "ball", "speak", "speak_rate", "remember", "engine", "talk_key", "notes_folder", "server_folder")


class Server(ModelServer):
    """The model server has no .exe at the end of its name outside Windows."""

    def start(self, exe: Path, *a: Any) -> bool:
        return super().start(ready.server_file(str(exe.parent), sys.platform == "win32"), *a)


class NoServer(ModelServer):
    """For trying the program out: starts nothing and asks nothing."""

    def look(self) -> str:
        return self.state

    def start(self, *a: Any) -> bool:
        self.state, self.message = "failed", "试运行时不启动模型"
        return False


class RemoteDesk(main.Desk):
    def __init__(self, wire: Wire, *, can_act: bool, data: Path, **more: Any):
        self.wire, self.can_act, self._held, self._guide = wire, can_act, "", False
        # Desk builds its windows from these names, which is also where its tests put theirs.
        main.Home, main.Ball, main.VoiceBar, main.ConfirmDialog = views.Home, views.Ball, views.VoiceBar, views.ConfirmDialog
        root = views.Root(wire)
        file = data / "config" / "local.json"
        settings = store.load(file)
        wire.send("hello", protocol=PROTOCOL, platform=sys.platform, can_act=can_act, data=str(data),
                  settings={n: getattr(settings, n) for n in CHANGEABLE if hasattr(settings, n)},
                  choices={"engine": list(main.store.ENGINES), "ball": list(store.BALLS), "speak_rate": ["慢", "正常", "快"]})
        super().__init__(root, file=file, diary=data / "logs" / "voice_diary.jsonl", memory_file=data / "config" / "memory.json",
                         **{"server": Server(data / "logs" / "model_server.log"), **more})
        self._orders: dict[str, tuple[Callable[..., Any], tuple[type, ...]]] = {
            "choose": (self.choose, (str,)), "typed": (self.typed, (str,)), "mic": (self.mic, ()), "pause": (self.pause_or_go_on, ()),
            "stop": (self.stop, ()), "read_again": (self.read_again, ()), "ball": (self.ball_on_off, ()),
            "ball_pressed": (self._press_ball, (str,)), "ball_moved": (self._move_ball, (int, int)),
            "model": (self.model_on_off, ()), "refresh_models": (self.refresh_models, ()), "use_file": (self.use_file, (str,)),
            "set_layers": (self.set_layers, (str,)), "try_model": (self.try_model, ()), "models_folder": (self.open_models_folder, ()),
            "memory": (self.show_memory, ()), "forget": (self.forget, (str, str)), "forget_all": (self.forget_all, ()),
            "change": (self._change, (str, object)), "answer": (self._answer, (int, bool)), "guide": (self.show_guide, ()),
            "quit": (self.close, ())}

    # ------------------------------------------------------------ orders of the front end
    def order(self, order: dict) -> bool:
        """Only what is listed above can be asked for, and only with the right kind of words."""
        fn, kinds = self._orders.get(order["do"], (None, ()))
        args = order["args"]
        if fn is None or len(args) != len(kinds) or not all(k is object or type(a) is k for a, k in zip(args, kinds)):
            return False
        fn(*args)
        return True

    def run(self, failed: Callable[[], None]) -> None:
        import queue
        while not self.root.over:
            try:
                order = self.wire.orders.get(timeout=self.root.wait_s())
            except queue.Empty:
                order = None
            if order:
                try:
                    self.order(order)
                except Exception:  # noqa: BLE001 - the window stays usable
                    failed()
            if not self.root.over:
                self.root.run_due(failed)

    # ------------------------------------------------------------ different from the Tk window
    def choose(self, mode: str) -> None:
        if mode not in main.WORDS:
            return
        if mode != "plan" and not self.can_act:
            self.home.write("hint", "动手操作目前只支持 Windows。在这台电脑上可以聊天和看计划")
            return
        super().choose(mode)

    def typed(self, text: str) -> bool:
        """Without a way chosen, the careful one is used: it only shows the plan."""
        text = text[:LONGEST_COMMAND]
        if self.session or self._busy or not text.strip():
            return super().typed(text)
        self._held = text
        self.choose("plan")
        return True

    def _arrive(self, mode: str) -> None:
        super()._arrive(mode)
        held, self._held = self._held, ""
        if held:
            super().typed(held)

    def open_models_folder(self) -> None:
        folder = self.settings.models_folder
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.home.try_line.configure(text=f"打不开文件夹 {folder}")
            return
        self.wire.send("open_folder", path=str(folder))

    def _change(self, name: str, value: Any) -> None:
        if name in CHANGEABLE and type(value) is type(getattr(self.settings, name, None)):
            choices = {"ball": store.BALLS, "engine": main.store.ENGINES, "speak_rate": ("慢", "正常", "快")}.get(name)
            if choices is None or value in choices:
                self.change(name, value)
                self.show_guide()

    def _press_ball(self, what: str) -> None:
        if self.ball:
            self.ball.pressed(what)

    def _move_ball(self, x: int, y: int) -> None:
        if self.ball:
            self.ball.moved(x, y)

    def _answer(self, number: int, yes: bool) -> None:
        dialog = views.ConfirmDialog.open.get(number)
        if dialog:
            dialog.answer(yes)

    # ------------------------------------------------------------ shown besides
    def _found(self, files: list) -> None:
        super()._found(files)
        self.show_guide()

    def show_guide(self) -> None:
        self.wire.tell("guide", steps=ready.steps(self.settings, self.files, self.using, windows=sys.platform == "win32" and self.can_act,
                                                  answering=self.server.state == "foreign"))

    def _show_state(self) -> None:
        super()._show_state()
        self.wire.tell("face", look=self._look(), busy=bool(self._busy))

    def _look(self) -> str:
        """off | listening | thinking | acting | paused | gone | ask | halted | speaking"""
        s = self.session
        state = s.state() if s else "off"
        if self._asks or (s and s.talk.asking):
            return "ask"
        if self.speaker.speaking and state in ("off", "listening"):
            return "speaking"
        if s and s.talk.stopped and state in ("off", "listening"):
            return "halted"
        return "thinking" if self._busy and state == "off" else state


def usual_settings(file: Path, **values: Any) -> None:
    """Write the settings of a first start, if there are none yet."""
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(values), encoding="utf-8")
