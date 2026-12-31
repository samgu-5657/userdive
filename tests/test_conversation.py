"""Mock tests for the running conversation: scripted ears, a fake agent, no microphone, no model, no input."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from agent import TaskResult, quick_command
from executor.safety import SafetyState
from speech.conversation import GO_ON, Conversation
from speech.ears import Heard


def until(check, timeout_s=3.0):
    end = time.monotonic() + timeout_s
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.002)


class Safety:
    def __init__(self):
        self.state, self.reason, self.log = SafetyState.RUNNING, None, []

    def _set(self, state, reason=None):
        self.state, self.reason = state, reason
        self.log.append(state.value)

    def pause(self, reason): self._set(SafetyState.PAUSED, reason)
    def takeover(self, reason): self._set(SafetyState.TAKEOVER, reason)
    def resume(self): self._set(SafetyState.RUNNING)
    def reset(self): self._set(SafetyState.RUNNING)


class Source:
    def __init__(self):
        self.take, self.opened = None, 0

    def start(self, callback):
        self.take, self.opened = callback, self.opened + 1

    def stop(self):
        self.take = None


class Ears:
    """Each chunk of sound stands for a list of things heard."""

    def __init__(self):
        self.script, self.resets = [], 0

    def reset(self):
        self.resets += 1

    def feed(self, samples):
        return self.script.pop(0)


@pytest.fixture
def talk():
    safety = Safety()
    ctl = SimpleNamespace(safety=safety, emergency_stop=lambda reason: safety._set(SafetyState.STOPPED, reason))
    ears, source, shown, done, gate = Ears(), Source(), [], [], threading.Event()
    gate.set()
    answers = {}

    def run(text):
        done.append(text)
        while not gate.is_set() and safety.state is SafetyState.RUNNING:
            time.sleep(0.002)
        if safety.state is not SafetyState.RUNNING:
            return TaskResult("stopped", "已停止")
        return answers.get(text) or TaskResult("done", "完成")
    c = Conversation(SimpleNamespace(run=run), ctl, ears, source, 16000, show=lambda k, t: shown.append((k, t)))

    def say(*texts, kind="sentence"):
        ears.script.append([Heard(kind, t) for t in texts])
        source.take(np.zeros((800, 1), np.float32))
        until(lambda: not ears.script)
    t = SimpleNamespace(c=c, say=say, safety=safety, source=source, shown=shown, done=done, gate=gate, answers=answers,
                        results=lambda: [x for k, x in shown if k == "result"], idle=lambda: until(lambda: not c.busy))
    yield t
    gate.set()
    c.close()


def test_one_press_listens_until_the_next_press(talk):
    assert talk.source.opened == 0                                    # nothing is open before the first press
    assert talk.c.toggle() is True
    for i, text in enumerate(("打开记事本", "嗯，打开浏览器", "往下滑一点"), 1):
        talk.say(text)
        until(lambda: len(talk.results()) == i)
        assert talk.c.listening and talk.source.take is not None      # still on after every task
    assert talk.done == ["打开记事本", "打开浏览器", "往下滑一点"] and talk.source.opened == 1
    assert talk.c.toggle() is False and talk.source.take is None


def test_sentences_wait_their_turn_and_the_queue_is_short(talk):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("第二件", "第三件", "第四件", "第五件")
    assert any("没有记下“第五件”" in x for _, x in talk.shown)
    talk.gate.set()
    until(lambda: len(talk.results()) == 4)
    assert talk.done == ["第一件", "第二件", "第三件", "第四件"]


@pytest.mark.parametrize("kind,word,state", [("keyword", "停止", "stopped"), ("partial", "停", "stopped"),
                                             ("sentence", "哎呀停下啊", "stopped"), ("keyword", "暂停", "paused"),
                                             ("partial", "亭止", "stopped")])
def test_stop_words_end_the_task_at_once_and_drop_what_waits(talk, kind, word, state):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("第二件")
    talk.say(word, kind=kind)
    talk.idle()
    until(lambda: talk.results() == ["已停止"])
    assert talk.safety.log == [state] and talk.done == ["第一件"]
    if kind != "sentence":
        talk.say("亭止")                                              # the rest of the same sentence is no command
    talk.gate.set()
    talk.say("第三件")                                                # talking goes on without another press
    until(lambda: talk.done == ["第一件", "第三件"])
    assert talk.c.listening


def test_stop_words_do_nothing_while_nothing_runs(talk):
    talk.c.toggle()
    talk.say("停止", kind="keyword")
    talk.say("停", "暂停一下")
    assert talk.safety.log == [] and talk.done == []


def test_after_the_mouse_was_used_a_new_sentence_is_a_new_command(talk):
    """Changed on 2026-12-28 at the user's wish: they had to say "继续" first, did not see that, and felt unheard."""
    waited = []
    talk.c._hands_off = lambda: waited.append(1)
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("第二件")
    assert any("听到了“第二件”" in x for _, x in talk.shown)
    talk.safety.takeover("physical mouse")
    until(lambda: any("直接说新的指令" in x for _, x in talk.shown))
    talk.gate.set()
    talk.say("第三件")
    until(lambda: talk.done == ["第一件", "第三件"])         # what had been waiting is dropped
    assert waited == [1] and talk.safety.state is SafetyState.RUNNING


def test_after_a_stop_key_only_go_on_helps(talk):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("第二件")
    talk.safety.takeover("pause hotkey")
    until(lambda: talk.results())
    talk.gate.set()
    talk.say("第三件")
    assert talk.done == ["第一件"] and talk.safety.state is SafetyState.TAKEOVER
    talk.say("继续吧")
    talk.say("第四件")
    until(lambda: talk.done == ["第一件", "第四件"])


def test_moving_the_mouse_as_a_task_ends_well_needs_no_go_on(talk):
    def run(text):
        talk.done.append(text)
        talk.safety.takeover("physical mouse")             # as after the click on "执行"
        return TaskResult("done", "完成")
    talk.c.agent = SimpleNamespace(run=run)
    talk.c.toggle()
    talk.say("第一件")
    until(lambda: talk.results() == ["完成"])
    talk.say("第二件")
    until(lambda: talk.done == ["第一件", "第二件"])


def test_using_the_mouse_between_tasks_is_no_takeover(talk):
    talk.c.toggle()
    talk.safety.takeover("physical mouse")
    talk.say("第一件")
    until(lambda: talk.results() == ["完成"])


@pytest.mark.parametrize("halt", [lambda s: s._set(SafetyState.STOPPED, "emergency stop hotkey"),
                                  lambda s: s.takeover("pause hotkey")])
def test_a_hotkey_between_tasks_is_not_undone_by_the_next_sentence(talk, halt):
    talk.c.toggle()
    talk.say("第一件")
    until(lambda: len(talk.results()) == 1)
    halt(talk.safety)
    talk.say("第二件")
    until(lambda: any("说“继续”" in x for _, x in talk.shown))
    assert talk.done == ["第一件"] and talk.safety.state is not SafetyState.RUNNING
    talk.say("继续")
    talk.say("第三件")
    until(lambda: talk.done == ["第一件", "第三件"])


def test_switching_off_forgets_what_waits(talk):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("第二件")
    talk.c.toggle()
    talk.gate.set()
    talk.idle()
    time.sleep(0.05)
    assert talk.done == ["第一件"]


def test_an_answer_is_joined_to_the_question(talk):
    talk.answers["帮我打开那个"] = TaskResult("ask", "打开哪个？")
    talk.c.toggle()
    talk.say("帮我打开那个")
    until(lambda: talk.results() == ["打开哪个？"])
    talk.say("记事本")
    until(lambda: len(talk.done) == 2)
    assert talk.done[1] == "帮我打开那个（补充：记事本）"
    talk.answers["再打开那个"] = TaskResult("ask", "打开哪个？")
    talk.say("再打开那个")
    until(lambda: len(talk.results()) == 3)
    talk.say("算了，取消")
    talk.say("打开浏览器")
    until(lambda: len(talk.done) == 4)
    assert talk.done[3] == "打开浏览器"


def test_a_crash_stops_the_executor_but_not_the_conversation(talk):
    talk.answers["坏了"] = None
    talk.c.agent = SimpleNamespace(run=lambda text: 1 / 0)
    talk.c.toggle()
    talk.say("坏了")
    until(lambda: any("出错了" in x for x in talk.results()))
    until(lambda: talk.safety.state is SafetyState.STOPPED)
    assert talk.c.listening


@pytest.mark.parametrize("text,yes", [("继续", True), ("好，继续吧", True), ("请继续执行任务", True), ("继续往下滑", False),
                                      ("打开继续教育网站", False)])
def test_go_on_words(text, yes):
    assert bool(GO_ON.match(text)) is yes


@pytest.mark.parametrize("text", ["挺好的", "听一下这首歌", "亭子很漂亮", "停车场在哪", "取消勾选开发票", "把停止两个字写上"])
def test_eager_listening_still_ignores_ordinary_talk(text):
    assert quick_command(text, running=True) is None


def test_understanding_starts_at_the_first_pause_and_only_once(talk):
    ahead = []
    talk.c.agent.think_ahead = ahead.append
    talk.c.toggle()
    talk.say("打开", kind="partial")
    talk.say("打开浏览器", kind="partial")
    assert ahead == []
    for _ in range(40):
        talk.say()
    until(lambda: ahead)
    time.sleep(0.05)
    assert ahead == ["打开浏览器"] and talk.done == []
    talk.say("打开浏览器")
    until(lambda: talk.done == ["打开浏览器"])
    for words in ("停止", "继续"):                      # not something to plan
        talk.say(words, kind="partial")
        for _ in range(40):
            talk.say()
    time.sleep(0.05)
    assert ahead == ["打开浏览器"]


MOUSE, KEY = "physical mouse move", "pause hotkey"


@pytest.mark.parametrize("status,log,why,goes_on", [
    ("ignored", [], KEY, True), ("ask", [], KEY, True), ("refused", [], KEY, True), ("failed", [], KEY, True),
    ("failed", [("x", "failed", "y")], KEY, False), ("stopped", [], KEY, False),
    ("failed", [("x", "failed", "y")], MOUSE, True), ("stopped", [], MOUSE, True), ("ignored", [], MOUSE, True)])
def test_when_go_on_is_needed_after_a_takeover(talk, status, log, why, goes_on):
    def run(text):
        talk.done.append(text)
        if text == "你好":
            talk.safety.takeover(why)
            return TaskResult(status, "", log)
        return TaskResult("done", "完成")
    talk.c.agent.run = run
    talk.c.toggle()
    talk.say("你好")
    until(lambda: len(talk.results()) == 1)
    talk.idle()
    time.sleep(0.02)
    if why == KEY and goes_on:
        talk.safety.resume()                         # nothing had been begun: the key ended nothing
    talk.say("帮我打开浏览器")
    time.sleep(0.1)
    assert (len(talk.done) == 2) is goes_on          # an answer to a question is joined to it


def test_the_strip_on_the_screen_says_what_is_going_on():
    from ui.voice_bar import LONGEST, hide_from_screenshots, view
    assert view("mic", "on", True)[0] == "在听" and view("mic", "off", False)[0] == "麦克风关" and "Ctrl+Alt+Shift+V" in view("mic", "off", False)[2]
    assert view("result", "完成", False)[0] == "麦克风关"                       # a late result does not look like listening
    assert view("waiting", "说“继续”", True)[::2] == ("等你", "说“继续”") and view("doing", "打开浏览器", True)[0] == "在做"
    assert len(view("said", "很" * 200, True)[2]) == LONGEST
    calls = []
    api = SimpleNamespace(GetAncestor=lambda h, f: h + 1, SetWindowDisplayAffinity=lambda h, a: calls.append((h, a)) or 1)
    assert hide_from_screenshots(5, api) and calls == [(6, 0x11)]


def test_a_stop_is_measured_from_the_end_of_the_word(talk):
    talk.gate.clear()
    talk.c.toggle()
    loud, silent = np.full(1600, 0.3, dtype=np.float32), np.zeros(1600, dtype=np.float32)        # 0.1 s each
    talk.c.ears.script = [[Heard("sentence", "打开浏览器")], [], [], [], [Heard("keyword", "停止")]]
    talk.source.take(loud)
    until(lambda: talk.c.busy)
    for chunk in (loud, silent, silent, silent):
        talk.source.take(chunk)
    until(lambda: talk.c.halts and talk.c.halts[0].ended_s is not None)
    halt, = talk.c.halts
    assert halt.words == "停止" and 0.25 < halt.after_s < 0.6 and halt.ended_s < 1


# ------------------------------------------------------------------ buttons, typed commands, reading aloud
def paused_agent(talk):
    """An agent that keeps the rest of a paused task."""
    a = SimpleNamespace(rest=None, resumed=0)

    def run(text, typed=False):
        talk.done.append((text, typed))
        while not talk.gate.is_set() and talk.safety.state is SafetyState.RUNNING:
            time.sleep(0.002)
        if talk.safety.state in (SafetyState.PAUSED, SafetyState.TAKEOVER):
            a.rest = "rest"
        return TaskResult("done" if talk.safety.state is SafetyState.RUNNING else "stopped", "完成")

    def resume():
        a.rest = None
        a.resumed += 1
        return TaskResult("done", "剩下的也做完了")
    a.run, a.resume = run, resume
    talk.c.agent = a
    return a


def test_typed_commands_need_no_microphone(talk):
    a = paused_agent(talk)
    waited = []
    talk.c._hands_off = lambda: waited.append(1)
    talk.c.submit("  打开浏览器 ")
    until(lambda: talk.results() == ["完成"])
    assert talk.done == [("打开浏览器", True)] and waited == [1] and not talk.c.listening and a.rest is None
    talk.c.submit("   ")
    talk.c.submit("继续")
    assert any("没有停在一半的任务" in x for _, x in talk.shown) and len(talk.done) == 1


@pytest.mark.parametrize("halt", [lambda t: t.c.pause(), lambda t: t.safety.takeover("physical mouse"), lambda t: t.c.submit("暂停")])
def test_pause_and_go_on_with_buttons(talk, halt):
    a = paused_agent(talk)
    talk.gate.clear()
    talk.c.submit("第一件")
    until(lambda: talk.c.busy and talk.done)
    halt(talk)
    talk.idle()
    until(lambda: talk.c.can_go_on)
    talk.c.go_on()
    until(lambda: "剩下的也做完了" in talk.results())
    assert a.resumed == 1 and talk.safety.state is SafetyState.RUNNING and not talk.c.can_go_on
    assert talk.c.halts == []                                        # buttons do not count as stops by voice


def test_stop_ends_a_paused_task_for_good(talk):
    a = paused_agent(talk)
    talk.gate.clear()
    talk.c.submit("第一件")
    until(lambda: talk.c.busy and talk.done)
    talk.c.pause()
    until(lambda: talk.c.can_go_on)
    talk.c.stop()
    assert not talk.c.can_go_on and any("不做了" in x for _, x in talk.shown)
    talk.c.go_on()
    time.sleep(0.05)
    assert a.resumed == 0
    talk.c.stop()
    assert any("现在没有正在做的事" in x for _, x in talk.shown)


def test_go_on_said_aloud_takes_up_the_paused_task(talk):
    a = paused_agent(talk)
    talk.c.toggle()
    talk.gate.clear()
    talk.c.submit("第一件")
    until(lambda: talk.c.busy and talk.done)
    talk.say("暂停", kind="keyword")
    talk.idle()
    until(lambda: talk.c.can_go_on)
    talk.say()                                                       # the end of the word "暂停"
    talk.say("暂停")
    talk.say("继续")
    until(lambda: a.resumed == 1)


def test_its_own_voice_is_not_taken_for_a_command(talk):
    reads, hushed = ["已经关闭浏览器啦，还要做什么吗？"], []
    talk.c._saying, talk.c._hush = lambda at: reads[0], lambda: hushed.append(1)
    talk.c.toggle()
    talk.say("已经关闭浏览器啦")
    talk.say("还要做什么嘛", kind="partial")
    reads[0] = ""
    talk.say("还要做什么嘛")                                          # written down late, after she had ended
    time.sleep(0.03)
    assert talk.done == [] and not hushed and not [x for k, x in talk.shown if k in ("said", "hearing")]


def test_whoever_speaks_while_she_reads_is_heard_and_silences_her(talk):
    reads, hushed = ["哈哈，别急呀，我正在找呢。"], []
    talk.c._saying, talk.c._hush = lambda at: reads[0], lambda: (hushed.append(1), reads.__setitem__(0, ""))
    talk.c.toggle()
    talk.say("哈哈别急呀打开记事本", kind="partial")
    assert hushed == [1] and talk.shown[-1] == ("hearing", "打开记事本")
    talk.say("哈哈别急呀打开记事本")
    until(lambda: talk.done == ["打开记事本"])
    reads[0] = "今天天气很好，适合出门。"
    talk.say("别说了")
    reads[0] = "今天天气很好，适合出门。"
    talk.say("停止", kind="keyword")
    time.sleep(0.03)
    assert hushed == [1, 1, 1] and talk.done == ["打开记事本"]


@pytest.mark.parametrize("text", ["再读一遍", "把结果读出来", "结果念给我听", "请再念一遍吧"])
def test_reading_the_result_again_is_no_task(talk, text):
    talk.c.toggle()
    talk.say(text)
    talk.c.submit(text)
    until(lambda: talk.shown.count(("again", "")) == 2)
    assert talk.done == []


def test_the_answer_itself_is_reported(talk):
    talk.answers["几点开会"] = TaskResult("done", "完成：已抄下时间；三点", told="三点")
    talk.c.toggle()
    talk.say("几点开会")
    until(lambda: ("told", "三点") in talk.shown and talk.results())


def test_the_ball_can_show_that_it_hears_something(talk):
    assert talk.c.level == 0
    talk.c.toggle()
    talk.c.ears.script = [[], []]
    talk.source.take(np.full((800, 1), 0.06, np.float32))
    until(lambda: talk.c.level > 0.4)
    talk.source.take(np.full((800, 1), 0.001, np.float32))
    until(lambda: talk.c.level == 0)


def test_an_agent_with_a_memory_gets_the_answer_as_it_is(talk):
    talk.c.agent.past = []
    talk.answers["帮我打开那个"] = TaskResult("ask", "打开哪个？")
    talk.c.toggle()
    talk.say("帮我打开那个")
    until(lambda: talk.results())
    talk.say("怎么没反应")
    until(lambda: talk.done == ["帮我打开那个", "怎么没反应"])


def test_the_sentence_after_a_stop_is_heard_even_if_the_stop_was_not_written_down(talk):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("停止", kind="keyword")                                 # only the small model noticed it: no sentence follows
    talk.idle()
    talk.gate.set()
    for _ in range(35):
        talk.say()                                                  # 1.75 s of silence
    talk.say("第二件")
    until(lambda: talk.done == ["第一件", "第二件"])


def test_what_is_said_while_it_looks_goes_to_the_running_task(talk):
    told, late = [], []
    talk.c.agent.interject = lambda t: told.append(t) or True
    talk.c.agent.unread = lambda: [late.pop()] if late else []
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("在上面")
    assert told == ["在上面"] and any("马上照你说的来" in x for _, x in talk.shown)
    late.append("打开浏览器")                                        # said just as it ended
    talk.gate.set()
    until(lambda: talk.done == ["第一件", "打开浏览器"])
    talk.agent = None


# ------------------------------------------------------------------ neither deaf nor too eager
def test_what_was_said_just_before_the_key_still_counts(talk):
    talk.c.ears.finish = lambda: [Heard("sentence", "打开记事本")]
    talk.c.toggle()
    talk.say("打开记事", kind="partial")
    talk.c.toggle()
    until(lambda: talk.done == ["打开记事本"])
    talk.c.toggle()
    talk.c.toggle()                                                  # nothing was being said this time
    until(lambda: talk.c._sound.empty())
    time.sleep(0.03)
    assert talk.done == ["打开记事本"]


def test_a_sentence_is_closed_soon_after_the_last_word(talk):
    talk.c.ears.finish = lambda: [Heard("sentence", "打开记事本")]
    talk.c.toggle()
    talk.c.ears.script = [[Heard("partial", "打开记事")]] + [[]] * 30
    for level in [0.05] + [0.0005] * 30:                             # 50 ms each
        talk.source.take(np.full((800, 1), level, np.float32))
    until(lambda: talk.done == ["打开记事本"] and not talk.c.ears.script)


def test_the_two_halves_of_a_sentence_come_together(talk):
    talk.c.toggle()
    talk.say("帮我把")
    talk.say("记事本打开")
    until(lambda: talk.done == ["帮我把 记事本打开"])


@pytest.mark.parametrize("text", ["我", "嗯嗯", "Okay", "对对"])
def test_a_filler_is_passed_over_but_may_be_an_answer(talk, text):
    talk.c.toggle()
    talk.answers["放点音乐"] = TaskResult("done", "要不要我放点轻音乐？")
    talk.say(text)
    talk.say("放点音乐")
    until(lambda: talk.done == ["放点音乐"] and not talk.c.busy)
    talk.say("好的")
    until(lambda: talk.done == ["放点音乐", "好的"])


def test_a_faint_voice_is_somebody_else_unless_it_asks_for_something(talk):
    talk.c.toggle()
    talk.c._usual.extend([0.02, 0.03, 0.02])

    def faint(text):
        talk.c.ears.script.append([Heard("sentence", text)])
        talk.source.take(np.full((800, 1), 0.002, np.float32))
        until(lambda: not talk.c.ears.script)
    faint("半夜谁敢吃这个")
    faint("打开记事本")
    until(lambda: talk.done == ["打开记事本"])
    assert ("passed", "声音很远：半夜谁敢吃这个") in talk.shown


def test_taking_it_back_ends_the_running_task(talk):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("第一件")                                                # out of impatience: it is being done
    talk.say("算了，不用了")
    talk.idle()
    time.sleep(0.03)
    assert talk.safety.log[0] == SafetyState.STOPPED.value and talk.done == ["第一件"]


def test_only_what_does_not_say_it_can_wait_may_change_the_running_task(talk):
    talk.c.toggle()
    talk.gate.clear()
    talk.say("第一件")
    until(lambda: talk.c.busy)
    talk.say("然后保存")
    assert not talk.c.something_else() and talk.c.waits_for_its_turn()
    talk.say("不对，点右边那个")
    assert talk.c.something_else()


def test_after_words_that_changed_nothing_the_task_goes_on_by_itself(talk):
    order = []

    def run(text):
        order.append(text)
        if text == "点选购":
            until(lambda: talk.c.something_else())
            return TaskResult("aside", "你又说了别的")
        return TaskResult("done", "快好了", goes_on=True)
    talk.c.agent.run, talk.c.agent.resume = run, lambda: (order.append("resume"), TaskResult("done", "完成"))[1]
    talk.c.toggle()
    talk.say("点选购")
    until(lambda: talk.c.busy)
    talk.say("那个按钮在哪里")
    until(lambda: order == ["点选购", "那个按钮在哪里", "resume"] and not talk.c.busy)
    assert talk.results() == ["快好了", "完成"] and talk.shown.count(("doing", "点选购")) == 1


class Loaded(Ears):
    """Writes down whatever comes: one sentence for each chunk."""

    def feed(self, samples):
        return [Heard("sentence", "打开记事本")]


def on_demand(talk, make):
    from speech.ears import EarsOnDemand
    talk.c.ears = EarsOnDemand(make)
    return talk.c.ears


def test_the_models_are_in_memory_only_while_the_voice_is_on(talk):
    import weakref
    made = []

    def make():
        ears = Loaded()
        made.append(weakref.ref(ears))
        return ears
    ears = on_demand(talk, make)
    assert not ears.loaded and not made                               # nothing is loaded before the voice is switched on
    for turn in (1, 2):
        talk.c.toggle()
        until(lambda: ears.loaded)
        talk.source.take(np.zeros((800, 1), np.float32))
        until(lambda: len(talk.done) == turn)
        talk.idle()
        talk.c.toggle()
        until(lambda: made[-1]() is None)                             # really gone, nobody holds it any more
        assert not ears.loaded and len(made) == turn


def test_what_is_said_while_the_models_load_is_not_lost(talk):
    from speech.conversation import LOADS
    gate = threading.Event()
    ears = on_demand(talk, lambda: gate.wait(5) and Loaded())
    talk.c.toggle()
    talk.source.take(np.zeros((800, 1), np.float32))
    assert talk.shown[-2:] == [("mic", "on"), ("waiting", LOADS)] and not ears.loaded and talk.done == []
    gate.set()
    until(lambda: talk.done == ["打开记事本"])
    assert talk.shown.count(("mic", "on")) == 2                       # shown again: now it really listens


def test_switched_off_while_loading_leaves_nothing_behind(talk):
    gate, begun = threading.Event(), threading.Event()

    def make():
        begun.set()
        gate.wait(5)
        return Loaded()
    ears = on_demand(talk, make)
    talk.c.toggle()
    talk.source.take(np.zeros((800, 1), np.float32))
    assert begun.wait(5)
    talk.c.toggle()
    gate.set()
    until(lambda: talk.c._sound.empty())
    time.sleep(0.05)
    assert not ears.loaded and talk.done == [] and talk.shown[-1] == ("mic", "off")


def test_models_that_cannot_be_loaded_are_reported_and_tried_again(talk):
    from speech.conversation import NO_EARS
    broken = [True]

    def make():
        if broken[0]:
            raise RuntimeError("no such file")
        return Loaded()
    on_demand(talk, make)
    talk.c.toggle()
    until(lambda: ("waiting", NO_EARS) in talk.shown)
    talk.c.toggle()
    broken[0] = False
    talk.c.toggle()
    talk.source.take(np.zeros((800, 1), np.float32))
    until(lambda: talk.done == ["打开记事本"])


class Slow(Loaded):
    """The last sentence is only written down when it is asked for."""

    def feed(self, samples):
        return [Heard("partial", "打开记事")]

    def finish(self):
        return [Heard("sentence", "打开记事本")]


@pytest.mark.parametrize("sleeps", [False, True])
def test_the_models_stay_until_the_last_words_are_written_down(talk, sleeps):
    ears = on_demand(talk, Slow)
    talk.c.toggle()
    until(lambda: ears.loaded)
    talk.source.take(np.zeros((800, 1), np.float32))
    until(lambda: ("hearing", "打开记事") in talk.shown)
    if sleeps:                                                            # sent to sleep: nothing new is begun
        talk.c.forget_last()
    talk.c.toggle()
    until(lambda: not ears.loaded)
    talk.idle()
    time.sleep(0.03)
    assert talk.done == ([] if sleeps else ["打开记事本"])
