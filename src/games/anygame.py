"""Play a game nobody wrote a program for: look at the picture, work out what the game wants, try, see what happened, remember.

Only pictures come in and only a few kinds of moves go out, so it does not matter which game it is. What was found out about
a game (goal, keys, rules, lessons from lost rounds) is kept in a notebook and used the next time.

For games that wait for the player. A thought takes a few seconds, so games that run on by themselves need fast reflexes
beside it (games.reflex); here such a game is only recognised.
"""
from __future__ import annotations

import json
import re
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from PIL import Image, ImageChops

from model_client import encode_image, user_message

KEYS = {"up", "down", "left", "right", "space", "enter", "escape", "tab", "backspace", *"abcdefghijklmnopqrstuvwxyz0123456789"}
MOVES = ("click", "right_click", "drag", "key", "wait")
COARSE, FINE = 256, 700                      # picture tokens. Measured 2026-12-29: a 2048 board is read without a mistake at 256 (3.6 s; 13.5 s at 2116)
MOVED = 0.0015                               # share of the picture that must change for "something happened"


class World(Protocol):
    """The game as the player gets it: a picture and moves. Points are 0 to 1000 across and down the picture."""

    def look(self) -> Image.Image: ...
    def do(self, move: list) -> None: ...


@dataclass
class Notebook:
    """What is known about one game."""
    name: str = ""
    goal: str = ""
    kind: str = "turns"                      # turns: it waits for the player | live: it runs on by itself
    controls: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    lessons: list[str] = field(default_factory=list)
    rounds: int = 0

    def text(self) -> str:
        parts = [f"Game: {self.name}", f"Goal: {self.goal}"]
        for title, lines in (("Controls", self.controls), ("Rules found out", self.rules), ("Lessons from before", self.lessons)):
            if lines:
                parts.append(title + ":\n" + "\n".join(f"- {t}" for t in lines))
        return "\n".join(parts)

    def add(self, table: str, line: str, most: int = 12) -> None:
        lines, line = getattr(self, table), " ".join(str(line).split())[:200]
        if line and not any(_same(line, other) for other in lines):
            lines.append(line)
            del lines[:-most]


def _same(a: str, b: str) -> bool:
    words = lambda t: set(re.findall(r"\w+", t.lower()))  # noqa: E731
    x, y = words(a), words(b)
    return bool(x) and len(x & y) >= 0.8 * max(len(x), len(y))


def load(folder: Path, name: str) -> Notebook:
    try:
        data = json.loads(_file(folder, name).read_text(encoding="utf-8"))
        return Notebook(**{k: v for k, v in data.items() if type(v) is type(getattr(Notebook(), k, None))})
    except (OSError, ValueError, TypeError, AttributeError):
        return Notebook(name=name)


def save(folder: Path, name: str, book: Notebook) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    _file(folder, name).write_text(json.dumps(asdict(book), ensure_ascii=False, indent=1), encoding="utf-8")


def _file(folder: Path, name: str) -> Path:
    return folder / (re.sub(r"[^\w\u4e00-\u9fff-]+", "_", name)[:60] + ".json")


FIRST = """This is a picture of a game. Work out from it how the game is played. %s
Answer with one JSON object only:
{"name":"<name or kind of game>","goal":"<how to win or score>","kind":"turns" or "live","controls":["<what each key or click probably does>"],"rules":["<rules you are fairly sure of>"]}
"turns": the game waits until the player moves. "live": things move by themselves."""

TURN = """You play this game from its picture. Points are x,y from 0 to 1000 across and down the picture.
Moves: ["click",x,y]  ["right_click",x,y]  ["drag",x1,y1,x2,y2]  ["key","up"] (up down left right space enter escape tab, a letter or a digit)  ["wait",1]
Answer with one JSON object only, in this order, every text as short as possible:
{"see":"<the state in one line, exact: score, positions, numbers, whose turn>","last":"better" or "worse" or "same" (what your last move did to the score or the state),"learned":"<what the last result shows about the rules, or empty>",
"think":"<at most 30 words: the best moves compared, one or two steps ahead>","do":["key","up"],"memo":"<at most 25 words: plan, hidden things seen, guesses still open>","over":false}
Compare "see" of your last moves: did the score or state get better or worse? What made it better, do again; a guess that made it worse is wrong.
If the rules are unknown, test the simplest guess first (biggest, smallest, first, last, same colour), one at a time, and drop it when it fails.
Trust results more than guesses. A move that changed nothing is useless: choose another.
"over": true only if the picture says that the round is won or lost; then "do" is the move that starts a new round.

%s

Your memo from the last move: %s
Your last moves, oldest first:
%s

Your next move:"""

AFTER = """A round of this game has ended. This is the last picture.
%s
The last moves:
%s
What is the one thing to do differently next time? Answer with one JSON object only: {"result":"won" or "lost" or "unclear","lesson":"<one short, general piece of advice>"}"""


STUDY = """You are learning an unknown game by trying. This is the full record, oldest first: what was seen before each move, the move, and its result.
%s

%s
Think like a scientist. List the simple rules that could explain the results (biggest, smallest, first, last, a position, a colour, an order, what a move changes around it ...).
Check every one of them against EVERY line of the record and throw out those that a single line contradicts. Work out for each line what exactly was chosen.
Answer at the end with one JSON object only: {"rules":["<rules that fit every line>"],"wrong":["<guesses that the record rules out>"],"plan":"<what to do or test next, short>"}"""


def parse(raw: str) -> dict | None:
    for m in re.finditer(r"\{", raw):
        try:
            data, _ = json.JSONDecoder().raw_decode(raw[m.start():])
            if isinstance(data, dict):
                return data
        except ValueError:
            continue
    return None


def allowed(move) -> list | None:
    """The move in its proper form, or None. Nothing but these few kinds ever reaches the game."""
    if not isinstance(move, list) or not move or move[0] not in MOVES:
        return None
    kind, rest = move[0], move[1:]
    if kind == "key":
        key = str(rest[0]).lower().removeprefix("arrow").strip() if rest else ""
        return ["key", key] if key in KEYS else None
    need = {"click": 2, "right_click": 2, "drag": 4, "wait": 1}[kind]
    if len(rest) < need or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in rest[:need]):
        return None
    if kind == "wait":
        return ["wait", max(0.1, min(5.0, float(rest[0])))]
    return [kind, *(int(max(0, min(1000, v))) for v in rest[:need])]


def difference(a: Image.Image, b: Image.Image) -> tuple[float, tuple[int, int, int, int] | None]:
    """(share of the picture that changed, where, in 0 to 1000)"""
    if a.size != b.size:
        return 1.0, (0, 0, 1000, 1000)
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 24 else 0)
    box = d.getbbox()
    if box is None:
        return 0.0, None
    share = d.histogram()[255] / (a.width * a.height)
    return share, (box[0] * 1000 // a.width, box[1] * 1000 // a.height, box[2] * 1000 // a.width, box[3] * 1000 // a.height)


def what_happened(before: Image.Image, after: Image.Image) -> str:
    share, box = difference(before, after)
    if share < MOVED or box is None:
        return "nothing changed"
    if share > 0.4:
        return "the whole picture changed"
    return f"the picture changed between x {box[0]}-{box[2]}, y {box[1]}-{box[3]}"


class AnyGame:
    """Plays one game. say(text) tells the user what it thinks; stop() is asked before every move."""

    def __init__(self, client, world: World, book: Notebook | None = None, *, tokens: int = COARSE, say: Callable[[str], None] = lambda text: None,
                 stop: Callable[[], bool] = lambda: False, sleep: Callable[[float], None] = time.sleep, effort: str | None = "low"):
        self.client, self.world, self.book, self.tokens = client, world, book or Notebook(), tokens
        self.say, self.stop, self.sleep = say, stop, sleep
        self.memo, self.past = "", deque(maxlen=7)          # past: (what it saw, its move, what the move did)
        self.extra = {"chat_template_kwargs": {"reasoning_effort": effort}} if effort else None
        self.record: deque[str] = deque(maxlen=30)               # every move of this game, for studying
        self.poor = 0                        # moves in a row that made nothing better
        self.dead: set[str] = set()          # moves that changed nothing in the present picture
        self.thinking_s: list[float] = []
        self.studied_s: list[float] = []

    def _ask(self, prompt: str, picture: Image.Image, start: str, most: int) -> dict | None:
        image = encode_image(picture, max_tokens=self.tokens, min_tokens=min(200, self.tokens))
        t0 = time.monotonic()
        for again in (False, True):
            r = self.client.chat([user_message(prompt, [image]), {"role": "assistant", "content": start}], max_tokens=most * (2 if again else 1), extra=self.extra)
            data = parse(r.content if r.content.lstrip().startswith("{") else start + r.content)
            if data:
                self.thinking_s.append(time.monotonic() - t0)
                return data
        return None

    def settled(self, at_most_s: float = 3.0) -> Image.Image:
        """The picture once nothing moves any more: animations have ended."""
        last, end = self.world.look(), time.monotonic() + at_most_s
        while time.monotonic() < end:
            self.sleep(0.12)
            now = self.world.look()
            if difference(last, now)[0] < MOVED:
                return now
            last = now
        return last

    def learn(self, hint: str = "") -> Notebook:
        """The first look at an unknown game. hint: what the user says about it."""
        if self.book.goal:
            return self.book
        data = self._ask(FIRST % (f'The user says about it: "{hint}".' if hint else ""), self.settled(), '{"name":"', 400) or {}
        b = self.book
        b.name, b.goal = b.name or str(data.get("name", ""))[:80], str(data.get("goal", ""))[:300]
        b.kind = "live" if data.get("kind") == "live" else "turns"
        for table in ("controls", "rules"):
            for line in data.get(table) or []:
                b.add(table, line)
        if hint:
            b.add("rules", f"The user says: {hint}")
        self.say(f"这是{b.name}。目标：{b.goal}")
        return b

    def study(self) -> None:
        """Nothing gets better: stop trying and think it through, once, over the whole record. Slow, without a picture."""
        self.poor = 0
        self.say("没有起色，停下来把前面的记录对一遍")
        t0 = time.monotonic()
        r = self.client.chat([user_message(STUDY % (self.book.text(), "\n".join(self.record)))], max_tokens=1800,
                             extra={"chat_template_kwargs": {"reasoning_effort": "medium"}})
        self.studied_s.append(time.monotonic() - t0)
        data = parse(r.content[r.content.rfind('{"rules"'):] if '{"rules"' in r.content else r.content)
        if not data:
            return
        self.book.rules = [t for t in self.book.rules if t.startswith("The user says")]              # the old guesses have had their chance
        for line in data.get("rules") or []:
            self.book.add("rules", line)
        for line in (data.get("wrong") or [])[:6]:
            self.book.add("rules", f"WRONG: {line}")
        self.memo = str(data.get("plan", ""))[:300]
        self.say(f"想明白了一些：{'；'.join(self.book.rules[:3])[:200]}")

    def move(self) -> str:
        """One move. Returns moved | nothing | over | stuck | stopped."""
        if self.stop():
            return "stopped"
        if self.poor >= 4 and len(self.record) >= 5:
            self.study()
        before = self.settled()
        lines = "\n".join(f"- saw: {s} | did {m} | {r}" for s, m, r in self.past) or "- none yet"
        if self.dead:
            lines += "\nThese change nothing in this picture, do not choose them again: " + "; ".join(sorted(self.dead))
        data = self._ask(TURN % (self.book.text(), self.memo or "none", lines), before, '{"see":"', 300)
        if data is None:
            return "stuck"
        self.memo, seen = str(data.get("memo", ""))[:300], str(data.get("see", ""))[:140]
        if self.past and self.record:
            self.record[-1] += f" | then: {seen} | {data.get('last', '')}"
            self.poor = 0 if data.get("last") == "better" else self.poor + 1
        if data.get("learned") and self.past:
            self.book.add("rules", data["learned"])
        move = allowed(data.get("do"))
        if self.stop():
            return "stopped"
        if data.get("over") is True:
            self._round_ended(before)
            if move:
                self.world.do(move)
            return "over"
        if move is None or json.dumps(move) in self.dead:
            self.past.append((seen, json.dumps(data.get("do"), ensure_ascii=False), "not possible" if move is None else "did nothing before, not tried again"))
            return "nothing"
        self.say(f"{str(data.get('think', ''))[:120]} → {move}")
        self.world.do(move)
        happened = what_happened(before, self.settled())
        self.past.append((seen, json.dumps(move), happened))
        self.record.append(f"- saw: {seen} | did {json.dumps(move)} | {happened}")
        if happened == "nothing changed" and move[0] != "wait":
            self.dead.add(json.dumps(move))
            return "nothing"
        self.dead.clear()
        return "moved"

    def _round_ended(self, picture: Image.Image) -> None:
        lines = "\n".join(f"- saw: {s} | did {m} | {r}" for s, m, r in self.past) or "- none"
        data = self._ask(AFTER % (self.book.text(), lines), picture, '{"result":"', 200) or {}
        self.book.rounds += 1
        if data.get("lesson"):
            self.book.add("lessons", data["lesson"], 8)
        self.say(f"这一局结束：{ {'won': '赢了', 'lost': '输了'}.get(data.get('result'), '结果不清楚') }。记下：{data.get('lesson', '')}")
        self.past.clear()
        self.dead.clear()
        self.memo, self.poor = "", 0

    def play(self, moves: int = 50, rounds: int = 1) -> int:
        """Returns the number of moves made. Ends after that many moves or rounds, or when it gets nowhere."""
        self.learn()
        made = useless = 0
        for _ in range(moves):
            how = self.move()
            if how == "stopped" or how == "stuck":
                break
            made += how == "moved"
            useless = 0 if how in ("moved", "over") else useless + 1
            if useless >= 6 or (how == "over" and self.book.rounds >= rounds):
                break
        return made
