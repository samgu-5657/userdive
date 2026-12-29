"""A game window as games.anygame sees it: pictures of the window come in, single clicks and keys go out, only into that window."""
from __future__ import annotations

import re
import time

from executor.safety import SafetyState

# Playing by program is forbidden in these, watched by anti-cheat programs, or against other people. No list can be complete:
# the user is asked before the first round of every game as well.
ONLINE = re.compile(
    r"valorant|无畏契约|league of legends|英雄联盟|counter-?strike|\bcs ?2\b|\bcsgo\b|dota|overwatch|守望先锋|fortnite|堡垒之夜|pubg|绝地求生|和平精英|apex|call of duty|使命召唤|"
    r"rainbow six|彩虹六号|clash royale|皇室战争|clash of clans|部落冲突|王者荣耀|honor of kings|原神|genshin|星穹铁道|star ?rail|绝区零|zenless|鸣潮|wuthering|"
    r"world of warcraft|魔兽世界|final fantasy xiv|最终幻想14|梦幻西游|永劫无间|naraka|roblox|among us|liar'?s bar|poker ?stars|扑克之星|casino|赌场|bet365|"
    r"chess\.com|lichess|天天象棋|炉石|hearthstone|elden ring|艾尔登法环|destiny 2|escape from tarkov|逃离塔科夫|rust$|dead by daylight|黎明杀机|street fighter|街头霸王|rocket league", re.I)
REST_S = 0.3                                 # how long the mouse rests on a thing before the click
LAUNCHERS = {"steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "epicwebhelper.exe", "battle.net.exe", "galaxyclient.exe", "ubisoftconnect.exe", "eadesktop.exe"}
BROWSERS = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe"}


class Interrupted(Exception):
    """The game cannot go on. The text says why, for the user."""


class WindowGame:
    def __init__(self, ctl, hwnd: int, area: list[int] | None = None, sleep=time.sleep):
        """area: the part of the window that belongs to the game, on the screen; for a browser its page."""
        self.ctl, self.hwnd, self.area, self.sleep = ctl, hwnd, area, sleep
        self._at = (0, 0, 1, 1)

    def __enter__(self) -> "WindowGame":
        self.ctl.safety.allowed_windows = {self.hwnd}            # whatever goes wrong: no click and no key lands anywhere else
        return self

    def __exit__(self, *_) -> None:
        self.ctl.safety.allowed_windows = None

    def check(self) -> None:
        if self.ctl.safety.state is not SafetyState.RUNNING:
            raise Interrupted("已被你中断")
        front = self.ctl.query({"action": "get_active_window", "parameters": {}})
        if not front.success or (front.data.get("window") or {}).get("hwnd") != self.hwnd:
            raise Interrupted("游戏窗口不在最前面了")

    def look(self):
        self.check()
        r = self.ctl.query({"action": "screenshot", "parameters": {"hwnd": self.hwnd}})
        if not r.success:
            raise Interrupted("看不到游戏画面")
        shot = r.data["capture"]
        img, left, top = shot.image, shot.region.left, shot.region.top
        if self.area:
            x1, y1, x2, y2 = self.area
            box = (max(0, x1 - left), max(0, y1 - top), min(img.width, x2 - left), min(img.height, y2 - top))
            if box[2] - box[0] > 50 and box[3] - box[1] > 50:
                img, left, top = img.crop(box), left + box[0], top + box[1]
        self._at = (left, top, img.width, img.height)
        return img

    def do(self, move: list) -> None:
        self.check()
        left, top, w, h = self._at
        at = lambda x, y: (left + min(w - 1, x * w // 1000), top + min(h - 1, y * h // 1000))  # noqa: E731
        kind = move[0]
        if kind in ("click", "right_click", "hover"):
            # Many games only take a click on what the mouse already rests on: they look where it is once per frame.
            x, y = at(*move[1:3])
            self.ctl.execute({"action": "move", "parameters": {"x": x, "y": y, "allow_repeat": True}})
            self.sleep(REST_S)
        if kind == "hover":
            return
        if kind == "key":
            r = self.ctl.press(move[1], allow_repeat=True)
        elif kind == "click":
            r = self.ctl.click(*at(*move[1:3]), allow_repeat=True)
        elif kind == "right_click":
            r = self.ctl.right_click(*at(*move[1:3]), allow_repeat=True)
        elif kind == "drag":
            r = self.ctl.drag(*at(*move[1:3]), *at(*move[3:5]), allow_repeat=True)
        else:
            r = self.ctl.execute({"action": "wait", "parameters": {"ms": int(move[1] * 1000)}})
        if not r.success:
            if self.ctl.safety.state is not SafetyState.RUNNING:
                raise Interrupted("已被你中断")
            raise Interrupted(f"这一步没有按下去：{r.error}")
