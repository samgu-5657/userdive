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

ACTIONS = ("open_app", "open_url", "type_text", "save", "click", "scroll", "switch_window", "close", "delete", "send", "pay")
DANGEROUS = {"delete", "send", "pay"}
SLOTS = {"app", "url", "text", "target", "direction", "file", "recipient", "amount"}
REQUIRED = {"open_app": "app", "open_url": "url", "type_text": "text", "click": "target", "scroll": "direction"}
DIRECTIONS = {"up", "down", "left", "right"}
MAX_STEPS = 8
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
                "type_text": f"写入文字（{len(s.get('text', ''))} 个字）", "save": f"保存{s.get('file', '')}",
                "click": f"点击{quoted(s.get('target', ''))}", "scroll": f"滚动（{s.get('direction')}）",
                "close": f"关闭{s.get('app') or s.get('target') or '当前窗口'}",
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
- type_text: text (exactly what to write), target (field to write into, only if named), app (only if named)
- save: file (file name, only if named), app (only if named)
- click: target (the control, in the user's words, with its position or colour), app (window, only if named)
- scroll: direction (up, down, left or right)
- switch_window: app or target
- close: app (the window to close), or target "标签页" to close only the note or tab just made. No slots: the current window
- delete: file or target
- send: recipient, text, file, target
- pay: recipient, amount, target

Answer with one JSON object and nothing else:
{"steps": [{"intent": "...", "slots": {...}}]}
Use one step per action, in order, and nothing the user did not ask for.
If something needed is missing or it is unclear what is meant ("open that thing", "delete it", "send it to him"),
answer {"ask": "<one short question to the user, in the user's language>"} instead.
If the user wants you to enter a password or a verification code for them, answer {"refuse": true}.
Saving, scrolling and switching without further details refer to the current window: do not ask then.

Command: """
SPOKEN = """The command was heard through a microphone that stays on. The writing may contain mishearings.
If it is not meant for the computer (people talking to each other, a video, half a sentence without a request),
answer {"ignore": true}.
The first word is sometimes cut off or garbled ("b 浏览器", "闭记事本"). If you cannot tell whether something should be
opened or closed, ask. Never guess the verb.

Command: """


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
    for s in steps:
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


class Interpreter:
    def __init__(self, client, *, max_tokens: int = 900, effort: str | None = "low", spoken: bool = False):
        self.client, self.max_tokens = client, max_tokens
        self.prompt = PROMPT.removesuffix("Command: ") + SPOKEN if spoken else PROMPT
        self.extra = {"chat_template_kwargs": {"reasoning_effort": effort}} if effort else None

    def interpret(self, text: str) -> Plan:
        """Raises PlanError after two unusable answers; model errors pass through."""
        last = None
        for attempt in range(2):
            hint = "" if attempt == 0 else "\n(Your last answer was not usable. Answer with the JSON object only.)"
            r = self.client.chat([user_message(self.prompt + json.dumps(text, ensure_ascii=False) + hint)],
                                 max_tokens=self.max_tokens, extra=self.extra)
            try:
                return review(text, parse_plan(r.content))
            except PlanError as e:
                last = e
        raise last
