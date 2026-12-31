"""What the home window and the ball do, without a window: pretended model server, session, voice and widgets."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

import app.main as main
from app.models import ModelFile
from app.settings import Settings, load, save


class Widget:
    """Takes everything, remembers what was written."""

    def __init__(self, *a, **k):
        self.lines, self.closed, self.models, self.text = [], False, None, ""
        self.try_line = self.entry = self.window = self

    def configure(self, text="", **k): self.text = text
    def write(self, kind, text): self.lines.append((kind, text))
    def say_setting(self, text, good): self.lines.append(("setting" if good else "bad", text))
    def show_model(self, *a): self.models = a
    def show_state(self, *a, **k): self.state = (a, k)
    def close(self): self.closed = True
    def __getattr__(self, name): return lambda *a, **k: None


class Root(Widget):
    def after(self, ms, fn): self.tick = fn


class Server:
    def __init__(self): self.state, self.message, self.started, self.programs = "off", "", [], []
    def look(self): return self.state

    def start(self, exe, model, eyes, layers, device=""):
        self.programs.append((exe, device))
        self.started.append((model.title, eyes and eyes.title, layers))
        self.state = "ready"
        return True

    def stop(self): self.state = "off"


class Voice:
    def __init__(self): self.read, self.speaking, self.problem = [], False, ""
    def say(self, text, rate): self.read.append(text)
    def hush(self): self.speaking = False
    def saying(self, at): return ""
    def close(self): pass


class Session:
    made = []

    def __init__(self, settings, *, live, **k):
        self.live, self.k, self.voice_problem, self.key_problem, self.closed = live, k, "", "", False
        self.said = []
        self.talk = SimpleNamespace(busy=False, listening=False, can_go_on=False, stopped=False, asking=False, level=0.0, loudest=0.1, submit=self.said.append,
                                    toggle=lambda: self.said.append("mic"), pause=lambda: self.said.append("pause"),
                                    go_on=lambda: self.said.append("go on"), stop=lambda: self.said.append("stop"))
        Session.made.append(self)

    def state(self): return "acting" if self.talk.busy else "off"
    def close(self): self.closed = True


FILES = [ModelFile(main.Path("small.gguf"), "Small", "llm", 5, 4, 8), ModelFile(main.Path("big.gguf"), "Big", "llm", 9, 4, 6),
         ModelFile(main.Path("eyes.gguf"), "Eyes", "clip", 1, 1, 6, True)]


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for name in ("Home", "Ball", "VoiceBar"):
        monkeypatch.setattr(main, name, Widget)
    monkeypatch.setattr(main, "find_models", lambda folders: list(FILES))
    monkeypatch.setattr(main, "look_at", lambda p: next(f for f in FILES if f.path == p))
    Session.made = []
    file = tmp_path / "local.json"
    save(Settings(start_model=False, server_folder=str(tmp_path / "rocm")), file)          # never the programs of this computer
    d = main.Desk(Root(), file=file, server=Server(), make_session=Session, speaker=Voice(), card=0, diary=tmp_path / "logs" / "d.jsonl", memory_file=tmp_path / "memory.json")

    def until(check):
        end = time.monotonic() + 3
        while not check():
            assert time.monotonic() < end, "timed out"
            d.root.tick()
            time.sleep(0.002)
    d.until = until
    until(lambda: d.files)
    yield d
    if not d._closing:
        d.close()


def test_the_biggest_model_is_used_until_another_is_chosen(desk):
    desk.until(lambda: desk.home.models and desk.home.models[1] == "Big")
    desk.use_file("small.gguf")
    desk.until(lambda: desk.using.title == "Small")
    assert load(desk._file).model == "small.gguf" and desk.server.started == []       # nothing runs: only remembered
    desk.use_file("eyes.gguf")
    assert "视觉文件" in desk.home.text and desk.using.title == "Small"


def test_choosing_a_way_starts_the_model_then_the_session(desk):
    desk.choose("voice")
    desk.until(lambda: desk.session)
    assert desk.server.started == [("Big", "Eyes", main.layers_that_fit(FILES[1], None, 0))]
    assert desk.mode == "voice" and desk.session.live and desk.ball and desk.strip
    first = desk.session
    desk.choose("type")
    assert desk.session is first and desk.mode == "type"                               # both really work: the same session
    desk.choose("plan")
    desk.until(lambda: desk.session and desk.session is not first)
    desk.until(lambda: first.closed)
    assert desk.session.live is False and desk.ball is None and len(desk.server.started) == 1


def test_the_program_that_fits_the_card_is_started(desk, monkeypatch):
    engines, card = main.engines, main.engines.Card("NVIDIA GeForce RTX 4090", "nvidia", 24 << 30)
    monkeypatch.setattr(engines, "best_card", lambda: card)
    exe = main.Path(desk.settings.server_folder) / "cuda" / "llama-server.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setattr(engines, "choose", lambda folder, c: engines.Engine(exe, "cuda", "CUDA0"))
    desk.choose("type")
    desk.until(lambda: desk.session)
    assert desk.server.programs == [(exe, "CUDA0")]
    assert "RTX 4090" in desk._runs_on() and "CUDA" in desk._runs_on() and "显存" not in desk._runs_on()          # how much is not known
    desk.server.stop()
    desk.card = card.memory
    monkeypatch.setattr(main, "memory_in_use", lambda: 3 << 30)
    desk._card_used = 0
    desk.refresh_models()
    desk.until(lambda: desk._card_used)
    assert "显存 24.0 GB，其他程序占 3.0 GB" in desk._runs_on()
    desk.server.state, desk._card_used = "ready", 1 << 30
    done = []
    desk.refresh_models(then=lambda: done.append(1))
    desk.until(lambda: done)
    assert desk._card_used == 1 << 30          # our own model does not count as another program
    desk.server.stop()
    monkeypatch.setattr(engines, "choose", lambda folder, c: engines.Engine(exe, "rocm", sees=False))
    desk.start_model()
    desk.until(lambda: len(desk.server.programs) == 2 and not desk._busy)
    assert desk.server.programs[1] == (exe, "") and "会非常慢" in desk._runs_on()


def test_the_card_and_what_is_used_of_it_are_shown(desk, monkeypatch):
    engines, shown = main.engines, []
    monkeypatch.setattr(desk.home, "show_card", lambda **k: shown.append(k))
    monkeypatch.setattr(engines, "best_card", lambda: None)
    desk._show_card(0)
    assert not shown                                       # no card was recognised: no line about it
    monkeypatch.setattr(engines, "best_card", lambda: engines.Card("AMD Radeon RX 7900 XT", "amd", 20 << 30))
    exe = main.Path(desk.settings.server_folder) / "llama-server.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"")
    desk.card, desk.engine = 20 << 30, engines.Engine(exe, "rocm")
    desk._show_card(15 << 30)
    assert shown[-1] == {"name": "AMD Radeon RX 7900 XT", "memory": "20.0 GB", "part": 75, "words": "已用 15.0 GB，还剩 5.0 GB", "program": "模型程序：ROCm 版", "advice": main.says(20 << 30, desk.using.path.name if desk.using else "")}
    desk._show_card(0)
    assert shown[-1]["words"] == "" and shown[-1]["memory"] == "20.0 GB"           # how much is used is not known
    desk.card = 0
    desk._show_card(0)
    assert shown[-1]["memory"] == "" and "没有自己的显存" in shown[-1]["words"]


def test_changing_the_model_restarts_it_and_comes_back(desk):
    desk.choose("type")
    desk.until(lambda: desk.session)
    old = desk.session
    desk.use_file("small.gguf")
    desk.until(lambda: desk.session and desk.session is not old)
    assert [t for t, _, _ in desk.server.started] == ["Big", "Small"] and desk.mode == "type"
    desk.session.talk.busy = True
    desk.use_file("big.gguf")
    assert desk.using.title == "Small" and "正在忙" in desk.home.text
    desk.model_on_off()
    assert desk.server.state == "ready" and "先停下" in desk.home.lines[-1][1]


def test_layers_by_hand_and_back_to_automatic(desk):
    desk.set_layers("3")
    assert desk.settings.layers == {"big.gguf": 3} and desk._parts(desk.using)[1:] == (3, True)
    desk.set_layers("many")
    assert desk.settings.layers == {"big.gguf": 3}
    desk.set_layers("")
    assert desk.settings.layers == {} and desk._parts(desk.using)[2] is False


def test_buttons_and_typing_reach_the_conversation(desk):
    assert not desk.typed("打开浏览器")
    desk.choose("type")
    desk.until(lambda: desk.session)
    desk.typed("打开浏览器")
    desk._ball_pressed("mic")
    desk._ball_pressed("pause")
    desk._ball_pressed("go_on")
    desk._ball_pressed("paused")
    desk.stop()
    desk.session.talk.can_go_on = True
    desk.pause_or_go_on()
    assert desk.session.said == ["打开浏览器", "mic", "pause", "go on", "stop", "go on"]
    desk.speaker.speaking = True
    desk.mic()                                                                         # first the voice, then the microphone
    assert not desk.speaker.speaking and desk.session.said.count("mic") == 1


def test_results_are_read_only_if_wanted_and_the_answer_itself_first(desk):
    desk._heard("result", "完成：已打开浏览器")
    assert desk.speaker.read == []
    desk._heard("again", "")
    desk.change("speak", True)
    desk._heard("said", "几点")
    desk._heard("told", "三点")
    desk._heard("result", "完成：已抄下时间；三点")
    desk._heard("said", "我操，可以")                                                    # no command: her reply is read as well
    desk._heard("told", "好用就好")
    desk._heard("result", "好用就好")
    assert desk.speaker.read == ["完成：已打开浏览器", "三点", "好用就好"]
    desk.speaker.speaking = True
    desk._heard("doing", "理解指令")
    assert not desk.speaker.speaking                                                   # "stop" must be heard from now on


def test_bad_settings_are_not_kept(desk):
    desk.change("talk_key", "ctrl+alt+shift+s")
    assert desk.home.lines[-1][0] == "bad" and load(desk._file).talk_key == "ctrl+alt+shift+v"
    desk.change("talk_key", "Shift+Ctrl+M")
    assert load(desk._file).talk_key == "ctrl+shift+m"


def test_a_session_that_cannot_start_is_explained(desk):
    def broken(*a, **k):
        raise main.CannotStart("急停快捷键被占用")
    desk._make_session = broken
    desk.choose("type")
    desk.until(lambda: ("bad", "急停快捷键被占用") in desk.home.lines)
    assert desk.session is None and desk.mode == ""


def test_a_confirmation_without_an_answer_is_a_no(desk, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "ConfirmDialog", lambda request, master, on_result: seen.append((request.action, on_result)))
    import threading
    got = []
    t = threading.Thread(target=lambda: got.append(desk._confirm("关闭浏览器", "网页", "会丢失内容")))
    t.start()
    desk.until(lambda: seen)
    assert desk._asks and seen[0][0] == "关闭浏览器"
    seen[0][1](SimpleNamespace(approved=False))
    t.join(3)
    assert got == [False] and not desk._asks


def test_closing_ends_everything(desk):
    desk.choose("voice")
    desk.until(lambda: desk.session)
    s, ball = desk.session, desk.ball
    desk.close()
    assert s.closed and ball.closed and desk.server.state == "off"


def test_the_diary_keeps_what_was_heard_but_no_results(desk):
    desk._heard("said", "网页上写了什么")
    desk._heard("told", "秘密内容")
    desk._heard("result", "完成：秘密内容")
    text = desk._diary.read_text(encoding="utf-8")
    assert "网页上写了什么" in text and "秘密" not in text and "完成" in text


def test_a_reminder_rings_when_it_is_time(desk):
    from datetime import datetime, timedelta
    desk.remind(datetime.now() + timedelta(hours=1), "以后")
    desk.remind(datetime.now() - timedelta(seconds=1), "关火")
    desk.until(lambda: desk.speaker.read == ["提醒你：关火"])
    assert ("hint", "提醒：关火") in desk.home.lines and [t for _, t in desk.reminders] == ["以后"]
