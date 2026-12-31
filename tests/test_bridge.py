"""The bridge between the assistant and a front end in another process. Starts no model, opens no window, operates nothing."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Front:
    """The bridge as a real process, spoken to the way the front end does."""

    def __init__(self, data: Path, *more: str):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
               "USERPROFILE": str(data), "HOME": str(data)}         # the models of whoever runs this are none of our business
        self.p = subprocess.Popen([sys.executable, "-m", "bridge", "--try-out", "--data", str(data), *more], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", env=env)
        self.seen: list[dict] = []

    def order(self, do: str, *args) -> None:
        self.p.stdin.write(json.dumps({"do": do, "args": list(args)}) + "\n")
        self.p.stdin.flush()

    def until(self, event: str, check=lambda e: True) -> dict:
        """The process ends by itself if this waits in vain: the test then sees an empty line."""
        while True:
            line = self.p.stdout.readline()
            assert line, f"no {event}; came: {[e['event'] for e in self.seen]}; {self.p.stderr.read()[-1500:] if self.p.poll() is not None else ''}"
            e = json.loads(line)
            self.seen.append(e)
            if e["event"] == event and check(e):
                return e


@pytest.fixture
def front(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "local.json").write_text(json.dumps(
        {"server_folder": str(tmp_path / "rocm"), "speech_folder": str(tmp_path / "speech"), "start_model": False}), encoding="utf-8")
    f = Front(tmp_path)
    import threading
    late = threading.Timer(40, f.p.kill)
    late.start()
    yield f
    late.cancel()
    f.p.kill()
    f.p.wait()
    for pipe in (f.p.stdin, f.p.stdout, f.p.stderr):
        try:
            pipe.close()
        except OSError:
            pass


def test_a_front_end_is_greeted_changes_a_setting_and_leaves(front, tmp_path):
    hello = front.until("hello")
    assert hello["can_act"] is False and hello["platform"] == sys.platform and hello["settings"]["ball"] == "中"
    guide = front.until("guide")
    assert "上面" not in front.seen[1]["text"] and "只看计划" not in front.seen[1]["text"]
    assert [s["id"] for s in guide["steps"]][:3] == ["server", "model", "eyes"] and not any(s["done"] for s in guide["steps"])
    front.order("change", "ball", "大")
    assert front.until("setting")["value"] == "大"
    front.order("change", "ball", "巨大")                       # no such size
    front.order("change", "ball_at", [1, 2])                    # not for the settings page
    front.order("open_the_door")
    front.order("choose", 5)
    front.order("choose", "type")                               # would act: refused here, in words
    assert "Windows" in front.until("write", lambda e: "Windows" in e["text"])["text"]
    front.order("quit")
    assert front.p.wait(20) == 0
    kept = json.loads((tmp_path / "config" / "local.json").read_text(encoding="utf-8"))
    assert kept["ball"] == "大" and kept["ball_at"] == []


def test_it_ends_with_the_front_end(front):
    front.until("hello")
    front.p.stdin.close()
    assert front.p.wait(20) == 0


# ---------------------------------------------------------------- the parts, in this process
@pytest.fixture
def bridge():
    if sys.platform != "win32":
        from bridge.elsewhere import stand_in
        stand_in()
    import app.main as main
    from bridge import desk, elsewhere, ready, views, wire
    old = {n: getattr(main, n) for n in ("Home", "Ball", "VoiceBar", "ConfirmDialog")}
    yield SimpleNamespace(desk=desk, views=views, wire=wire, ready=ready, elsewhere=elsewhere, main=main)
    for n, v in old.items():
        setattr(main, n, v)
    views.ConfirmDialog.open.clear()


class Sink:
    def __init__(self): self.events = []
    def write(self, line): self.events.append(json.loads(line))
    def flush(self): ...
    def of(self, event): return [e for e in self.events if e["event"] == event]


class Talk:
    """In place of a session that acts."""
    made: list["Talk"] = []

    def __init__(self, settings, *, live, **k):
        self.live, self.k, self.voice_problem, self.key_problem, self.now, self.said = live, k, "", "", "off", []
        self.talk = SimpleNamespace(busy=False, listening=False, can_go_on=False, stopped=False, asking=False, level=0.5, loudest=0.1,
                                    submit=self.said.append, toggle=lambda: self.said.append("mic"), pause=lambda: self.said.append("pause"),
                                    go_on=lambda: self.said.append("go on"), stop=lambda: self.said.append("stop"), forget_last=lambda: None)
        Talk.made.append(self)

    def state(self): return self.now
    def close(self): ...


class Server:
    state, message = "ready", ""
    def look(self): return self.state
    def start(self, *a): return True
    def stop(self): ...


@pytest.fixture
def desk(bridge, tmp_path):
    Talk.made = []
    sink = Sink()
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "local.json").write_text(json.dumps({"server_folder": str(tmp_path), "start_model": False}), encoding="utf-8")
    voice = SimpleNamespace(speaking=False, problem="", say=lambda *a: None, hush=lambda: None, saying=lambda at: "", close=lambda: None)
    d = bridge.desk.RemoteDesk(bridge.wire.Wire(io.StringIO(), sink), can_act=True, data=tmp_path, server=Server(), make_session=Talk,
                               speaker=voice, card=0)
    d.sink = sink

    def until(check):
        end = time.monotonic() + 5
        while not check():
            assert time.monotonic() < end, "timed out"
            d.root.run_due(lambda: pytest.fail("a callback failed"))
            time.sleep(0.005)
    d.until = until
    yield d
    if not d.root.over:
        d.close()


def test_voice_opens_the_ball_and_presses_keep_their_meaning(desk):
    assert desk.order({"do": "choose", "args": ["voice"]})
    desk.until(lambda: desk.ball)
    assert desk.sink.of("ball")[-1]["open"] and desk.session.live
    assert not desk.sink.of("window")                                # the home page stays where it is
    desk.session.now = "acting"
    desk.until(lambda: desk.sink.of("ball_state") and desk.sink.of("ball_state")[-1]["through"])           # clicks reach what is below
    desk.session.now = "paused"
    desk.until(lambda: desk.sink.of("ball_state")[-1]["go_on"])
    desk.order({"do": "ball_pressed", "args": ["task"]})            # the hand reaching for "pause" had already paused it
    assert "go on" not in desk.session.said
    desk.order({"do": "ball_pressed", "args": ["mic"]})
    assert desk.session.said == ["mic"]
    desk.order({"do": "ball_moved", "args": [30, 40]})
    assert desk.settings.ball_at == [30, 40]


def test_one_press_ends_reading_aloud_and_listening(desk):
    desk.order({"do": "choose", "args": ["voice"]})
    desk.until(lambda: desk.ball)
    talk, hushed = desk.session.talk, []
    desk.speaker.hush = lambda: (hushed.append(1), setattr(desk.speaker, "speaking", False))
    talk.listening, talk.toggle = True, lambda: setattr(talk, "listening", not talk.listening)
    desk.speaker.speaking = True
    assert desk.order({"do": "voice_off", "args": []})
    assert not talk.listening and hushed == [1]
    desk.order({"do": "voice_off", "args": []})                      # pressed twice: it never switches the microphone on
    assert not talk.listening and desk.ball
    talk.listening = True
    desk.order({"do": "ball", "args": []})                           # sent home, she no longer listens either
    assert not talk.listening and desk.ball is None
    desk.order({"do": "ball", "args": []})
    assert desk.ball and not talk.listening


def test_nothing_stays_on_the_desktop_when_she_is_sent_home(desk):
    desk.order({"do": "choose", "args": ["voice"]})
    desk.until(lambda: desk.ball and desk.strip)
    desk.order({"do": "ball", "args": []})
    assert desk.ball is None and desk.strip is None
    last = [e for e in desk.sink.events if e["event"] in ("ball", "strip")][-2:]
    assert [(e["event"], e["open"]) for e in last] == [("strip", False), ("ball", False)]     # her words first: they never stand alone
    desk.order({"do": "typed", "args": ["打开浏览器"]})
    assert desk.strip is None
    desk.order({"do": "choose", "args": ["voice"]})
    desk.until(lambda: desk.ball and desk.strip)


def test_her_own_voice_is_in_memory_only_while_the_voice_is_on(desk):
    wishes, read = [], []
    desk.voice.want, desk.speaker.say = wishes.append, lambda text, rate: read.append(text)
    desk.settings.speak = True
    desk.order({"do": "choose", "args": ["voice"]})
    desk.until(lambda: desk.ball)
    assert True not in wishes
    desk._heard("mic", "on")
    assert wishes[-1] is True
    desk._heard("result", "好了")
    desk._heard("mic", "off")
    assert wishes[-1] is False and read == ["好了"]
    desk._heard("result", "又好了")                                  # switched off she does not speak, and nothing is loaded again
    assert read == ["好了"] and wishes[-1] is False
    desk._change("speak", True)                                       # asked for by hand, also without the microphone
    desk._heard("result", "第三件")
    assert read == ["好了", "第三件"]


def test_one_press_puts_everything_to_sleep_also_in_the_middle_of_a_task(desk):
    stopped, wishes = [], []
    desk.server.stop, desk.voice.want = lambda: stopped.append(1), wishes.append
    desk.order({"do": "choose", "args": ["voice"]})
    desk.until(lambda: desk.ball)
    session = desk.session
    session.talk.busy = True
    assert desk.order({"do": "sleep", "args": []})
    assert session.said == ["stop"] and desk.session is desk.ball is desk.strip is None and stopped == [1] and wishes[-1] is False
    desk.server.state = "foreign"                                     # started by somebody else: that is not ours to end
    desk.order({"do": "sleep", "args": []})
    assert stopped == [1] and "别的窗口" in desk.sink.of("write")[-1]["text"]


def test_what_is_written_is_done_without_choosing_anything(desk):
    desk.order({"do": "typed", "args": ["打开浏览器"]})
    desk.until(lambda: desk.session and desk.session.said)
    assert desk.mode == "type" and desk.session.live is True and desk.session.said == ["打开浏览器"] and desk.ball is None


def test_where_nothing_can_be_done_writing_only_plans(desk):
    desk.can_act = False
    desk.order({"do": "typed", "args": ["打开浏览器"]})
    desk.until(lambda: desk.session and desk.session.said)
    assert desk.mode == "plan" and desk.session.live is False and desk.session.said == ["打开浏览器"]


def test_no_word_speaks_of_buttons_that_are_not_there(desk, bridge):
    from app.check import Check
    good = Check(understood=7, commands=7, found=4, looked=4, plan_s=1, look_s=1)
    for words in ("选上面一种方式开始。第一次用，可以先点“只看计划”试试。", "先在上面选一种方式", "可以打字了。它做事时请别碰鼠标键盘。", good.summary()):
        assert not any(old in bridge.views.placed(words) for old in ("只看计划", "选", "用打字", "上面")), words


def test_a_confirmation_needs_a_yes_in_time(desk, bridge):
    import threading

    def ask():
        got = []
        t = threading.Thread(target=lambda: got.append(desk._confirm("关闭浏览器", "网页", "会丢失内容")))
        before = len(desk.sink.of("confirm"))
        t.start()
        desk.until(lambda: len(desk.sink.of("confirm")) > before)
        return desk.sink.of("confirm")[-1]["id"], t, got
    number, t, got = ask()
    assert not desk.order({"do": "answer", "args": [number, 1]}) and not desk.order({"do": "answer", "args": [number, "true"]})
    desk.order({"do": "answer", "args": [number + 5, True]})        # some other question
    assert not got
    desk.order({"do": "answer", "args": [number, True]})
    t.join(3)
    assert got == [True] and desk.sink.of("confirm_over")[-1]["id"] == number
    number, t, got = ask()
    dialog = bridge.views.ConfirmDialog.open[number]
    dialog.session._started_at -= 60                                # nobody answered in time
    desk.order({"do": "answer", "args": [number, True]})
    t.join(3)
    assert got == [False]


def test_the_front_end_is_no_window_to_work_in(bridge):
    from agent import hands
    windows = [{"hwnd": 1, "pid": 4242, "process_name": "Userdive.exe"}, {"hwnd": 2, "pid": 77, "process_name": "notepad.exe"}]
    h = SimpleNamespace(_read=lambda what: {"windows": windows})
    assert hands.Hands._in_view(h) == 1
    hands.OWN_PROCESSES.add(4242)
    try:
        assert hands.Hands._in_view(h) == 2
    finally:
        hands.OWN_PROCESSES.discard(4242)


def test_planning_works_without_an_executor(bridge):
    said = []
    client = SimpleNamespace(close=lambda: said.append("closed"))
    s = bridge.elsewhere.PlanSession(None, live=False, looking=None, show=lambda k, t: said.append((k, t)), confirm=None, make_client=lambda: client)
    from agent import Plan, Step
    s.talk.agent.agent.understand = lambda text, typed=False: Plan("steps", (Step("open_url", {"url": "https://example.com"}),))
    s.talk.submit("打开 example.com")
    end = time.monotonic() + 5
    while not any(k == "result" for k, _ in said):
        assert time.monotonic() < end
        time.sleep(0.01)
    assert "没有执行" in dict(said)["result"] and s.live is False
    s.close()
    assert said[-1] == "closed"


def test_what_exists_only_on_windows_says_so(bridge):
    missing = bridge.elsewhere._Missing("user32")
    missing.SendInput.argtypes = [int]
    with pytest.raises(bridge.elsewhere.OnlyOnWindows, match="user32.SendInput"):
        missing.SendInput(1)
    assert bridge.elsewhere.stand_in("win32") is False


def test_the_guide_knows_what_is_there(bridge, tmp_path):
    from app.settings import Settings
    (tmp_path / "speech" / "sherpa-x-asr").mkdir(parents=True)
    (tmp_path / "llama-server.exe").write_bytes(b"")
    s = Settings(server_folder=str(tmp_path), speech_folder=str(tmp_path / "speech"))
    assert not next(x for x in bridge.ready.steps(s, [], None, windows=True) if x["id"] == "speech")["done"]      # an empty folder is no model
    for f in ALL:
        (tmp_path / "speech" / "sherpa-x-asr" / f).write_bytes(b"")
    done = {x["id"]: x["done"] for x in bridge.ready.steps(s, [], None, windows=True)}
    assert done == {"server": True, "model": False, "eyes": False, "speech": True, "stop": False, "voice": False}
    assert [x["id"] for x in bridge.ready.steps(s, [], None, windows=False)] == ["server", "model", "eyes"]


def test_the_guide_names_every_file_on_hugging_face(bridge, tmp_path, monkeypatch):
    monkeypatch.setattr(bridge.ready.engines, "best_card", lambda: bridge.ready.engines.Card("RX 7900 XT", "amd", 20 << 30))
    from app.own_voice import CODEC, TALKER
    from app.settings import Settings
    s = Settings(server_folder=str(tmp_path), speech_folder=str(tmp_path / "speech"))
    steps = {x["id"]: x for x in bridge.ready.steps(s, [], None, windows=True)}
    for name in ("model", "eyes", "voice"):
        assert steps[name]["link"].startswith("https://huggingface.co/") and steps[name]["files"]
        for f in steps[name]["files"]:
            assert f["link"].startswith("https://huggingface.co/") and f"/{f['name']}?" in f["link"] and f["size"].endswith(" GB")
    assert [f["name"] for f in steps["voice"]["files"]] == [TALKER, CODEC]
    first, table = steps["model"]["files"]
    assert first["name"].replace("00001-of", "00002-of") in table["note"]          # only under this name is it found as the second part
    assert "20 GB" in steps["model"]["words"] and not steps["server"]["files"]
    monkeypatch.setattr(bridge.ready.engines, "best_card", lambda: None)              # not recognised: one for each size of memory
    steps = {x["id"]: x for x in bridge.ready.steps(s, [], None, windows=False)}
    assert sum(f["of"].startswith("显存") for f in steps["model"]["files"]) == 3 and len(steps["eyes"]["files"]) == 2


def test_the_models_of_the_package_need_no_download(bridge, tmp_path, monkeypatch):
    import app.own_voice
    import speech.models as ears
    from app.settings import Settings
    from speech.ears import Ears
    own, came = tmp_path / "nothing there", tmp_path / "package"
    s = Settings(server_folder=str(tmp_path), speech_folder=str(own))
    steps = lambda: {x["id"]: x for x in bridge.ready.steps(s, [], None, windows=True)}  # noqa: E731
    assert not Ears.there(own) and steps()["speech"]["link"]
    ear(came, "sherpa-x-asr", *ALL)
    ear(came, "sherpa-kws", *ALL)
    ear(came, app.own_voice.FOLDER, app.own_voice.TALKER, app.own_voice.CODEC)
    monkeypatch.setattr(app.own_voice, "SIZES", {app.own_voice.TALKER: 10, app.own_voice.CODEC: 10})
    for module in (ears, app.own_voice, bridge.ready):
        monkeypatch.setattr(module, "BUILT_IN", came)
    assert Ears.there(own) and app.own_voice.model_files(own)[0].parent == came / app.own_voice.FOLDER
    for name in ("speech", "stop", "voice"):
        assert steps()[name]["done"] and "自带" in steps()[name]["words"] and not steps()[name]["link"]
    mine = ear(own, "sherpa-x-asr", *ALL)
    assert [m.path for m in ears.find(own)] == [mine, came / "sherpa-kws"]          # the user's own goes first, nothing twice


@pytest.mark.parametrize("line", ["", "no json", "[]", '{"do": 1}', '{"do": "x", "args": 3}', "x" * 200_001])
def test_strange_lines_are_no_orders(bridge, line):
    assert bridge.wire.parse(line) is None


def test_a_reminder_brings_the_window_to_the_front(desk):
    from datetime import datetime
    before = len(desk.sink.of("window"))
    desk.remind(datetime.now(), "喝水")
    desk.until(lambda: len(desk.sink.of("window")) > before)
    assert desk.sink.of("window")[-1]["to"] == "show" and desk.sink.of("write")[-1]["text"] == "提醒：喝水" and desk.reminders == []


def ear(folder: Path, name: str, *files: str) -> Path:
    (folder / name).mkdir(parents=True)
    for f in files:
        (folder / name / f).write_bytes(b"x" * 2_000_000)
    return folder / name


ALL = ("tokens.txt", "encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx")


def test_the_models_that_listen_are_found_and_the_usual_one_is_used(tmp_path):
    from speech.models import find, in_use, parts
    ear(tmp_path, "sherpa-onnx-a-streaming", *ALL, "encoder.onnx")
    ear(tmp_path, "sherpa-onnx-x-asr-480ms", *ALL)
    ear(tmp_path, "sherpa-onnx-kws-small", *ALL)
    ear(tmp_path, "sherpa-onnx-rumble-2", "encoder.int8.onnx", "decoder.int8.onnx")
    (tmp_path / "empty").mkdir()
    models = {m.path.name: m for m in find(tmp_path)}
    assert set(models) == {"sherpa-onnx-a-streaming", "sherpa-onnx-x-asr-480ms", "sherpa-onnx-kws-small", "sherpa-onnx-rumble-2"}
    assert models["sherpa-onnx-kws-small"].kind == "stop" and "说完" in models["sherpa-onnx-rumble-2"].problem
    assert parts(tmp_path / "sherpa-onnx-a-streaming")["encoder"].name == "encoder.int8.onnx"
    all_ = list(models.values())
    assert in_use(all_).title == "X-ASR" and in_use(all_, "sherpa-onnx-a-streaming").title == "a-streaming"
    assert in_use(all_, "sherpa-onnx-rumble-2").title == "X-ASR" and in_use(all_, "sherpa-onnx-kws-small").title == "X-ASR"     # neither can write
    assert find(tmp_path / "nowhere") == [] and in_use([]) is None


def test_a_model_that_does_not_load_does_not_take_the_program_with_it(tmp_path):
    from speech.models import works
    assert works(ear(tmp_path, "broken", *ALL)) is False


def test_another_speech_model_is_tried_first_and_used_at_once(desk, monkeypatch, tmp_path):
    from speech import models as ears
    d, sink = desk, desk.sink
    folder = tmp_path / "speech"
    old, new = ear(folder, "sherpa-onnx-x-asr", *ALL), ear(folder, "sherpa-onnx-new-streaming", *ALL)
    ear(folder, "sherpa-onnx-rumble-2", "encoder.onnx")
    d.settings.speech_folder = str(folder)
    d._found([])
    shown = sink.of("speech")[-1]
    assert shown["using"]["title"] == "X-ASR" and [r["usable"] for r in shown["rows"]] == [True, False, True]
    tried = []
    monkeypatch.setattr(ears, "works", lambda path: tried.append(path) or path == new)
    d.order({"do": "choose", "args": ["type"]})
    d.until(lambda: len(Talk.made) == 1)
    d.order({"do": "use_speech", "args": ["sherpa-onnx-rumble-2"]})
    d.order({"do": "use_speech", "args": ["../elsewhere"]})
    assert tried == []                                                                   # not usable, not in the list
    d.order({"do": "use_speech", "args": [new.name]})
    d.until(lambda: len(Talk.made) == 2)                                             # the session is made again and loads it
    assert d.settings.speech_model == new.name and tried == [new] and sink.of("speech")[-1]["using"]["title"] == "new-streaming"
    assert "已换成" in sink.of("speech")[-1]["line"]
    assert json.loads((tmp_path / "config" / "local.json").read_text(encoding="utf-8"))["speech_model"] == new.name
    d.order({"do": "use_speech", "args": [old.name]})
    d.until(lambda: "载入失败" in sink.of("speech")[-1]["line"])
    assert d.settings.speech_model == new.name and len(Talk.made) == 2                   # it stays as it was


def test_reading_aloud_stops_at_once_when_it_is_switched_off(desk):
    hushed = []
    desk.speaker.hush = lambda: hushed.append(1)
    assert desk.order({"do": "change", "args": ["speak", True]})
    desk.until(lambda: desk.settings.speak)
    assert not hushed
    assert desk.order({"do": "change", "args": ["speak", False]})
    desk.until(lambda: not desk.settings.speak)
    assert hushed


def test_her_own_voice_is_in_memory_only_while_it_is_wanted(desk):
    wishes = []
    desk.voice.want = lambda on: wishes.append(on)
    desk._heard("mic", "on")                                          # with the voice switched off it is never wanted
    for name, value, wanted in (("speak", True, True), ("voice", "慧慧", False), ("voice", "澪汐", True), ("speak", False, False)):
        assert desk.order({"do": "change", "args": [name, value]})
        desk.until(lambda: getattr(desk.settings, name) == value)
        assert wishes[-1] is wanted
    desk.order({"do": "change", "args": ["voice", "somebody"]})
    assert desk.settings.voice == "澪汐"
    desk.speaker.close = lambda: None
    desk.close()
    assert wishes[-1] is False
