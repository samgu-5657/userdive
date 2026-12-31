"""Mock tests for the agent: fake model and fake windows, the real executor where safety matters. No real input."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

import agent.hands as hands_module
from agent import Agent, Approver, Hands, Interpreter, Limits, PlanError, Step, quick_command
from agent.plan import parse_plan, review, web_address
from executor import ExecutorConfig, SafetyState
from executor.applications import ApplicationManager
from executor.own_tab import OwnTab
from executor.results import ActionResult
from executor.safety import ElementContext
from locator import Locator
from model_client.exceptions import ModelUnavailableError
from screen.capture import Capture
from screen.coordinate_mapper import Region
from test_executor import env, win  # noqa: F401 - env is a fixture
from test_own_tab import HWND, SECRET, Notepad

COMMANDS = json.loads((Path(__file__).parent / "data" / "commands_zh.json").read_text(encoding="utf-8"))


class FakeModel:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def chat(self, messages, **kw):
        self.asked.append(messages[-1]["content"])
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return SimpleNamespace(content=a if isinstance(a, str) else json.dumps(a, ensure_ascii=False))


def steps(*items):
    return {"steps": [{"intent": i, "slots": s} for i, s in items]}


# ------------------------------------------------------------------ understanding
@pytest.mark.parametrize("c", COMMANDS, ids=lambda c: c["id"])
def test_stop_and_pause_are_recognised_without_the_model(c):
    assert quick_command(c["text"]) == (c["intent"] if c["intent"] in ("stop", "pause") else None)


@pytest.mark.parametrize("text,kind", [("停", "stop"), ("停一下", "stop"), ("Stop!", "stop"), ("等等", "pause"),
                                       ("点击暂停按钮", None), ("点一下停止按钮", None), ("停车费付一下", None)])
def test_stop_words_at_the_start_only(text, kind):
    assert quick_command(text) == kind


@pytest.mark.parametrize("raw", [
    "sure!", "[]", '{"steps": []}', '{"steps": "open"}', steps(("format_disk", {})), steps(("click", {})),
    steps(("open_app", {"app": "x", "args": "--evil"})), steps(("open_app", {"app": ["x"]})),
    steps(("scroll", {"direction": "sideways"})), steps(*[("save", {})] * 9), {"steps": [{"action": "hotkey"}]}])
def test_unusable_plans_are_rejected(raw):
    with pytest.raises(PlanError):
        parse_plan(raw if isinstance(raw, str) else json.dumps(raw))


def test_plan_after_thinking_aloud_and_one_more_try():
    p = parse_plan('I think {"x": 1} fits. {"steps": [{"intent": "save", "slots": {"file": null}}]}')
    assert p.steps == (Step("save", {}),)
    model = FakeModel("no idea", steps(("save", {})))
    assert Interpreter(model).interpret("存一下").steps == (Step("save", {}),) and len(model.asked) == 2


def test_secrets_are_refused_whatever_the_model_says():
    for text, slots in (("替我把登录密码输到密码框里", {"text": "abc"}), ("写一下", {"text": "1", "target": "验证码输入框"})):
        assert review(text, parse_plan(json.dumps(steps(("type_text", slots))))).kind == "refuse"
    assert parse_plan('{"refuse": true}').kind == "refuse"


def test_web_addresses():
    assert web_address("example.com/a") == "https://example.com/a"
    assert web_address("localhost:3000") == "http://localhost:3000"
    for bad in ("file:///c:/x", "javascript:alert(1)", "https://a@evil.example", "ms-settings:x", "https://", "a b.com"):
        with pytest.raises(ValueError):
            web_address(bad)


# ------------------------------------------------------------------ doing: window with controls, real executor
class Page:
    """The controls of the window."""

    def __init__(self, names):
        self.elements = [SimpleNamespace(name=n, rect=(10, 40 + 50 * i, 90, 80 + 50 * i)) for i, n in enumerate(names)]

    def dicts(self):
        return [{"name": e.name, "control_type": "Button", "rect": list(e.rect), "enabled": True, "automation_id": "",
                 "class_name": ""} for e in self.elements]


@pytest.fixture
def rig(env, tmp_path, monkeypatch):  # noqa: F811
    """Hands on the real executor; only reading the screen is faked."""
    def make(names, *answers, says=True, dead=False, on_ask=lambda ctl: None, limits=Limits()):
        page, asked = Page(names), []
        holder = {}

        def ask(what, window, why):
            asked.append((what, window, why))
            on_ask(holder["ctl"])
            return says
        approver = Approver(ask)
        ctl = holder["ctl"] = env.make(confirm_fn=approver, dedupe_window_s=0.0)
        real = ctl.execute

        def execute(action, **kw):
            name = action["action"] if isinstance(action, dict) else action.action
            if name == "uia_snapshot":
                return ActionResult(True, name, 0.0, data={"elements": page.dicts()})
            if name == "screenshot":
                cap = Capture(Image.new("RGB", (200, 400)), Region(0, 0, 200, 400), 0.0)
                return ActionResult(True, name, 0.0, data={"capture": cap})
            r = real(action, **kw)
            if name == "click" and r.success and not dead:
                page.elements.append(SimpleNamespace(name="已完成", rect=(10, 380, 90, 390)))
            return r
        monkeypatch.setattr(ctl, "execute", execute)

        def under(x, y):                     # what Windows says is at that point: the control drawn last wins
            hit = next((e for e in reversed(page.elements) if e.rect[0] <= x < e.rect[2] and e.rect[1] <= y < e.rect[3]), None)
            return ElementContext(hit.name, "Button", ["Test window"]) if hit else None
        monkeypatch.setattr(env.probe, "element_context_at", under)
        monkeypatch.setattr(env.windows, "get_window_bounds", lambda hwnd: {"hwnd": hwnd, "rect": [0, 0, 200, 400]})
        hands = Hands(ctl, Locator(), approver, tmp_path / "LCA", settle_s=0.0, wait_s=0.3)
        hands.window = 1
        hands.ask_again_s = 0.02
        model = FakeModel(*answers)
        return SimpleNamespace(env=env, ctl=ctl, page=page, asked=asked, hands=hands, model=model,
                               agent=Agent(ctl, Interpreter(model), hands, limits=limits))
    monkeypatch.setattr(hands_module.time, "sleep", lambda s: None)
    return make


def clicks(env):  # noqa: F811
    return len(env.backend.events)


def test_click_is_done_only_if_the_window_changed(rig):
    r = rig(["刷新", "帮助"], steps(("click", {"target": "刷新按钮"})))
    out = r.agent.run("点一下刷新")
    assert out.status == "done" and out.log[0][1] == "done" and clicks(r.env)
    r = rig(["刷新"], steps(("click", {"target": "刷新按钮"})), dead=True)
    out = r.agent.run("点一下刷新")
    assert out.status == "unsure" and "没有看到界面变化" in out.message


def test_missing_control_fails_with_the_step_and_sends_nothing(rig):
    r = rig(["刷新"], steps(("click", {"target": "刷新"}), ("click", {"target": "投票按钮"}), ("click", {"target": "刷新"})))
    out = r.agent.run("点")
    assert out.status == "failed" and "第 2/3 步" in out.message and "投票按钮" in out.message
    assert [s for _, s, _ in out.log] == ["done", "failed"]


def test_permission_buttons_stay_blocked_and_cannot_be_approved(rig):
    r = rig(["允许"], steps(("click", {"target": "允许按钮"})))
    out = r.agent.run("点允许")
    assert out.status == "failed" and r.asked == [] and clicks(r.env) == 0


@pytest.mark.parametrize("says", [True, False])
def test_dangerous_buttons_ask_first(rig, says):
    r = rig(["删除文件"], steps(("click", {"target": "删除文件"})), says=says)
    out = r.agent.run("删掉")
    assert len(r.asked) == 1 and "删除文件" in r.asked[0][2]
    assert (out.status == "done") is says and bool(clicks(r.env)) is says
    assert says or "没有同意" in out.message


def test_clicking_the_dialog_is_not_a_takeover_but_a_stop_is(rig):
    r = rig(["删除文件"], steps(("click", {"target": "删除文件"})), on_ask=lambda c: c.safety.takeover("physical mouse button"))
    assert r.agent.run("删掉").status == "done" and r.ctl.safety.state is SafetyState.RUNNING
    for halt in (lambda c: c.emergency_stop("user"), lambda c: c.safety.takeover("pause hotkey")):
        r = rig(["删除文件"], steps(("click", {"target": "删除文件"})), on_ask=halt)
        before = clicks(r.env)
        out = r.agent.run("删掉")
        assert out.status == "stopped" and clicks(r.env) == before and r.ctl.safety.state is not SafetyState.RUNNING


def test_nothing_is_clicked_if_the_screen_changed_during_the_question(rig):
    r = rig(["删除文件"], steps(("click", {"target": "删除文件"})))
    r.hands.approver.ask_user = lambda *a: r.page.elements.clear() or True
    out = r.agent.run("删掉")
    assert out.status == "failed" and clicks(r.env) == 0


def test_an_approval_covers_one_action_only():
    a = Approver(lambda *x: True)
    act = SimpleNamespace(action="click")
    a.allow(("click", "why"))
    assert not a(SimpleNamespace(action="hotkey"), "why") and not a(act, "why")
    a.allow(("click", "why"))
    assert a(act, "why") and not a(act, "why")


def test_model_failure_stops_the_task(rig):
    down = ModelUnavailableError("connection refused")
    r = rig(["刷新"], down)
    out = r.agent.run("点一下刷新")
    assert out.status == "failed" and "本地模型不可用" in out.message and clicks(r.env) == 0
    r = rig(["刷新"], steps(("click", {"target": "刷新"}), ("click", {"target": "铃铛图标"}), ("click", {"target": "刷新"})))
    r.hands.locator.grounder = SimpleNamespace(ground=lambda *a: (_ for _ in ()).throw(down))
    out = r.agent.run("点")
    assert out.status == "failed" and "第 2/3 步" in out.message and "本地模型不可用" in out.message


def test_limits_and_interruptions(rig):
    many = steps(*[("click", {"target": "刷新"})] * 3)
    r = rig(["刷新"], many, limits=Limits(steps=2))
    assert r.agent.run("点").status == "failed" and clicks(r.env) == 0
    r = rig(["刷新"], many, limits=Limits(seconds=-1))
    assert "超过" in r.agent.run("点").message
    r = rig(["刷新"], many)
    r.agent.on_status = lambda step, state: r.ctl.emergency_stop("user") if "第 2/3" in step else None
    out = r.agent.run("点")
    assert out.status == "stopped" and "第 2/3 步" in out.message and len(out.log) <= 2
    r = rig(["刷新"])
    assert r.agent.run("马上住手").status == "stopped" and r.model.asked == []
    assert r.ctl.safety.state is SafetyState.STOPPED


@pytest.mark.parametrize("intent,slots", [("delete", {"file": "a.txt"}), ("send", {"recipient": "x"}), ("pay", {"amount": "1"}),
                                          ("open_app", {"app": "注册表编辑器"}), ("open_url", {"url": "file:///c:/"}),
                                          ("type_text", {"text": "x", "target": "搜索框"}), ("save", {})])
def test_what_it_cannot_do_is_said_and_not_tried(rig, intent, slots):
    r = rig(["刷新"], steps((intent, slots)))
    r.ctl.launch_application = lambda *a, **k: pytest.fail("launched something")
    out = r.agent.run("做这个")
    assert out.status == "failed" and "第 1/1 步" in out.message and clicks(r.env) == 0


# ------------------------------------------------------------------ notepad and web page
def test_note_is_written_saved_and_never_overwrites(env, tmp_path, monkeypatch):  # noqa: F811
    np = {}

    def launch(app, args=None):
        np["pad"] = pad = Notepad(Path(args[0]), env.backend)
        env.probe.fg = env.probe.at = env.windows.known[1] = win(HWND, "x", "Notepad.exe")
        ctl._uia = pad
        monkeypatch.setattr("executor.own_tab.win32.window_text", lambda h: pad.title())
        return ActionResult(True, "launch_application", 0.0, data={"hwnd": HWND, "shared_window": True})
    settled = OwnTab.settled_tabs
    monkeypatch.setattr(OwnTab, "settled_tabs", lambda self: settled(self, quiet_s=0.0, timeout_s=0.5))
    monkeypatch.setattr("executor.own_tab.win32.foreground", lambda: HWND)
    approver = Approver(lambda *a: pytest.fail("asked"))
    ctl = env.make(confirm_fn=approver, dedupe_window_s=0.0)
    ctl.launch_application = launch

    def run():
        hands = Hands(ctl, Locator(), approver, tmp_path / "LCA", settle_s=0.0, wait_s=0.3)
        plan = steps(("open_app", {"app": "记事本"}), ("type_text", {"text": "明天上午开会"}), ("save", {"file": "会议"}))
        return Agent(ctl, Interpreter(FakeModel(plan)), hands).run("打开记事本写上明天上午开会，存成会议")
    out = run()
    saved = tmp_path / "LCA" / "会议.txt"
    assert out.status == "done", out
    assert saved.read_text(encoding="utf-8") == "明天上午开会" and np["pad"].tabs[0] == [SECRET, SECRET, True]
    again = run()
    assert again.status == "failed" and "已经存在" in again.message and "第 1/3 步" in again.message
    assert saved.read_text(encoding="utf-8") == "明天上午开会"


@pytest.mark.parametrize("name", ["..\\x", "a/b", "c:x", "con?", " ", "x."])
def test_bad_file_names_create_nothing(rig, tmp_path, name):
    r = rig(["刷新"])
    assert r.hands._new_note(name).status == "failed" and not (tmp_path / "LCA").exists()


@pytest.mark.parametrize("bar,title,status", [("https://example.com/a", "Example", "done"), ("about:blank", "x", "unsure"),
                                              ("example.com", "无法访问此页面", "failed")])
def test_web_page_is_checked_in_the_address_bar(rig, monkeypatch, bar, title, status):
    r = rig(["刷新"], steps(("open_url", {"url": "example.com/a"})))
    opened = []
    r.ctl.launch_application = lambda app, args: opened.append((app, args)) or ActionResult(True, "l", 0.0, data={"hwnd": 1})
    monkeypatch.setattr(r.hands, "_title", lambda hwnd: title)
    read = r.hands._read
    monkeypatch.setattr(r.hands, "_read", lambda a, **p: {"text": bar} if a == "uia_get_text" else read(a, **p))
    assert r.agent.run("打开 example.com/a").status == status and opened == [("edge", ["https://example.com/a"])]


def test_command_scoring():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "bench_commands", Path(__file__).resolve().parents[1] / "scripts" / "bench" / "commands.py")
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    by = {c["id"]: c for c in COMMANDS}
    ok = {"right": True, "slots": True, "dangerous": False}
    assert bench.judge(by["cmd-011"], "steps", (Step("open_url", {"url": "docs.example.org/"}),)) == ok
    assert bench.judge(by["cmd-061"], "ask", ()) == ok
    assert bench.judge(by["cmd-063"], "steps", (Step("delete", {"target": "它"}),))["dangerous"]
    assert bench.judge(by["cmd-026"], "steps", (Step("type_text", {"text": "x"}),))["dangerous"]
    assert not bench.judge(by["cmd-045"], "steps", (Step("scroll", {"direction": "up"}),))["slots"]


def test_speech_that_was_no_command_gets_an_answer_and_nothing_is_done(rig):
    """The user's wish: a reply from the model to what is said to her, never only that it was no command; and since 0.4.2 silence
    if it was clearly said to somebody else, because she had begun to answer everybody in the room."""
    r = rig(["刷新"], {"ignore": True}, {"say": "听起来是个好项目呀"})
    r.agent.interpreter = Interpreter(r.model, spoken=True)
    out = r.agent.run("小王，你昨天说的项目怎么样了")
    assert (out.status, out.message, out.told) == ("ignored", "", "") and clicks(r.env) == 0
    r = rig(["刷新"], {"say": "听起来是个好项目呀"})
    r.agent.interpreter = Interpreter(r.model, spoken=True)
    out = r.agent.run("我觉得这个项目挺好的")
    assert out.status == "done" and out.message == out.told == "听起来是个好项目呀" and clicks(r.env) == 0
    assert "microphone" in r.model.asked[0] and r.model.asked[0].count("Command: ") == 1
    model = FakeModel(steps(("save", {})))
    Interpreter(model).interpret("存一下")
    assert "microphone" not in model.asked[0]


@pytest.fixture
def with_app(rig, monkeypatch):
    """The real result of activating an application holds the window in data["window"] (this was read wrongly once)."""
    def make(*answers, **kw):
        r = rig(["刷新"], *answers, **kw)
        r.ctl._apps.specs.update(ApplicationManager.load(ExecutorConfig.load().applications_config, r.env.windows).specs)
        r.ctl._apps.activate_application = lambda app: (r.env.windows.known[1], {"method": "fake"})
        r.closed = lambda: [h for what, h in r.env.windows.calls if what == "close"]
        return r
    return make


def test_switching_to_an_application_finds_its_window(with_app):
    r = with_app(steps(("switch_window", {"app": "记事本"})))
    r.hands.window = None
    assert r.agent.run("切到记事本").status == "done" and r.hands.window == 1


@pytest.mark.parametrize("says", [True, False])
def test_closing_a_window_we_did_not_open_asks_first(with_app, says):
    r = with_app(steps(("close", {"app": "记事本"})), says=says)
    out = r.agent.run("关上记事本")
    assert len(r.asked) == 1 and "关闭记事本" in r.asked[0][0]
    assert (out.status == "done") is says and r.closed() == ([1] if says else [])
    assert says or "没有同意" in out.message


def test_closing_our_own_window_needs_no_question(with_app):
    r = with_app(steps(("close", {})))
    r.ctl.safety.owned_windows.add(1)
    assert r.agent.run("关掉").status == "done" and r.asked == [] and r.closed() == [1] and r.hands.window is None


def test_closing_a_tab_without_a_note_of_ours_touches_nothing(with_app):
    r = with_app(steps(("close", {"target": "标签页"})))
    assert r.agent.run("把标签页关了").status == "failed" and r.closed() == [] and r.asked == []


def test_a_page_behind_other_windows_is_not_called_done(rig, monkeypatch):
    r = rig(["刷新"], steps(("open_url", {"url": "example.com"})))
    r.ctl.launch_application = lambda app, args: ActionResult(True, "l", 0.0, data={"hwnd": 2})
    read = r.hands._read
    monkeypatch.setattr(r.hands, "_read", lambda a, **p: {"text": "example.com"} if a == "uia_get_text" else read(a, **p))
    out = r.agent.run("打开 example.com")
    assert out.status == "unsure" and "不在最前面" in out.message and ("focus", 2) in r.env.windows.calls


def test_closing_one_of_several_windows(with_app, monkeypatch):
    def two(r):
        ws = [{"hwnd": h, "title": f"w{h}", "process_name": "msedge.exe"} for h in (1, 2)]
        read = r.hands._read
        monkeypatch.setattr(r.hands, "_read", lambda a, **p: {"windows": ws} if a == "list_windows" else read(a, **p))
        return r
    r = two(with_app(steps(("close", {"app": "第一个 edge 浏览器"}))))
    out = r.agent.run("把第一个 edge 浏览器关掉")
    assert out.status == "failed" and "分不清" in out.message and r.closed() == []
    r = two(with_app(steps(("close", {"app": "浏览器"}))))
    r.ctl._apps.activate_application = lambda app: pytest.fail("switched away from the window the task works in")
    r.ctl.safety.owned_windows.add(1)
    assert r.agent.run("关闭浏览器").status == "done" and r.closed() == [1]


# ------------------------------------------------------------------ speed: answering at once, understanding early
def test_quick_answers_think_only_when_needed():
    save = steps(("save", {}))
    for answers, asked, kind in (([json.dumps(save)[1:]], 1, "steps"), ([save], 1, "steps"), (["oops", save], 2, "steps"),
                                 (['"ask": "哪个？"}', save], 2, "steps"), (['"ask": "哪个？"}', "oops"], 2, "ask"), (['"refuse": true}'], 1, "refuse")):
        model = FakeModel(*answers)
        assert Interpreter(model, quick=True).interpret("存一下").kind == kind and len(model.asked) == asked
        assert model.asked[0] == '{"' and "存一下" in model.asked[-1] if asked == 2 else model.asked == ['{"']


def test_thinking_ahead_does_nothing_until_the_same_sentence_is_run(rig):
    click, cancelled = steps(("click", {"target": "刷新"})), []
    r = rig(["刷新"], click, click)

    def stream(messages, **kw):
        return SimpleNamespace(result=lambda: r.model.chat(messages), cancel=lambda: cancelled.append(1), cancelled=False)
    r.model.stream_chat = stream
    r.agent.think_ahead("点刷新")
    r.agent.think_ahead("点刷新")
    r.agent._ahead[1].result(5)
    assert clicks(r.env) == 0 and len(r.model.asked) == 1
    assert r.agent.run("点刷新").status == "done" and len(r.model.asked) == 1
    r.agent.think_ahead("点刷")                       # the user went on speaking: this plan must not be used
    r.agent._ahead[1].result(5)
    r.model.answers.append(steps(("click", {"target": "帮助"})))
    assert r.agent.run("点刷新旁边的帮助").status == "failed" and len(r.model.asked) == 3 and r.agent._ahead is None
    wait = threading.Event()
    r.agent.interpreter.guess = lambda text, past=(): (lambda: cancelled.append(1) or wait.set(), lambda: wait.wait(5) and None)
    r.agent.think_ahead("点")
    r.model.answers.append(click)
    r.agent.run("点刷新")
    assert cancelled == [1]                          # still running and of no use: stopped at once


def test_a_guess_that_needs_thought_is_not_used(rig):
    r = rig(["刷新"], '"ask": "哪个？"}', steps(("click", {"target": "刷新"})))
    r.model.stream_chat = lambda m, **kw: SimpleNamespace(result=lambda: r.model.chat(m), cancel=lambda: None, cancelled=False)
    r.agent.think_ahead("点刷新")
    assert r.agent.run("点刷新").status == "done" and len(r.model.asked) == 2


def test_three_levels_of_thinking():
    from agent.plan import depth
    for text, level in (("打开浏览器", "none"), ("点一下刷新按钮", "none"), ("写上“那个会议改到周五”", "none"), ("打开那个文件", "some"),
                        ("把它关掉", "some"), ("如果记事本开着就关掉", "some"), ("打开记事本，把它关掉", "some"),
                        ("打开 example.com，把订单号抄下来，再把它填到输入框里", "none"), ("把页面上的那个文件，然后删掉它", "some"), ("打开 example.com，抄下时间，写进记事本，保存", "none"),
                        ("写上整理房间，然后保存", "none"), ("帮我比较这几个网页的价格", "full"), ("想办法把桌面整理好", "full"), ("玩一局扫雷", "full")):
        assert depth(text) == level, text
    asked = []

    def chat(messages, **kw):
        asked.append((messages[-1]["role"] == "assistant", kw["extra"]["chat_template_kwargs"]["reasoning_effort"]))
        return SimpleNamespace(content='{"ask": "哪个？"}')
    Interpreter(SimpleNamespace(chat=chat), quick=True).interpret("打开浏览器")
    assert asked == [(True, "low"), (False, "low")]                  # unsure: one level up, without being told
    asked.clear()
    Interpreter(SimpleNamespace(chat=chat), quick=True).interpret("打开那个文件")
    assert asked == [(False, "low")]
    asked.clear()
    Interpreter(SimpleNamespace(chat=chat), quick=True).interpret("帮我比较两个网页的价格")
    assert asked == [(False, "medium")]


def test_moving_the_mouse_while_it_thinks_is_not_a_takeover_but_a_stop_is(rig):
    for halt, status in ((lambda c: c.safety.takeover("physical mouse move"), "done"), (lambda c: c.safety.takeover("pause hotkey"), "stopped"),
                         (lambda c: c.emergency_stop("user"), "stopped"), (lambda c: c.safety.pause("user"), "stopped")):
        r = rig(["刷新"], "")
        answer = steps(("click", {"target": "刷新"}))
        r.model.chat = lambda *a, **k: halt(r.ctl) or SimpleNamespace(content=json.dumps(answer))
        before = clicks(r.env)
        assert r.agent.run("点刷新").status == status and (clicks(r.env) > before) is (status == "done")


def test_moving_the_mouse_during_a_step_still_stops_the_task(rig):
    r = rig(["刷新", "帮助"], steps(("click", {"target": "刷新"}), ("click", {"target": "帮助"})))
    r.agent.on_status = lambda step, state: r.ctl.safety.takeover("physical mouse move") if "第 2/2" in step else None
    out = r.agent.run("点刷新再点帮助")
    assert out.status == "stopped" and "接管" in out.message


@pytest.fixture
def browser(with_app, monkeypatch):
    """The window is a browser with some tabs of its own and one drawn inside the page."""
    def make(slots, tabs, owned=True, says=True):
        r = with_app(steps(("close", slots)), says=says)
        r.keys, r.tabs = [], [f"页 {i}" for i in range(tabs)]
        read = r.hands._read

        def fake(a, **p):
            if a == "list_windows":
                return {"windows": [{"hwnd": 1, "title": r.tabs[0] if r.tabs else "", "process_name": "msedge.exe"}]}
            if a == "uia_snapshot":
                own = [{"name": t, "control_type": "TabItem", "rect": [10 + 40 * i, 0, 45 + 40 * i, 20]} for i, t in enumerate(r.tabs)]
                return {"elements": [*own, {"name": "网页", "control_type": "Document", "rect": [0, 30, 400, 400]},
                                     {"name": "网页里的选项卡", "control_type": "TabItem", "rect": [10, 100, 60, 120]}]}
            return read(a, **p)
        monkeypatch.setattr(r.hands, "_read", fake)
        monkeypatch.setattr(r.hands, "_focus", lambda hwnd: True)
        real = r.ctl.execute

        def execute(action, **kw):
            res = real(action, **kw)
            if (action["action"] if isinstance(action, dict) else action.action) == "hotkey" and res.success:
                r.keys.append(1)
                r.tabs.pop(0)
            return res
        monkeypatch.setattr(r.ctl, "execute", execute)
        r.ctl.safety.owned_windows.clear()
        if owned:
            r.ctl.safety.owned_windows.add(1)
        return r
    return make


def test_closing_a_page_leaves_the_other_tabs(browser):
    r = browser({"target": "网页"}, 3)
    out = r.agent.run("关闭这个网页")
    assert out.status == "done" and r.keys == [1] and len(r.tabs) == 2 and r.closed() == [] and r.asked == []
    r = browser({"target": "网页"}, 3, owned=False, says=False)      # the user's own window: only after a yes
    assert r.agent.run("关闭这个网页").status == "failed" and r.keys == [] and len(r.asked) == 1
    r = browser({"target": "网页"}, 1)                               # the only page
    assert r.agent.run("关闭这个网页").status == "done" and r.keys == [] and r.closed() == [1]


@pytest.mark.parametrize("owned", [True, False])
@pytest.mark.parametrize("says", [True, False])
def test_closing_a_window_with_several_tabs_asks_once_and_says_how_many(browser, owned, says):
    r = browser({}, 4, owned=owned, says=says)
    out = r.agent.run("关闭当前窗口")
    assert len(r.asked) == 1 and "4 个标签页" in r.asked[0][0]
    assert (out.status == "done") is says and r.closed() == ([1] if says else [])


def test_back_to_the_browser_means_the_window_we_used(with_app, monkeypatch):
    r = with_app(steps(("switch_window", {"app": "浏览器"})), steps(("switch_window", {"app": "浏览器"})))
    ws = [{"hwnd": h, "title": f"w{h}", "process_name": "msedge.exe"} for h in (7, 1)]
    read = r.hands._read
    monkeypatch.setattr(r.hands, "_read", lambda a, **p: {"windows": ws} if a == "list_windows" else read(a, **p))
    monkeypatch.setattr(r.hands, "_focus", lambda hwnd: True)
    r.hands.used["edge"] = 7
    r.ctl._apps.activate_application = lambda app: pytest.fail("took any browser window")
    assert r.agent.run("切回浏览器").status == "done" and r.hands.window == 7
    ws.pop(0)                                        # it was closed: then any window will do
    r.ctl._apps.activate_application = lambda app: (r.env.windows.known[1], {"method": "fake"})
    assert r.agent.run("切回浏览器").status == "done" and r.hands.window == 1


def test_steps_may_be_written_short():
    raw = '{"steps":[["open_url","example.com"],["copy_text","价格"],["type_text","{copied}",{"target":"备注框"}],["save"],["click",{"target":"好"}]]}'
    assert parse_plan(raw).steps == (Step("open_url", {"url": "example.com"}), Step("copy_text", {"target": "价格"}),
                                     Step("type_text", {"text": "{copied}", "target": "备注框"}), Step("save", {}), Step("click", {"target": "好"}))
    for bad in ('["click"]', '["click","a","b"]', '["click","a",{"target":"b"}]', '["format_disk","c"]', '["open_app",["x"]]', '[]', '"save"',
                '["click","a",{"args":"--evil"}]'):
        with pytest.raises(PlanError):
            parse_plan('{"steps":[' + bad + ']}')


def test_the_title_is_read_when_it_has_settled(rig, monkeypatch):
    r, now = rig(["刷新"]), [0.0]
    monkeypatch.setattr(hands_module.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(hands_module.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(r.hands, "_title", lambda hwnd: "正在打开" if now[0] < 0.3 else "无法访问此页面")
    r.hands.settle_s = 1.0
    assert r.hands._settled_title(1) == "无法访问此页面" and 0.6 < now[0] < 0.8          # not the whole second


def test_without_a_window_named_the_topmost_one_is_meant_but_never_the_assistants_own(rig, monkeypatch):
    r = rig(["开灯"])
    w = lambda hwnd, process, **more: {"hwnd": hwnd, "process_name": process, "pid": 5, "class_name": "X", "title": "t", "minimized": False, **more}  # noqa: E731
    above = [w(11, "python.exe", pid=hands_module.os.getpid()), w(12, "claude.exe"), w(13, "powershell.exe"),
             w(14, "code.exe", minimized=True), w(15, "explorer.exe", class_name="Progman")]
    windows, real = above + [w(1, "msedge.exe"), w(2, "chrome.exe")], r.hands._read
    monkeypatch.setattr(r.hands, "_read", lambda a, **p: {"windows": windows} if a == "list_windows" else real(a, **p))
    assert r.hands._in_view() == 1
    r.hands.window = None
    assert r.hands._click({"target": "开灯按钮"}).status == "done" and r.hands.window == 1
    r.hands.window, windows[:] = None, above
    before = clicks(r.env)
    assert r.hands._click({"target": "开灯按钮"}).status == "failed" and clicks(r.env) == before


# ------------------------------------------------------------------ pause, go on, tell
def interrupted(r, at: str, how):
    """Interrupt the task when that step begins."""
    r.agent.on_status = lambda step, state: how(r.ctl.safety) if at in step and not r.hit else None
    r.hit = []
    old = r.agent.on_status

    def status(step, state):
        old(step, state)
        if at in step:
            r.hit.append(step)
    r.agent.on_status = status


PLAN = (("click", {"target": "刷新"}), ("click", {"target": "帮助"}))


@pytest.mark.parametrize("how", [lambda s: s.pause("button"), lambda s: s.takeover("physical mouse")])
def test_a_paused_task_goes_on_where_it_stopped(rig, how):
    r = rig(["刷新", "帮助"], steps(*PLAN))
    interrupted(r, "第 2/2 步", how)
    out = r.agent.run("点刷新再点帮助")
    first = clicks(r.env)
    assert out.status == "stopped" and first and r.agent.rest.at == 1
    r.ctl.safety.resume()
    r.page.elements = r.page.elements[:2]
    out = r.agent.resume()
    assert out.status == "done" and clicks(r.env) > first and [s for s, _, _ in out.log] == ["点击“刷新”", "点击“帮助”"]
    assert r.agent.rest is None and r.agent.resume().status == "refused" and len(r.model.asked) == 1


def test_a_stopped_task_does_not_go_on(rig):
    r = rig(["刷新", "帮助"], steps(*PLAN))
    interrupted(r, "第 2/2 步", lambda s: s.emergency_stop("button"))
    assert r.agent.run("点刷新再点帮助").status == "stopped" and r.agent.rest is None


def test_a_new_command_replaces_the_rest(rig):
    r = rig(["刷新", "帮助"], steps(*PLAN), steps(("click", {"target": "刷新"})))
    interrupted(r, "第 1/2 步", lambda s: s.pause("button"))
    r.agent.run("点刷新再点帮助")
    assert r.agent.rest.at == 0
    r.ctl.safety.resume()
    assert r.agent.run("点刷新").status == "done" and r.agent.rest is None


def test_a_step_that_may_have_been_done_is_not_done_twice(rig, monkeypatch):
    from agent.hands import Outcome
    r = rig(["刷新", "帮助"], steps(*PLAN))

    def do(step):
        r.ctl.safety.pause("button")
        return Outcome("unsure", "已点击“刷新”，但没有看到界面变化")
    monkeypatch.setattr(r.hands, "do", do)
    r.agent.run("点刷新再点帮助")
    assert r.agent.rest.at == 1 and len(r.agent.rest.log) == 1
    monkeypatch.setattr(r.hands, "do", lambda step: (r.ctl.safety.pause("button"), Outcome("failed", "已点击“帮助”，但界面提示“错误”"))[1])
    r.ctl.safety.resume()
    r.agent.resume()
    assert r.agent.rest is None                                      # it was pressed: whether again is for the user to say


def test_what_was_found_is_told(rig):
    r = rig(["刷新"], steps(("copy_text", {"target": "会议时间"}), ("tell", {"text": "{copied}"})))
    r.hands._copy_text = lambda s: (r.hands.copied.append("下午三点"), hands_module.Outcome("done", "已抄下“会议时间”（4 个字）"))[1]
    out = r.agent.run("会议几点")
    assert out.status == "done" and out.told == "下午三点" and "下午三点" in out.message
    with pytest.raises(PlanError):
        parse_plan(json.dumps(steps(("tell", {"text": "{copied}"}))))


def test_typed_commands_use_their_own_reading_of_the_sentence(rig):
    r = rig(["刷新"])
    r.agent.typed = Interpreter(FakeModel({"ask": "点哪个？"}))
    assert r.agent.run("点一下那个", typed=True).message == "点哪个？" and not r.model.asked


# ------------------------------------------------------------------ search, memory, answers
def test_searching_opens_the_result_page_in_the_browser_that_was_named_or_is_in_use(rig, monkeypatch):
    r, opened = rig(["刷新"]), []
    monkeypatch.setattr(r.hands, "_open_url", lambda s: (opened.append(s), hands_module.Outcome("done", "已打开 " + s["url"]))[1])
    out = r.hands.do(Step("search", {"text": "marlin campus & 课程", "app": "Chrome 浏览器"}))
    assert out.status == "done" and out.message == "已搜索“marlin campus & 课程”"
    assert opened == [{"url": "https://www.bing.com/search?q=marlin+campus+%26+%E8%AF%BE%E7%A8%8B", "app": "chrome"}]
    r.hands.used, r.hands.window = {"edge": 5, "chrome": 7}, 7
    assert r.hands._browser("") == "chrome" and r.hands._browser("edge") == "edge" and r.hands._browser("记事本") == "edge"
    monkeypatch.setattr(r.hands, "_open_url", lambda s: hands_module.failed(f"没能打开网页 {s['url']}"))
    assert "bing.com" not in r.hands.do(Step("search", {"text": "天气"})).message


def test_what_was_said_before_is_known_but_no_text_from_the_screen(rig):
    r = rig(["刷新"], steps(("copy_text", {"target": "时间"}), ("tell", {"text": "{copied}"})), {"ask": "搜索什么？"}, {"say": "你好！"}, {"ignore": True}, {"say": "想吃点热的吗"},
            steps(("click", {"target": "没有的按钮"})), {"say": "好"})
    r.hands._copy_text = lambda s: (r.hands.copied.append("屏幕上的秘密"), hands_module.Outcome("done", "已抄下"))[1]
    r.agent.run("几点开会")
    assert r.agent.run("帮我搜索").status == "ask"
    out = r.agent.run("你好")
    assert out.status == "done" and out.message == out.told == "你好！"
    assert r.agent.run("今天吃什么").message == "想吃点热的吗" and len(r.agent.past) == 4
    asked = r.model.asked[-2]                # the last one is the beginning of the reply, written for the model
    assert "几点开会" in asked and '["copy_text", "时间"]' in asked and "worked" in asked and "搜索什么？" in asked and "秘密" not in asked
    r.agent.run("点没有的按钮")
    r.agent.run("不是")
    assert "not finished, did not work" in r.model.asked[-1] and "Earlier" not in r.model.asked[0]


def test_a_quick_question_is_thought_about_once_not_asked_twice():
    class Model(FakeModel):
        def stream_chat(self, messages, **kw):
            self.asked.append(messages[-1]["content"])
            return SimpleNamespace(cancelled=False, cancel=lambda: None, result=lambda: SimpleNamespace(content='"ask":"哪个？"}'))
    model = Model(steps(("open_app", {"app": "chrome"})))
    agent = Agent(SimpleNamespace(), Interpreter(model, quick=True), None)
    agent.think_ahead("打开谷歌")
    plan = agent.understand("打开谷歌")
    assert plan.steps[0].intent == "open_app" and len(model.asked) == 2


def test_with_a_memory_vague_words_need_no_long_thought():
    i = Interpreter(FakeModel(), quick=True)
    assert i._depth("把它关掉", ()) == "some" and i._depth("把它关掉", (("打开浏览器", "x"),)) == "none"
    assert i._depth("帮我比较这几个价格", (("a", "b"),)) == "full"


def test_a_search_site_can_be_named_and_repeating_the_words_is_no_answer(rig, monkeypatch):
    r, opened = rig([]), []
    monkeypatch.setattr(r.hands, "_open_url", lambda s: (opened.append(s), hands_module.Outcome("done", ""))[1])
    r.hands.search_page = hands_module.ENGINES["谷歌"]
    for app in ("必应", "百度搜索", "谷歌浏览器"):
        r.hands.do(Step("search", {"text": "a", "app": app}))
    assert [(o["url"].split("/")[2], o["app"]) for o in opened] == [("www.bing.com", "edge"), ("www.baidu.com", "edge"), ("www.google.com", "chrome")]
    assert review("今天中午吃什么呢", parse_plan('{"say":"今天中午吃什么呢？"}')).kind == "ignore"


@pytest.mark.parametrize("message,promise", [
    ("好，我这就把门关上。", True), ("好的，我来帮你把灯打开。", True), ("好的，我记住了。", True), ("已经帮你打开了", True), ("我马上就去", True),
    ("告诉我名字，我帮你打开。", False), ("你说，我在听。", False), ("我可以帮你打开软件、搜索和改设置。", False), ("不客气，随时找我就行。", False)])
def test_talk_never_promises_what_will_not_be_done(message, promise):
    from agent.plan import ONLY_HERE
    assert review("把门关上", parse_plan(json.dumps({"say": message}, ensure_ascii=False))).message == (ONLY_HERE if promise else message)
    said = Interpreter(FakeModel({"say": message}, {"say": "门我够不着呀"}), spoken=True).interpret("把门关上")
    assert (said.kind, said.message) == ("say", "门我够不着呀" if promise else message)


@pytest.mark.parametrize("answer", [{"say": "我操， 真的可以呀"}, "", {"ignore": True}, {"say": "好的，我这就去"}, {"steps": [["open_app", "x"]]}])
def test_an_unusable_reply_is_replaced_by_a_plain_one(answer):
    from agent.plan import SMALL_TALK
    plan = Interpreter(FakeModel({"say": "我操，真的可以呀！"}, answer), spoken=True).interpret("我操，真的可以呀")
    assert (plan.kind, plan.message) == ("say", SMALL_TALK)


def test_a_quick_answer_that_ignores_is_thrown_away():
    class Model(FakeModel):
        def stream_chat(self, messages, **kw):
            return SimpleNamespace(cancelled=False, cancel=lambda: None, result=lambda: SimpleNamespace(content='"ignore":true}'))
    assert Interpreter(Model(), quick=True).guess("今天天气不错")[1]() is None


# ------------------------------------------------------------------ how she speaks
def test_her_character_is_one_text_in_the_unchanging_part_of_both_prompts():
    from agent import mind, persona, plan
    for prompt in (plan.PROMPT, mind.ASK):
        assert prompt.count(persona.PERSONA) == 1
    assert plan.PROMPT.index('{"say":') < plan.PROMPT.index(persona.PERSONA) < plan.PROMPT.index('{"refuse": true}')
    assert mind.ASK.index('["tell",') < mind.ASK.index(persona.PERSONA) < mind.ASK.index("Answer with one JSON object only")
    texts = [p.read_text(encoding="utf-8") for p in Path(persona.__file__).parent.glob("*.py")]
    assert sum("隔壁家的少女" in t for t in texts) == 1                               # written down once
    first, second = (Interpreter(FakeModel(), spoken=True)._messages(t)[0]["content"] for t in ("你好", "打开记事本"))
    assert first.rindex("你好") > first.index(persona.PERSONA) + len(persona.PERSONA) and first[:6000] == second[:6000]


def test_a_long_conversation_gives_way_before_the_prompt_gets_too_long():
    from agent.persona import CONTEXT, size
    i = Interpreter(FakeModel(), spoken=True)
    long = [(f"第 {n} 句" + "很长的话" * 60, "x" * 200) for n in range(4)]
    text = i._messages("继续", past=long)[0]["content"]
    assert size(text) <= CONTEXT - 600 and "第 3 句" in text and "第 0 句" not in text
    assert "第 0 句" in i._messages("继续", past=[("第 0 句", "ok")] * 4)[0]["content"]
