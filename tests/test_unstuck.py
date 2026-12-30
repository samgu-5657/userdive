"""A task that gets nowhere must not hold up what comes next. Made-up windows, words and model; nothing is really pressed."""
from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

import agent.hands as hands_module
from agent import Limits, TaskResult
from agent.plan import Plan, Step, review
from app import models
from app.errors import ErrorLog
from app.server import ModelServer
from executor.results import ActionResult
from executor.safety import SafetyState
from locator import Locator
from locator.match import nearly
from model_client import LocalModelClient
from model_client.exceptions import RequestCancelledError
from screen.text import Text
from speech.chatter import only_talk
from speech.recorder import DEFAULT_SAMPLE_RATE_OUT  # noqa: F401 - the module loads without a microphone
from test_agent import clicks, env, rig, steps  # noqa: F401 - fixtures
from test_conversation import talk, until  # noqa: F401 - fixture
from test_locator import CAP, SCREEN, el
from test_mind_memory import moves, see, thinking  # noqa: F401 - fixture


# ------------------------------------------------------------------ what is only talk
@pytest.mark.parametrize("text", ["太慢了吧， 我操我不想说话", "没事了", "你在做什么事情", "它是还能识别游戏画面， 怎么可能不能识别中文字呢？", "不应该哦", "Okay ok", "唉， 好蠢啊"])
def test_talk_beside_the_work_is_known_as_talk(text):
    assert only_talk(text)


@pytest.mark.parametrize("text", ["点击进一步了解", "点击选购 iPhone", "Click on the second result", "打开商店按钮旁边的库", "不是等一下", "在上面呢", "把音乐关掉吧", "搜一下天气吧",
                                  "第二件", "刚才不是停止了吗", "Click on the continue button", "声音大一点好吗", "你选一个吧"])
def test_whatever_could_be_meant_for_her_is_not(text):
    assert not only_talk(text)


def test_talk_does_not_take_the_place_of_a_command(talk):  # noqa: F811
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("太慢了吧", "没事了", "你在做什么事情", "不应该哦", "点击选购 iPhone", "点击选购 iPhone")
    assert any("我还在做“第一件”" in x for k, x in talk.shown if k == "waiting")
    talk.gate.set()
    until(lambda: talk.done == ["第一件", "点击选购 iPhone"])                   # said twice out of impatience: done once
    talk.idle()
    assert talk.done == ["第一件", "点击选购 iPhone"]


# ------------------------------------------------------------------ a step does not last for ever
def slow(r, seconds=5.0):
    """A model that thinks for so long, unless it is told to leave it, as the client does (LocalModelClient.stop_when)."""
    def ground(*_):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if r.hands.give_up():
                raise RequestCancelledError("request cancelled")
            threading.Event().wait(0.002)
        raise AssertionError("nobody stopped it")
    r.hands.locator.grounder = SimpleNamespace(ground=ground)


@pytest.fixture
def stuck(rig):  # noqa: F811
    def make(limits=Limits(), *more):
        r = rig(["刷新"], steps(("click", {"target": "铃铛图标"})), *more, limits=limits)
        slow(r)
        return r
    return make


def test_a_search_that_takes_too_long_is_given_up_and_said_so(stuck):
    r = stuck(Limits(step_seconds=0.1))
    t = time.monotonic()
    out = r.agent.run("点铃铛图标")
    assert out.status == "failed" and "还没有结果，先不做这件了" in out.message and time.monotonic() - t < 2 and not clicks(r.env)


def test_it_is_given_up_sooner_if_the_next_command_waits(stuck):
    r = stuck(Limits(step_seconds=60, patience=0.05))
    r.agent.next_waits = lambda: True
    out = r.agent.run("点铃铛图标")
    assert out.status == "failed" and "先做你后面说的" in out.message and not clicks(r.env)


def test_a_stop_does_not_wait_for_the_model(stuck):
    r = stuck()
    threading.Timer(0.05, lambda: r.ctl.emergency_stop("voice")).start()
    t = time.monotonic()
    out = r.agent.run("点铃铛图标")
    assert out.status == "stopped" and time.monotonic() - t < 1 and r.ctl.safety.state is SafetyState.STOPPED and not clicks(r.env)


def test_the_conversation_tells_the_agent_that_somebody_waits(talk):  # noqa: F811
    from speech.conversation import Conversation
    agent = SimpleNamespace(run=lambda text: TaskResult("done", ""), next_waits=None)
    c = Conversation(agent, talk.c.ctl, talk.c.ears, talk.c.source, 16000)
    assert agent.next_waits() is False
    c.close()


def test_what_the_user_says_ends_a_thought_that_is_now_out_of_date(thinking):  # noqa: F811
    r = thinking(["左边", "右边"], *moves(["click", 1], ["click", 2], ["done", "好了"]))
    first, asked = r.model.chat, []

    def chat(messages, **kw):
        asked.append(messages)
        if len(asked) == 1:                                       # while it thinks for the first time
            first(messages, **kw)
            r.agent.context.news.append("我说的是右边")
            assert r.hands.give_up()
            raise RequestCancelledError("request cancelled")
        return first(messages, **kw)
    r.model.chat = chat
    r.hands.minding = True
    out = see(r, "点左边")
    assert out.status == "unsure" and len(r.said) == 1 and r.said[0].endswith("点击“右边”") and "我说的是右边" in r.model.asked[1]


def test_a_running_request_is_left_at_once_but_only_where_that_is_wanted():
    waits = threading.Event()

    def answer(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "m"}]})
        waits.wait(3)
        return httpx.Response(200, json={"choices": [{"message": {"content": "late"}, "finish_reason": "stop"}]})
    from model_client.config import ModelClientConfig
    from dataclasses import replace
    config = replace(ModelClientConfig.load(), model="m", raw_log_dir=None)
    stop = threading.Event()
    with LocalModelClient(config, transport=httpx.MockTransport(answer)) as c:
        c.stop_when = stop.is_set
        threading.Timer(0.1, stop.set).start()
        t = time.monotonic()
        with pytest.raises(RequestCancelledError):
            c.chat([{"role": "user", "content": "x"}])
        assert time.monotonic() - t < 1
        waits.set()
        stop.clear()
        assert c.chat([{"role": "user", "content": "x"}]).content == "late"
        c.stop_when = None
        assert c.chat([{"role": "user", "content": "x"}]).content == "late"


# ------------------------------------------------------------------ words that are only painted on the screen
def painted(*texts):
    """(text, x, y) in pixels of a 2560x1440 screen."""
    return lambda picture: [Text(t, round(x * 1000 / 2560), round(y * 1000 / 1440), 40, 20) for t, x, y in texts]


def test_words_on_the_screen_are_found_without_the_model():
    loc = Locator(reader=painted(("商店", 500, 60), ("库", 640, 60), ("你的库里有 3 个游戏", 900, 700)))
    r = loc.locate("库按钮", SCREEN, CAP)
    assert r.found and r.method == "text" and abs(r.point[0] - 640) < 5 and abs(r.point[1] - 60) < 5


def test_words_decide_nothing_if_they_stand_there_twice_or_elsewhere():
    twice = Locator(reader=painted(("库", 640, 60), ("库", 900, 700)))
    assert not twice.locate("库", SCREEN, CAP).found
    assert twice.locate("库", SCREEN, CAP, area=(0, 0, 2560, 300)).found            # the other one is in another window
    assert not Locator(reader=painted(("刷新", 640, 60))).locate("刷新图标", SCREEN, CAP).found       # a picture is meant


def test_a_letter_misheard_is_no_other_name():
    save = [el("Take your first quantum-safe step", (10, 10, 60, 40), "Hyperlink"), el("Learn more", (10, 60, 60, 90))]
    r = Locator().locate("take your first quantum save step", save, CAP)
    assert r.found and r.name == "Take your first quantum-safe step"
    assert not Locator().locate("“Take your first quantum-safe step”输入框", save, CAP).found                   # a field is meant, not the link
    assert not nearly("subscribe", "unsubscribe") and not nearly("version 12 notes", "version 13 notes") and not nearly("enable updates", "disable updates")


@pytest.fixture
def painted_window(rig, monkeypatch):  # noqa: F811
    """A window that tells Windows nothing about its buttons."""
    def make(word, says=True):
        r = rig(["边框"], steps(("click", {"target": word})), says=says)
        r.hands.locator = Locator(reader=lambda picture: [Text(word, 500, 750, 200, 50)])
        return r
    return make


def test_a_painted_button_is_pressed(painted_window):
    r = painted_window("库")
    assert r.agent.run("点击库").status in ("done", "unsure") and clicks(r.env) and not r.asked


@pytest.mark.parametrize("word", ["删除", "发送", "购买", "Delete"])
def test_a_painted_button_that_could_do_harm_needs_a_yes(painted_window, word):
    r = painted_window(word, says=False)
    out = r.agent.run("点它")
    assert out.status == "failed" and "没有同意" in out.message and len(r.asked) == 1 and not clicks(r.env)


def test_a_painted_button_that_gives_a_permission_is_never_pressed(painted_window):
    r = painted_window("允许")
    assert r.agent.run("点它").status == "failed" and not clicks(r.env) and not r.asked


def test_the_mind_sees_painted_words_and_can_press_them(thinking):  # noqa: F811
    r = thinking(["推荐"], *moves(["click", 2], ["done", "打开了"]))
    r.hands.locator = Locator(reader=lambda picture: [Text("库", 500, 750, 200, 50), Text("推荐", 250, 150, 200, 50)])
    see(r, "打开库")
    assert "库" in r.model.asked[0].split("<screen>")[1] and r.model.asked[0].split("<screen>")[1].count("推荐") == 1 and r.said[0].endswith("点击“库”") and clicks(r.env)


# ------------------------------------------------------------------ opening a site
def test_opening_a_site_does_not_end_with_the_results():
    found = Plan("steps", (Step("search", {"text": "苹果官网"}),))
    assert [s.intent for s in review("打开苹果官网", found).steps] == ["search", "see"]
    for only in ("搜索苹果官网", "OK. Use Google search to search on the official website for IBM", "打开知乎"):
        assert [s.intent for s in review(only, found).steps] == ["search"]


# ------------------------------------------------------------------ the model
def test_room_is_left_for_what_other_programs_use():
    muse = models.ModelFile(models.Path("m.gguf"), "Muse", "muse", 16358746144, 52, 8)
    eyes = models.ModelFile(models.Path("e.gguf"), "Eyes", "clip", 1664293760, 1, 8, True)
    card = 21458059264
    assert models.layers_that_fit(muse, eyes, card) == 50 and models.layers_that_fit(muse, eyes, card, models.GB) == 50
    assert models.layers_that_fit(muse, eyes, card, int(3.4 * models.GB)) == 42                # as measured
    assert models.layers_that_fit(muse, eyes, card, 30 * models.GB) == 0


def test_the_progress_is_what_has_been_read(monkeypatch, tmp_path):
    from app import server
    s = ModelServer(tmp_path / "x.log", ask=lambda path: None)
    assert s.progress == 0
    s.state, s._process = "starting", SimpleNamespace(poll=lambda: None)
    s.model, s.vision = SimpleNamespace(table=0, size=900), SimpleNamespace(size=100)
    monkeypatch.setattr(server, "bytes_read", lambda p: 460)
    assert s.progress == 0.46
    monkeypatch.setattr(server, "bytes_read", lambda p: 5000)
    assert s.progress == 0.95                                              # not ready before it answers
    s.state = "ready"
    assert s.progress == 1


# ------------------------------------------------------------------ the error log
def test_errors_are_kept_and_the_file_does_not_grow_for_ever(tmp_path, monkeypatch):
    from app import errors
    log = ErrorLog(tmp_path / "logs")
    log.write("启动模型", "显存不够")
    assert "[启动模型]  显存不够" in log.file.read_text(encoding="utf-8")
    monkeypatch.setattr(errors, "LARGEST", 10)
    log.write("后台", "又一次")
    assert "又一次" in log.file.read_text(encoding="utf-8") and "显存不够" not in log.file.read_text(encoding="utf-8")
    assert "显存不够" in (tmp_path / "logs" / "errors.old.log").read_text(encoding="utf-8")
    ErrorLog(tmp_path / "logs" / "errors.log" / "no folder").write("x", "y")                # cannot be written: no trouble


def test_a_crash_says_in_the_log_where_it_happened(talk):  # noqa: F811
    def run(text):
        raise ValueError("broken")
    talk.c.agent.run = run
    talk.c.toggle()
    talk.say("点一下")
    until(lambda: any(k == "crash" for k, _ in talk.shown))
    assert "ValueError: broken" in next(x for k, x in talk.shown if k == "crash")
    until(lambda: any("出错了，已停下" in x for x in talk.results()))


# ------------------------------------------------------------------ new words are weighed against the running task
def leaves(r, answer_after=0.05):
    """The user says something else while the model still looks for the button."""
    said = []
    t = time.monotonic()
    r.agent.something_else = lambda: not said and time.monotonic() - t > answer_after
    return said


def test_new_words_interrupt_the_search_and_the_planner_learns_what_was_open(stuck):
    r = stuck(Limits(), steps(("click", {"target": "刷新"})))
    said, t = leaves(r), time.monotonic()
    out = r.agent.run("点铃铛图标")
    assert out.status == "aside" and time.monotonic() - t < 1 and not clicks(r.env)
    said.append(1)
    out = r.agent.run("不对，点刷新")
    asked = r.model.asked[-1]
    assert out.status in ("done", "unsure") and clicks(r.env) and "Still to do: [[\"click\", \"铃铛图标\"]]" in asked and "Weigh it against that task" in asked
    r.agent.past.append(("x", "y"))
    from agent.plan import past_lines
    assert "Weigh it" not in past_lines(r.agent.past)                 # only for the words right after


@pytest.mark.parametrize("answer,goes_on", [({"say": "马上就好"}, True), ({"ignore": True}, True), ({"drop": True}, False)])
def test_talk_leaves_the_task_as_it_was_and_dropping_ends_it(stuck, answer, goes_on):
    r = stuck(Limits(), answer, {"say": "马上就好"})
    said = leaves(r)
    assert r.agent.run("点铃铛图标").status == "aside"
    said.append(1)
    out = r.agent.run("还没好吗")
    assert out.goes_on is goes_on and (r.agent.rest is not None) is goes_on and out.status == "done"
    if goes_on:
        r.hands.locator.grounder = None
        r.agent.resume()
        assert r.agent.past[-1][0] == "点铃铛图标" and "Still to do" not in r.agent.past[-1][1]


def test_somebody_who_keeps_talking_cannot_keep_a_task_from_being_done(stuck):
    r = stuck(Limits(step_seconds=0.3, patience=0.2, asides=2))
    r.agent.something_else = lambda: True
    assert [r.agent.run("点铃铛图标").status] + [r.agent.resume().status for _ in range(2)] == ["aside", "aside", "failed"]


def test_what_is_said_to_somebody_else_is_not_answered(rig):  # noqa: F811
    from agent import Interpreter
    from test_agent import FakeModel
    she = lambda *a: Interpreter(FakeModel(*a), spoken=True)  # noqa: E731
    assert she({"ignore": True}).interpret("半夜谁吃饭呀").kind == "ignore"
    assert she({"ignore": True}, {"say": "没找到呀"}).interpret("你点击一下选购呀").kind == "say"       # names an action: never passed over in silence
