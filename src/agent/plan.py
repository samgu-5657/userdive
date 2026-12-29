"""Turn a user's sentence into a plan made of a few known kinds of steps.

The model only ever returns data. Everything it returns is checked here against a closed list; what needs a
confirmation or must be refused is decided by this code, not by the model. Text from the screen never enters
the planning prompt, so a web page cannot add steps.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from model_client import user_message
from model_client.exceptions import ModelClientError

ACTIONS = ("open_app", "open_url", "copy_text", "type_text", "save", "click", "scroll", "switch_window", "close", "check_project", "tell", "delete", "send", "pay")
DANGEROUS = {"delete", "send", "pay"}
SLOTS = {"folder", "app", "url", "text", "target", "direction", "file", "recipient", "amount"}
REQUIRED = {"open_app": "app", "open_url": "url", "copy_text": "target", "check_project": "folder", "type_text": "text", "click": "target", "scroll": "direction", "tell": "text"}
# The first slot of each kind: a step may be written short, ["open_url", "example.com"]. Half the words, half the wait.
FIRST = {"open_app": "app", "open_url": "url", "copy_text": "target", "type_text": "text", "save": "file", "click": "target",
         "scroll": "direction", "switch_window": "app", "close": "app", "check_project": "folder", "tell": "text", "delete": "target", "send": "recipient",
         "pay": "recipient"}
DIRECTIONS = {"up", "down", "left", "right"}
MAX_STEPS = 8
COPIED = re.compile(r"\{copied(?: (\d+))?\}")            # where copied text goes: {copied}, or {copied 2} for the second
SECRET = re.compile(r"密码|口令|验证码|动态码|password|passcode|captcha|one.?time code|\botp\b", re.I)


def quoted(name: str) -> str:
    """In quotation marks, unless the user already put some."""
    return name if "“" in name or '"' in name else f"“{name}”"


class PlanError(Exception):
    """The model's answer is not a usable plan."""


@dataclass(frozen=True)
class Step:
    intent: str
    slots: dict = field(default_factory=dict)

    def describe(self) -> str:
        s = self.slots
        return {"open_app": f"打开{s.get('app')}", "open_url": f"打开网页 {s.get('url')}",
                "copy_text": f"抄下{quoted(s.get('target', ''))}",
                "type_text": f"写入文字（{len(s.get('text', ''))} 个字）", "save": f"保存{s.get('file', '')}",
                "click": f"点击{quoted(s.get('target', ''))}", "scroll": f"滚动（{s.get('direction')}）",
                "close": f"关闭{s.get('app') or s.get('target') or '当前窗口'}",
                "tell": "告诉你结果",
                "check_project": f"检查项目 {s.get('folder')}",
                "switch_window": f"切换到{s.get('app') or s.get('target')}", "delete": "删除", "send": "发送",
                "pay": "付款"}[self.intent]


@dataclass(frozen=True)
class Plan:
    kind: str                                # steps | ask | refuse | ignore (speech that was not meant for us)
    steps: tuple[Step, ...] = ()
    message: str = ""                        # the question, or why it is refused


PROMPT = """You turn one command of a computer user into JSON. You do not carry it out.

Kinds of steps ("intent") and their slots:
- open_app: app
- open_url: url (exactly the address the user gave; never invent one)
- copy_text: target (which text to take from the current window, in the user's words). Its content is unknown to you
- type_text: text (exactly what to write; {copied} stands for the text of the last copy_text, {copied 1}, {copied 2}
  for the first, second), target (field to write into, only if named), app (only if named)
- save: file (file name, only if named), app (only if named)
- click: target (the control, in the user's words, with its position or colour), app (window, only if named)
- scroll: direction (up, down, left or right)
- switch_window: app or target
- close: app (the window to close), or target "网页" for only the current web page or browser tab ("关闭这个网页"),
  or target "标签页" for the note just made. No slots: the current window
- check_project: folder (its name). Opens it in VS Code, looks for problems and sums it up, all in one step, changing
  nothing. {copied} then stands for the summary
- tell: text (says it to the user; {copied} after a copy_text). When the user asks what something on the screen says,
  or wants it read out: copy_text, then tell. Never answer from your own knowledge
- delete: file or target
- send: recipient, text, file, target
- pay: recipient, amount, target

Answer with one JSON object without any spaces and nothing else. Each step is a list: the kind, the value of its first slot
above, and only if there are more slots an object with them:
{"steps":[["open_url","example.com"],["copy_text","价格"],["type_text","{copied}",{"target":"备注框"}],["save"]]}
Use one step per action, in order, and nothing the user did not ask for.
If something needed is missing or it is unclear what is meant ("open that thing", "delete it", "send it to him"),
answer {"ask": "<one short question to the user, in the user's language>"} instead.
If the user wants you to enter a password or a verification code for them, answer {"refuse": true}.
Saving, scrolling and switching without further details refer to the current window: do not ask then.

Command: """
SPOKEN = """The command was heard through a microphone that stays on. The writing may contain mishearings.
If nothing in it asks for something to be done on a computer (people talking to each other, a video, half a sentence
without a request), answer {"ignore": true}.
Naming a button to press is always meant for the computer, however it is said ("你摁登录按钮", "按那个绿色的按钮"), also after
other words such as a text read aloud from the screen ("还没有开始，你按开始按钮"): only the request counts, as a click.
A mere name that could be a button ("登录", "刷新") without a verb for pressing it: ask whether to click it.
The first word is sometimes cut off or garbled ("b 浏览器", "闭记事本"). If you cannot tell whether something should be
opened or closed, ask. Never guess the verb.

Command: """


def _long(step):
    """A step written short, as the object it stands for. Whatever does not fit stays as it is and is refused later."""
    if not isinstance(step, list) or not step or step[0] not in FIRST:
        return step
    more = step[-1] if isinstance(step[-1], dict) else {}
    values = step[1:-1] if isinstance(step[-1], dict) else step[1:]
    if len(values) > 1 or (values and FIRST[step[0]] in more):
        return None
    return {"intent": step[0], "slots": {**({FIRST[step[0]]: values[0]} if values else {}), **more}}


def parse_plan(raw: str) -> Plan:
    """The last JSON object in the answer (the model may think aloud first), checked strictly."""
    data = None
    for m in re.finditer(r"\{", raw):
        try:
            data, _ = json.JSONDecoder().raw_decode(raw[m.start():])
        except ValueError:
            continue
        if isinstance(data, dict) and data.keys() & {"steps", "ask", "refuse", "ignore"}:
            break
        data = None
    if data is None:
        raise PlanError("no JSON plan in the answer")
    if data.get("ignore") is True:
        return Plan("ignore", message="听起来不是对我说的，没有执行。")
    if data.get("refuse") is True:
        return Plan("refuse", message="我不能替你输入密码或验证码，请你自己输入。")
    if isinstance(data.get("ask"), str) and data["ask"].strip():
        return Plan("ask", message=data["ask"].strip()[:200])
    steps = data.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise PlanError(f"a plan needs 1 to {MAX_STEPS} steps")
    out = []
    for s in map(_long, steps):
        if not isinstance(s, dict) or s.get("intent") not in ACTIONS or not isinstance(s.get("slots", {}), dict):
            raise PlanError("unknown kind of step")
        slots = {k: v for k, v in s.get("slots", {}).items() if v not in (None, "")}
        if not slots.keys() <= SLOTS or not all(isinstance(v, str) and len(v) <= 5000 for v in slots.values()):
            raise PlanError(f"bad slots for {s['intent']}")
        need = REQUIRED.get(s["intent"])
        if need and need not in slots:
            raise PlanError(f"{s['intent']} without {need}")
        if "direction" in slots and slots["direction"] not in DIRECTIONS:
            raise PlanError("bad direction")
        copies = sum(o.intent in ("copy_text", "check_project") for o in out)
        if any(not 1 <= int(n or copies) <= copies for n in COPIED.findall(slots.get("text", ""))):
            raise PlanError("text that was not copied before")
        out.append(Step(s["intent"], slots))
    return Plan("steps", tuple(out))


def review(text: str, plan: Plan) -> Plan:
    """Rules that hold whatever the model says."""
    for s in plan.steps:
        if s.intent == "type_text" and (SECRET.search(s.slots.get("target", "")) or SECRET.search(text)):
            return Plan("refuse", message="我不能替你输入密码或验证码，请你自己输入。")
    return plan


def web_address(url: str) -> str:
    """http(s) only, no user name or password inside."""
    u = url.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I):
        local = re.match(r"^(localhost|127\.0\.0\.1)(?=[:/]|$)", u, re.I)
        u = ("http://" if local else "https://") + u
    p = urlsplit(u)
    _ = p.port                               # "javascript:x", "ms-settings:x": not a port, raises ValueError
    if p.scheme.lower() not in ("http", "https") or not p.hostname or "@" in p.netloc or re.search(r"[\s\"<>\\^`{|}]", u):
        raise ValueError("not a web address")
    return u


# Only a goal is named and the way there has to be worked out. A long list of steps the user has already spelled out is
# no such thing: measured on long tasks, planning it took 5 s without thinking, 28 s with much, and was no better.
GOAL = re.compile(r"整理|比较|对比|分析|总结|归纳|规划|计划一下|安排一下|想办法|想个办法|想想|策略|怎么赢|玩|挑一?个|选出|找出|最(?:好|合适|便宜|划算|快)|研究")


# "那个" alone is vague, "那个刷新按钮" is not.
VAGUE = re.compile(r"[那这][个些](?:东西|文件夹?|文档|人|地方|窗口|页面|网址|按钮|图标)?(?:里面?|上)?(?:吧|呢|了|看看|\s|[，。])*(?:$|关|删|打开|发)|它|他|她|刚才|刚刚|上次|上一个|昨天|之前的|原来的|如果|要是|除非|不然|否则|或者|还是|除了|别的|其他|怎么|哪")


def depth(text: str) -> str:
    """How much to think about this command: "none", "some" or "full". Read off the wording, so it costs no time.
    A quick answer that turns out unsure moves up to "some" by itself (Interpreter.interpret)."""
    own = re.sub(r"[“\"「].*?[”\"」]|写上?.*?(?=[，。]|$)", "", text)       # without what is only to be written down
    own = re.sub(r"(?<=.{10})[，,；;](.*?)它", r"，\1", own)                     # "copy the number, put it there": clear enough
    if re.search(r"项目|代码|文件夹|vs ?code", own, re.I):         # looking through a project is a step of its own: nothing to work out
        own = re.sub(r"分析|总结|研究", "", own)
    return "full" if GOAL.search(own) else "some" if VAGUE.search(own) else "none"


class Interpreter:
    def __init__(self, client, *, max_tokens: int = 900, effort: str | None = "low", spoken: bool = False, quick: bool = False):
        """quick: the answer is started for the model, so it writes the plan at once instead of thinking aloud first
        (5.0 s -> 1.6 s per command). If that answer is unusable, or a question
        back to the user, the second try thinks: a needless question costs more time than thinking.
        depth() decides beforehand: vague commands are thought about, goals without a way there thoroughly."""
        self.client, self.max_tokens, self.quick = client, max_tokens, quick
        self.prompt = PROMPT.removesuffix("Command: ") + SPOKEN if spoken else PROMPT
        self.extra = {"chat_template_kwargs": {"reasoning_effort": effort}} if effort else None
        self.deep = {"chat_template_kwargs": {"reasoning_effort": "medium"}} if effort and quick else self.extra

    def _messages(self, text: str, hint: str = "", quick: bool = False) -> list[dict]:
        start = [{"role": "assistant", "content": "{"}] if quick else []
        return [user_message(self.prompt + json.dumps(text, ensure_ascii=False) + hint), *start]

    def guess(self, text: str):
        """A quick answer that can be thrown away: (cancel, result). result() is a Plan, or None if it needs thought."""
        if depth(text) != "none":
            return (lambda: None), (lambda: None)
        stream = self.client.stream_chat(self._messages(text, quick=True), max_tokens=self.max_tokens, extra=self.extra)

        def result() -> Plan | None:
            try:
                answer = stream.result().content
                plan = review(text, parse_plan(answer if answer.lstrip().startswith("{") else "{" + answer))
            except (PlanError, ModelClientError):
                return None
            return None if stream.cancelled or plan.kind == "ask" else plan
        return stream.cancel, result

    def interpret(self, text: str) -> Plan:
        """Raises PlanError after two unusable answers; model errors pass through."""
        last, asked, level = None, None, depth(text)
        for attempt in range(2):
            hint = "" if attempt == 0 or asked else "\n(Your last answer was not usable. Answer with the JSON object only.)"
            quick = self.quick and attempt == 0 and level == "none"
            r = self.client.chat(self._messages(text, hint, quick), max_tokens=self.max_tokens * (2 if level == "full" else 1),
                                 extra=self.deep if level == "full" else self.extra)
            answer = r.content if not quick or r.content.lstrip().startswith("{") else "{" + r.content
            try:
                plan = review(text, parse_plan(answer))
            except PlanError as e:
                last = e
                continue
            if not (quick and plan.kind == "ask"):
                return plan
            asked = plan
        if asked:
            return asked
        raise last
