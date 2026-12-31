"""What the home window and the ball do: holds the model, the running session and the voice together.

Slow work (starting a model, opening a session) runs in one other thread; every result comes back through a queue and
is shown by the main thread, so the window never hangs.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import tkinter as tk
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from ui.ball import Ball
from ui.confirm_dialog import ConfirmDialog
from ui.home import Home
from ui.logic import ConfirmRequest
from ui.voice_bar import VoiceBar

from agent.memory import Memory

from . import settings as store
from .check import try_out
from .errors import ErrorLog
from . import engines
from .advice import says
from .models import GB, ModelFile, card_memory, find_models, layers_that_fit, look_at, looking, memory_in_use, vision_for
from .server import ModelServer
from .session import CannotStart, Session
from .speaker import Speaker

WORDS = {"voice": "用说的", "type": "用打字的", "plan": "只看计划"}
STATE = {"off": "麦克风关着。点小球或“开麦克风”就可以说话，也可以打字", "listening": "在听，请说话", "thinking": "正在理解指令",
         "acting": "正在操作电脑，请先别碰鼠标键盘。动一下就会停", "paused": "停在一半。点“继续”接着做，或直接说新的指令",
         "gone": "操作电脑的程序自己退出了，请重新选一种方式", "speaking": "正在读结果，点一下小球就不读了"}
HOW = """换模型只要三步：
1. 下载 .gguf 模型文件，“指南”里有 Hugging Face 的地址。要能看图的话，还要同一个模型的视觉文件，文件名里一般有 mmproj。
2. 点“打开模型文件夹”，把文件放进去（{folder}）。
3. 点“刷新”，再点那个模型后面的“使用”。视觉文件和显卡层数会自动配好。换完建议点一次“试一试这个模型”。"""


FAILED = ("卡在", "没有", "超过", "出错")          # how the results begin that tell of a failure


class Desk:
    def __init__(self, root: tk.Tk, *, file: Path = store.FILE, server: ModelServer | None = None, make_session=Session,
                 speaker: Speaker | None = None, card: int | None = None, diary: Path = store.ROOT / "logs" / "voice_diary.jsonl",
                 memory_file: Path = store.ROOT / "config" / "memory.json"):
        self.root, self._file, self._make_session, self._diary = root, file, make_session, diary
        self.errors = ErrorLog(diary.parent)
        self._began = 0.0
        self._command, self._step = "", ""            # what is being done, and which part of it
        self.settings = store.load(file)
        self.server = server or ModelServer(store.ROOT / "logs" / "model_server.log")
        self.speaker = speaker or Speaker()
        self.card = card_memory() if card is None else card
        self.engine: engines.Engine | None = None           # the program the model runs with, once somebody looked
        self.memory = Memory(memory_file, self.settings.remember)
        self._card_used = 0                  # by other programs, when somebody looked last while no model of ours was running
        self.files: list[ModelFile] = []
        self.session: Session | None = None
        self.mode = ""
        self.ball: Ball | None = None
        self.strip: VoiceBar | None = None
        self._silent = False                 # the voice was switched off: results are only written until it is on again
        self._news: queue.SimpleQueue = queue.SimpleQueue()
        self._worker = ThreadPoolExecutor(1, "home-worker")
        self._busy = ""                      # what the other thread is doing, for the user
        self._asks = False
        self._last, self._told = "", ""
        self._shown_model = None
        self._closing = False
        self.reminders: list[tuple[datetime, str]] = []
        self.home = Home(root, self)
        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=self._watch_server, daemon=True, name="model-watch").start()
        self.refresh_models(then=lambda: self.settings.start_model and self.server.state == "off" and self.start_model())
        self.home.write("hint", "选上面一种方式开始。第一次用，可以先点“只看计划”试试。")
        self._tick()

    # ------------------------------------------------------------ the main thread's clock
    def _tick(self) -> None:
        if self._closing:
            return
        while not self._news.empty():
            self._news.get()()
        for due in [r for r in self.reminders if r[0] <= datetime.now()]:
            self.reminders.remove(due)
            self._ring(due[1])
        self._show_state()
        if self.strip:
            self.strip.window.attributes("-topmost", True)
        self.root.after(60, self._tick)

    def _later(self, fn) -> None:
        """From any thread: have the main thread do it."""
        self._news.put(fn)

    def _slow(self, what: str, fn, after) -> None:
        """fn in the other thread, then after(its result) in the main thread."""
        self._busy = what

        def work():
            try:
                result = fn()
            except CannotStart as e:
                self.errors.write(what, str(e))
                result = e
            except Exception as e:  # noqa: BLE001 - shown to the user, the window stays usable
                self.errors.write(what, traceback.format_exc())
                result = CannotStart(f"出错了：{type(e).__name__}")

            def done():
                self._busy = ""
                after(result)
            self._later(done)
        self._worker.submit(work)

    def _watch_server(self) -> None:
        while not self._closing:
            self.server.look()
            used = memory_in_use() if self.card else 0
            self._later(lambda u=used: self._show_card(u))
            time.sleep(2)

    def _show_state(self) -> None:
        s = self.session
        state = s.state() if s else "off"
        mic = bool(s and s.talk.listening)
        speaking = self.speaker.speaking
        text = self._busy or ("先在上面选一种方式" if not s else STATE["speaking" if speaking and state in ("off", "listening") else state])
        if s and self.mode == "plan" and state == "off":
            text = "只看计划：不会操作电脑。可以打字，也可以开麦克风说"
        self.home.show_state(self.mode, text, mic=mic, can_mic=bool(s and not s.voice_problem), busy=state in ("thinking", "acting"),
                             go_on=state == "paused" and s is not None and s.talk.can_go_on, ball=self.ball is not None)
        if self.ball:
            self.ball.show(state, mic, self._asks or bool(s and s.talk.asking), bool(s and s.talk.stopped), s.talk.level if mic else 0.0)
        now = (self.server.state, self.server.message, self.using)
        if now != self._shown_model:
            self._shown_model = now
            name = self.server.message if self.server.state == "foreign" else self.using.title if self.using else "没有模型"
            self.home.show_model(self.server.state, name, self.server.message)

    # ------------------------------------------------------------ the model
    @property
    def using(self) -> ModelFile | None:
        """The chosen model; without a choice the biggest one there is."""
        usable = [f for f in self.files if f.usable]
        chosen = next((f for f in usable if str(f.path) == self.settings.model), None)
        return chosen or max(usable, key=lambda f: f.size, default=None)

    def _parts(self, model: ModelFile) -> tuple[ModelFile | None, int, bool]:
        """Vision file, layers on the graphics card, and whether the number was chosen by hand."""
        eyes = vision_for(model, self.files, self.settings.vision.get(model.path.name, ""))
        own = self.settings.layers.get(model.path.name)
        return eyes, layers_that_fit(model, eyes, self.card, self._card_used) if own is None else own, own is not None

    def _engine(self) -> engines.Engine:
        """The model program that works with this graphics card. Asks the programs, which takes about half a second each: not in the main thread."""
        self.engine = engines.choose(Path(self.settings.server_folder), engines.best_card())
        return self.engine

    def _show_card(self, used: int) -> None:
        """used: what all programs together occupy on the card at this moment, our own model too."""
        card, e = engines.best_card(), self.engine
        if self._closing or card is None or e is None:
            return
        known = bool(self.card and used)
        self.home.show_card(name=card.name, memory=f"{self.card / GB:.1f} GB" if self.card else "", part=round(100 * min(1.0, used / self.card)) if known else 0,
                            words=f"已用 {used / GB:.1f} GB，还剩 {max(0, self.card - used) / GB:.1f} GB" if known else "没有自己的显存" if not self.card else "",
                            program=(f"模型程序：{engines.NAMES[e.kind]} 版" if e.sees else "现有的模型程序用不了这张显卡，会非常慢") if e.exe.is_file() else "还没有模型程序，看看“指南”",
                            advice=says(self.card, self.using.path.name if self.using else ""))

    def _runs_on(self) -> str:
        """The card and the program, for the user."""
        card, e = engines.best_card(), self.engine
        if e is None or not e.exe.is_file():
            return ""
        memory = f"，显存 {self.card / GB:.1f} GB，其他程序占 {self._card_used / GB:.1f} GB" if card and self.card else ""
        return f"\n显卡：{card.name if card else '没有认出来'}{memory}\n模型程序：{engines.NAMES[e.kind]} 版，{e.exe.parent}" + ("" if e.sees else "。用不了你的显卡，会非常慢")

    def refresh_models(self, then=lambda: None) -> None:
        folders, chosen = self.settings.model_folders(), self.settings.model

        def find():
            self._engine()
            if self.card and self.server.state in ("off", "failed"):
                self._card_used = memory_in_use()
            files = find_models(folders)
            if chosen and Path(chosen).is_file() and all(str(f.path) != chosen for f in files):
                files.append(look_at(Path(chosen)))
                files += [f for f in find_models([Path(chosen).parent]) if f.vision and all(f.path != g.path for g in files)]
            self._later(lambda: (self._found(files), then()))
        threading.Thread(target=find, daemon=True, name="find-models").start()

    def _found(self, files: list[ModelFile]) -> None:
        self.files = files
        self._show_models()

    def _show_models(self) -> None:
        now, rows = self.using, []
        for f in sorted((f for f in self.files if not f.vision), key=lambda f: -f.size):
            eyes = vision_for(f, self.files, self.settings.vision.get(f.path.name, ""))
            detail = f"{f.path.name}   {f.size / GB:.1f} GB   " + (f.problem or ("能看图" if eyes else "不能看图：没有找到配套的 mmproj 文件"))
            rows.append({"title": f.title, "detail": detail, "path": str(f.path), "using": f == now, "usable": f.usable})
        using = None
        if now:
            eyes, layers, by_hand = self._parts(now)
            most = now.blocks + 1
            hint = f"共 {most} 层，" + (f"自动算出放 {'全部' if layers >= most else layers}" if not by_hand else "这是你填的；清空再点应用就改回自动")
            using = {"title": now.title, "detail": f"{now.path}\n视觉文件：{eyes.path if eyes else '没有，不能看图'}", "runs_on": self._runs_on(),
                     "layers": str(min(layers, most)), "layers_hint": hint}
        self.home.show_models(rows, using, HOW.format(folder=self.settings.models_folder))

    def open_models_folder(self) -> None:
        folder = self.settings.models_folder
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(folder)
        except OSError:
            self.home.try_line.configure(text=f"打不开文件夹 {folder}")

    def model_on_off(self) -> None:
        if self.server.state in ("ready", "starting"):
            if self._working():
                self.home.write("bad", "正在做事，请先停下它，再关模型")
                return
            self._leave()
            self.server.stop()
        else:
            self.start_model()

    def sleep(self) -> None:
        """One press for everything that needs memory: the task, the voice, she herself on the desktop, and the large model."""
        if self._busy and self.server.state != "starting":
            self.home.write("hint", "请稍等，还在准备")
            return
        mine = self.server.state in ("ready", "starting")
        if self.session:
            self.session.talk.forget_last()
        self.voice_off()
        if self._working():
            self.session.talk.stop()
        self._leave()
        if mine:
            self.server.stop()
            self.home.write("hint", "澪汐休息了：语言模型和语音都已关闭，内存和显存还给电脑了。写一句话，或点“叫醒澪汐”，她就回来")
        elif self.server.state == "foreign":
            self.home.write("hint", "语音已经关闭。语言模型是在别的窗口里启动的，要在那边关")

    def start_model(self, then=lambda: None) -> None:
        """then() runs once a model answers."""
        if self.server.look() in ("ready", "foreign"):
            then()
            return
        if self._busy:
            return
        model = self.using
        if model is None:
            self.home.write("bad", "还没有找到模型文件，请到“模型”页看看怎么放")
            return
        self._card_used = memory_in_use() if self.card else 0
        eyes, layers, _ = self._parts(model)

        def go() -> bool:
            e = self._engine()
            slow = engines.why_not(e, engines.best_card())
            if slow:
                self._later(lambda: self.home.write("bad", slow))
            return self.server.start(e.exe, model, eyes, layers, **({"device": e.device} if e.device else {}))

        def after(result) -> None:
            if result is True:
                self.home.write("hint", f"模型准备好了：{model.title}")
                then()
            elif self.server.state == "failed":
                self.errors.write("启动模型", f"{model.path.name}，{layers} 层：{self.server.message}（详细信息在 model_server.log）")
                self.home.write("bad", f"模型没有启动：{self.server.message}")
        self._slow(f"正在启动模型 {model.title}，约需十几秒到一分钟", go, after)

    def _restart(self) -> None:
        """After another model or another number of layers was chosen: only if a model is running."""
        self._show_models()
        self._shown_model = None
        if self.server.state in ("ready", "starting"):
            mode = self.mode
            self._leave()
            self.server.stop()
            self.start_model(then=lambda: mode and self.choose(mode))
        elif self.server.state == "foreign":
            self.home.try_line.configure(text="已经记住。现在的模型是在别的窗口里启动的，请先在那边关掉它，再点“启动模型”")

    def use_file(self, path: str) -> None:
        if self._working() or self._busy:
            self.home.try_line.configure(text="正在忙，请等它做完再换模型")
            return
        f = look_at(Path(path))
        if f.vision:
            self.home.try_line.configure(text="这是视觉文件，不是模型。请选同名但不带 mmproj 的那个文件")
            return
        if f.problem:
            self.home.try_line.configure(text=f"用不了：{f.problem}")
            return
        self.settings.model = str(Path(path))
        self._save()
        self.home.try_line.configure(text="")
        self.refresh_models(then=self._restart)

    def set_layers(self, text: str) -> None:
        model = self.using
        if model is None or self._working() or self._busy:
            return
        text = text.strip()
        if text and not (text.isdigit() and int(text) <= 999):
            self.home.try_line.configure(text="显卡层数要填一个整数，留空就是自动")
            return
        self.settings.layers.pop(model.path.name, None)
        if text:
            self.settings.layers[model.path.name] = int(text)
        self._save()
        self.root.focus_set()
        self._restart()

    def try_model(self) -> None:
        if self._working() or self._busy:
            self.home.try_line.configure(text="正在忙，请等一下再试")
            return

        def go() -> None:
            from model_client import LocalModelClient

            def work():
                with LocalModelClient() as client:
                    how = looking(None if self.server.state == "foreign" else self.using)
                    sees = bool(client.health().vision)
                    return try_out(client, how, sees, lambda text: self._later(lambda: self.home.try_line.configure(text=text)))

            def after(result) -> None:
                self.home.try_line.configure(text=str(result) if isinstance(result, CannotStart) else result.summary())
            self._slow("正在试这个模型，约半分钟到一分钟", work, after)
        self.home.try_line.configure(text="正在启动模型…" if self.server.state not in ("ready", "foreign") else "")
        self.start_model(then=go)

    # ------------------------------------------------------------ the session
    def _working(self) -> bool:
        return bool(self.session and self.session.talk.busy)

    def choose(self, mode: str) -> None:
        if self._busy:
            self.home.write("hint", "请稍等，还在准备")
            return
        if self._working():
            self.home.write("bad", "正在做事，请先停下它")
            return
        if self.session and (self.mode == "plan") == (mode == "plan") and self.session.state() != "gone":
            self._arrive(mode)
            return
        self._leave()
        self.start_model(then=lambda: self._open(mode))

    def _open(self, mode: str) -> None:
        settings, look = replace(self.settings), looking(None if self.server.state == "foreign" else self.using)

        def work():
            return self._make_session(settings, live=mode != "plan", looking=look, show=lambda k, t: self._later(lambda: self._heard(k, t)),
                                      confirm=self._confirm, memory=self.memory, remind=self.remind, saying=self.speaker.saying, hush=self.speaker.hush)

        def after(result) -> None:
            if isinstance(result, CannotStart):
                self.home.write("bad", str(result))
                return
            self.session = result
            for problem in (result.voice_problem, result.key_problem):
                if problem:
                    self.home.write("bad", problem)
            self._arrive(mode)
        self._slow("正在准备，约两秒", work, after)

    def _arrive(self, mode: str) -> None:
        self.mode = mode
        self.home.write("hint", {"voice": "已打开小球：点一下开始说话，再点一下结束。它做事时请别碰鼠标键盘。",
                                 "type": "可以打字了。它做事时请别碰鼠标键盘。",
                                 "plan": "只看计划：无论说什么、写什么，都不会操作电脑。"}[mode])
        if mode == "voice" and not self.session.voice_problem:
            self._show_ball()                # the home page stays as it is: the user closes or shrinks it when they like
        else:
            self.home.entry.focus_set()

    def _leave(self) -> None:
        """End the session; the model stays."""
        s, self.session, self.mode = self.session, None, ""
        self.speaker.hush()
        for thing in (self.ball, self.strip):
            if thing:
                thing.close()
        self.ball = self.strip = None
        if s:
            self._worker.submit(s.close)

    def _heard(self, kind: str, text: str) -> None:
        """Something the conversation reports."""
        if kind == "crash":
            self.errors.write(f"做“{self._command}”时程序出错", text)
            return
        if kind == "doing":
            if not self._command:
                self._command, self._step, self._began = text, "", time.monotonic()
            else:
                self._step = text
        elif kind == "result":
            if text.startswith(FAILED):
                self.errors.write(f"没做成“{self._command}”", text[:300])
            self._command = self._step = ""
        self._note(kind, text)
        if kind == "passed":
            return
        if self.strip and kind not in ("told", "again"):
            self.strip.show(kind, text)
        if kind in ("doing", "mic"):
            self.speaker.hush()              # from now on stop words must be heard
        if kind == "mic":
            self._silent = text != "on"
        if kind == "said":
            self.home.write("you", f"你：{text}")
            self._told = ""
        elif kind == "told":
            self._told = text
        elif kind == "result":
            self.home.write("result", text)
            self._last = self._told or text
            if self.settings.speak and not self._silent:
                self._read(self._last)
        elif kind == "again":
            self._read(self._last or "还没有结果可以读")
        elif kind == "question":
            self.home.write("hint", "（请直接回答，或说新的指令）")
        elif kind in ("waiting", "halted", "ask"):
            self.home.write("hint", {"halted": f"已停下（{text}）"}.get(kind, text))

    def _note(self, kind: str, text: str) -> None:
        """A diary of what was heard and how it ended, for finding out why something went wrong. Stays in logs/; results
        are left out, they may contain text from the screen; only why something failed is kept."""
        if kind in ("hearing", "told", "again"):
            return
        s = self.session
        line = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "text": (text[:90] if text.startswith(FAILED) else text[:4]) if kind == "result" else text[:200],
                "level": round(s.talk.loudest, 3) if s and s.talk.listening else None}
        try:
            self._diary.parent.mkdir(parents=True, exist_ok=True)
            with open(self._diary, "a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _read(self, text: str) -> None:
        self.speaker.say(text, self.settings.speak_rate)
        if self.speaker.problem:
            self.home.write("bad", self.speaker.problem)

    def read_again(self) -> None:
        if self.speaker.speaking:
            self.speaker.hush()
        elif self._working():
            self.home.write("hint", "正在做事，做完再读")
        else:
            self._read(self._last or "还没有结果可以读")

    def _confirm(self, what: str, window: str, why: str) -> bool:
        """Called in the task's thread; the question is shown by the main thread."""
        answer: queue.SimpleQueue = queue.SimpleQueue()

        def ask() -> None:
            self._asks = True
            if self.strip:
                self.strip.show("ask", f"请用鼠标确认：{what}")

            def decided(result) -> None:
                self._asks = False
                answer.put(bool(result.approved))
            ConfirmDialog(ConfirmRequest(what, window or "（没有标题）", why), master=self.root, on_result=decided)
        self._later(ask)
        try:
            return answer.get(timeout=40)
        except queue.Empty:
            return False

    # ------------------------------------------------------------ buttons
    def typed(self, text: str) -> bool:
        if not self.session:
            return False
        self.speaker.hush()
        self.session.talk.submit(text)
        return True

    def mic(self) -> None:
        if self.speaker.speaking:
            self.speaker.hush()
            return
        if not self.session or self.session.voice_problem:
            return
        try:
            self.session.talk.toggle()
        except Exception as e:  # noqa: BLE001 - the microphone was unplugged or is in use
            self.home.write("bad", f"麦克风打不开（{type(e).__name__}）")

    def voice_off(self) -> None:
        """One press for all of it: she stops reading aloud, no longer listens, and the recognition models leave the memory.
        What she is doing goes on."""
        self.speaker.hush()
        if self.session and self.session.talk.listening:
            self.session.talk.toggle()

    def pause_or_go_on(self) -> None:
        if self.session:
            self.session.talk.go_on() if self.session.talk.can_go_on else self.session.talk.pause()

    def stop(self) -> None:
        if self.session:
            self.session.talk.stop()

    def _ball_pressed(self, what: str) -> None:
        if what == "mic":
            self.mic()
        elif what == "home":
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        elif self.session and what == "pause":
            self.session.talk.pause()
        elif self.session and what == "go_on":
            self.session.talk.go_on()
        elif what == "paused" and self.strip:
            self.strip.show("waiting", "已经停下。要接着做，再点一下 ▶")

    def _show_ball(self) -> None:
        if self.ball is None:
            self.ball = Ball(self.root, store.BALLS[self.settings.ball], list(self.settings.ball_at), self._ball_pressed, self._ball_moved)
        if self.settings.strip and self.strip is None:
            self.strip = VoiceBar(master=self.root)          # her words come and go with her

    def ball_on_off(self) -> None:
        if self.ball:
            self.voice_off()                 # nobody should be listened to by someone who is no longer to be seen
            if self.strip:
                self.strip.close()
            self.ball.close()
            self.ball = self.strip = None
        elif self.session:
            self._show_ball()

    def _ball_moved(self, at: list[int]) -> None:
        self.settings.ball_at = at
        self._save()

    # ------------------------------------------------------------ reminders
    def remind(self, at: datetime, text: str) -> None:
        """From the task's thread. Kept in memory only: they end with this program."""
        self._later(lambda: self.reminders.append((at, text)))

    def _ring(self, text: str) -> None:
        self.home.write("hint", f"提醒：{text}")
        if self.strip:
            self.strip.show("waiting", f"提醒：{text}")
        self._read(f"提醒你：{text}")                    # also if results are not read aloud: that is what it is for
        self.home.ring(text)

    # ------------------------------------------------------------ memory
    def show_memory(self) -> None:
        self.home.show_memory(self.memory.lines())

    def forget(self, table: str, name: str) -> None:
        self.memory.forget(table, name)
        self.show_memory()

    def forget_all(self) -> None:
        self.memory.forget_all()
        self.show_memory()

    # ------------------------------------------------------------ settings
    def _save(self) -> bool:
        try:
            store.save(self.settings, self._file)
            return True
        except OSError:
            self.home.say_setting("设置没有保存成功，config 文件夹写不进去", False)
            return False

    def change(self, name: str, value) -> None:
        if name == "talk_key":
            value = store.clean_key(value) or value
        old = getattr(self.settings, name)
        setattr(self.settings, name, value)
        problem = self.settings.problems().get(name)
        if problem:
            setattr(self.settings, name, old)
            self.home.say_setting(problem, False)
            return
        if not self._save():
            return
        self.home.show_setting(name, value)
        words = "已保存"
        if name == "ball" and self.ball:
            self.ball.close()
            self.ball = None
            self._show_ball()
        elif name == "speak" and value:
            self._silent = False
        elif name == "strip" and self.ball:
            if value and self.strip is None:
                self.strip = VoiceBar(master=self.root)
            elif not value and self.strip:
                self.strip.close()
                self.strip = None
        elif name in ("talk_key", "notes_folder", "engine") and self.session:
            words = "已保存，重新选一次使用方式后生效"
            if not self._working() and not self._busy:
                self._leave()
        elif name == "remember":
            self.memory.on = value
        elif name == "server_folder":
            words = "已保存，下次启动模型时生效"
            self.refresh_models()
        self.home.say_setting(words, True)

    def close(self) -> None:
        """Ends everything: task, microphone, model."""
        self._closing = True
        self.root.withdraw()
        self.speaker.close()
        s, self.session = self.session, None
        if s:
            s.talk.stop() if s.talk.busy else None
        for thing in (self.ball, self.strip):
            if thing:
                thing.close()
        self.ball = self.strip = None
        self.server.stop()                   # first: a session waiting for the model is free to end then
        if s:
            s.close()
        self._worker.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()
