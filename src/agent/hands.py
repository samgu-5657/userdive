"""Carry out one step and check what came of it. Every action goes through the executor and its safety checks.

An Outcome never claims more than was checked: "done" was verified, "unsure" was sent but could not be verified.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from urllib.parse import quote_plus, urlsplit

from executor.own_tab import OwnTab, OwnTabError
from executor.safety import SafetyState

from locator import Location, Locator, written
from locator.core import PICTURE
from locator.match import clean

from .mind import MONEY
from .plan import BROWSER, COPIED, NOTES, SOUNDS, WINDOWS, Step, quoted, web_address
from .project import asks_for_trust, describe, editor_says, look_through, report
from .reading import browser_tabs, inside, page_area
from .sounds import on_screen

KEYS = {"enter": ("enter",), "回车": ("enter",), "return": ("enter",), "escape": ("escape",), "esc": ("escape",), "tab": ("tab",), "space": ("space",),
        "空格": ("space",), "backspace": ("backspace",), "退格": ("backspace",), "up": ("up",), "down": ("down",), "left": ("left",), "right": ("right",),
        "pageup": ("pageup",), "pagedown": ("pagedown",), "home": ("home",), "end": ("end",), "back": ("alt", "left"), "返回": ("alt", "left"),
        "forward": ("alt", "right"), "refresh": ("f5",), "刷新": ("f5",), "f5": ("f5",),
        "new_tab": ("ctrl", "t"), "next_tab": ("ctrl", "tab"), "reopen_tab": ("ctrl", "shift", "t"), "zoom_in": ("ctrl", "add"), "zoom_out": ("ctrl", "subtract"),
        "fullscreen": ("f11",), "f11": ("f11",), "find": ("ctrl", "f"), "copy": ("ctrl", "c"), "select_all": ("ctrl", "a"), "undo": ("ctrl", "z")}
SOUND_KEYS = {"up": ("volumeup", 5), "down": ("volumedown", 5), "mute": ("volumemute", 1), "play": ("mediaplay", 1), "next": ("medianext", 1),
              "previous": ("mediaprevious", 1)}
FOLDERS = {"下载": "Downloads", "download": "Downloads", "文档": "Documents", "document": "Documents", "桌面": "Desktop", "desktop": "Desktop"}
SEARCHES = re.compile(r"搜索|搜一搜|查询|查找|地址|search|find|look up|address", re.I)      # Enter there sends nothing to anybody
DESKTOP = {"Progman", "WorkerW", "Shell_TrayWnd"}
CONTROLLED_FROM = {"claude.exe", "windowsterminal.exe", "openconsole.exe", "conhost.exe", "powershell.exe", "pwsh.exe", "cmd.exe"}

OWN_PROCESSES = {os.getpid()}                 # whose windows are never worked in; the bridge adds the front end
PROCESSES = {"notepad": "notepad.exe", "edge": "msedge.exe", "chrome": "chrome.exe", "vscode": "code.exe"}
APPS = {"notepad": ("记事本", "notepad", "笔记本"), "edge": ("edge", "浏览器", "browser"),
        "chrome": ("chrome", "谷歌"), "vscode": ("vs code", "vscode", "visual studio code", "代码编辑器")}
ENGINES = {"谷歌": "https://www.google.com/search?q=", "必应": "https://www.bing.com/search?q=", "百度": "https://www.baidu.com/s?wd="}
ADDRESS_BARS = ("地址和搜索栏", "Address and search bar")
# Buttons that only make a popup go away. Nothing here agrees to, accepts or sends anything.
DISMISS = re.compile(r"(关闭|关掉)(此|该)?(弹窗|弹出窗口|提示|对话框|窗口|广告|通知)?|(我)?知道了|以后再说|稍后(再说)?|暂不|不用了|跳过|×|✕|"
                     r"close( (dialog|popup|window))?|dismiss|not now|no,? thanks|maybe later|got it|skip", re.I)
PROBLEM = re.compile(r"失败|错误|出错|无效|不能为空|请先|请重试|\bfailed\b|\berror\b|\binvalid\b|try again", re.I)
ERROR_PAGE = re.compile(r"无法访问|找不到|无法显示|can.?t reach|not available|isn.?t working|\berror\b|\b404\b", re.I)


@dataclass(frozen=True)
class Outcome:
    status: str                              # done | unsure | failed
    message: str
    retry: bool = False                      # nothing was changed: trying again is safe


def failed(message: str, retry: bool = False) -> Outcome:
    return Outcome("failed", message, retry)


class Approver:
    """The executor asks this object before a risky action. It says yes only to what the user has just approved."""

    def __init__(self, ask_user: Callable[[str, str, str], bool], *, valid_s: float = 15.0):
        self.ask_user = ask_user             # (what, window title, why) -> approved?
        self.valid_s = valid_s
        self.needed: tuple[str, str] | None = None
        self._approved: tuple[tuple[str, str], float] | None = None

    def __call__(self, act, reason: str) -> bool:      # ConfirmFn of the executor
        key = (act.action, reason)
        approved, self._approved = self._approved, None              # one approval, one action
        if approved and approved[0] == key and time.monotonic() < approved[1]:
            return True
        self.needed = key
        return False

    def allow(self, key: tuple[str, str]) -> None:
        self._approved = (key, time.monotonic() + self.valid_s)

    def clear(self) -> None:
        self.needed = self._approved = None


ASIDE = "你又说了别的"                       # why a step was left: the new words are looked at first
TIMED = {"click", "type_text", "copy_text", "press", "see", "scroll", "switch_window", "close"}          # steps that search the screen


class Hands:
    ask_again_s = 0.8                        # how long to doubt what Windows says is at a point

    def __init__(self, ctl, locator, approver: Approver, folder: Path, *, reader=None, spare: Path | None = None,
                 settle_s: float = 1.0, wait_s: float = 10.0, search_page: str = "https://www.bing.com/search?q="):
        self.ctl, self.locator, self.approver = ctl, locator, approver
        self.folder = folder                 # new documents go here; existing files are never touched
        self.reader = reader                 # finds the text to copy (agent.reading.Reader)
        self.spare = spare                   # used when folder cannot be made (drive gone, no permission)
        self.settle_s, self.wait_s, self.search_page = settle_s, wait_s, search_page
        self.copied: list[str] = []          # texts copied in this task, in memory only
        self.remind: Callable | None = None  # (when, text): the home window rings
        self.programs: dict[str, dict] = {}  # other programs that may be opened (app.programs)
        self.mind = None                     # goes on by looking at the screen (agent.mind.Mind)
        self.minding = False                 # the mind is working: what the user says goes to it at once
        self.context = None                  # what it knows besides the screen (agent.mind.Context)
        self.whole: Callable[[int], list[dict]] | None = None        # reads a window with what is scrolled out of sight
        self.just_opened = False             # the step before this one opened a program
        self.arrived = ""                    # title of the page where it ended
        self.progress: Callable[[str], None] = lambda text: None
        self.gamer = None                    # (window, notebook, **callbacks) -> games.anygame.AnyGame
        self.range = None                    # the practice range that comes with the program (games.own_range.OwnRange)
        self.games: Path | None = None       # what was found out about games
        self.wrote_in: str | None = None     # name of the field written in last, until Enter
        self.moves: list[str] = []           # what the last work towards a goal did, if it got there
        self.told: list[str] = []            # what the user asked to be told, in memory only
        self.window: int | None = None       # the window the task works in
        self.used: dict[str, int] = {}       # the window last worked with, per application
        self.note: OwnTab | None = None
        self.next_waits: Callable[[], bool] = lambda: False           # the user has given another command meanwhile
        self.something_else: Callable[[], bool] = lambda: False       # and it may change what is being done now
        self.step_s, self.patience_s = 25.0, 12.0                     # agent.loop.Limits
        self._since, self._timed = time.monotonic(), False
        self.gave_up = ""                    # why the step was given up, for the user
        self.coming: tuple[Step, ...] = ()   # later steps of the plan: a note needs its name when it is created

    # ------------------------------------------------------------ not for ever
    def begin(self, intent: str) -> None:
        """A step begins, or the mind's next move. Playing a game or looking through a project takes as long as it takes."""
        self._since, self._timed, self.gave_up = time.monotonic(), intent in TIMED, ""

    def give_up(self) -> bool:
        """Asked again and again while the model thinks or looks: is it time to leave it? After a stop, or if the user has taken
        the mouse; if it takes too long; sooner if the user already waits with the next command; or if what they have just
        said makes this thought useless."""
        if self.ctl.safety.state is not SafetyState.RUNNING:
            return True
        spent = time.monotonic() - self._since
        if self._timed and spent > self.step_s:
            self.gave_up = f"找了 {self.step_s:.0f} 秒还没有结果，先不做这件了"
        elif self._timed and not self.minding and self.something_else():
            self.gave_up = ASIDE
        elif self._timed and spent > self.patience_s and self.next_waits():
            self.gave_up = "这件一时做不成，先做你后面说的"
        return bool(self.gave_up) or bool(self.context is not None and self.minding and self.context.news)

    # ------------------------------------------------------------ helpers
    def _read(self, action: str, **p):
        r = self.ctl.query({"action": action, "parameters": p})
        return r.data if r.success else None

    def _wait(self, check, timeout_s: float | None = None, poll_s: float = 0.2):
        end = time.monotonic() + (self.wait_s if timeout_s is None else timeout_s)
        while True:
            value = check()
            if value or time.monotonic() >= end or self.ctl.safety.state is not SafetyState.RUNNING:
                return value
            time.sleep(poll_s)

    def _in_view(self) -> int | None:
        """The window the user is looking at when they name none and none was used yet: the topmost one that is neither
        this program nor the window it is controlled from. The list goes from top to bottom."""
        for w in (self._read("list_windows") or {}).get("windows", []):
            if w.get("pid") not in OWN_PROCESSES and not w.get("minimized") and w.get("class_name") not in DESKTOP \
                    and (w.get("process_name") or "").lower() not in CONTROLLED_FROM:
                return w["hwnd"]
        return None

    def _front(self) -> dict:
        return ((self._read("get_active_window") or {}).get("window")) or {}

    def _title(self, hwnd: int) -> str:
        ws = (self._read("list_windows") or {}).get("windows", [])
        return next((w["title"] for w in ws if w["hwnd"] == hwnd), "")

    def _focus(self, hwnd: int) -> bool:
        if self._front().get("hwnd") == hwnd:
            return True
        self.ctl.focus_window(hwnd, allow_repeat=True)
        return bool(self._wait(lambda: self._front().get("hwnd") == hwnd, 2.0))

    def _app_id(self, name: str) -> str | None:
        low = name.lower()
        named = re.sub(r"浏览器|browser", "", low)                    # "Chrome 浏览器" is Chrome; a mere "浏览器" is Edge
        return next((a for text in (named, low) for a, words in APPS.items() if any(w in text for w in words)), None)

    def _state(self, hwnd: int):
        """What the window shows, as far as UI Automation can tell."""
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        return self._title(hwnd), frozenset((e["control_type"], e["name"], tuple(e["rect"]), e.get("enabled")) for e in els)

    def _risky(self, build: Callable[[], dict | None], hwnd: int, what: str):
        """Execute build(); if the executor wants a confirmation, ask the user, look at the screen again, repeat once."""
        action = build()
        if action is None:
            return None, "目标不见了"
        self.approver.clear()
        r = self.ctl.execute(action)
        need = self.approver.needed
        if r.success or need is None:
            return r, r.error or ""
        safety = self.ctl.safety
        if safety.state is not SafetyState.RUNNING:
            return r, "已被你中断"
        if not self.approver.ask_user(what, self._title(hwnd), need[1]):
            self.approver.clear()
            return r, "你没有同意，所以没有执行"
        # Clicking the button is physical input, so the executor now thinks the user took over. The approval says
        # go on; a stop or pause does not get undone.
        self._after_question()
        if safety.state is not SafetyState.RUNNING:
            return r, "已被你中断"
        if not self._focus(hwnd):
            return r, "目标窗口不在最前面"
        action = build()                     # the screen may have changed while the question was open
        if action is None:
            return None, "目标不见了"
        action["parameters"]["allow_repeat"] = True
        self.approver.clear()
        self.approver.allow(need)
        try:
            r = self.ctl.execute(action)
        finally:
            self.approver.clear()
        return r, r.error or ""

    # ------------------------------------------------------------ steps
    def do(self, step: Step) -> Outcome:
        fn = getattr(self, f"_{step.intent}", None)
        if fn is None:
            return failed(f"我还不会“{step.describe()}”，没有执行")
        if step.intent in ("click", "press", "scroll", "copy_text") or "target" in step.slots:
            why = None if self.note is not None and self.window == self.note.hwnd else self.leave_notes()        # its own note is its own
            if why:
                return failed(why)
        out = fn(step.slots)
        self.just_opened = step.intent == "open_app"
        return out

    def _own_range(self, said: str) -> Outcome:
        """The practice range that comes with the program. It needs no permission of its own: it can be nothing else."""
        from games.own_range import THEIRS, wish
        if self.range is None:
            return failed("现在没有练习靶场可以打")
        if THEIRS.search(said):
            return self._open_range()
        w = wish(said)
        self.progress(f"打开练习靶场：{w.words()}")
        status, what = self.range.play(w)
        return Outcome(status, what) if status != "failed" else failed(what, retry=False)

    def _open_range(self) -> Outcome:
        """For the user's own hand, with the view that locks the mouse."""
        self.range.close()
        self.range.process = self.range.open([])
        return Outcome("done", "已打开练习靶场，点“开始”就能打")

    def _open_app(self, s) -> Outcome:
        from games.own_range import MEANT
        if self.range is not None and MEANT.search(s["app"]) and self._app_id(s["app"]) is None:
            if any(c.intent == "play" for c in self.coming):
                return Outcome("done", "练习靶场开打时会打开")
            return self._open_range()
        app = self._app_id(s["app"])
        if app is None or len(clean(s["app"])) > 12:         # "Microsoft Edge WebView 设置" is not Edge
            other = self._open_program(s["app"])
            if app is None or other is not None:
                return other or failed(f"这台电脑上没有找到“{s['app']}”，或者它不在我可以打开的范围里")
        if app == "notepad" and any(c.intent in ("type_text", "save") for c in self.coming):
            return self._new_note(next((c.slots["file"] for c in self.coming if c.intent == "save" and "file" in c.slots), None))
        r = self.ctl.launch_application(app)
        if not r.success or not r.data.get("hwnd"):
            return failed(f"没能打开{s['app']}：{r.error or '没有出现窗口'}")
        self.window = self.used[app] = r.data["hwnd"]
        if not self._focus(self.window):
            return Outcome("unsure", f"{s['app']}已经打开，但不在最前面")
        return Outcome("done", f"已打开{s['app']}")

    def _open_program(self, name: str) -> Outcome | None:
        """Any program of the Start menu. None: there is none of this name."""
        from app.programs import match
        hits = match(name, self.programs)
        if not hits:
            return None
        if len(hits) > 1:
            return failed("有几个名字像的：" + "、".join(self.programs[i]["name"] for i in hits[:4]) + "。请说全名")
        return self._launch(hits[0], self.programs[hits[0]]["name"])

    def _launch(self, app: str, title: str, wait_s: float = 15.0, named: str = "") -> Outcome:
        """named: title of a window that may already be there and is only taken to another page."""
        windows = lambda: (self._read("list_windows") or {}).get("windows", [])  # noqa: E731
        top = self._front()
        before, front = {w["hwnd"] for w in windows()}, top.get("hwnd")
        turning = bool(named) and named.lower() in (top.get("title") or "").lower()   # already in front: only its page will change
        was = self._state(front) if turning else None
        r = self.ctl.launch_application(app, wait=False)
        if not r.success:
            return failed(f"没能打开{title}：{r.error}")

        def came() -> int | None:            # a new window, or one that was there and has come to the front
            now = self._front()
            new = [w["hwnd"] for w in windows() if w["hwnd"] not in before and w.get("pid") not in OWN_PROCESSES]
            if new:
                return now["hwnd"] if now.get("hwnd") in new else new[0]
            other = now.get("hwnd")
            return other if other and other != front and now.get("class_name") not in DESKTOP and now.get("pid") not in OWN_PROCESSES else None
        hwnd = self._wait(lambda: came() or (front if turning and self._state(front) != was else None), 1.5 if turning else wait_s)
        if not hwnd:
            already = [w["hwnd"] for w in windows() if (named or title).lower() in w["title"].lower()]
            if not already:
                return Outcome("unsure", f"已让 Windows 打开{title}，但还没看到它的窗口，可能还在启动")
            hwnd = already[0]
        self.window = self.used[title] = hwnd
        return Outcome("done", f"已打开{title}")

    def _settings(self, s) -> Outcome:
        from app.windows_settings import OWN_HANDS, page_for
        if OWN_HANDS.search(s["text"]):
            return failed("安全、账户、权限和重置电脑这类设置，请你自己改")
        page = page_for(s["text"])
        if page is None or page not in self.programs:
            return self._open_program("设置") or failed("没有找到 Windows 的设置")
        name = self.programs[page]["name"]
        out = self._launch(page, name, 4.0, "设置")          # one window for all pages: it may only turn to another one
        if out.status == "done":
            self.settled()
        return out

    def _remind(self, s) -> Outcome:
        if self.remind is None:
            return failed("现在不能设提醒")
        when, now = s["when"].strip(), datetime.now()
        clock = re.fullmatch(r"(\d{1,2})[:：](\d{2})", when)
        if clock and int(clock[1]) < 24 and int(clock[2]) < 60:
            at = now.replace(hour=int(clock[1]), minute=int(clock[2]), second=0, microsecond=0)
            at += timedelta(days=1) if at <= now else timedelta(0)
        elif re.fullmatch(r"\d{1,4}(\.\d+)?", when) and 0 < float(when) <= 1440:
            at = now + timedelta(minutes=float(when))
        else:
            return failed(f"没有听懂要在什么时候提醒：{when}")
        self.remind(at, s.get("text") or "时间到了")
        return Outcome("done", f"好，{at:%H:%M} 提醒你：{s.get('text') or '时间到了'}（要让我一直开着）")

    def _screenshot(self, s) -> Outcome:
        shot = self._read("screenshot")
        if not shot:
            return failed("没有截成图")
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"截图_{datetime.now():%Y%m%d_%H%M%S}.png"
            shot["capture"].image.save(path)
        except OSError as e:
            return failed(f"截图没有存成：{type(e).__name__}")
        return Outcome("done", f"截图存到了 {path}")

    def _play(self, s) -> Outcome:
        """Play the game in front until the round is over, the user stops it, or it gets nowhere."""
        from games.anygame import load, save
        from games.window import BROWSERS, ONLINE, Interrupted, WindowGame
        from games.own_range import MEANT
        said = f"{s.get('text', '')} {self.context.words if self.context else ''}"
        if MEANT.search(said) and not ONLINE.search(said):
            return self._own_range(said)
        hwnd = self._game_window() if self.gamer else None
        if hwnd is None:
            return failed("没有看到要玩的游戏，请先把它打开")
        w = next((w for w in (self._read("list_windows") or {}).get("windows", []) if w["hwnd"] == hwnd), {})
        title, process = w.get("title", ""), (w.get("process_name") or "").lower()
        if ONLINE.search(title) or ONLINE.search(process.removesuffix(".exe")):
            return failed(f"{quoted(title[:30])}是联网游戏，或者禁止自动操作，玩了可能封号，我不玩", retry=False)
        self.window, area = hwnd, None
        name = title or process
        if process in BROWSERS:
            name = re.split(r" [-–—] |和另外 \d+ 个页面", title)[0].strip() or title
            area = page_area([e for e in self.everything() if e.get("visible", True)])
            if area is None:
                return failed("看不到网页里的游戏")
        folder = self.games or self.folder / "games"
        book = load(folder, name)
        if not book.agreed:
            if not self.approver.ask_user("自己玩这个游戏", title, "我会在这个窗口里自己点鼠标、按键盘。请确认它是单机游戏：联网游戏大多禁止自动操作，可能会封号"):
                return failed("你没有同意，所以没有玩", retry=False)
            self._after_question()
            book.agreed = True
        if not self._focus(hwnd):
            return failed("游戏窗口不在最前面，没有开始玩")
        said = s.get("text", "")
        many = re.search(r"(\d+|[两二三四五六七八九十])\s*[局盘把次]", said)
        rounds = 50 if re.search(r"一直|不停", said) else 1 if not many else int(many[1]) if many[1].isdigit() else "一二三四五六七八九十".find(many[1].replace("两", "二")) + 1

        until_won = bool(re.search(r"(直到|到|为止).{0,6}(赢|胜|通关)|(赢|胜|通关).{0,4}(为止|再停)", said))
        if until_won:
            rounds = 50

        def heard() -> list[str]:
            news = self.context.news if self.context else ()
            return [news.popleft() for _ in range(len(news))]
        game = None
        try:
            with WindowGame(self.ctl, hwnd, area) as window:
                game = self.gamer(window, book, title=name, say=self.progress, heard=heard, stop=lambda: self.ctl.safety.state is not SafetyState.RUNNING)
                game.learn(said)
                if book.kind == "live":
                    return failed(f"《{book.name}》自己会一直动，我每一步要想几秒，现在还跟不上", retry=False)
                how = game.play(rounds=rounds, **({"moves": 3000, "seconds": 6 * 3600, "until_won": True} if until_won else {}))
        except Interrupted as e:
            return failed(f"{str(e).removeprefix('已')}，玩了 {game.count if game else 0} 步", retry=False)
        finally:
            save(folder, name, book)
        ended = "，".join(f"{n} 局{word}" for word, n in (("赢", game.results.count("won")), ("输", game.results.count("lost")), ("看不出结果", game.results.count("unclear"))) if n)
        if how == "over":
            return Outcome("done", f"玩完了：{ended}，一共 {game.count} 步" + (f"。学到：{book.lessons[-1]}" if book.lessons else ""))
        if how == "stopped":
            return failed(f"停下了，玩了 {game.count} 步", retry=False)
        why = {"stuck": "想不出下一步", "nowhere": "怎么点、怎么按都没有反应"}.get(how, "玩了很久，还没有分出结果")
        return Outcome("unsure" if game.count else "failed", f"玩了 {game.count} 步，{why}" + (f"（{ended}）" if ended else ""))

    def _game_window(self, at_most_s: float = 40.0) -> int | None:
        """The window to play in. A game that was just started first shows other windows, or none: wait until one stays in front."""
        from games.window import LAUNCHERS
        last, since, end = None, time.monotonic(), time.monotonic() + (at_most_s if self.just_opened else 0)
        while True:
            hwnd = self._in_view()
            if self.just_opened and hwnd is not None and time.monotonic() < end:
                w = next((w for w in (self._read("list_windows") or {}).get("windows", []) if w["hwnd"] == hwnd), {})
                if (w.get("process_name") or "").lower() in LAUNCHERS:       # its "starting ..." is not the game
                    hwnd = None
            if hwnd != last:
                last, since = hwnd, time.monotonic()
            here = hwnd is not None and self._front().get("hwnd") == hwnd
            if not self.just_opened or (here and time.monotonic() - since >= 3.0) or time.monotonic() >= end or self.ctl.safety.state is not SafetyState.RUNNING:
                return hwnd
            time.sleep(0.3)

    def _is_known_game(self) -> bool:
        """The window in front is a game that was played before, and Windows can read nothing in it: words are about the game then."""
        from games.anygame import load
        from games.window import BROWSERS
        hwnd = self._in_view()
        if self.gamer is None or hwnd is None:
            return False
        w = next((w for w in (self._read("list_windows") or {}).get("windows", []) if w["hwnd"] == hwnd), {})
        if (w.get("process_name") or "").lower() in BROWSERS or not load(self.games or self.folder / "games", w.get("title") or w.get("process_name") or "").agreed:
            return False
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        return len({e["name"] for e in els if e["name"] and e["name"] != w.get("title") and e["control_type"] not in ("Window", "TitleBar", "Button", "MenuBar", "MenuItem")}) < 3

    def set_control(self, element: dict, wanted: str) -> Outcome:
        """Bring a switch or slider to a state, whatever it is now, and read it back."""
        kind = lambda e: (e["name"], e["control_type"], e.get("automation_id", ""))  # noqa: E731

        def now() -> str | None:
            same = [e for e in self.everything() if kind(e) == kind(element)]
            near = min(same, key=lambda e: abs(e["rect"][1] - element["rect"][1]), default=None)
            return near.get("state", "") if near else None
        state, what = now(), quoted(element["name"] or "这个开关")
        wanted = {"开": "on", "关": "off", "打开": "on", "关闭": "off", "true": "on", "false": "off"}.get(wanted.strip().lower(), wanted.strip().lower())
        if state in ("on", "off", "partly on") and wanted in ("on", "off"):
            if state == wanted:
                return Outcome("done", f"{what}本来就是{'开' if wanted == 'on' else '关'}着的")
            r = self._click({"target": element["name"] or "这个开关", "control": element, "until": lambda: now() == wanted})
            if r.status == "failed":
                return r
            return Outcome("done", f"{what}已{'打开' if wanted == 'on' else '关掉'}") if self._wait(lambda: now() == wanted, 4.0) else \
                Outcome("unsure", f"点了{what}，但它没有变成你要的样子")
        slider = re.fullmatch(r"(-?[\d.]+) of (-?[\d.]+) to (-?[\d.]+)", state or "")
        if slider and re.fullmatch(r"-?[\d.]+%?", wanted):
            low, high, target = float(slider[2]), float(slider[3]), float(wanted.rstrip("%"))
            if not low <= target <= high:
                return failed(f"{what}只能在 {low:g} 到 {high:g} 之间")
            at = {"hwnd": self.window, "control_type": element["control_type"], **({"name": element["name"]} if element["name"] else {"automation_id": element["automation_id"]})}
            if not self._focus(self.window) or not self.ctl.execute({"action": "uia_focus", "parameters": at}).success:
                return failed(f"没能选中{what}")
            value = lambda: float((now() or "nan").split(" ")[0])  # noqa: E731
            here, step = value(), 1.0
            for _ in range(6):               # arrow keys; how far one goes is seen from the first
                if abs(target - here) < step / 2 + 1e-6:
                    return Outcome("done", f"{what}已调到 {here:g}")
                times = max(1, min(50, round(abs(target - here) / step)))
                self.ctl.execute({"action": "press", "parameters": {"key": "right" if target > here else "left", "repeat": times, "allow_repeat": True}})
                self._wait(lambda: value() != here, 1.5)
                moved, here = abs(value() - here), value()
                step = moved / times if moved else step
            return Outcome("unsure", f"{what}现在是 {here:g}，没有正好调到 {target:g}")
        return failed("it is not a switch or slider that can be set this way; click it")

    def _open_folder(self, s) -> Outcome:
        said = s["folder"].strip().strip("“”\"")
        key = next((k for k in FOLDERS if k in said.lower()), None)
        root = Path.home() / FOLDERS[key] if key else Path.home() / "Documents"
        inner = re.sub(r"[/\\]|(上面?|里面?|中|下面?)?的|文件夹|目录|里面?", " ", re.sub(re.escape(key), "", said, flags=re.I) if key else said).split()
        path = root
        if inner:
            near = [p for base in ([root] if key else [Path.home() / f for f in ("Documents", "Desktop", "Downloads")]) if base.is_dir()
                    for p in base.iterdir() if p.is_dir() and inner[0].lower() in p.name.lower()]
            if len(near) != 1:
                return failed(f"没有找到文件夹“{inner[0]}”" if not near else f"有 {len(near)} 个文件夹名字里有“{inner[0]}”，请说全名")
            path = near[0]
        before = {w["hwnd"] for w in (self._read("list_windows") or {}).get("windows", [])}
        r = self.ctl.execute({"action": "file_open_in_explorer", "parameters": {"path": str(path)}})
        if not r.success:
            return failed(f"没能打开文件夹：{r.error}")
        new = self._wait(lambda: next((w["hwnd"] for w in (self._read("list_windows") or {}).get("windows", []) if w["hwnd"] not in before), None))
        if not new:
            return Outcome("unsure", f"已让 Windows 打开“{path.name}”，但没看到新窗口")
        self.window = new
        return Outcome("done", f"已打开文件夹“{path.name}”")

    def _sound(self, s) -> Outcome:
        what = s["action"].strip().lower().rstrip("%")
        if what.isdigit() and int(what) <= 100:              # each press is 2 %: all the way down, then up
            presses = [("volumedown", 50)] + ([("volumeup", round(int(what) / 2))] if int(what) >= 2 else [])
        elif what in SOUND_KEYS:
            presses = [SOUND_KEYS[what]]
        else:
            return failed(f"我不知道怎么调“{s['action']}”")
        for key, times in presses:
            r = self.ctl.execute({"action": "press", "parameters": {"key": key, "repeat": times, "allow_repeat": True}})
            if not r.success:
                return failed(f"没有调成：{r.error}")
        return Outcome("done", f"已把音量调到大约 {what}%" if what.isdigit() else "已" + SOUNDS[what])

    def _window(self, s) -> Outcome:
        what = s["action"].strip().lower()
        if what in ("fullscreen", "full screen", "全屏"):
            return self._press({"key": "fullscreen"})
        if what == "desktop":
            r = self.ctl.execute({"action": "hotkey", "parameters": {"keys": ["win", "d"]}})
        elif what in WINDOWS:
            self.window = self.window or self._in_view()
            if self.window is None:
                return failed("没有看到可以调整的窗口")
            r = self.ctl.execute({"action": f"{what}_window", "parameters": {"hwnd": self.window}})
        else:
            return failed(f"我还不会这样调整窗口：{s['action']}")
        return Outcome("done", "已" + WINDOWS[what]) if r.success else failed(f"没有调整成：{r.error}")

    def _new_note(self, name: str | None) -> Outcome:
        """Our own new file in Notepad: its window may also hold the user's tabs (see executor.own_tab)."""
        name = (name or f"笔记_{datetime.now():%Y%m%d_%H%M%S}").strip()
        if not name or re.search(r'[\\/:*?"<>|\x00-\x1f]', name) or name.strip(". ") != name or len(name) > 100:
            return failed(f"文件名“{name}”不能用")
        if not Path(name).suffix:
            name += ".txt"
        folder, moved = self.folder, ""
        for folder in filter(None, (self.folder, self.spare)):
            try:
                folder.mkdir(parents=True, exist_ok=True)
                break
            except OSError:
                moved = f"（{self.folder} 用不了，改放在 {self.spare}）"
        else:
            return failed(f"保存位置 {self.folder} 用不了，没有新建文件")
        path = folder / name
        try:
            path.open("x").close()
        except FileExistsError:
            return failed(f"{name} 已经存在，我不会覆盖它，请换个名字")
        except OSError as e:
            return failed(f"没能新建文件 {name}：{type(e).__name__}")
        opened = False
        try:
            r = self.ctl.launch_application("notepad", [str(path)])
            opened = bool(r.data.get("hwnd"))
            if not r.success or not opened:
                return failed(f"没能打开记事本：{r.error or '没有出现窗口'}")
            tab = OwnTab(self.ctl, r.data["hwnd"], path, "")
            if not self._focus(tab.hwnd):
                return failed("记事本不在最前面，没有写入")
            tab.claim(r.data.get("shared_window", True))
        except OwnTabError as e:
            return failed(f"不能确认当前标签是新建的文件，没有写入（{e}）")
        finally:
            if not opened:
                path.unlink(missing_ok=True)       # created above and still empty
        self.window, self.note = tab.hwnd, tab
        return Outcome("done", f"已在记事本里新建 {name}{moved}")

    def _copy_text(self, s) -> Outcome:
        self.window = self.window or self._in_view()
        if self.window is None:
            return failed("不知道要从哪个窗口抄，请先打开它")
        if self.reader is None:
            return failed("现在没有能读懂文字的模型，没有抄")
        wanted, last = s["target"], None
        end = time.monotonic() + self.wait_s
        while True:                          # a page may still be loading: look again whenever it has changed
            state = self._state(self.window)
            if state != last:
                last = state
                els = (self._read("uia_snapshot", hwnd=self.window) or {}).get("elements", [])
                text = self.reader.find(wanted, els)
                if text:
                    self.copied.append(text)
                    return Outcome("done", f"已抄下{quoted(wanted)}（{len(text)} 个字）")
            if time.monotonic() >= end or self.ctl.safety.state is not SafetyState.RUNNING:
                return failed(f"在窗口里没有找到{quoted(wanted)}，没有抄")
            time.sleep(0.3)

    def _filled(self, text: str) -> str | None:
        """The text with every {copied} replaced; None if something was never copied."""
        try:
            return COPIED.sub(lambda m: self.copied[int(m[1]) - 1 if m[1] else -1], text)
        except IndexError:
            return None

    def _value(self, at: dict) -> str:
        """What is typed in a field. Its value counts: in browsers the text around an empty field reads as its text."""
        value = ((self._read("uia_get_state", **at) or {}).get("element") or {}).get("value")
        if value is None:
            value = (self._read("uia_get_text", **at) or {}).get("text")
        return (value or "").strip(" \r\n\t\u00a0\u200b\ufffc")

    def _fill(self, target: str, text: str) -> Outcome:
        """Write into an empty field of the current window and read it back. Password fields are refused by the executor."""
        hwnd = self.window
        if hwnd is None:
            return failed("不知道要写在哪个窗口里，请先打开它")
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        area = page_area(els)                # the only search field, or the only field at all, needs no long look
        fields = [e for e in els if e["control_type"] in ("Edit", "ComboBox") and e["name"] and inside(e["rect"], area)]
        fields = [e for e in fields if SEARCHES.search(e["name"])] if SEARCHES.search(target) else fields
        if area is not None and len(fields) == 1 and (SEARCHES.search(target) or target in ("输入框", "文本框")):
            return self.write_into(fields[0], text)
        loc, why = self._find(hwnd, target, only={"Edit", "ComboBox"})
        if loc is None:
            return failed(f"没有找到{quoted(target)}：{why}")
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        same = [e for e in els if e["name"] == loc.name and e["control_type"] in ("Edit", "ComboBox")]
        if not loc.name or len(same) != 1:
            return failed(f"不能确定哪个是{quoted(target)}，没有写入")
        at = {"hwnd": hwnd, "name": loc.name, "control_type": same[0]["control_type"]}
        if self._value(at) and same[0]["control_type"] == "Edit":
            return failed(f"{quoted(target)}里已经有内容，我不会覆盖它")
        r = self.ctl.execute({"action": "uia_set_value", "parameters": {**at, "value": text}})
        if not r.success:
            return failed(f"没有写入{quoted(target)}：{r.error}")
        # The browser takes the text over a moment later: reading at once still shows the old value.
        if not self._wait(lambda: self._value(at) == text.strip(), 3.0, 0.1):
            return Outcome("unsure", f"已写入{quoted(target)}，但读回的内容不一样")
        self.wrote_in = loc.name
        self.ctl.execute({"action": "uia_focus", "parameters": at})            # so that Enter goes there
        return Outcome("done", f"已写入{quoted(target)}，读回一致")

    def write_into(self, element: dict, text: str) -> Outcome:
        """Write into this very field. Only a search field may be overwritten."""
        hwnd, name = self.window, element["name"]
        at = {"hwnd": hwnd, "control_type": element["control_type"]}
        at.update({"name": name} if name else {"automation_id": element["automation_id"]})
        if self._value(at) not in ("", text) and not SEARCHES.search(f"{name} {element.get('automation_id', '')}"):
            return failed("那里已经有内容，我不会覆盖它")
        if not self._focus(hwnd):
            return failed("窗口不在最前面，没有写入")
        self.ctl.execute({"action": "uia_focus", "parameters": at})
        r = self.ctl.execute({"action": "uia_set_value", "parameters": {**at, "value": text}})
        if not r.success:
            return failed(f"没有写入：{r.error}")
        self.wrote_in = name or element.get("automation_id", "")
        if not self._wait(lambda: self._value(at) == text.strip(), 3.0, 0.1):
            return Outcome("unsure", "已写入，但读回的内容不一样")
        return Outcome("done", "已写入，读回一致")

    def _press(self, s) -> Outcome:
        """Keys from a short list. Enter may send what was written, so outside of search fields the user is asked."""
        keys = KEYS.get(s["key"].strip().lower())
        if keys is None:
            return failed(f"我还不会按“{s['key']}”，没有执行")
        self.window = self.window or self._in_view()
        hwnd = self.window
        if hwnd is None or not self._focus(hwnd):
            return failed("不知道要在哪个窗口里按，没有执行")
        if keys == ("enter",) and self.wrote_in is not None and not SEARCHES.search(self.wrote_in):
            if not self.approver.ask_user("按回车", self._title(hwnd), f"刚在{quoted(self.wrote_in[:30] or '输入框')}里写了字，按回车可能会发送或提交"):
                return failed("你没有同意，所以没有按回车")
            self._after_question()
            if not self._focus(hwnd):
                return failed("窗口不在最前面，没有按回车")
        before = self._state(hwnd)
        action = {"action": "press", "parameters": {"key": keys[0]}} if len(keys) == 1 else {"action": "hotkey", "parameters": {"keys": list(keys)}}
        r = self.ctl.execute(action)
        if not r.success:
            return failed(f"没有按{s['key']}：{r.error}")
        if keys == ("enter",):
            self.wrote_in = None
        said = {"enter": "回车", "escape": "Esc", "tab": "Tab", "back": "返回", "refresh": "刷新"}.get(s["key"].strip().lower(), s["key"])
        if self._wait(lambda: self._state(hwnd) != before, 3.0):
            return Outcome("done", f"已按{said}，界面有变化")
        return Outcome("unsure", f"已按{said}，但没有看到界面变化")

    def web_page(self) -> str:
        """The address in the browser that is in use, or ""."""
        if self.window is None or self._tabs(self.window) == 0:
            return ""
        for bar in ADDRESS_BARS:
            d = self._read("uia_get_text", hwnd=self.window, name=bar, control_type="Edit")
            if d and d.get("text"):
                return d["text"]
        return ""

    def _see(self, s) -> Outcome:
        if self.mind is None or self.context is None:
            return failed("现在没有能看着屏幕做事的模型，没有执行")
        if self._is_known_game():
            return self._play({"text": self.context.words})
        self.arrived = ""
        return self.mind.work(self, self.context)

    def glance(self, said: str) -> str:
        """For the first glance, which must not read text from the screen: what kind of window is in front, and which of the
        user's own words stand in it."""
        there = {w["hwnd"]: w for w in (self._read("list_windows") or {}).get("windows", [])}
        hwnd = self.window if self.window in there else self._in_view()
        if hwnd is None:
            return ""
        own, self.window = self.window, hwnd
        try:
            els = self.everything()
        finally:
            self.window = own
        browser = (there.get(hwnd, {}).get("process_name") or "").lower() in (PROCESSES["edge"], PROCESSES["chrome"])
        tabs = browser_tabs(els) if browser else []
        kind = f"a web page, {len(tabs)} tabs are open in this browser" if tabs else "a web page" if browser else "a window of a program"
        words = on_screen(said, [e["name"] for e in els if e["name"]])
        programs = {clean(p["name"]) for p in self.programs.values()} | {w for names in APPS.values() for w in names}
        words = [w for w in words if clean(w) not in programs]           # "打开微信" is the program, also if a page mentions it
        return kind + ("; these of the user's words stand there: " + ", ".join(f'"{w}"' for w in words) if words else "")

    def everything(self) -> list[dict]:
        """The window's elements, also those out of sight, each marked "visible"."""
        if self.whole is not None:
            try:
                els = self.whole(self.window)
                if els:
                    return els
            except Exception:  # noqa: BLE001 - then what is in sight has to do
                pass
        return (self._read("uia_snapshot", hwnd=self.window) or {}).get("elements", [])

    def bring_into_view(self, element: dict) -> dict | None:
        """Scroll until this control can be seen. Its place is known, so the way and the distance are too."""
        kind = (element["name"], element["control_type"])
        order = lambda els: sorted((e for e in els if (e["name"], e["control_type"]) == kind), key=lambda e: (e["rect"][1], e["rect"][0]))  # noqa: E731
        first = order(self.everything())
        nth = next((i for i, e in enumerate(first) if e["rect"] == element["rect"]), 0)
        per_notch, stuck = 100.0, 0
        for _ in range(14):
            els = self.everything()
            same, area = order(els), page_area([e for e in els if e.get("visible", True)])
            if nth >= len(same) or self.ctl.safety.state is not SafetyState.RUNNING or not self._focus(self.window):
                return None
            e = same[nth]
            left, top, right, bottom = e["rect"]
            if area is None:
                return e if e.get("visible", True) else None
            middle, away = (area[1] + area[3]) // 2, (top + bottom) // 2 - (area[1] + area[3]) // 2
            if e.get("visible", True) and area[1] + 60 <= (top + bottom) // 2 <= area[3] - 40:      # not under a fixed header
                return e
            if stuck >= 2:
                return e if e.get("visible", True) else None
            x = min(max((left + right) // 2, area[0] + 40), area[2] - 40) if stuck else (area[0] + area[2]) // 2   # a list inside the page?
            notches = max(1, min(30, round(abs(away) / per_notch)))
            r = self.ctl.scroll(x, middle, -notches if away > 0 else notches)
            if not r.success:
                return None

            def moved():
                now = order(self.everything())
                return nth < len(now) and now[nth]["rect"][1] != top and now[nth]
            now = self._wait(moved, 1.0, 0.05)
            stuck = 0 if now else stuck + 1
            if now:
                time.sleep(min(0.25, self.settle_s))         # smooth scrolling comes to rest
                last = order(self.everything())
                gone = abs((last[nth]["rect"][1] if nth < len(last) else now["rect"][1]) - top)
                per_notch = max(10.0, gone / notches)
        return None

    def _tell(self, s) -> Outcome:
        text = self._filled(s["text"])
        if not text:
            return failed("要告诉你的内容还没有找到")
        self.told.append(text)
        return Outcome("done", text if len(text) <= 500 else text[:500] + "…")

    def _type_text(self, s) -> Outcome:
        text = self._filled(s["text"])
        if text is None:
            return failed("要写的内容还没有抄到，没有写入")
        s = {**s, "text": text}
        if re.fullmatch(r"(?:那个|这个|一个)?(?:新的?|新建的?)?(?:记事本|笔记本?|文本)?(?:里面?|文件|文档|窗口|笔记)*", s.get("target", "x")):
            del s["target"]                  # "into the new note": that is the note itself, not a field on a page
        if "target" in s:
            return self._fill(s["target"], text)
        if "app" in s and self._app_id(s["app"]) != "notepad":
            return failed("我现在只会在自己新建的记事本文件或网页的输入框里写字，没有写入")
        name = next((c.slots["file"] for c in self.coming if c.intent == "save" and "file" in c.slots), None)
        if self.note is None or (name and Path(name).stem != self.note.path.stem):           # a note of an earlier task keeps its own name
            made = self._new_note(name)
            if made.status != "done":
                return made
        if not self._focus(self.note.hwnd):  # the task may have been in the browser meanwhile
            return failed("没能切回记事本，没有写入")
        old = self.note.text
        try:
            self.note.set_text(f"{old}\n{s['text']}" if old else s["text"])
        except OwnTabError as e:
            return failed(f"没有写入：{e}")
        return Outcome("done", "已写入，读回一致")

    def _save(self, s) -> Outcome:
        if self.note is None:
            return failed("我只会保存自己新建的记事本文件，现在没有这样的文件")
        want = s.get("file")
        if want and want not in (self.note.path.name, self.note.path.stem):
            return failed(f"文件已经叫 {self.note.path.name}，我还不会另存为别的名字")
        if not self._focus(self.note.hwnd):
            return failed("没能切回记事本，没有保存")
        try:
            self.note.save()
        except OwnTabError as e:
            return failed(f"没有保存成功：{e}")
        return Outcome("done", f"已保存到 {self.note.path}")

    def _open_url(self, s) -> Outcome:
        try:
            url = web_address(s["url"])
        except ValueError:
            return failed("这不是可以打开的网址，没有执行")
        app = self._browser(s.get("app", ""))
        r = self.ctl.launch_application(app, [url])
        if not r.success or not r.data.get("hwnd"):
            return failed(f"没能打开网页：{r.error or '没有出现窗口'}")
        self.window = self.used[app] = hwnd = r.data["hwnd"]
        host = urlsplit(url).hostname.lower().removeprefix("www.")

        def shown():
            for bar in ADDRESS_BARS:
                d = self._read("uia_get_text", hwnd=hwnd, name=bar, control_type="Edit")
                if d and host in (d.get("text") or "").lower():
                    return True
            return False
        if not self._wait(shown):
            return Outcome("unsure", f"已让浏览器打开 {url}，但没能在地址栏里确认")
        title = self._settled_title(hwnd)
        if ERROR_PAGE.search(title):
            return failed(f"网页没有正常打开，窗口显示“{title[:60]}”")
        if not self._focus(hwnd):            # a page nobody sees is not what was asked for
            return Outcome("unsure", f"已打开 {url}，但浏览器不在最前面")
        return Outcome("done", f"已打开 {url}")

    def _browser(self, name: str) -> str:
        """The one that was named, else the one in use."""
        used = [a for a in self.used if a in ("edge", "chrome")]
        named = BROWSER.search(self.context.words) if self.context is not None else None
        app = self._app_id(name) if name else next((a for a in used if self.used[a] == self.window), None) or (self._app_id(named[1] or named[2]) if named else used[-1] if used else None)
        return app if app in ("edge", "chrome") else "edge"

    def leave_notes(self) -> str | None:
        """The user's notes are private: unless they spoke of them, nothing is read or pressed in a Notepad window that happens to be in
        front. Goes back to the browser this task works with; else says why it stops."""
        if self.context is None or NOTES.search(self.context.all_words()):
            return None
        windows = {w["hwnd"]: (w.get("process_name") or "").lower() for w in (self._read("list_windows") or {}).get("windows", [])}
        if windows.get(self.window) != PROCESSES["notepad"]:
            return None
        back = next((h for a, h in reversed(self.used.items()) if a in ("edge", "chrome") and h in windows), None)
        if back is None:
            return "现在最前面是你的记事本，你没有说要用它，所以我没有动它。请告诉我要在哪个窗口里做"
        self.window = back
        return None

    def _search(self, s) -> Outcome:
        asked = s.get("app", "").lower()     # "换成必应搜" names the site, not a browser
        page = ENGINES["必应"] if re.search("必应|bing", asked) else ENGINES["百度"] if re.search("百度|baidu", asked) else self.search_page
        url = page + quote_plus(s["text"])
        r = self._open_url({"url": url, "app": self._browser("" if page != self.search_page else s.get("app", ""))})
        if r.status != "done":
            return replace(r, message=r.message.replace(url, "搜索页"))
        return Outcome("done", f"已搜索{quoted(s['text'])}")

    def _settled_title(self, hwnd: int) -> str:
        """The window's title once it has not changed for a moment (an error page announces itself there)."""
        end = time.monotonic() + self.settle_s
        title, since = self._title(hwnd), time.monotonic()
        while time.monotonic() < end and time.monotonic() - since < 0.35:
            time.sleep(0.05)
            now = self._title(hwnd)
            if now != title:
                title, since = now, time.monotonic()
        return title

    def _switch_window(self, s) -> Outcome:
        name = s.get("app") or s.get("target") or ""
        app = self._app_id(name)
        there = {w["hwnd"] for w in (self._read("list_windows") or {}).get("windows", [])}
        if app and self.used.get(app) in there:
            hwnd = self.used[app]            # "back to the browser": the one we used, not another one of the user's
        elif app:
            r = self.ctl.activate_application(app)
            hwnd = (r.data.get("window") or {}).get("hwnd") if r.success else None
        else:
            hits = [w for w in (self._read("list_windows") or {}).get("windows", []) if name and name.lower() in w["title"].lower()]
            if len(hits) > 1:
                return failed(f"有 {len(hits)} 个窗口都叫“{name}”，不知道是哪一个")
            hwnd = hits[0]["hwnd"] if hits else None
        if not hwnd:
            return failed(f"没有找到窗口“{name}”", retry=True)
        if not self._focus(hwnd):
            return failed(f"没能把“{name}”切到最前面", retry=True)
        self.window = hwnd
        return Outcome("done", f"已切换到{name}")

    def _close(self, s) -> Outcome:
        """A window we did not open, or that also holds the user's tabs, is closed only after they confirm it."""
        if re.fullmatch(r"(这个|那个|现在|当前|的|整个|\s)*(网页|页面|标签页?|窗口|window|page|tab)", s.get("app", ""), re.I):
            thing = s["app"]                 # "网页" is no program
            s = {k: v for k, v in s.items() if k != "app"} | ({} if re.search("窗口|window", thing, re.I) else {"target": "网页"})
        what = s.get("app") or s.get("target") or "当前窗口"
        if re.search(r"标签|笔记|文件|文档", s.get("target", "")) and "app" not in s:
            if self.note is None:
                return failed("我只会关自己新建的笔记标签，现在没有")
            if not self._focus(self.note.hwnd):
                return failed("没能切回记事本，没有关掉")
            try:
                self.note.close()
            except OwnTabError as e:
                return failed(f"没有关掉：{e}")
            name, self.note = self.note.path.name, None
            return Outcome("done", f"已关掉 {name} 这个标签，文件还在")
        if re.search(r"网页|页面|标签", s.get("target", "")) and "app" not in s and self._tabs(self.window) > 1:
            return self._close_tab(self.window)
        if re.search(r"网页|页面|标签", s.get("target", "")):
            s = {}                           # the only page: closing it closes the window
            what = "当前网页"
        app = self._app_id(what)
        same = [w["hwnd"] for w in (self._read("list_windows") or {}).get("windows", [])
                if app and (w.get("process_name") or "").lower() == PROCESSES[app]]
        if len(same) > 1 and re.search(r"第.{1,2}个|左边|右边|另一个|所有|全部|都", what):
            return failed(f"现在有 {len(same)} 个这样的窗口，我还分不清是哪一个，请你自己关")
        if self.window not in same and ("app" in s or "target" in s):        # else: the one we just worked in
            moved = self._switch_window(s)
            if moved.status != "done":
                return moved
        hwnd = self.window
        if hwnd is None:
            return failed("不知道要关哪个窗口，请说出它的名字")
        tabs = self._tabs(hwnd)
        asked = f"关闭{what}" + (f"（里面有 {tabs} 个标签页）" if tabs > 1 else "")
        if tabs > 1 and hwnd in self.ctl.safety.owned_windows:       # for other windows the executor asks anyway
            if not self.approver.ask_user(asked, self._title(hwnd), "会关掉里面所有的标签页"):
                return failed(f"你没有同意，所以没有关闭{what}")
            self._after_question()
        r, why = self._risky(lambda: {"action": "close_window", "parameters": {"hwnd": hwnd}}, hwnd, asked)
        if not r.success:
            return failed(f"没有关闭{what}：{why}")
        if not r.data.get("closed"):
            return Outcome("unsure", f"已让{what}关闭，但它还开着，可能在问你要不要保存")
        self.window = None
        if self.note is not None and self.note.hwnd == hwnd:
            self.note = None
        return Outcome("done", f"已关闭{what}")

    def _after_question(self) -> None:
        """Clicking an answer is physical input, which the executor books as a takeover. The answer says go on; a stop
        or a pause is not undone."""
        time.sleep(0.3)
        safety = self.ctl.safety
        if safety.state is SafetyState.TAKEOVER and (safety.reason or "").startswith("physical"):
            safety.resume()
        self._since = time.monotonic()       # the time the user needed for the answer does not count

    def _tabs(self, hwnd: int | None) -> int:
        """Open tabs of a browser window, 0 for any other window. Tabs drawn inside a page do not count."""
        w = next((w for w in (self._read("list_windows") or {}).get("windows", []) if w["hwnd"] == hwnd), None)
        if w is None or (w.get("process_name") or "").lower() not in (PROCESSES["edge"], PROCESSES["chrome"]):
            return 0
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        area = page_area(els)
        return sum(e["control_type"] == "TabItem" and (area is None or not inside(e["rect"], area)) for e in els)

    def _close_tab(self, hwnd: int) -> Outcome:
        before, title = self._tabs(hwnd), self._title(hwnd)
        if not self._focus(hwnd):
            return failed("浏览器不在最前面，没有关网页")

        def build() -> dict | None:          # the page must still be the one that was meant
            return {"action": "hotkey", "parameters": {"keys": ["ctrl", "w"]}} if self._title(hwnd) == title else None
        r, why = self._risky(build, hwnd, "关闭当前网页（只关这一个标签页）")
        if r is None or not r.success:
            return failed(f"没有关闭网页：{why}")
        if not self._wait(lambda: self._tabs(hwnd) == before - 1, 3.0):
            return Outcome("unsure", "已让浏览器关闭这个网页，但没能确认")
        return Outcome("done", "已关闭这个网页，其他标签页还在")

    def _folder(self, name: str) -> tuple[Path | None, str]:
        """A folder of that name on the desktop, in the documents or the downloads (where the executor may look)."""
        given = Path(name.strip().strip('"“”'))
        if given.is_absolute():
            return (given, "") if given.is_dir() and self._read("file_list", path=str(given), limit=1) is not None else (None, "没有这个文件夹，或者它不在我能看的地方")
        hits = []
        for root in self.ctl.config.file_roots:
            entries = (self._read("file_list", path=str(Path(root).expanduser()), limit=2000) or {}).get("entries", [])
            hits += [Path(e["path"]) for e in entries if e["is_dir"] and e["name"].lower() == str(given).lower()]
        if len(hits) != 1:
            return None, "桌面、文档和下载里都没有这个名字的文件夹" if not hits else f"有 {len(hits)} 个文件夹都叫这个名字，请说完整路径"
        return hits[0], ""

    def _check_project(self, s) -> Outcome:
        """Open the folder in VS Code, read its problem count, and look through the files. Nothing is changed or run."""
        folder, why = self._folder(s["folder"])
        if folder is None:
            return failed(f"不能检查“{s['folder']}”：{why}")
        r = self.ctl.launch_application("vscode", [str(folder)])
        if not r.success or not r.data.get("hwnd"):
            return failed(f"没能用 VS Code 打开它：{r.error or '没有出现窗口'}")
        self.window = self.used["vscode"] = hwnd = r.data["hwnd"]
        shown = self._wait(lambda: folder.name.lower() in self._title(hwnd).lower())
        facts, seen = look_through(folder), {}

        def count() -> bool:
            els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
            seen["trust"] = asks_for_trust(els)
            now = editor_says(els)
            steady, seen["says"] = now is not None and now == seen.get("says"), now
            return steady or seen["trust"]
        self._wait(count, poll_s=1.0)            # its checks need a moment: the same answer twice in a row
        editor = None if seen.get("trust") else seen.get("says")
        text = report(facts, describe(self.reader.client, facts) if self.reader else "", editor)
        self.copied.append(text)
        if seen.get("trust"):
            return Outcome("unsure", text + "VS Code 在问你是否信任这个文件夹，这个要你自己决定。")
        if not shown or editor is None:
            return Outcome("unsure", text + ("没能读到 VS Code 的问题数。" if shown else "没能确认 VS Code 打开的是这个文件夹。"))
        return Outcome("done", text)

    def _scroll(self, s) -> Outcome:
        self.window = self.window or self._in_view()
        if self.window is None or not self._focus(self.window):
            return failed("不知道要滚动哪个窗口")
        b = (self._read("get_window_bounds", hwnd=self.window) or {})
        left, top, right, bottom = b.get("frame") or b["rect"]
        before = self._state(self.window)
        d = s["direction"]
        r = self.ctl.scroll((left + right) // 2, (top + bottom) // 2, 5 if d in ("up", "right") else -5,
                            horizontal=d in ("left", "right"))
        if not r.success:
            return failed(f"没有滚动：{r.error}")
        moved = self._wait(lambda: self._state(self.window) != before, 2.0)
        return Outcome("done", "已滚动") if moved else Outcome("unsure", "已滚动，但画面没有变化，可能已经到头了")

    # ------------------------------------------------------------ finding and clicking, with other ways if it fails
    def _choose(self, hwnd: int, target: str) -> Outcome | None:
        """If no single control has just this name, the mind reads the page and says which one is meant. None: the name was enough, or
        it could not tell; then the picture has to help."""
        if self.mind is None or self.context is None or self.minding or PICTURE.search(target) or not self._focus(hwnd):
            return None
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        shot = self._read("screenshot")
        plain = Locator(reader=getattr(self.locator, "reader", None))
        if plain.locate(target, els, shot["capture"] if shot else None, area=self._bounds(hwnd)).found:
            return None
        self.settled()                       # a page that is still loading has no complete list
        c, question = self.mind.pick(self, self.context, target)
        if question:
            return Outcome("ask", question)
        if question is None:
            return failed(f"没有找到{quoted(target)}")
        if c is None:
            return None
        from .mind import COMMITS, MONEY
        if MONEY.search(c.name) and not MONEY.search(target):
            return failed(f"最像的是{quoted(c.name[:40])}，付款、下单这类事请你自己来", retry=False)
        if COMMITS.search(c.name) and not COMMITS.search(target):
            if not self.approver.ask_user(f"点击{quoted(c.name[:40])}", self._title(hwnd), "这可能会替你答应或下载什么"):
                return failed("你没有同意，所以没有点击", retry=False)
            self._after_question()
        element = c.element if c.visible else self.bring_into_view(c.element)
        if element is None:
            return failed(f"找到了{quoted(c.name[:40])}，但没能把它翻到眼前")
        near = c.near.removeprefix("of: ") if c.near.startswith("of: ") else ""
        return self._click({"target": target, "control": element, "near": f"是{quoted(near)}的那个" if near else ""})

    def _find(self, hwnd: int, target: str, only: set[str] | None = None):
        """(location, "") or (None, why). While the control is missing and the window keeps changing, look again."""
        end = time.monotonic() + self.wait_s
        while True:
            if not self._focus(hwnd):
                return None, "窗口不在最前面"
            state = self._state(hwnd)
            els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
            if only:
                els = [e for e in els if e["control_type"] in only]
            shot = self._read("screenshot")
            if getattr(self.locator, "reader", None):
                loc = self.locator.locate(target, els, shot["capture"] if shot else None, area=self._bounds(hwnd))
            else:
                loc = self.locator.locate(target, els, shot["capture"] if shot else None)
            if loc.found:
                # The model looks for seconds. If the window has changed meanwhile, its answer is about an old picture.
                changed = loc.method not in ("uia", "text") and self._state(hwnd) != state
                if not changed or time.monotonic() >= end + self.wait_s:
                    kind = next((e["control_type"] for e in els if e["name"] == loc.name and tuple(e["rect"]) == tuple(loc.rect or ())), "")
                    if kind == "TabItem" and "按钮" in target:       # the tab carries the page's title: not a button
                        return None, "没有找到它"
                    return self._where_now(hwnd, loc), ""
                time.sleep(self.settle_s / 2)
                continue
            if self.ctl.safety.state is not SafetyState.RUNNING:
                return None, "已被你中断"
            if self.give_up():
                return None, self.gave_up or "你又说了别的"
            if not self._wait(lambda: self._state(hwnd) != state, max(0.0, end - time.monotonic()), 0.3):
                return None, "没有找到它"
            time.sleep(self.settle_s / 2)

    def _bounds(self, hwnd: int) -> tuple[int, int, int, int] | None:
        b = self._read("get_window_bounds", hwnd=hwnd) or {}
        r = b.get("frame") or b.get("rect")
        return tuple(r) if r else None

    def written(self, hwnd: int) -> list[dict]:
        """The words that can be seen in a window, for programs that draw their own buttons."""
        shot = self._read("screenshot") if getattr(self.locator, "reader", None) else None
        return written(self.locator.reader, shot["capture"], self._bounds(hwnd)) if shot else []

    def _nameless(self, loc, words: str) -> str | None:
        """Buttons are judged by their names (executor.safety). One that has none, only words painted on it, is judged by these
        words here: what gives a permission stays untouched, what sends, deletes or pays needs a yes. None: go on."""
        if loc.name and loc.method != "text":
            return None
        config = self.ctl.config
        if any(re.search(p, words, re.I) for p in config.permission_patterns):
            return "这会给出权限，请你自己来点"
        if any(re.search(p, words, re.I) for p in config.destructive_patterns) or MONEY.search(words):
            if not self.approver.ask_user(f"点击{quoted(words[:40])}", self._title(self.window), "这个按钮可能删除、发送或付款"):
                return "你没有同意，所以没有执行"
            self._after_question()
        return None

    def _where_now(self, hwnd: int, loc):
        """Looking can take seconds. A control that has moved meanwhile is taken where it is now."""
        if not loc.name or loc.rect is None:
            return loc
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        same = [e for e in els if e["name"] == loc.name and e["control_type"] != "Text"]
        if len(same) != 1 or tuple(same[0]["rect"]) == tuple(loc.rect):
            return loc
        left, top, right, bottom = same[0]["rect"]
        return replace(loc, rect=(left, top, right, bottom), point=((left + right) // 2, (top + bottom) // 2))

    def _instead(self, hwnd: int, target: str) -> str | None:
        """The button may have another name today. The model names the one that serves the purpose; the user decides."""
        shot = self._read("screenshot")
        if self.locator.repicker is None or not shot:
            return None
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        area = page_area(els)
        picked, _ = self.locator.repicker.choose(target, [e for e in els if inside(e["rect"], area)], shot["capture"].region)
        if picked is None or not self.approver.ask_user(f"没有找到{quoted(target)}，改点{quoted(picked['name'])}", self._title(hwnd),
                                                        "名字和你说的不一样"):
            return None
        self._after_question()
        return picked["name"]

    def _this(self, hwnd: int, element: dict):
        """Where this control is now: same name and kind, the nearest one to where it was."""
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        same = [e for e in els if e["name"] == element["name"] and e["control_type"] == element["control_type"]]
        if not same:
            return None
        was = element["rect"]
        now = min(same, key=lambda e: abs(e["rect"][0] - was[0]) + abs(e["rect"][1] - was[1]))
        left, top, right, bottom = now["rect"]
        return Location(True, "uia", "picked from the list", ((left + right) // 2, (top + bottom) // 2), (left, top, right, bottom), now["name"])

    def _painted(self, hwnd: int, element: dict):
        """The same for words that are only painted there: they are read once more."""
        same = [e for e in self.written(hwnd) if clean(e["name"]) == clean(element["name"])]
        if not same:
            return None
        was = element["rect"]
        left, top, right, bottom = min(same, key=lambda e: abs(e["rect"][0] - was[0]) + abs(e["rect"][1] - was[1]))["rect"]
        return Location(True, "text", "picked from the list", ((left + right) // 2, (top + bottom) // 2), (left, top, right, bottom), None)

    def settled(self, quiet_s: float = 0.5, at_most_s: float = 4.0) -> None:
        """Wait until the window has stopped changing, e.g. a page that is still loading."""
        end, state, since = time.monotonic() + at_most_s, self._state(self.window), time.monotonic()
        while time.monotonic() < end and time.monotonic() - since < min(quiet_s, self.settle_s):
            time.sleep(0.1)
            now = self._state(self.window)
            if now != state:
                state, since = now, time.monotonic()

    def _named(self, hwnd: int, name: str):
        """Where the only control of this name is now, or None."""
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        same = [e for e in els if e["name"] == name and e["control_type"] != "Text"]
        if len(same) != 1:
            return None
        left, top, right, bottom = same[0]["rect"]
        return Location(True, "agreed", "the user agreed to this one", ((left + right) // 2, (top + bottom) // 2), (left, top, right, bottom), name)

    def _cover(self, loc) -> str | None:
        """The name of what lies over the control, by asking Windows what is at that point. None: nothing, or unknown."""
        ctx = self._at(loc.point, loc.name) if loc.name and self.ctl.safety.probe else None
        if ctx is None or ctx.control_type == "Document" or loc.name in (ctx.name, *ctx.ancestors):     # Document: too coarse
            return None
        # A nameless picture or box inside the control is not a cover; a named thing or a dialog around it is.
        return ctx.name or next(iter(ctx.ancestors), None)

    def _at(self, point, name: str):
        """What Windows says is at a point. Browsers answer the first question about a spot from memory and may be wrong;
        so ask again for a moment before believing that it is not the control called name."""
        ctx, end = None, time.monotonic() + self.ask_again_s
        while True:
            ctx = self.ctl.safety.probe.element_context_at(*point) or ctx
            if (ctx is not None and name in (ctx.name, *ctx.ancestors)) or time.monotonic() >= end:
                return ctx
            time.sleep(0.05)

    def _dismiss(self, hwnd: int) -> str | None:
        """Close a popup with a button that does nothing else. Returns the button's name, or None."""
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        area = page_area(els)                # the browser's own close buttons lie outside the page
        if area is None:
            return None
        for e in els:
            x, y = (e["rect"][0] + e["rect"][2]) // 2, (e["rect"][1] + e["rect"][3]) // 2
            if e["control_type"] != "Button" or not DISMISS.fullmatch(e["name"].strip()) or not inside(e["rect"], area):
                continue
            top = self._at((x, y), e["name"])
            if top is None or e["name"] not in (top.name, *top.ancestors):
                continue                     # covered itself: not the popup's button
            before = self._state(hwnd)
            r = self.ctl.click(x, y)
            if r.success and self._wait(lambda: self._state(hwnd) != before, 3.0):
                return e["name"]
        return None

    @staticmethod
    def _changed(before, after, point) -> bool:
        """Has the window changed because of a click at point? If that was inside the page, only the page counts: the
        browser's tabs and title change by themselves."""
        if before == after:
            return False
        area = page_area([{"control_type": t, "rect": r} for t, _, r, _ in before[1]])
        if area is None or not (area[0] <= point[0] < area[2] and area[1] <= point[1] < area[3]):
            return True
        return {e for e in before[1] if inside(e[2], area)} != {e for e in after[1] if inside(e[2], area)}

    def _enabled_now(self, hwnd: int, loc) -> bool:
        els = (self._read("uia_snapshot", hwnd=hwnd) or {}).get("elements", [])
        same = [e for e in els if e["name"] == loc.name and tuple(e["rect"]) == tuple(loc.rect or ())]
        return not same or any(e.get("enabled", True) for e in same)

    def _click(self, s) -> Outcome:
        if "app" in s:
            moved = self._switch_window({"app": s["app"]})
            if moved.status != "done":
                return moved
        self.window = self.window or self._in_view()
        hwnd = self.window
        if hwnd is None:
            return failed("不知道要在哪个窗口里点，请说出窗口的名字")
        target, found, extra = s["target"], {}, [s["near"]] if s.get("near") else []
        if "control" not in s:
            chosen = self._choose(hwnd, target)
            if chosen is not None:
                return chosen

        def build() -> dict | None:
            if "control" in s:               # exactly this one, picked from the window's own list
                loc, why = (self._painted if s["control"].get("seen") else self._this)(hwnd, s["control"]) if self._focus(hwnd) else None, "它不在了"
            elif "instead" in found:         # the user has already agreed to another button
                loc, why = self._named(hwnd, found["instead"]) if self._focus(hwnd) else None, "画面变了"
            else:
                loc, why = self._find(hwnd, target)
                if loc is None and why == "没有找到它":
                    name = self._instead(hwnd, target)
                    if name:
                        found["instead"] = name
                        extra.append(f"没有找到它，经你同意改点了{quoted(name)}")
                        return build()
            if loc is None:
                found["why"] = why
                return None
            if "asked" not in found:
                refused = self._nameless(loc, target)
                if refused:
                    found["why"] = refused
                    return None
                found["asked"] = True
            cover = self._cover(loc)
            if cover:
                closed = self._dismiss(hwnd) if "closed" not in found else None
                if closed is None:
                    found["why"] = f"它被“{cover[:40]}”挡住了，我没有找到能放心关掉它的按钮"
                    return None
                found["closed"] = closed
                extra.append(f"先用“{closed}”关掉了挡在前面的“{cover[:40]}”")
                return build()
            if not self._wait(lambda: self._enabled_now(hwnd, loc), self.wait_s / 2):
                found["why"] = "它是灰色的，现在不能点，可能要先勾选或填写别的内容"
                return None
            b = self._read("get_window_bounds", hwnd=hwnd) or {}
            left, top, right, bottom = b.get("frame") or b.get("rect") or (0, 0, 0, 0)
            if not (left <= loc.point[0] < right and top <= loc.point[1] < bottom):
                found["why"] = "找到的位置在窗口外面"
                return None
            if found.get("name", loc.name) != loc.name:              # second look, after a confirmation
                found["why"] = "画面变了，那里已经是别的控件"
                return None
            found["name"] = loc.name
            found["before"], found["point"] = self._state(hwnd), loc.point
            return {"action": "click", "parameters": {"x": loc.point[0], "y": loc.point[1]}}

        r, why = self._risky(build, hwnd, f"点击{quoted(target)}")
        if r is None:
            return failed(f"没有点击{quoted(target)}：{found.get('why', why)}")
        if not r.success:
            return failed(f"没有点击{quoted(target)}：{why}")
        name, wanted = clean(found["name"] or ""), clean(target)
        if name and "instead" not in found and name not in wanted and wanted.removesuffix("按钮").strip() not in name:
            extra.append(f"上面写的是{quoted(found['name'].strip())}")          # found by its looks: say what it really was
        note = "".join(f"（{x}）" for x in extra)
        reached = s.get("until", lambda: False)                      # a switch that turns looks the same to _changed
        if not self._wait(lambda: reached() or self._changed(found["before"], self._state(hwnd), found["point"]), 3.0):
            return Outcome("unsure", f"已点击{quoted(target)}，但没有看到界面变化{note}")
        new = {name for _, name, _, _ in self._state(hwnd)[1]} - {name for _, name, _, _ in found["before"][1]}
        problem = next((n for n in sorted(new, key=len) if PROBLEM.search(n) and len(n) <= 120), None)
        if problem:                          # pressing it again could do something twice: that is for the user to decide
            return failed(f"已点击{quoted(target)}，但界面提示“{problem[:60]}”{note}")
        return Outcome("done", f"已点击{quoted(target)}，界面有变化{note}")
