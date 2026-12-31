"""app.main.Desk with its windows in another process."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

import app.main as main
from app import settings as store
from app.own_voice import Engine, Voices, model_files
from app.server import ModelServer
from app.speaker import Speaker
from speech import models as ears

from . import PROTOCOL, ready, views
from .views import placed
from .wire import Wire

LONGEST_COMMAND = 2000
CHANGEABLE = ("start_model", "strip", "ball", "speak", "speak_rate", "voice", "remember", "engine", "talk_key", "notes_folder", "server_folder")


class Server(ModelServer):
    """The model server has no .exe at the end of its name outside Windows."""

    def start(self, exe: Path, *a: Any, **more: Any) -> bool:
        return super().start(ready.server_file(str(exe.parent), sys.platform == "win32"), *a, **more)


class NoServer(ModelServer):
    """For trying the program out: starts nothing and asks nothing."""

    def look(self) -> str:
        return self.state

    def start(self, *a: Any, **more: Any) -> bool:
        self.state, self.message = "failed", "试运行时不启动模型"
        return False


class RemoteDesk(main.Desk):
    def __init__(self, wire: Wire, *, can_act: bool, data: Path, voice: Engine | None = None, **more: Any):
        self.wire, self.can_act, self._held, self._guide = wire, can_act, "", False
        self._ears: list[ears.EarModel] = []
        self._voice_on = False               # the microphone is on, as the session last reported
        self._new_ears = False               # chosen, but the running session still listens with the old one
        self._ears_line = ""                 # what came of the last wish to change the speech model
        # Desk builds its windows from these names, which is also where its tests put theirs.
        main.Home, main.Ball, main.VoiceBar, main.ConfirmDialog = views.Home, views.Ball, views.VoiceBar, views.ConfirmDialog
        root = views.Root(wire)
        file = data / "config" / "local.json"
        settings = store.load(file)
        wire.send("hello", protocol=PROTOCOL, platform=sys.platform, can_act=can_act, data=str(data),
                  settings={n: getattr(settings, n) for n in CHANGEABLE if hasattr(settings, n)},
                  choices={"engine": list(main.store.ENGINES), "ball": list(store.BALLS), "speak_rate": ["慢", "正常", "快"], "voice": list(store.VOICES)})
        self.voice = voice or Engine(lambda: model_files(self.settings.speech_folder), data / "logs" / "voice_engine.log")
        speaker = Speaker(lambda: Voices(self.voice, lambda: self.settings.voice))
        super().__init__(root, file=file, diary=data / "logs" / "voice_diary.jsonl", memory_file=data / "config" / "memory.json",
                         **{"server": Server(data / "logs" / "model_server.log"), "speaker": speaker, **more})
        self._ready_voice()
        self._orders: dict[str, tuple[Callable[..., Any], tuple[type, ...]]] = {
            "choose": (self.choose, (str,)), "typed": (self.typed, (str,)), "mic": (self.mic, ()), "voice_off": (self.voice_off, ()), "pause": (self.pause_or_go_on, ()),
            "stop": (self.stop, ()), "read_again": (self.read_again, ()), "ball": (self.ball_on_off, ()),
            "ball_pressed": (self._press_ball, (str,)), "ball_moved": (self._move_ball, (int, int)),
            "model": (self.model_on_off, ()), "sleep": (self.sleep, ()), "refresh_models": (self.refresh_models, ()), "use_file": (self.use_file, (str,)),
            "set_layers": (self.set_layers, (str,)), "try_model": (self.try_model, ()), "models_folder": (self.open_models_folder, ()),
            "use_speech": (self.use_speech, (str,)), "speech_folder": (self.open_speech_folder, ()), "logs_folder": (self.open_logs_folder, ()),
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
        if self._new_ears and not self._busy and not self._working():
            self._new_ears = False
            self._leave()                    # the session loads its speech models when it is made
        super().choose(mode)

    def typed(self, text: str) -> bool:
        """What is written is done, without choosing anything first. Where nothing can be done, the plan is shown."""
        text = text[:LONGEST_COMMAND]
        if self.session or self._busy or not text.strip():
            return super().typed(text)
        self._held = text
        self.choose("type" if self.can_act else "plan")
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

    def open_logs_folder(self) -> None:
        folder = self.errors.file.parent
        folder.mkdir(parents=True, exist_ok=True)
        self.wire.send("open_folder", path=str(folder))

    def _change(self, name: str, value: Any) -> None:
        if name in CHANGEABLE and type(value) is type(getattr(self.settings, name, None)):
            choices = {"ball": store.BALLS, "engine": main.store.ENGINES, "speak_rate": ("慢", "正常", "快"), "voice": store.VOICES}.get(name)
            if choices is None or value in choices:
                self.change(name, value)
                if name == "speak" and not value:
                    self.speaker.hush()          # switched off in the middle of a sentence
                if name in ("speak", "voice"):
                    self._ready_voice()
                self.show_guide()

    def _ready_voice(self) -> None:
        """Her own voice (3.4 GB) is kept in memory only while the voice is switched on. To read a typed answer it comes for a while."""
        if self.can_act:
            self.voice.want(self._voice_on and self.settings.speak and self.settings.voice == store.VOICES[0])

    def _heard(self, kind: str, text: str) -> None:
        super()._heard(kind, text)
        if kind == "mic" and self._voice_on != (text == "on"):
            self._voice_on = text == "on"
            self._ready_voice()
            if not self._voice_on:
                self.home.write("hint", "语音已关闭：听和念的模型都退出了")

    def voice_off(self) -> None:
        super().voice_off()
        self.voice.want(False)               # also if it only came to read one thing

    def close(self) -> None:
        self.voice.want(False)
        super().close()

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
        self._ears = ears.find(Path(self.settings.speech_folder)) if self.can_act else []
        if self.voice.state == "off":
            self._ready_voice()                  # its model may have come just now
        self.show_speech()
        self.show_guide()

    def show_speech(self) -> None:
        """The models that listen. They run beside the big one, on the processor, as long as the voice is switched on."""
        if not self.can_act:
            return
        now, s = ears.in_use(self._ears, self.settings.speech_model), self.session
        state = "正在听" if s and s.talk.listening else "没有载入，不占内存。打开语音时才载入"
        rows = [{"title": m.title, "detail": f"{m.size / 1e6:.0f} MB   " + (m.problem or m.path.name), "path": m.path.name, "using": m == now, "usable": m.usable}
                for m in self._ears if m.kind == "hear"]
        stop = next((m for m in self._ears if m.kind == "stop" and m.usable), None)
        using = {"title": now.title, "detail": f"{state}。在处理器上运行，不占显存",
                 "stop": f"停止词模型：{stop.size / 1e6:.0f} MB，专门听“停止”，固定不换" if stop else "没有找到停止词模型，不能用语音"} if now else None
        self.home.show_speech(rows, using, self.settings.speech_folder, self._ears_line)

    def use_speech(self, name: str) -> None:
        """name: a folder in the speech folder. It is loaded once on trial before the present one is given up."""
        model = next((m for m in self._ears if m.kind == "hear" and m.path.name == name), None)
        if model is None or not model.usable:
            return
        self._ears_line = f"正在试着载入 {model.title}…"
        self.show_speech()

        def attempt():
            good = ears.works(model.path)
            self._later(lambda: self._speech_tried(model, good))
        threading.Thread(target=attempt, daemon=True, name="try-speech").start()

    def _speech_tried(self, model: ears.EarModel, good: bool) -> None:
        self._ears_line = f"{model.title} 载入失败，还是用原来的"
        if good:
            self.settings.speech_model = model.path.name
            self._save()
            self._new_ears, waits = self.session is not None, self._working() or bool(self._busy)
            self._ears_line = f"已换成 {model.title}" + ("。等它做完，再选一次用法就生效" if self._new_ears and waits else "")
            if self._new_ears and not waits:
                self.choose(self.mode)
        self.show_speech()

    def open_speech_folder(self) -> None:
        folder = Path(self.settings.speech_folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self._ears_line = f"打不开文件夹 {folder}"
            self.show_speech()
            return
        self.wire.send("open_folder", path=str(folder))

    def show_guide(self) -> None:
        self.wire.tell("guide", steps=ready.steps(self.settings, self.files, self.using, windows=sys.platform == "win32" and self.can_act,
                                                  answering=self.server.state == "foreign", engine=self.engine))

    def _show_state(self) -> None:
        super()._show_state()
        self.show_speech()
        self.wire.tell("face", look=self._look(), busy=bool(self._busy))
        self.wire.tell("loading", part=round(getattr(self.server, "progress", 0.0) * 50) / 50)
        working = self._working()
        # What is slow in the background is also something the user waits for: the session that opens, the model that is tried
        self.wire.tell("doing", text=(self._step or self._command) if working else placed(self._busy) if self.server.state != "starting" else "",
                       seconds=int(time.monotonic() - self._began) if working and self._command else 0)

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
