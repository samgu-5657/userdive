"""The practice range that comes with the program (practice/range3d): opened by the assistant itself and shot at with fast reflexes.

It is the only shooting game this is for. The window is one that this module has just opened, so no other game can ever be meant.
It is opened in the mode in which the view follows the cursor and nothing puts the cursor back: every safety check of the executor
stays as it is.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from executor.safety import SafetyState

from .aim_player import AimPlayer

HOME = Path(__file__).resolve().parents[2]                    # the project, or "backend" of the installed program
TITLE, SIZE, START, BAR = "LCA Range", (1280, 720), (640, 444), 54
HEAD, EDGE, PANEL = (249, 115, 22), (255, 237, 213), (30, 41, 59)
CLOSE = (400, 260)                                            # the surroundings of the crosshair
SENS, MARGIN = 0.08, 12                                       # degrees per step: fine enough for far heads, and 45 degrees to each side still fit into the window
MEANT = re.compile(r"靶场|打靶|练枪|打人头|个人头|练瞄准|瞄准练习|shooting range|aim (practice|trainer)", re.I)
THEIRS = re.compile(r"我(想|要|来)?自己(来)?(打|玩|练)|让我(来)?(打|玩|练|自己)")             # the user wants to shoot
DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2}


@dataclass(frozen=True)
class Wish:
    count: int = 30
    speed: str = "medium"
    move: bool = False

    def words(self) -> str:
        return f"{self.count} 个{'会左右移动的' if self.move else ''}人头，{ {'slow': '慢速', 'medium': '中速', 'fast': '快速'}[self.speed] }"


def number(text: str) -> int | None:
    m = re.search(r"(\d{1,3}|[两一二三四五六七八九十百]{1,5})\s*(?:个|人头|只|發|发)", text)
    if not m:
        return None
    if m[1].isdigit():
        return int(m[1])
    total, last = 0, 0
    for c in m[1]:
        if c in DIGITS:
            last = DIGITS[c]
        else:
            total, last = total + (last or 1) * (10 if c == "十" else 100), 0
    return total + last


def wish(said: str) -> Wish:
    said = re.sub(r"(别|不要|不用|不)太?(快|难)", "", said)
    still = re.search(r"不(要|会)?(移|动)|站着|静止|固定", said)
    return Wish(max(1, min(100, number(said) or 30)),
                "fast" if re.search(r"(?<![赶尽])快|难|fast|hard", said, re.I) else "slow" if re.search(r"慢|简单|容易|slow|easy", said, re.I) else "medium",
                bool(re.search(r"移动|会动|会跑|左右|难|moving|hard", said, re.I)) and not still)


def ended(picture: np.ndarray) -> bool:
    """A panel covers the middle: start, pause or the end."""
    return all(np.abs(picture[y:y + 8, x:x + 8].astype(int) - PANEL).max() <= 4 for x, y in ((380, 200), (890, 200), (380, 500), (890, 500)))


class OwnRange:
    """ctl: the executor. open_: starts the window (tests put a made-up one here)."""

    def __init__(self, ctl, client_rect: Callable[[int], tuple[int, int, int, int]], open_: Callable[[list[str]], object] | None = None,
                 sleep=time.sleep, clock=time.perf_counter):
        self.ctl, self.client_rect, self.sleep, self.clock, self.open = ctl, client_rect, sleep, clock, open_ or self._open
        self.process = self._tmp = None

    @staticmethod
    def _open(args: list[str]):
        return subprocess.Popen([sys.executable, "-m", "practice.range3d", *args], cwd=HOME, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _windows(self) -> set[int]:
        r = self.ctl.query({"action": "list_windows", "parameters": {}})
        return {w["hwnd"] for w in r.data.get("windows", []) if w["title"].startswith(TITLE)} if r.success else set()

    def close(self) -> None:
        """Only the window opened here."""
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(5)
            except subprocess.TimeoutExpired:
                pass
            self.process = None
        tmp, self._tmp = self._tmp, None
        for _ in range(20 if tmp is not None else 0):        # the record is free a moment after the window has gone
            tmp.cleanup()
            if not Path(tmp.name).exists():
                break
            self.sleep(0.1)

    def play(self, w: Wish) -> tuple[str, str]:
        """(done | unsure | failed, what happened). The window stays open with its result."""
        self.close()
        before = self._windows()
        self._tmp = tempfile.TemporaryDirectory(prefix="lca_range_", ignore_cleanup_errors=True)
        record = Path(self._tmp.name) / "record.jsonl"       # the range's own record is the judge, not what the player thinks
        self.process = self.open(["--count", str(w.count), "--speed", w.speed, "--sens", str(SENS), "--seed", str(int(time.time()) % 100000), "--free-cursor",
                                  "--log", str(record), *(["--move"] if w.move else [])])
        hwnd, end = None, self.clock() + 12
        while hwnd is None and self.clock() < end and self.ctl.safety.state is SafetyState.RUNNING:
            self.sleep(0.05)
            hwnd = next(iter(self._windows() - before), None)
        if hwnd is None:
            self.close()
            return "failed", "练习靶场的窗口没有出来"
        try:
            self.ctl.safety.allowed_windows = {hwnd}         # whatever goes wrong: nothing is clicked anywhere else
            why, shots = self._shoot(hwnd, w)
        finally:
            self.ctl.safety.allowed_windows = None
        self.sleep(0.3)
        result = self._result(record)
        if result is None:
            self.close()
            return "failed", f"没有打完：{why}，开了 {shots} 枪"
        return "done", f"{result['count']} 个人头打中 {result['headshot_knockdowns']} 个，开了 {result['shots_fired']} 枪"

    def _shoot(self, hwnd: int, w: Wish) -> tuple[str, int]:
        self.ctl.focus_window(hwnd, allow_repeat=True)
        self.sleep(0.6)                                      # the window's opening animation
        left, top, right, bottom = self.client_rect(hwnd)
        if (right - left, bottom - top) != SIZE:
            return "靶场窗口的大小不对", 0
        at = [*START]                                        # where the cursor is, inside the window

        def front() -> bool:
            r = self.ctl.query({"action": "get_active_window", "parameters": {}})
            return r.success and (r.data.get("window") or {}).get("hwnd") == hwnd and self.ctl.safety.state is SafetyState.RUNNING

        def see(x: int, y: int, wide: int, high: int) -> np.ndarray | None:
            shot = self.ctl.query({"action": "screenshot", "parameters": {"region": [left + x, top + y, wide, high]}}) if front() else None
            if shot is None or not shot.success:
                return None
            return np.array(shot.data["capture"].image.convert("RGB"))

        def look() -> np.ndarray | None:
            picture = see(0, 0, *SIZE)
            if picture is not None:
                picture[:BAR] = 0                            # the line of text at the top
            return picture

        def close() -> np.ndarray | None:
            return see((SIZE[0] - CLOSE[0]) // 2, (SIZE[1] - CLOSE[1]) // 2, *CLOSE)

        def turn(dx: int, dy: int) -> bool:
            at[0], at[1] = max(MARGIN, min(SIZE[0] - MARGIN, at[0] + dx)), max(BAR, min(SIZE[1] - MARGIN, at[1] + dy))
            return self.ctl.execute({"action": "move", "parameters": {"x": left + at[0], "y": top + at[1], "allow_repeat": True}}).success

        def shoot() -> bool:
            return self.ctl.click(left + at[0], top + at[1], allow_repeat=True).success
        if not front():
            return "靶场窗口不在最前面", 0
        if not shoot():                                      # this click is the start button
            return "点不了开始", 0
        self.sleep(0.25)
        out = AimPlayer(look, turn, shoot, HEAD, edge=EDGE, close=close, over=ended, sleep=self.sleep, clock=self.clock).play(w.count * 4.0 + 15)
        return {"over": "打完了", "stopped": "被你中断，或者窗口不在最前面了"}.get(out.why, "时间到了"), out.shots

    @staticmethod
    def _result(record: Path) -> dict | None:
        for line in reversed(record.read_text(encoding="utf-8").splitlines() if record.exists() else []):
            try:
                data = json.loads(line)
            except ValueError:                               # still being written
                continue
            if data.get("event") == "summary":
                return data
        return None
