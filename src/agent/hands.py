"""Carry out one step and check what came of it. Every action goes through the executor and its safety checks.

An Outcome never claims more than was checked: "done" was verified, "unsure" was sent but could not be verified.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from executor.own_tab import OwnTab, OwnTabError
from executor.safety import SafetyState

from locator import Location
from locator.match import clean

from .plan import COPIED, Step, quoted, web_address
from .project import asks_for_trust, describe, editor_says, look_through, report
from .reading import inside, page_area

DESKTOP = {"Progman", "WorkerW", "Shell_TrayWnd"}
CONTROLLED_FROM = {"claude.exe", "windowsterminal.exe", "openconsole.exe", "conhost.exe", "powershell.exe", "pwsh.exe", "cmd.exe"}

PROCESSES = {"notepad": "notepad.exe", "edge": "msedge.exe", "chrome": "chrome.exe", "vscode": "code.exe"}
APPS = {"notepad": ("记事本", "notepad", "笔记本"), "edge": ("edge", "浏览器", "browser"),
        "chrome": ("chrome", "谷歌"), "vscode": ("vs code", "vscode", "visual studio code", "代码编辑器")}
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


class Hands:
    ask_again_s = 0.8                        # how long to doubt what Windows says is at a point

    def __init__(self, ctl, locator, approver: Approver, folder: Path, *, reader=None, spare: Path | None = None,
                 settle_s: float = 1.0, wait_s: float = 10.0):
        self.ctl, self.locator, self.approver = ctl, locator, approver
        self.folder = folder                 # new documents go here; existing files are never touched
        self.reader = reader                 # finds the text to copy (agent.reading.Reader)
        self.spare = spare                   # used when folder cannot be made (drive gone, no permission)
        self.settle_s, self.wait_s = settle_s, wait_s
        self.copied: list[str] = []          # texts copied in this task, in memory only
        self.told: list[str] = []            # what the user asked to be told, in memory only
        self.window: int | None = None       # the window the task works in
        self.used: dict[str, int] = {}       # the window last worked with, per application
        self.note: OwnTab | None = None
        self.coming: tuple[Step, ...] = ()   # later steps of the plan: a note needs its name when it is created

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
            if w.get("pid") != os.getpid() and not w.get("minimized") and w.get("class_name") not in DESKTOP \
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
        return next((a for a, words in APPS.items() if any(w in low for w in words)), None)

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
        return fn(step.slots)

    def _open_app(self, s) -> Outcome:
        app = self._app_id(s["app"])
        if app is None:
            return failed(f"我还不能打开“{s['app']}”，目前只支持记事本、Edge、Chrome 和 VS Code")
        if app == "notepad" and any(c.intent in ("type_text", "save") for c in self.coming):
            return self._new_note(next((c.slots["file"] for c in self.coming if c.intent == "save" and "file" in c.slots), None))
        r = self.ctl.launch_application(app)
        if not r.success or not r.data.get("hwnd"):
            return failed(f"没能打开{s['app']}：{r.error or '没有出现窗口'}")
        self.window = self.used[app] = r.data["hwnd"]
        if not self._focus(self.window):
            return Outcome("unsure", f"{s['app']}已经打开，但不在最前面")
        return Outcome("done", f"已打开{s['app']}")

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
        return Outcome("done", f"已写入{quoted(target)}，读回一致")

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
        if self.note is None:
            made = self._new_note(next((c.slots["file"] for c in self.coming if c.intent == "save" and "file" in c.slots), None))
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
        app = self._app_id(s.get("app", "")) if s.get("app") else "edge"
        if app not in ("edge", "chrome"):
            app = "edge"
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
            loc = self.locator.locate(target, els, shot["capture"] if shot else None)
            if loc.found:
                # The model looks for seconds. If the window has changed meanwhile, its answer is about an old picture.
                changed = loc.method != "uia" and self._state(hwnd) != state
                if not changed or time.monotonic() >= end + self.wait_s:
                    kind = next((e["control_type"] for e in els if e["name"] == loc.name and tuple(e["rect"]) == tuple(loc.rect or ())), "")
                    if kind == "TabItem" and "按钮" in target:       # the tab carries the page's title: not a button
                        return None, "没有找到它"
                    return self._where_now(hwnd, loc), ""
                time.sleep(self.settle_s / 2)
                continue
            if self.ctl.safety.state is not SafetyState.RUNNING:
                return None, "已被你中断"
            if not self._wait(lambda: self._state(hwnd) != state, max(0.0, end - time.monotonic()), 0.3):
                return None, "没有找到它"
            time.sleep(self.settle_s / 2)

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
        target, found, extra = s["target"], {}, []

        def build() -> dict | None:
            if "instead" in found:           # the user has already agreed to another button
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
        if not self._wait(lambda: self._changed(found["before"], self._state(hwnd), found["point"]), 3.0):
            return Outcome("unsure", f"已点击{quoted(target)}，但没有看到界面变化{note}")
        new = {name for _, name, _, _ in self._state(hwnd)[1]} - {name for _, name, _, _ in found["before"][1]}
        problem = next((n for n in sorted(new, key=len) if PROBLEM.search(n) and len(n) <= 120), None)
        if problem:                          # pressing it again could do something twice: that is for the user to decide
            return failed(f"已点击{quoted(target)}，但界面提示“{problem[:60]}”{note}")
        return Outcome("done", f"已点击{quoted(target)}，界面有变化{note}")
