"""Turn a user's sentence into a plan made of a few known kinds of steps.

The model only ever returns data. Everything it returns is checked here against a closed list; what needs a
confirmation or must be refused is decided by this code, not by the model. Text from the screen never enters
the planning prompt, so a web page cannot add steps.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlsplit

from model_client import user_message
from model_client.exceptions import ModelClientError

from speech.chatter import asks_for_something

from .persona import PERSONA, room, size

ACTIONS = ("open_app", "open_url", "search", "copy_text", "type_text", "save", "click", "scroll", "switch_window", "close", "check_project", "tell", "press", "see", "sound", "window", "open_folder", "settings", "remind", "screenshot", "play", "delete", "send", "pay")
DANGEROUS = {"delete", "send", "pay"}
SLOTS = {"key", "action", "when", "folder", "app", "url", "text", "target", "direction", "file", "recipient", "amount"}
REQUIRED = {"open_app": "app", "open_url": "url", "search": "text", "copy_text": "target", "check_project": "folder", "type_text": "text", "click": "target", "scroll": "direction", "tell": "text", "press": "key", "sound": "action",
            "window": "action", "open_folder": "folder", "settings": "text", "remind": "when"}
# The first slot of each kind: a step may be written short, ["open_url", "example.com"]. Half the words, half the wait.
FIRST = {"open_app": "app", "open_url": "url", "search": "text", "copy_text": "target", "type_text": "text", "save": "file", "click": "target",
         "scroll": "direction", "switch_window": "app", "close": "app", "check_project": "folder", "tell": "text", "press": "key", "see": "text", "sound": "action", "window": "action", "open_folder": "folder", "settings": "text", "remind": "when", "screenshot": "file", "play": "text", "delete": "target", "send": "recipient",
         "pay": "recipient"}
SECOND = {"type_text": "target", "send": "text", "open_url": "app", "search": "app"}          # only where it can mean nothing else
DIRECTIONS = {"up", "down", "left", "right"}
MAX_STEPS = 8
SOUNDS = {"up": "调高音量", "down": "调低音量", "mute": "静音或取消静音", "play": "播放或暂停", "next": "下一首", "previous": "上一首"}
WINDOWS = {"maximize": "窗口最大化", "minimize": "窗口最小化", "restore": "窗口还原", "desktop": "显示桌面"}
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
                "search": f"在网上搜索{quoted(s.get('text', ''))}",
                "copy_text": f"抄下{quoted(s.get('target', ''))}",
                "type_text": f"写入文字（{len(s.get('text', ''))} 个字）", "save": f"保存{s.get('file', '')}",
                "click": f"点击{quoted(s.get('target', ''))}", "scroll": f"滚动（{s.get('direction')}）",
                "close": f"关闭{s.get('app') or s.get('target') or '当前窗口'}",
                "tell": "告诉你结果", "press": f"按{s.get('key')}", "sound": SOUNDS.get(s.get("action", ""), f"把音量调到 {s.get('action')}"),
                "window": WINDOWS.get(s.get("action", ""), "调整窗口"), "open_folder": f"打开文件夹 {s.get('folder')}",
                "settings": f"打开设置：{s.get('text')}", "remind": f"到时提醒你：{s.get('text') or '时间到了'}", "screenshot": "截图", "play": "自己玩这个游戏", "see": "看着屏幕接着做",
                "check_project": f"检查项目 {s.get('folder')}",
                "switch_window": f"切换到{s.get('app') or s.get('target')}", "delete": "删除", "send": "发送",
                "pay": "付款"}[self.intent]


@dataclass(frozen=True)
class Plan:
    kind: str                                # steps | ask | say | refuse | drop (the interrupted task) | ignore (not said to her; with a message:
                                             # no command and no usable answer, Interpreter._reply makes one)
    steps: tuple[Step, ...] = ()
    message: str = ""                        # the question, the answer, or why it is refused


PROMPT = """You turn one command of a computer user into JSON. You do not carry it out.

Kinds of steps ("intent") and their slots:
- open_app: app (any program: 微信, Word, 计算器, 设置, Steam …)
- settings: text (what it is about: 蓝牙, 深色模式, 亮度, 壁纸, 默认浏览器, 开机启动 …). Opens that page of the Windows settings.
  To change something there: settings, then see. Not for the volume, that is sound; not for a program's own settings, that
  is see. Also for questions about this computer ("我电脑什么配置": 系统信息)
- remind: when (minutes from now such as "10", or a time such as "18:30"), text (what about)
- screenshot (no slots): saves a picture of the screen
- play: text (what the user says about it: rules, how many rounds). You play the game that is on the screen by yourself, until the
  round is over, only if the user wants YOU to play ("你来玩", "帮我玩这个", "自己玩一局扫雷"). If a game is named, open_app before it.
  The practice range ("打靶场", "练枪", "打30个人头") opens by itself: only play, with all the user's words as text.
  To open a game for the user is only open_app; a single move the user names is a click or a key
- open_folder: folder (下载, 文档, 桌面, or one inside them)
- open_url: url (exactly the address the user gave; never invent one), app (browser, only if named)
- search: text (what to look for on the internet), app (browser, only if named). It opens the browser by itself. Also for a
  web site named without its address ("打开知乎"), and for weather, news, prices and other things that change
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
- press: key (enter, escape, tab, backspace, up, down; end for the bottom of a page, home for its top; back and forward in the browser, refresh, new_tab, next_tab,
  reopen_tab, zoom_in and zoom_out for bigger or smaller text, fullscreen, find, copy, select_all, undo)
- sound: action (up, down, mute, play for play or pause, next, previous, or a loudness such as "30"): music and volume
- window: action (maximize, minimize, restore, desktop to show the desktop)
- see (no slots, always the last step): look at the screen and go on from there, move by move, with the user's own words in
  mind. For everything where the next move depends on what the screen shows, and for whatever no other kind fits: "点开第一个
  结果", "找到我的课程表", "看看哪个最便宜", "帮我登录进去", "这个页面讲了什么", "关掉这个弹窗", "选 2140 那门课". Before it, open or
  search what it needs, or scroll if the user says where to look. "This", "here" and "the page" mean what is on the screen:
  look instead of asking ("这个英文是什么意思", "下载这个文件")
  Not for what is already clear: a button or link the user names is a click, words to write are type_text (without target
  they go into the note), opening something "to have a look" is only open_app or open_url. Never for paying, sending or
  deleting: those have their own kinds. To write something named into a note it is not needed: that is
  copy_text (it finds the text on the page by itself), open_app 记事本, type_text with {copied}, save
- delete: file or target
- send: recipient, text, file, target
- pay: recipient, amount, target

Answer with one JSON object without any spaces and nothing else. Each step is a list: the kind, the value of its first slot
above, and only if there are more slots an object with them:
{"steps":[["open_url","example.com"],["copy_text","价格"],["type_text","{copied}",{"target":"备注框"}],["save"]]}
Use one step per action, in order, and nothing the user did not ask for.
Words listed under "On the screen now" are the user's own words that also stand there. Opening or choosing such a thing
means that one: {"steps":[["see"]]}, not a search and not a program of that name, unless they say to search.
To get rid of a window, page or tab, however it is said ("删了", "去掉", "叉掉", "不要了"), is close.
If the user is unclear but something is on the screen, do not ask: see can look first and find out what is meant.
Only if something needed is missing and the screen cannot help ("send it to him", "delete that file"),
answer {"ask": "<one short question to the user, in the user's language>"} instead.
If the user only talks to you, or asks something you can answer without the screen and the internet (what you can do, the
time, arithmetic, a translation, general knowledge), answer {"say": "<short answer, in the user's language>"} instead. You
are the assistant on this computer. You can open programs, folders and web pages, search the internet, press buttons and
keys, scroll, find things on the screen step by step, change Windows settings, copy texts, write notes, remind the user, and
control music, volume and windows. You cannot delete, send or pay.
""" + PERSONA + """So much for the wording. The choice of steps stays strict: a button the user names or describes is a click; looking at, going to or going back
to a window is switch_window; "that", "over there", "one more" without anything on the screen or said before is a question ({"ask"}),
never a see or a guess.
If the user wants you to enter a password or a verification code for them, answer {"refuse": true}.
Do not ask what the program finds out by itself:
- Saving, scrolling and switching without further details refer to the current window. Words to write without a place go where the
  cursor is: type_text without target, also "at the beginning" or "把这几个字输进去".
- delete, send and pay are never done, only named: always answer with that step, whatever is missing, without a question and without
  a refusal ("给小王发一句你好": {"steps":[["send","小王",{"text":"你好"}]]}). A send or pay button is send or pay, not a click.
- The save button of a document is save. "The window before" is switch_window with target "上一个窗口".
No see after a step that already does it all: "打开设置看看", "切到微信看一眼", "往上翻一点看看" are one step. A see follows only if
something on the screen has to be found, chosen, read or answered.

Command: """
SPOKEN = """The command was heard through a microphone that stays on. The writing may contain mishearings.
First decide who is meant. Other people and videos are heard too. Answer {"ignore":true}, and nothing else, if the words
- address another person: a name or a relative ("小明，作业写完了没有", "爸，门锁了吗"), what only people do ("我去接你", "一起吃饭吗")
- end or lead a phone call ("那先这样，回头聊"), or come from a video or a broadcast ("大家好，我是…", "别忘了点赞关注")
- tell a third person about you, as 他, 她 or 它 ("它听不懂的", "他找不到那个按钮")
You are not that person, so do not answer in their place and do not say who you are. But whoever says "you" and means a
computer or an assistant ("你能做什么", "怎么这么慢"), tells you how they feel, thanks you or asks for something, means you.
If you are meant but nothing in it asks for something to be done on a computer (small talk, praise, swearing, half a
sentence without a request), never make steps of it, and do not ask what to do. Just say something back, like a
friend who is in the room: {"say": "<one short, natural sentence in Chinese that fits what was said>"}. Do not repeat the
words, do not say that they were not meant for you, and do not claim to have done or seen anything. Nothing will be done after
such an answer, so never promise it ("我这就…", "我来帮你…", "记住了"); a door in the room you cannot reach. But a button ("按钮") is
always one on the screen, also "开灯按钮": a click. And two or three words that could be the name of a button ("开灯", "抽奖") are
not small talk: ask whether to click it.
A question or a complaint to you ("你能做什么", "怎么没反应") gets a real answer.
A wish about music, volume, windows, pages or programs is a command ("把音乐暂停一下", "换下一首歌", "声音大一点", "字太小了",
"屏幕太亮了", "十分钟后叫我"). So is a complaint or a wish that one of the steps would settle: "太吵了" is quieter, "我想记点东西" opens
Notepad.
Naming a button to press is always meant for the computer, however it is said ("你摁登录按钮", "按那个绿色的按钮"), also after
other words such as a text read aloud from the screen ("还没有开始，你按开始按钮"): only the request counts, as a click.
If the last thing in the conversation is not finished or only seems done, short remarks go on with it: "我登录了", "在上面", "再往下",
"不是这个", "继续找", a name or a number. Answer {"steps":[["see"]]}, or first scroll the way the user says and then see.
Otherwise a mere name that could be a button ("登录", "刷新") without a verb for pressing it: ask whether to click it.
Words are sometimes garbled, above all at the beginning and where Chinese and English are mixed. If the rest says clearly
what is wanted ("bowel that chrome 里面搜索天气": search), do that. Only if you cannot tell whether something should be opened
or closed ("b 浏览器", "闭记事本"), ask: never guess that.
Questions and answers to the user are always in Chinese.

Command: """


NEEDED = """
(You wanted to ask: %s
Is the question needed? The program can look at the screen by itself: "this", "that one", "here", what is written there, which page or
site is open, are all found by {"steps":[["see"]]}. Opening a program needs no question either, whatever comes after it. Answer with the
steps then. Keep the question only if it would remain after looking: to whom, which of several files, what to write.)"""
TALK = """
(Nothing is to be done now. Answer only {"say": "<one short sentence that fits>"}: no steps, no promise, not the user's own words.)"""
SMALL_TALK = "我在呢，你说。"
# Words are all that follows a "say": a promise in it would be a lie, whatever the model means by it.
PROMISE = re.compile(r"我(?:这就|马上就?|现在就|立刻)|(?:^|[，。！ ])(?:好的?|行|没问题)[，,！ ]*我(?:来|去|会)?(?:帮|给|替)你|我(?:已经|都|会)?记(?:住|下)了|已经?(?:帮|给|替)你")
ONLY_HERE = "这个我还没有做。电脑上的事，请直接说要我做什么；房间里的东西我动不了。"


def _long(step):
    """A step written short, as the object it stands for. Whatever does not fit stays as it is and is refused later."""
    if not isinstance(step, list) or not step or step[0] not in FIRST:
        return step
    more = step[-1] if isinstance(step[-1], dict) else {}
    values = step[1:-1] if isinstance(step[-1], dict) else step[1:]
    names = [n for n in (FIRST[step[0]], SECOND.get(step[0])) if n]           # the second slot is sometimes written without its name
    if len(values) > len(names) or any(n in more for n in names[:len(values)]):
        return None
    return {"intent": step[0], "slots": {**dict(zip(names, values)), **more}}


def parse_plan(raw: str) -> Plan:
    """The last JSON object in the answer (the model may think aloud first), checked strictly."""
    data = None
    for m in re.finditer(r"\{", raw):
        try:
            data, _ = json.JSONDecoder().raw_decode(raw[m.start():])
        except ValueError:
            continue
        if isinstance(data, dict) and data.keys() & {"steps", "ask", "say", "refuse", "ignore", "drop"}:
            break
        data = None
    if data is None:
        raise PlanError("no JSON plan in the answer")
    if data.get("drop") is True:
        return Plan("drop")
    if data.get("ignore") is True:
        return Plan("ignore")
    if data.get("refuse") is True:
        return Plan("refuse", message="我不能替你输入密码或验证码，请你自己输入。")
    if isinstance(data.get("ask"), str) and data["ask"].strip():
        return Plan("ask", message=data["ask"].strip()[:200])
    if isinstance(data.get("say"), str) and data["say"].strip():
        return Plan("say", message=data["say"].strip()[:500])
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
        if s["intent"] == "see":
            break                            # it goes on by itself until everything is done
    return Plan("steps", tuple(out))


# "… 看看" at the end: they want to look themselves.
THEY_LOOK = re.compile(r"(?:看看?|看一?[看眼下]|瞧瞧|瞅瞅)[吧啊呀。！!\s]*$")
ONE_STEP = {"open_app", "open_url", "switch_window", "scroll", "settings", "open_folder", "click", "save"}
# What the first step can do by itself. Two of these, and there is more to do.
WISHES = re.compile(r"打开|点开|点击|点|按|敲|切|跳|返回|回到|回|翻|滚|滑|拉|保存|存|\b(?:open|click|press|go|switch|scroll|save)\b", re.I)
# Only one of these, and opening something is not all of it: somebody wants to know, find, choose or change something there.
MORE = re.compile(r"关|选|挑|找|写|输|填|发|搜|查|登|改|调|设(?!置)|读|念|讲|告诉|下载|播放|放|买|比|删|里面?的|里有|中的|有没有|有什么|哪|什么|多少|几|怎么|吗|最"
                  r"|\b(?:close|choose|select|find|write|type|send|search|log|sign|change|read|tell|play|what|which|how|if|any)\b", re.I)


def one_wish(text: str) -> bool:
    """Asks for one thing only, or for one thing "看看". A second clause or a number is a hint where to look: more than one thing."""
    if re.search(r"[，,；;。]\s*\S|[零〇一二三四五六七八九幺]{3,}|(?<![\w./:])\d{2,}(?![\w./:])", text):
        return False
    names = re.sub(r"[“\"「].*?[”\"」]|\S+\.\S+|按钮|下拉|文件夹|窗口|设置", "", text)
    return not MORE.search(names) and len(WISHES.findall(re.sub(r"(?:去|来)?(?:看看?|看一?[看眼下]|瞧瞧|瞅瞅|一下)", "", names))) <= 1


BROWSER = re.compile(r"(?:用|在|打开|\b(?:use|with|in|open)\b)\s*(?:我的|谷歌的?)?\s*(?<![a-z])(chrome|edge)(?![a-z])|(?<![a-z])(chrome|edge)(?![a-z])\s*(?:浏览器)?(?:里|上|中|打开|搜)", re.I)
SITE = re.compile(r"(?:打开|进入?|去|上|\bopen\b|\bgo to\b).{1,40}(?:官网|官方网站|网站|主页|首页|website|web site|home ?page)[吧了一下。\s]*$", re.I)


NOTES = re.compile(r"记事本|笔记|记下|记到|记一|抄|写下|备忘|保存|存到|\b(?:notepad|notes?|write down)\b", re.I)
SEARCH_BOX = re.compile(r"搜索[框栏]|搜索的框|search (?:box|bar|field)", re.I)


def _on_the_page(text: str, steps: tuple[Step, ...]) -> tuple[Step, ...]:
    """Words to write without a place go into a new note. After a web page was opened, and if nobody speaks of a note, they belong on that
    page: into its search field if the user says so, else the mind finds the place."""
    web = False
    for i, s in enumerate(steps):
        if s.intent in ("open_url", "search"):
            web = True
        elif s.intent in ("open_app", "check_project"):
            web = False
        elif s.intent == "type_text" and web and not {"target", "app"} & s.slots.keys() and not COPIED.search(s.slots["text"]) and not NOTES.search(text):
            if not SEARCH_BOX.search(text):
                return (*steps[:i], Step("see"))
            steps = (*steps[:i], Step("type_text", {**s.slots, "target": "搜索框"}), *steps[i + 1:])
    return steps


def review(text: str, plan: Plan) -> Plan:
    """Rules that hold whatever the model says."""
    same = lambda t: re.sub(r"\W", "", t)  # noqa: E731
    if plan.kind == "say" and same(plan.message) == same(text) and len(same(text)) > 5:
        return Plan("ignore", message=SMALL_TALK)                # it only repeated what it heard: no answer
    if plan.kind == "say" and PROMISE.search(plan.message):
        return Plan("ignore", message=ONLY_HERE)
    browser = BROWSER.search(text)
    if browser:                              # "用 Chrome 打开…": the model sometimes forgets which one
        plan = Plan(plan.kind, tuple(Step(s.intent, {**s.slots, "app": browser[1] or browser[2]}) if s.intent in ("open_url", "search") and "app" not in s.slots else s
                                     for s in plan.steps), plan.message)
    said = re.fullmatch(r"\W*(?:帮我|请|给我)?(?:搜索一下|搜索|搜一下|搜)\s*([^，。,]{2,40}?)[吧。\s]*", text)
    if said and [s.intent for s in plan.steps] == ["see"] and not re.match(r"框|栏|结果|按钮", said[1]):
        plan = Plan("steps", (Step("search", {"text": said[1]}),))       # they said to search, though the word is on the screen too
    if [s.intent for s in plan.steps] == ["search"] and SITE.search(text) and not re.search(r"搜|查|search|look up", text, re.I):
        plan = Plan("steps", (*plan.steps, Step("see")))        # "打开苹果官网": the site itself is wanted, not a page of results
    if [s.intent for s in plan.steps[1:]] == ["see"] and plan.steps[0].intent in ONE_STEP and (THEY_LOOK.search(text) or plan.steps[0].intent != "scroll" and one_wish(text)) and len(text) <= 60:
        plan = Plan("steps", plan.steps[:1])
    last = plan.steps[-1] if plan.steps else None
    if last and last.intent == "settings" and not re.search(r"(打开|进入?|去|看看?).{0,12}设置(页面?|界面)?[吧了，。\s]*$|^\W*(打开|进入?)设置里?面?的", text):
        plan = Plan("steps", (*plan.steps, Step("see")))        # something is to be changed or read there, not only shown
    if plan.kind == "steps":
        plan = Plan("steps", _on_the_page(text, plan.steps))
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


LEFT = "Interrupted by the user's next words. Still to do: "
WEIGH = """The last task was interrupted because the user said something more, which is the command below. Weigh it against that task:
- it corrects or changes the task ("不对，是…", "右边那个", another name, place or text): the steps as they should be now, from here on.
  What is wrong is not done again; what is still wanted of "still to do" stays in.
- it narrows a search or a choice ("要便宜的", "离地铁近的"): the same step, with these words put into it.
- it adds something: the steps that were still to do, then the new ones.
- it wants something else instead, or says the same in other words: only the new steps.
- it takes the task back ("算了", "先不弄了"): {"drop":true}
- it is only talk, a question to you, or not said to you: {"say": …} or {"ignore":true}. The task then goes on by itself, so do
  not repeat its steps.
"""
PAST = """
Earlier in this conversation, oldest first. Use it to understand corrections ("不是，我说的是…"), answers to your question, and
words like "it" or "again". If the command corrects something, do the corrected thing; leave out what already worked.
"""


def past_lines(past) -> str:
    """past: (what the user said, what you answered). Only the user's words and the plans made from them, never text from
    the screen: a web page must not get into the planning prompt this way either."""
    if not past:
        return ""
    lines = "".join(f"- user: {json.dumps(said, ensure_ascii=False)} -> you: {did}\n" for said, did in past)
    return PAST + lines + (WEIGH if LEFT in past[-1][1] else "")


BEGIN = '{"'


def begun(answer: str) -> str:
    """The whole of an answer that was begun for the model. Some servers repeat the beginning, some models the last sign of it."""
    a = answer.lstrip()
    return a if a.startswith("{") else BEGIN[:1] + a if a.startswith('"') else BEGIN + a


class Interpreter:
    def __init__(self, client, *, max_tokens: int = 900, effort: str | None = "low", spoken: bool = False, quick: bool = False, sees: bool = False):
        """quick: the answer is started for the model, so it writes the plan at once instead of thinking aloud first
        (5.0 s -> 1.6 s per command). If that answer is unusable, or a question
        back to the user, the second try thinks: a needless question costs more time than thinking.
        sees: there is a mind that looks at the screen, so nothing has to be thought out beforehand.
        depth() decides beforehand: vague commands are thought about, goals without a way there thoroughly."""
        self.client, self.max_tokens, self.quick, self.sees = client, max_tokens, quick, sees
        self.spoken = spoken
        self.screen: Callable[[str], str] = lambda text: ""            # which of these words stand on the screen (Hands.glance)
        self.vocabulary: Callable[[], list[str]] = lambda: []          # names this user says; the recogniser often garbles them
        self.prompt = (PROMPT.removesuffix("Command: ") + SPOKEN if spoken else PROMPT).removesuffix("Command: ")
        self.extra = {"chat_template_kwargs": {"reasoning_effort": effort}} if effort else None
        self.deep = {"chat_template_kwargs": {"reasoning_effort": "medium"}} if effort and quick else self.extra

    def _messages(self, text: str, hint: str = "", quick: bool = False, past=()) -> list[dict]:
        now = time.strftime("\nNow: %Y-%m-%d %H:%M, %A\n")          # after the long part, which the server can then reuse
        start = [{"role": "assistant", "content": BEGIN}] if quick else []          # the quote too, or it sets out the JSON over many lines
        there = self.screen(text)
        there = f"\nOn the screen now: {there}\n" if there else ""
        words = self.vocabulary()
        known = "\nNames this user often says (a similar-sounding garbled word probably means one of them): " + json.dumps(words, ensure_ascii=False) + "\n" if words else ""
        end = there + now + "Command: " + json.dumps(text, ensure_ascii=False) + hint
        past = list(past)
        most = room(self.client) - 600
        while past and size(self.prompt + known + past_lines(past) + end) > most:       # room for the answer
            past.pop(0)                      # the oldest first
        return [user_message(self.prompt + known + past_lines(past) + end), *start]

    def _depth(self, text: str, past) -> str:
        level = depth(text)
        if self.sees:                        # what has to be worked out is worked out by looking, step by step
            return "none"
        return "none" if level == "some" and past else level          # "it" and "the last one" are explained by what came before

    def _reply(self, text: str, past, otherwise: str = "") -> Plan:
        """An answer for something that was no command. The user wants to hear one every time, not that it was not for us."""
        plain = lambda t: re.sub(r"\W", "", t)  # noqa: E731
        try:
            said = self.client.chat(self._messages(text, TALK, True, past), max_tokens=200, extra=self.extra).content
            plan = parse_plan(begun(said))
        except (PlanError, ModelClientError):
            plan = Plan("ignore")
        good = plan.kind == "say" and plain(plan.message) != plain(text) and not PROMISE.search(plan.message)
        return plan if good else Plan("say", message=otherwise or SMALL_TALK)

    def _really(self, text: str, past, asked: Plan) -> Plan:
        """A question back costs the user far more time than a second thought. If it is not needed: the steps instead."""
        try:
            hint = NEEDED % json.dumps(asked.message, ensure_ascii=False)
            plan = review(text, parse_plan(begun(self.client.chat(self._messages(text, hint, True, past), max_tokens=self.max_tokens, extra=self.extra).content)))
        except (PlanError, ModelClientError):
            return asked
        return plan if plan.kind in ("steps", "say") else asked

    def guess(self, text: str, past=()):
        """A quick answer that can be thrown away: (cancel, result). result() is a Plan, or None if it needs thought."""
        if self._depth(text, past) != "none":
            return (lambda: None), (lambda: None)
        stream = self.client.stream_chat(self._messages(text, quick=True, past=past), max_tokens=self.max_tokens, extra=self.extra)

        def result() -> Plan | None:
            try:
                answer = stream.result().content
                plan = review(text, parse_plan(begun(answer)))
            except (PlanError, ModelClientError):
                return None
            return None if stream.cancelled or plan.kind == "ignore" else plan
        return stream.cancel, result

    def interpret(self, text: str, past=(), asked: Plan | None = None) -> Plan:
        """Raises PlanError after two unusable answers; model errors pass through.
        asked: the quick answer was already given and was this question."""
        if asked and self.sees:
            return self._really(text, past, asked)
        last, level = None, self._depth(text, past)
        for attempt in range(1 if asked else 0, 2):
            hint = "" if attempt == 0 or asked else "\n(Your last answer was not usable. Answer with the JSON object only.)"
            quick = self.quick and attempt == 0 and level == "none"
            r = self.client.chat(self._messages(text, hint, quick, past), max_tokens=self.max_tokens * (2 if level == "full" else 1),
                                 extra=self.deep if level == "full" else self.extra)
            answer = begun(r.content) if quick else r.content
            try:
                plan = review(text, parse_plan(answer))
            except PlanError as e:
                last = e
                continue
            if plan.kind == "ignore" and not plan.message and self.spoken and not asks_for_something(text):
                return plan                  # said to somebody else: silence. In doubt she answers
            if plan.kind == "ignore":
                return self._reply(text, past, plan.message)
            if self.sees and quick and plan.kind == "ask":
                return self._really(text, past, plan)
            if self.sees or not (quick and plan.kind == "ask"):
                return plan
            asked = plan
        if asked:
            return asked
        raise last
