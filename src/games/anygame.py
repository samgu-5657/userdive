"""Play a game nobody wrote a program for: look at the picture, work out what the game wants, try, see what happened, remember.

Only pictures come in, with the texts read from them, and only a few kinds of moves go out, so it does not matter which game it
is. The eyes stay on the game while the model thinks (games.eyes). What was found out about a game (goal, keys, rules, lessons
from lost rounds) is kept in a notebook and used the next time.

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
from types import SimpleNamespace
from typing import Callable, Protocol

from PIL import Image

from agent.persona import WIDE, room, size
from model_client import ModelClientError, encode_image, user_message
from screen.text import Text, alike, news

from . import solvers
from .eyes import MOVED, Eyes, difference, new_things, roughly, unlike, view

KEYS = {"up", "down", "left", "right", "space", "enter", "escape", "tab", "backspace", *"abcdefghijklmnopqrstuvwxyz0123456789"}
MOVES = ("click", "right_click", "drag", "key", "wait", "hover")
PROBES = [(x, y) for y in (500, 300, 700, 130, 870) for x in (500, 380, 620, 260, 740, 140, 860)]
GRIDS = [[(x + dx, y + dy) for x, y in PROBES] for dx, dy in ((0, 0), (60, -100), (30, 40), (-30, -50))]      # each time in the gaps of the times before
HANDS_OFF = re.compile(r"退出|离开|删除|重置|商店|购买|充值|联机|多人|quit|exit|delete|reset|shop|store|buy|purchase|online|multiplayer", re.I)
PICTURE, SMALL = 850, 320                    # what a FINE and a COARSE picture cost at the server, measured
COARSE, FINE = 256, 700                      # picture tokens. Measured 2026-12-29: a 2048 board is read without a mistake at 256 (3.6 s; 13.5 s at 2116)


def cost(text: str) -> int:
    """size() on the safe side: these texts are full of brackets and numbers, there it was up to a fifth too low."""
    return round(1.2 * size(text))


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
    turn: list[str] = field(default_factory=list)            # rules and things, from what the model knows of the game
    recalled: bool = False                   # it has been asked what it knows of this game
    rules: list[str] = field(default_factory=list)
    lessons: list[str] = field(default_factory=list)
    things: list[str] = field(default_factory=list)          # what the game itself says of its things when the mouse rests on them
    surveyed: list[str] = field(default_factory=list)        # scenes (eyes.view) that were looked through for that
    ways: list[dict] = field(default_factory=list)           # what worked in which scene: view, saw, did, then
    rounds: int = 0
    family: str = ""                         # one that solvers.py can calculate: merge, line, lamps, walk
    mine: str = ""                           # line: the user's mark
    need: int = 3                            # line: so many in a row
    falls: bool = False                      # line: pieces fall to the bottom
    agreed: bool = False                     # the user has said that this game may be played by a program

    def text(self) -> str:
        parts = [f"Game: {self.name}", f"Goal: {self.goal}"]
        for title, lines in (("Rules, from memory; if the screen shows otherwise, the screen is right", self.turn), ("What things do, read in the game itself, so it is true", self.things), ("Controls", self.controls), ("Rules found out", self.rules), ("Thoughts after earlier rounds, they may be wrong", self.lessons)):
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
Answer with one JSON object only, name and goal in Chinese:
{"name":"<name or kind of game>","goal":"<how to win or score>","kind":"turns" or "live","controls":["<what each key or click probably does>"],"rules":["<rules you are fairly sure of>"],
"family":"<see below, or empty>","mine":"","need":3,"falls":false}
"turns": the game waits until the player moves. "live": things move by themselves.
"family": only if the game surely is one of these: "merge" (2048: equal numbers join when all tiles are pushed one way), "line" (players take turns
putting marks on a board, so many of their own in a line win: tic-tac-toe, connect four, gomoku; then "mine" is the player's mark or colour,
"need" how many in a line, "falls" true if pieces drop to the bottom), "lamps" (pressing a lamp switches it and its neighbours, all must be off),
"walk" (a figure on a board of squares is moved with the arrow keys, one square at a time: mazes, pushing boxes, fetching things)."""

KNOWN = """The window of a computer game has the title "%s". What do you know about this game for sure? Leave out what you only guess: an empty list is better than a wrong line.
Do not say which keys or places to click, that will be seen on the screen. Answer with one JSON object only, every line short:
{"known":true or false,"goal":"<how to win, in Chinese>","rules":["<the exact rules: what the choices are, what each one leads to, who moves next>"]}"""

WHERE = """Where in this picture is "%s"? Its middle, x and y from 0 to 1000 across and down the picture.
Answer with one JSON object only: {"x":..,"y":..}, or {"x":-1,"y":-1} if it is not there."""

LEGENDS = {"merge": "the number, 0 for an empty place", "line": '"X" for the player\'s own marks (%s), "O" for the other side\'s, "." for an empty place',
           "lamps": '"1" for a lamp that is on (bright), "0" for one that is off',
           "walk": '"#" what must not be entered (walls, water, lava, enemies), "@" the player\'s figure, "$" a box to be pushed, " " free floor, '
                   'and for every other thing its name in one short word ("key", "door", "exit", "mark" for the place where a box belongs)'}
NEXT = """ %s
After the board add "next":"<the word from the board where the figure has to go now, by what the picture says is already done; with boxes: the word for the place where they belong>"."""
COPY = """Copy the board in this picture of a game exactly, cell by cell, every row from left to right, from the top row to the bottom row. One text per cell: %s.%s
Answer with one JSON object without spaces only: {"cols":<columns>,"rows":<rows>,"first":[x,y],"last":[x,y],"over":<true only if the picture says the round is won or lost>,"board":[["","",...],...]}
"first" and "last": the middle of the first (top left) and of the last (bottom right) cell, x and y from 0 to 1000 across and down the picture."""

# Qwen4 names the place of every single thing without a mistake, but loses cells when it copies whole rows (2026-12-30): so it lists them.
EMPTY = {"line": ".", "lamps": "0", "walk": " "}
PLACES = """Where is what on the board in this picture of a game? Columns and rows are counted from 0, from the left and from the top.
Signs: %s.
Leave out the cells with "%s". Look at every row once, and name every other cell. Answer with one JSON object without spaces only:
{"cols":<columns>,"rows":<rows>,"cells":[["<sign or word>",<column>,<row>],...],%s"first":[x,y],"last":[x,y],"over":<true only if the picture says the round is won or lost>}
"first" and "last": the middle of the first (top left) and of the last (bottom right) cell, x and y from 0 to 1000 across and down the picture.%s"""
THERE = """
The goal: %s
"order": the words of all things where the figure still has to go, in the right order: first what has to be fetched or done before the others
count. What the picture says is already done is left out. With boxes: only the word for the place where they belong.
Always name the figure itself. If it stands on a thing, that cell gets both."""


def placed(data: dict, empty: str) -> list[list[str]] | None:
    """The board from a list of places. None if it cannot be true."""
    cols, rows, cells = data.get("cols"), data.get("rows"), data.get("cells")
    if type(cols) is not int or type(rows) is not int or not (1 <= cols <= 40 and 1 <= rows <= 40) or not isinstance(cells, list):
        return None
    board = [[empty] * cols for _ in range(rows)]
    for c in cells:
        if not (isinstance(c, list) and len(c) == 3 and isinstance(c[0], str) and type(c[1]) is int and type(c[2]) is int and 0 <= c[1] < cols and 0 <= c[2] < rows):
            return None
        if board[c[2]][c[1]] != "@":                         # the figure stands on something: it is the figure's cell
            board[c[2]][c[1]] = c[0]
    return board


TURN = """You play a game from its picture. Points are x,y from 0 to 1000 across and down the picture.
Moves: ["click","开始"] a word or a thing in the picture, named by its text or by how it looks ("the red card on the left"); it is found and hit exactly, so prefer this
["hover","the can"] only rests the mouse on it: many games then tell what it is
["click",x,y] a place without a name  ["right_click",x,y]  ["drag",x1,y1,x2,y2]  ["key","up"] (up down left right space enter escape tab, a letter or a digit)  ["wait",1]
Answer with one JSON object only, in this order, every text as short as possible:
{"see":"<the state in one line, exact: score, positions, numbers, whose turn>","can":"<everything that can be chosen now>","last":"better" or "worse" or "same" (what your last move did to the score or the state),"learned":"<what the last result shows about the rules, or empty>",
"think":"<at most 30 words: the best moves compared, one or two steps ahead>","do":["click","开始"],"memo":"<at most 25 words: plan, numbers and hidden things to remember, guesses still open>","over":false}
Things in the scene can be clicked too, not only buttons. Words that stand in the scene itself, such as names, are choices as well, also if they are not listed as texts: click them by their name. In a room or corridor you go on through a door or passage. Texts that appear after you clicked a thing are usually the choices you have now: click one of them.
What appears after a click on a card, tool or weapon is whom or what to use it on.
In a menu start a game for one player. Is it the other side's turn, or is something still being shown: wait.
Compare "see" of your last moves: did the score or state get better or worse? What made it better, do again; a guess that made it worse is wrong.
If the rules are unknown, test the simplest guess first (biggest, smallest, first, last, same colour), one at a time, and drop it when it fails.
With hidden things keep count in the memo of what is left (so many of each kind), and take the move with the best odds.
Before a risky move you may use a thing you own: one that shows something hidden, heals you, hinders the other side or makes the move stronger. If it does not work at the first try, leave it and make the move.
Names or buttons that stand in the scene are what the game waits for: choose one of them, searching on only costs time.
A description that appears beside a thing tells what it does: remember it in "learned".
Never touch shops, purchases, advertisements, logins or chats.
A thing you took that now stands large in front of everything is in your hand: click the empty place where it belongs, or whom it is for.
What worked once often has to be done again until nothing is left: take every item, put each one down, deal every card.
Whoever does nothing loses as well: if the game waits for your choice and nothing more can be found out, choose with the best odds.
Trust results more than guesses. A move that changed nothing is useless: choose another.
"over": true only if the picture says that the round is won or lost; then "do" is the move that starts a new round."""

NOW = """%s

Your memo from the last move: %s
Your last moves, oldest first:
%s%s
Texts in this picture: %s

Your next move:"""

AFTER = """A round of this game has ended. This is the last picture.
%s
The last moves:
%s
What decided this round, and what is to be done again or differently next time? Think of the play itself, not of menus or of how to start and end it. Use only what the record shows: name no step that never worked there. Bad luck is a possible answer too. Answer with one JSON object only: {"result":"won" or "lost" or "unclear","lesson":"<one short, general piece of advice>"}"""


STUDY = """You are learning an unknown game by trying. This is the full record, oldest first: what was seen before each move, the move, and its result.
%s

%s
The picture shows the game as it is now. Its texts: %s

Think like a scientist. List the simple rules that could explain the results (biggest, smallest, first, last, a position, a colour, an order, what a move changes around it ...).
Check every one of them against EVERY line of the record and throw out those that a single line contradicts. Work out for each line what exactly was chosen.
Answer at the end with one JSON object only: {"rules":["<rules that fit every line>"],"wrong":["<guesses that the record rules out>"],"plan":"<what to do or test next, short>"}"""


def in_words(move: list) -> str:
    kind = move[0]
    if kind == "key":
        return "按 " + {"up": "↑", "down": "↓", "left": "←", "right": "→", "space": "空格", "enter": "回车"}.get(move[1], move[1].upper())
    return {"click": "点一下", "right_click": "点右键", "drag": "拖动", "wait": "等一下", "hover": "把鼠标停上去看看"}[kind]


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
    need = {"click": 2, "right_click": 2, "hover": 2, "drag": 4, "wait": 1}[kind]
    if len(rest) < need or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in rest[:need]):
        return None
    if kind == "wait":
        return ["wait", max(0.1, min(5.0, float(rest[0])))]
    return [kind, *(int(max(0, min(1000, v))) for v in rest[:need])]


def place(move, texts: list[Text]):
    """["click","开始"] becomes ["click",x,y] of that text. Other moves stay as they are."""
    if isinstance(move, list) and len(move) >= 2 and move[0] in ("click", "right_click", "hover") and isinstance(move[1], str):
        wanted = move[1].strip()
        hits = [t for t in texts if t.text == wanted] or [t for t in texts if alike(t.text, wanted)] or [
            t for t in texts if len(wanted) > 1 and wanted.lower() in t.text.lower() and 3 * len(wanted) >= 2 * len(t.text)]      # "Enter" is not "ENTER NAME:"
        return [move[0], hits[0].x, hits[0].y] if hits else [move[0], *move[2:4]]
    return move


class AnyGame:
    """Plays one game. say(text) tells the user what it thinks; stop() is asked before every move."""

    def __init__(self, client, world: World, book: Notebook | None = None, *, title: str = "", read: Callable[[Image.Image], list[Text]] = lambda picture: [], tokens: int = COARSE, say: Callable[[str], None] = lambda text: None,
                 stop: Callable[[], bool] = lambda: False,
                 heard: Callable[[], list[str]] = lambda: [], sleep: Callable[[float], None] = time.sleep, effort: str | None = "low"):
        self.client, self.world, self.book, self.tokens = client, world, book or Notebook(), tokens
        self.say, self.stop, self.heard, self.sleep = say, stop, heard, sleep
        self.title = title                   # of the window: often the name of a game that the model knows
        self.eyes = Eyes(world.look, read, sleep)
        self.before: list[Text] | None = None                    # the texts before the last move
        self.messages: dict[str, int] = {}   # sentences the game showed: the move at which they were last seen
        self.way: dict | None = None         # the entry of the last move in the notebook
        self.scene_before: Image.Image | None = None             # the picture before the last click
        self.began = 0                       # moves made before this round
        self.in_vain = 0                     # how often in a row feeling around has found nothing
        self.flat = 0                        # moves in a row after which nothing was better
        self.options: list[str] = []         # what it listed itself as possible
        self.tried: list[tuple[str, str]] = []                   # (scene, name) of the last clicks
        self.visits: list[str] = []          # the scenes one after the other
        self.idle = 0                        # moves in a row that did nothing
        self.touchy: list[tuple[int, int]] = []                  # where the picture answers to the mouse resting there
        self.held: tuple[int, int] | None = None                 # where the last click brought up something, perhaps into the hand
        self.changed = False                 # the last click did something
        self.fresh: list[tuple[int, int]] = []                   # where the last click brought up something
        self.told: list[str] = []            # what the user says about this round; it is not kept for the next
        self.results: list[str] = []         # won | lost | unclear, one per round
        self.again: list | None = None       # the move that starts a new round
        self.count = 0
        self.memo, self.past = "", deque(maxlen=7)          # past: (what it saw, its move, what the move did)
        self.extra = {"chat_template_kwargs": {"reasoning_effort": effort}} if effort else None
        self.record: deque[str] = deque(maxlen=30)               # every move of this game, for studying
        self.failed = 0                      # answers in a row that did not come
        self.closer = False                  # the last move did nothing: take a sharper picture
        self.poor = 0                        # moves in a row that made nothing better
        self.room = room(client)
        self.whole, self.small = (max(PICTURE, 1100), max(SMALL, 1100)) if self.room >= WIDE else (PICTURE, SMALL)      # Qwen4 takes no picture for less
        self.dead: set[str] = set()          # moves that changed nothing in the present picture
        self.thinking_s: list[float] = []
        self.studied_s: list[float] = []
        self.doubts = 0                      # times the calculated way did not do what it should
        self.things: dict[tuple[int, int], str] = {}             # walk: what lies where, also while something stands on it

    def _chat(self, messages: list, max_tokens: int, extra: dict | None):
        """The model's answer. The eyes stay on the game meanwhile, and the thought ends at once when the user wants the mouse back."""
        if not hasattr(self.client, "stream_chat"):
            return self.client.chat(messages, max_tokens=max_tokens, extra=extra)
        stream = self.client.stream_chat(messages, max_tokens=max_tokens, extra=extra)
        r = self.eyes.open_while(stream.result, self.stop, stream.cancel)
        if r.error and not r.cancelled:
            raise RuntimeError(r.error)
        return r

    def _chat_or_nothing(self, *args):
        """One answer that failed does not end a game of an hour. If the server is gone, the next one fails as well."""
        try:
            r, self.failed = self._chat(*args), 0
            return r
        except ModelClientError:
            self.failed += 1
            if self.failed > 2 and not self.stop():
                raise
            return SimpleNamespace(content="")

    def _ask(self, prompt: str, picture: Image.Image, start: str, most: int, rules: str = "", earlier: list[Image.Image] = ()) -> dict | None:
        """rules: what never changes. As a message of its own the server keeps it, so it is read only once."""
        tokens = max(self.tokens, FINE) if self.closer or self.book.family not in LEGENDS else self.tokens    # a scene has small things, a board has not
        image = encode_image(picture, max_tokens=tokens, min_tokens=min(200, tokens))
        images = [*(encode_image(p, max_tokens=COARSE, min_tokens=200) for p in earlier), image]
        t0 = time.monotonic()
        for again in (False, True):
            r = self._chat_or_nothing([*([user_message(rules)] if rules else []), user_message(prompt, images), {"role": "assistant", "content": start}], most * (2 if again else 1), self.extra)
            if self.stop():
                return None
            data = parse(r.content if r.content.lstrip().startswith("{") else start + r.content)
            if data:
                self.thinking_s.append(time.monotonic() - t0)
                return data
        return None

    def settled(self, at_most_s: float = 3.0) -> Image.Image:
        return self.eyes.settled(at_most_s)

    def _thought_through(self, ask: dict, start: str, most: int, effort: str, answer: int) -> dict | None:
        """An answer after as much thinking as it takes, up to a limit; then it has to say what it has got."""
        extra, key = {"chat_template_kwargs": {"reasoning_effort": effort}}, start.split(":")[0]
        said = self._chat_or_nothing([ask], most, extra).content
        if self.stop():
            return None
        data = parse(said[said.rfind(key):]) if key in said else parse(said)
        if data is None:
            more = self._chat_or_nothing([ask, {"role": "assistant", "content": f"{said}\n\nConclusion:\n{start}"}], answer, extra).content
            data = parse(more[more.index(key):] if key in more else start + more)
        return data

    def recall(self) -> None:
        """What the model knows of the game with this title. Thought through properly, but only once per game."""
        b, b0 = self.book, self.title or self.book.name
        b.recalled = True
        if not b0:
            return
        self.say(f"先想一想《{b0}》怎么玩，只有第一次要想这么久")
        data = self._thought_through(user_message(KNOWN % b0.replace('"', "'")), '{"known":', 700, "medium", 300) or {}
        if self.stop():
            b.recalled = False
            return
        if data.get("known") is not True:
            return
        b.name, b.goal = b.name or b0, str(data.get("goal", ""))[:300] or b.goal
        b.controls, b.turn = [], []
        for line in (data.get("rules") or [])[:10]:              # what it says of items and tactics is half made up: that is learned in the game
            b.add("turn", line)

    def learn(self, hint: str = "") -> Notebook:
        """The first look at an unknown game. hint: what the user says about it."""
        if hint:
            self.told.append(hint)           # also when the game is known: it is about this round
        if not self.book.rounds:
            self.book.rules = []             # guesses from a game that never got anywhere mislead
        if not self.book.recalled:
            self.recall()
        if self.book.goal or self.stop():
            return self.book
        data = self._ask(FIRST % (f'The user says about it: "{hint}".' if hint else ""), self.settled(), '{"name":"', 400) or {}
        b = self.book
        b.name, b.goal = b.name or str(data.get("name", ""))[:80], str(data.get("goal", ""))[:300]
        b.kind = "live" if data.get("kind") == "live" and self._moves_by_itself() else "turns"
        if data.get("family") in LEGENDS:
            b.family, b.mine, b.falls = data["family"], str(data.get("mine", ""))[:20], data.get("falls") is True
            b.need = data["need"] if type(data.get("need")) is int and 3 <= data["need"] <= 6 else 3
        for table in ("controls", "rules"):
            for line in data.get(table) or []:
                b.add(table, line)
        self.say(f"这是{b.name}。目标：{b.goal}")
        return b

    def _moves_by_itself(self, looks: int = 6) -> bool:
        last, moved = self.world.look(), 0
        for _ in range(looks):
            self.sleep(0.25)
            now = self.world.look()
            moved, last = moved + (roughly(last, now)[0] > 0.01), now              # not mere film grain
        return moved >= looks - 1

    def _told(self) -> None:
        """What the user says meanwhile counts from the next move on."""
        for text in self.heard():
            self.told = [*self.told[:1], *self.told[1:][-3:], text[:200]]
            self.dead.clear()

    def _known(self) -> str:
        said = "\n".join(f"- {t}" for t in self.told)
        return self.book.text() + (f"\nSaid by the user, the last line is the newest (what clearly has nothing to do with the game is talk in the room, ignore it):\n{said}" if said else "")

    def _listed(self, texts: list[Text]) -> str:
        """The texts with their places, and first what the last click brought up: that is what can be chosen now."""
        new = [t for t in news(self.before, texts)[0]] if self.before is not None else []
        places = [p for p in self.fresh if not any(abs(p[0] - t.x) < 60 and abs(p[1] - t.y) < 60 for t in texts)]
        said = [f'"{t.text}" at {t.x},{t.y}' for t in texts[:40]]
        marked = [f'"{t.text}" at {t.x},{t.y}' for t in new] + [f"something at {x},{y}" for x, y in places]
        return ("; ".join(said) or "none could be read") + (
            f"\nNEW since your last click: {'; '.join(marked)}. Either these are what you can choose now: take one of them. Or it is a thing that you now hold: "
            "then click the empty place where it belongs, or whom to use it on. Clicking the same thing again only takes them away." if 0 < len(marked) <= 6 else
            "\nYour last click changed the scene. Look for words and things that were not there before, also large or grey ones standing in the scene: they are what you can choose now." if self.changed else "")

    def study(self) -> None:
        """Nothing gets better: stop trying and think it through, once, over the whole record and the present picture.
        A scene that goes on by itself gets a short thought, a game that waits a long one."""
        self.poor = 0
        self.book.lessons = self.book.lessons[:-1]
        self.say("没有起色，停下来把前面的记录对一遍")
        t0 = time.monotonic()
        picture = self.settled()
        quick = self.eyes.restless or bool(self.book.turn)       # with known rules there is less to find out
        image = encode_image(picture, max_tokens=max(self.tokens, FINE), min_tokens=min(200, self.tokens))
        most, lines = 350 if quick else 700, list(self.record)
        while True:                          # what does not fit goes from the oldest line on
            text = STUDY % (self._known(), "\n".join(lines), self._listed(self.eyes.texts(picture)))
            if cost(text) + self.whole + most + 300 <= self.room or len(lines) < 3:
                break
            lines = lines[2:]
        ask = user_message(text, [image])
        self.eyes.begin(picture)
        data = self._thought_through(ask, '{"rules":["', most, "low" if quick else "medium", 300)
        if self.stop():
            return
        self.studied_s.append(time.monotonic() - t0)
        if not data:
            return
        self.book.rules = []                 # the old guesses have had their chance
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
        self._told()
        if self.poor >= 4 and len(self.record) >= 5:
            self.study()
        before = self.settled()
        if self.book.family in LEGENDS and self.doubts < 3:
            how = self._calculated(before)
            if how:
                return how
        if self.idle >= 3 and self.book.family not in LEGENDS and self.probe(before):
            return "moved"
        if self._worth_a_survey(before):
            self.survey(before)
            before = self.settled()
        for again in (False, True, True):    # until the picture it thought about is still the picture there is
            data = self._think(before)
            if self.stop():
                return "stopped"
            if data is None:
                return "stuck"
            now = self.eyes.outdated(before, again)
            if now is None:
                break
            before = now                     # the move is out of date, but not what it saw and noted
            self.memo = f"{str(data.get('memo', ''))[:300]} A moment ago you saw: {str(data.get('see', ''))[:200]}"
        else:                                # it goes on and on: a move for a picture that is gone would be blind
            return "nothing"
        self.memo, seen = str(data.get("memo", ""))[:300], str(data.get("see", ""))[:140]
        if self.way is not None:             # what the last move that worked has led to
            self.way["then"] = f"{self.way['then']}; then saw: {seen}"[:260]
            self.way = None
        if self.past and self.record:
            self.record[-1] += f" | then: {seen} | {data.get('last', '')}"
            went_on = data.get("last") != "worse" and self.book.family not in LEGENDS and not self.past[-1][2].startswith("nothing") and [p[1:] for p in self.past].count(self.past[-1][1:]) < 3
            self.poor = 0 if data.get("last") == "better" else self.poor + (not went_on)         # a story that goes on needs no study
        self.flat = 0 if data.get("last") == "better" else self.flat + 1
        self.options = [o for o in (re.sub(r"^(click|hover|press|the|on)\s+", "", o.strip().strip('"')) for o in re.split(r"[,;、，；]", str(data.get("can", "")))) if 0 < len(o) <= 40]
        if data.get("learned") and self.past:
            self.book.add("rules", data["learned"])
        do = data.get("do")
        move = allowed(self._found(place(do, self.eyes.texts(before)), do, before))
        there = next((t.text for t in self.eyes.texts(before) if move and "click" in move[0] and abs(move[1] - t.x) < 35 and abs(move[2] - t.y) < 45), None)
        there = there or (do[1] if move and "click" in move[0] and isinstance(do[1], str) else None)
        name = json.dumps([move[0], there] if there else move or do, ensure_ascii=False)                 # as the model said it, so that it knows it again
        if data.get("over") is True and self.count > self.began:              # else it is the end of a round that somebody else has played
            self.again = move
            self._round_ended(before)
            return "over"
        self.idle += 1
        if [p[1] for p in list(self.past)[-5:]] == [name] * 5 and data.get("last") != "better" and move[0] != "wait":
            self.dead.add(name)              # going round in circles, whatever flickers
        if move is None or name in self.dead or self._beside_dead(move):
            self.past.append((seen, name, "not possible" if move is None else "did nothing before or led nowhere, not tried again"))
            self.closer = True
            return "nothing"
        known = list(self.eyes.seen)
        self.eyes.moved()
        self.tried = [*self.tried[-29:], (view(before), re.sub(r"^the\s+", "", str(do[1]).lower()) if isinstance(do[1], str) else there or "")]
        self._do(move, str(data.get("think", "")))
        at = tuple(move[1:3]) if "click" in move[0] else None
        happened = self.eyes.happened(before, self.settled(), at)
        if happened.startswith("nothing") and move[0] != "wait":
            self.sleep(0.9)                  # some things take a moment before they begin
            happened = self.eyes.happened(before, self.settled(), at)
        self.closer = happened.startswith("nothing")
        if move[0] in ("hover", "click") and self.eyes.present is not None:
            self.remember_thing(news(self.eyes.texts(before), self.eyes.texts(self.eyes.present))[0])
        happened += self._put_down(before, move)
        if move[0] != "wait":                # choices stay while it waits
            self.changed = "click" in move[0] and not self.closer
            after = self.eyes.present or before
            here = "click" in move[0] and not self.closer and roughly(before, after)[0] < 0.1
            old = [*((t.x, t.y) for t in self.eyes.texts(before)), *self.fresh]                  # there something went away
            near = lambda p, others: any(abs(p[0] - o[0]) < 60 and abs(p[1] - o[1]) < 60 for o in others)  # noqa: E731
            self.before, places = (known, [p for p in new_things(before, after) if not near(p, old)]) if here else (None, [])
            self.scene_before = before if here else None
            self.fresh = [p for p in places[:5] if not self.eyes.name(after, *p)]
        self.past.append((seen, name, happened))
        self.record.append(f"- saw: {seen} | did {name} | {happened}")
        if not self.closer and move[0] != "wait":
            self._worked(view(before), seen, name, happened)
        if move[0] == "wait":
            self.dead.clear()                # what did nothing a moment ago may work now
        elif self.closer:
            self.dead.add(name)
            return "nothing"
        self.dead.clear()
        self.idle = 0 if move[0] not in ("wait", "hover") else self.idle
        return "moved"

    def _worth_a_survey(self, picture: Image.Image) -> bool:
        """A scene that comes back is part of the game, not of a film before it. Once for every such scene."""
        if self.book.family in LEGENDS or self.held or len(self.eyes.texts(picture)) > 3:
            return False
        now = view(picture)
        been = any(unlike(v, now) < 0.2 for v in self.visits[:-1])
        if not self.visits or unlike(self.visits[-1], now) >= 0.2:
            self.visits = [*self.visits[-19:], now]
        return been and len(self.book.surveyed) < 8 and not any(unlike(v, now) < 0.2 for v in self.book.surveyed)

    def survey(self, before: Image.Image) -> None:
        """Lets the mouse rest here and there, without a click: many games then say what the thing below it is."""
        self.book.surveyed.append(view(before))
        self.say("先看看这里的东西都是做什么的")
        known, last = self.eyes.texts(before), before
        for x, y in PROBES + GRIDS[1][:21]:
            if self.stop():
                return
            self.world.do(["hover", x, y])
            self.sleep(0.15)
            now = self.eyes.look()
            if (roughly if self.eyes.restless else difference)(last, now)[0] < MOVED:
                continue
            last = now
            self.remember_thing(news(known, self.eyes.texts(now))[0])

    def remember_thing(self, new: list[Text]) -> None:
        lines = [t.text for t in sorted(new, key=lambda t: t.y)]
        if not 2 <= len(lines) <= 5 or max(t.x for t in new) - min(t.x for t in new) > 250 or max(t.y for t in new) - min(t.y for t in new) > 200 \
                or len(re.findall(r"[^\W\d_]", "".join(lines[1:]))) < 4:
            return                           # a name and below it what it does; anything else is not such a description
        entry, name = f"{lines[0]}: {' '.join(lines[1:])}"[:160], lines[0]
        old = next((t for t in self.book.things if alike(t.split(":")[0], name)), None)
        if old is None and len(self.book.things) < 24:
            self.book.things.append(entry)
            self.say(f"记下：{entry}")
        elif old is not None and len(entry) > len(old):          # read more completely this time
            self.book.things[self.book.things.index(old)] = entry

    def probe(self, before: Image.Image) -> bool:
        """Several moves in a row did nothing: feel for what reacts instead of thinking about it. First the mouse only passes over the
        picture; if nothing answers to that, it clicks from place to place until something happens."""
        self.idle = 0
        self.book.lessons = self.book.lessons[:-1]               # following it has led nowhere
        self.say("这几步都没反应，我用鼠标探一探哪里能点")
        texts = self.eyes.texts(before)
        grid = GRIDS[self.in_vain % len(GRIDS)]
        self.in_vain += 1
        free = [(x, y) for x, y in grid if not any(HANDS_OFF.search(t.text) and abs(t.x - x) < 130 and abs(t.y - y) < 60 for t in texts)]
        if any(HANDS_OFF.search(t.text) for t in texts):
            free = free if len(texts) < 4 else []                # a menu: it has names, there is nothing to feel for
        found = []
        for kind in ("hover", "click"):
            for x, y in free:
                if self.stop():
                    return False
                self.world.do([kind, x, y])
                self.sleep(0.1)
                now = self.eyes.look()
                small = kind == "click" and self.eyes._small_change(before, now, (x, y))
                if not small and (self.eyes.restless and roughly(before, now)[0] <= self.eyes._much() or not self.eyes.restless and difference(before, now)[0] < MOVED):
                    continue
                if kind == "hover":
                    found.append((x, y))
                    continue
                self.count += 1
                self.in_vain = 0
                now = self.settled()
                happened = self.eyes.happened(before, now, (x, y) if kind == "click" else None)
                if happened.startswith("nothing"):
                    before = now
                    continue
                name = json.dumps(["click", x, y])
                happened += self._put_down(before, ["click", x, y])
                self.past.append(("feeling for what reacts", name, happened))
                self.record.append(f"- feeling for what reacts | did {name} | {happened}")
                self._worked(view(before), "feeling for what reacts", name, happened)
                self.dead.clear()
                self.before, self.fresh, self.scene_before = None, [], before
                return True
            if found and len(found) < len(free) // 2:            # not the pointer itself or the whole scene
                self.touchy = found[:8]
                self.dead.clear()
                return False
        return False

    def _found(self, move, said, picture: Image.Image):
        """The place of a thing that was named but whose name could not be read: the model points at it, which it does well."""
        if not isinstance(move, list) or len(move) != 1 or not isinstance(said[1], str) or not said[1].strip():
            return move
        at = self._ask(WHERE % said[1][:80].replace('"', "'"), picture, '{"x":', 24) or {}
        x, y = at.get("x"), at.get("y")
        return [move[0], x, y] if isinstance(x, (int, float)) and isinstance(y, (int, float)) and x >= 0 and y >= 0 else move

    def _put_down(self, before: Image.Image, move: list) -> str:
        """In words: what the last click brought up has gone from there, and something is now where this click went. So it was in the hand."""
        after, held, self.held = self.eyes.present, self.held, None
        if "click" not in move[0] or after is None or roughly(before, after)[0] > 0.3:
            return ""
        near = lambda a, b, far: abs(a[0] - b[0]) < far and abs(a[1] - b[1]) < far  # noqa: E731
        places = new_things(before, after)
        here = [p for p in places if near(p, move[1:3], 150)]
        if held and self.closer:
            self.held = held                 # it did not go there, so it is still in the hand
            return ""
        if held and here and not near(held, move[1:3], 150) and any(near(p, held, 120) for p in places):
            return f"; what stood large at {held[0]},{held[1]} is now at {here[0][0]},{here[0][1]}, where you clicked: YOU HELD IT AND PUT IT DOWN THERE"
        if len(places) == 1 or not here:
            self.held = places[0] if places else held
        elif here:
            self.held = here[0]
        return ""

    def _put_places(self, picture: Image.Image) -> list[tuple[int, int]]:
        now, places = view(picture), []
        for w in reversed(self.book.ways):
            if "PUT IT DOWN" in w["then"] and unlike(w["view"], now) < 0.2:
                _, x, y = json.loads(w["did"]) if w["did"].count(",") == 2 else (0, None, None)
                if isinstance(x, int) and not any(abs(x - a) < 60 and abs(y - b) < 60 for a, b in places):
                    places.append((x, y))
        return places[:10]

    def _worked(self, scene: str, seen: str, did: str, then: str) -> None:
        """A fact, not a guess, so it is kept also when no round is ever finished."""
        ways = self.book.ways
        ways[:] = [w for w in ways if not (w.get("did") == did and unlike(w["view"], scene) < 0.05)][-59:]
        self.way = {"view": scene, "saw": seen, "did": did, "then": then}
        ways.append(self.way)

    def _been_here(self, picture: Image.Image) -> str:
        """What worked the last times in a scene that looks like this one."""
        now = view(picture)
        known = sorted(((unlike(w["view"], now), -i, w) for i, w in enumerate(self.book.ways) if w is not self.way), key=lambda k: k[:2])
        lines = [f"- saw: {w['saw']} | did {w['did']} | {w['then']}" for far, _, w in known if far < 0.2][:5]
        return "\nYou have been in a scene like this before. These moves did something there:\n" + "\n".join(lines) if lines else ""

    def _beside_dead(self, move: list) -> bool:
        """A click a hair's breadth beside one that did nothing is the same click."""
        dead = [d for d in map(json.loads, self.dead) if d[0] == move[0] and len(d) == 3 and isinstance(d[1], int)]
        return "click" in move[0] and any(abs(d[1] - move[1]) < 25 and abs(d[2] - move[2]) < 25 for d in dead)

    def _think(self, picture: Image.Image) -> dict | None:
        """The model's next move for this picture."""
        self.eyes.begin(picture)
        lines = "\n".join(f"- saw: {s} | did {m} | {r}" for s, m, r in self.past) or "- none yet"
        if self.dead:
            lines += "\nThese change nothing in this picture, do not choose them again: " + "; ".join(sorted(self.dead))
        here = self.eyes.texts(picture)
        for t in [*self.eyes.passing, *(t.text for t in here)]:
            if len(re.findall(r"\w", t)) >= 4:                    # a sentence, not a button
                old = next((m for m in self.messages if alike(m, t)), t)
                self.messages.pop(old, None)
                self.messages[old] = self.count
        lately = [(t, self.count - n) for t, n in self.messages.items() if self.count - n <= 25 and not any(alike(t, h.text) for h in here)][-8:]
        shown = "\nWhat the game said lately and does not show now, the newest last (it may still count): " + ", ".join(f'"{t}" ({n} moves ago)' for t, n in lately) if lately else ""
        earlier = [p for p in self.eyes.moments if roughly(p, picture)[0] > 0.008]
        if earlier:
            shown += f"\nThere are pictures from before. The first {len(earlier) if len(earlier) > 1 else 'one'} shows what was there for a moment since your last move: note what matters in the memo. The next one is the game now."
        if self.touchy:
            shown += "\nThe picture reacts when the mouse rests at: " + "; ".join(f"{x},{y}" for x, y in self.touchy) + ". Something there can be used now."
            self.touchy = []
        if self.flat >= 3 and self.book.family not in LEGENDS:
            here_now = view(picture)
            tried = [name for scene, name in self.tried if name and unlike(scene, here_now) < 0.2]
            never = [o for o in self.options if not any(alike(o.lower(), t) or o.lower() in t or t in o.lower() for t in tried)][:8]
            if never:
                shown += "\nThe last moves brought nothing better. Of what you listed yourself you have not tried here: " + ", ".join(never) + ". Take the one that the game most likely waits for, by its name."
        put = self._put_places(picture) if self.held else []
        if put:
            shown += "\nIf you hold a thing now: here you have put things down before, one of them that is still empty will do: " + "; ".join(f"{x},{y}" for x, y in put)
        close = self.eyes.close_up(self.scene_before, picture) if self.scene_before is not None and self.fresh else None
        if close is not None:                # what it is, is not to be guessed from a few points
            earlier = [*earlier, close]
            shown += f"\nPicture {len(earlier)} is not the game but an enlarged part of it: what your last click brought up."
        been, known, listed = self._been_here(picture), self._known(), self._listed(self.eyes.texts(picture))
        text = lambda: NOW % (known, self.memo or "none", lines, been + shown, listed)  # noqa: E731
        left = lambda: self.room - 660 - cost(TURN + text()) - self.whole - self.small * len(earlier)  # noqa: E731
        if left() < 0:                       # what can be spared goes first
            earlier = []
        if left() < 0:
            been = ""
        if left() < 0:
            lines, known, listed = lines[-1200:], known[:2500], listed[:1200]
        return self._ask(text(), picture, '{"see":"', 330, TURN, earlier)

    def _do(self, move: list, why: str = "") -> None:
        self.count += 1
        self.say(f"第 {self.count} 步：{in_words(move)}" + (f"（{why[:100]}）" if why else ""))
        self.world.do(move)

    # ------------------------------------------------------------ a board: the model copies it, the program calculates
    def _calculated(self, before: Image.Image) -> str | None:
        """None: no way found or the round is over; then the model has to think for itself."""
        kind = self.book.family
        mine = f"{self.book.mine or 'X'}" if kind == "line" else ""
        signs, goal = LEGENDS[kind] % mine if mine else LEGENDS[kind], self.book.goal
        if self.room >= WIDE and kind in EMPTY:
            data = self._ask(PLACES % (signs, EMPTY[kind], *(('"order":["<word>",...],', THERE % goal) if kind == "walk" else ("", ""))), before, '{"cols":', 700) or {}
            data["board"] = placed(data, EMPTY[kind])
            if kind == "walk" and data["board"]:
                order = [str(o).strip().lower() for o in data.get("order") or [] if isinstance(o, str)] if isinstance(data.get("order"), list) else []
                there = {c[0].strip().lower(): (c[1], c[2]) for c in data["cells"] if c[0].strip() not in ("#", "@", "$")}
                data["next"] = next((o for o in order if o in there), order[0] if order else "")
                self.things.update({at: name for name, at in there.items()})
        else:
            data = self._ask(COPY % (signs, NEXT % f"The goal: {goal}" if kind == "walk" else ""), before, '{"cols":', 700) or {}
        board = solvers.even(data.get("board"))
        if board is None or data.get("over") is True:
            return None
        if kind == "walk":
            board = self._where_to(board, str(data.get("next", "")))
        moves = self._worked_out(kind, board, data)
        if not moves:
            self.doubts += 1                 # after three of them it is left to the model, which does not need the board
            return None
        done = 0
        for move in moves[:6]:               # as far as nothing unexpected can happen, without looking closely every time
            if self.stop():
                return "stopped"
            self._do(move)
            after = self.settled()
            happened = self.eyes.happened(before, after)
            self.past.append(("calculated", json.dumps(move), happened))
            if happened.startswith("nothing"):
                self.doubts += 1
                break
            before, done = after, done + 1
        if done:
            self.dead.clear()
            self.doubts = 0
        return "moved" if done else "nothing"

    def _worked_out(self, kind: str, board: list[list[str]], data: dict) -> list[list]:
        if kind == "merge":
            way = solvers.merge(board)
            return [["key", way]] if way else []
        if kind == "walk":
            return [["key", k] for k in solvers.walk(board) or []]
        places = solvers.lamps(board) or [] if kind == "lamps" else [p for p in [solvers.line(board, "X", self.book.need, self.book.falls)] if p]
        ends = [data.get("first"), data.get("last")]
        if not all(isinstance(e, list) and len(e) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1000 for v in e) for e in ends):
            return []
        (x1, y1), (x2, y2), h, w = *ends, len(board), len(board[0])
        return [["click", round(x1 + (x2 - x1) * x / max(1, w - 1)), round(y1 + (y2 - y1) * y / max(1, h - 1))] for x, y in places]

    def _where_to(self, board: list[list[str]], target: str) -> list[list[str]]:
        """Names become the signs of solvers.walk. The figure or a box hides what it stands on: its place is remembered."""
        target = target.strip().lower()
        for y, row in enumerate(board):
            for x, c in enumerate(row):
                c = c.strip().lower()
                if c and c not in "#@$":
                    self.things[(x, y)] = c
                elif not c or c == "#":
                    self.things.pop((x, y), None)                # it has been taken away
        signs = [[c.strip() if c.strip() in ("#", "@", "$") else " " for c in row] for row in board]
        for (x, y), name in self.things.items():
            if target and name == target and y < len(signs) and x < len(signs[0]):
                signs[y][x] = {" ": ".", "$": "*", "@": "+"}.get(signs[y][x], signs[y][x])
        return signs

    def _round_ended(self, picture: Image.Image) -> None:
        lines = "\n".join(self.record)[-5000:] or "- none"
        data = self._ask(AFTER % (self._known(), lines), picture, '{"result":"', 200) or {}
        self.book.rounds += 1
        self.results.append(data.get("result") if data.get("result") in ("won", "lost") else "unclear")
        if data.get("lesson"):
            self.book.add("lessons", data["lesson"], 8)
        self.say(f"这一局结束：{ {'won': '赢了', 'lost': '输了'}.get(data.get('result'), '结果不清楚') }。记下：{data.get('lesson', '')}")
        self.past.clear()
        self.record.clear()
        self.dead.clear()
        self.memo, self.poor, self.doubts = "", 0, 0
        self.things, self.told, self.before, self.fresh, self.messages = {}, [], None, [], {}
        self.scene_before = None

    def play(self, moves: int = 200, rounds: int = 1, seconds: float = 1800, until_won: bool = False) -> str:
        """Why it ended: over | stopped | stuck | nowhere (nothing it does changes anything) | long (moves or time used up)."""
        useless, stranded, end = 0, 0, time.monotonic() + seconds
        while self.count < moves and time.monotonic() < end:
            how = self.move()
            if how in ("stopped", "stuck"):
                return how
            useless = useless + 1 if how == "nothing" else 0
            if useless >= 6:
                stranded += 1
                if not until_won or stranded > 5:
                    return "nowhere"
                useless = 0                  # it was told to win: everything may be tried anew, after a proper look at what has happened
                self.dead.clear()
                self.study()
            elif how == "moved":
                stranded = 0
            if how == "over":
                if len(self.results) >= rounds or not self.again or (until_won and self.results[-1] == "won"):
                    return "over"
                self._do(self.again)
                self.began = self.count
        return "long"
