"""Small games that nobody has written a player for, to see how general the general player is. Everything stays in memory:
the games are drawn with Pillow, no window is opened, nothing is pressed for real.

    .venv\\Scripts\\python.exe scripts\\bench\\arena.py [--games 2048 lights ...] [--moves 25] [--random]

--random plays with random moves instead of the model: the yardstick.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src")]


def font(size: int):
    for name in ("msyhbd.ttc", "msyh.ttc", "arialbd.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


class Game:
    """size, drawing helpers, and what a player gets: look() and do(). good(): 0 to 1, how well it went."""
    W, H, moves = 640, 480, 25

    def __init__(self, seed: int = 0):
        self.r, self.made = random.Random(seed), 0
        self.over = False
        self.start()

    def look(self) -> Image.Image:
        img = Image.new("RGB", (self.W, self.H), "#20303c")
        self.draw(ImageDraw.Draw(img))
        return img

    def do(self, move: list) -> None:
        self.made += 1
        if self.over:
            return
        if move[0] == "key":
            self.key(move[1])
        elif move[0] == "click":
            self.click(move[1] * self.W // 1000, move[2] * self.H // 1000)

    def key(self, k: str) -> None: ...
    def click(self, x: int, y: int) -> None: ...
    def any_move(self, r: random.Random) -> list: ...

    @staticmethod
    def text(d, x, y, t, size=22, fill="white"):
        d.text((x, y), str(t), font=font(size), fill=fill, anchor="mm")


class Twenty48(Game):
    moves = 40

    def start(self):
        self.g = [[0] * 4 for _ in range(4)]
        self.score = 0
        self.new(), self.new()

    def new(self):
        free = [(y, x) for y in range(4) for x in range(4) if not self.g[y][x]]
        if free:
            y, x = self.r.choice(free)
            self.g[y][x] = 2

    def key(self, k):
        turns = {"left": 0, "up": 1, "right": 2, "down": 3}.get(k)
        if turns is None:
            return
        g = self.g
        for _ in range(turns):
            g = [list(row) for row in zip(*g)][::-1]
        out = []
        for row in g:
            v, line = [n for n in row if n], []
            while v:
                if len(v) > 1 and v[0] == v[1]:
                    line.append(2 * v[0])
                    self.score += 2 * v[0]
                    v = v[2:]
                else:
                    line.append(v.pop(0))
            out.append(line + [0] * (4 - len(line)))
        for _ in range((4 - turns) % 4):
            out = [list(row) for row in zip(*out)][::-1]
        if out != self.g:
            self.g = out
            self.new()

    def draw(self, d):
        self.text(d, 320, 28, f"SCORE {self.score}", 24)
        for y in range(4):
            for x in range(4):
                a, n = (125 + x * 100, 60 + y * 100), self.g[y][x]
                d.rounded_rectangle((*a, a[0] + 90, a[1] + 90), 8, fill="#cdc1b4" if not n else "#ede0c8" if n < 8 else "#f2b179" if n < 32 else "#f65e3b")
                if n:
                    self.text(d, a[0] + 45, a[1] + 45, n, 34, "#40352a")

    def any_move(self, r): return ["key", r.choice(("up", "down", "left", "right"))]
    def good(self): return min(1.0, self.score / 500)


class Grid(Game):
    """Three in a row against a player who takes a random free place."""
    moves = 6

    def start(self): self.b, self.end = [" "] * 9, ""

    def _won(self, p):
        b = self.b
        return any(b[i] == b[j] == b[k] == p for i, j, k in ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)))

    def click(self, x, y):
        cx, cy = (x - 155) // 110, (y - 95) // 110
        if self.end or not (0 <= cx < 3 and 0 <= cy < 3) or self.b[cy * 3 + cx] != " ":
            return
        self.b[cy * 3 + cx] = "X"
        free = [i for i, v in enumerate(self.b) if v == " "]
        if self._won("X"):
            self.end = "YOU WIN"
        elif not free:
            self.end = "DRAW"
        else:
            danger = [i for i in free if self._wins(i, "O")] or [i for i in free if self._wins(i, "X") and self.r.random() < 0.6]
            self.b[(danger or [self.r.choice(free)])[0]] = "O"
            if self._won("O"):
                self.end = "YOU LOSE"
            elif " " not in self.b:
                self.end = "DRAW"
        self.over = bool(self.end)

    def _wins(self, i, p):
        self.b[i] = p
        won = self._won(p)
        self.b[i] = " "
        return won

    def draw(self, d):
        self.text(d, 320, 40, self.end or "You are X", 28)
        for i, v in enumerate(self.b):
            a = (155 + i % 3 * 110, 95 + i // 3 * 110)
            d.rectangle((*a, a[0] + 104, a[1] + 104), fill="#36505f")
            self.text(d, a[0] + 52, a[1] + 52, v, 64, "#ffd166" if v == "X" else "#8ecae6")

    def any_move(self, r): return ["click", r.randint(245, 750), r.randint(200, 880)]
    def good(self): return {"YOU WIN": 1.0, "DRAW": 0.5}.get(self.end, 0.0)


class Lights(Game):
    """Pressing a lamp switches it and its neighbours. All must be off. Nothing on the screen says so."""
    moves = 14

    def start(self):
        self.on = [False] * 9
        for i in self.r.sample(range(9), 3):
            self._press(i)
        self.first = sum(self.on)
        self.best = self.first

    def _press(self, i):
        x, y = i % 3, i // 3
        for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            if 0 <= x + dx < 3 and 0 <= y + dy < 3:
                self.on[(y + dy) * 3 + x + dx] ^= True

    def click(self, x, y):
        cx, cy = (x - 170) // 105, (y - 100) // 105
        if 0 <= cx < 3 and 0 <= cy < 3:
            self._press(cy * 3 + cx)
            self.best = min(self.best, sum(self.on))
            self.over = not any(self.on)

    def draw(self, d):
        self.text(d, 320, 45, "ALL OFF - SOLVED!" if self.over else f"Switch all lamps off. Lamps on: {sum(self.on)}", 24)
        for i, v in enumerate(self.on):
            a = (170 + i % 3 * 105, 100 + i // 3 * 105)
            d.ellipse((*a, a[0] + 92, a[1] + 92), fill="#ffe066" if v else "#3b4a54", outline="#90a4ae", width=3)

    def any_move(self, r): return ["click", r.randint(270, 750), r.randint(210, 850)]
    def good(self): return 1.0 if self.over else 0.5 * (self.first - self.best) / max(1, self.first)


class Pairs(Game):
    """Memory: two cards are shown, then turned again."""
    moves = 34

    def start(self):
        self.cards = [c for c in "ABCDEF" for _ in (0, 1)]
        self.r.shuffle(self.cards)
        self.found, self.open = set(), []

    def click(self, x, y):
        cx, cy = (x - 70) // 128, (y - 80) // 128
        i = cy * 4 + cx
        if not (0 <= cx < 4 and 0 <= cy < 3) or i in self.found or i in self.open:
            return
        if len(self.open) == 2:
            self.open = []
        self.open.append(i)
        if len(self.open) == 2 and self.cards[self.open[0]] == self.cards[self.open[1]]:
            self.found |= set(self.open)
            self.open = []
        self.over = len(self.found) == 12

    def draw(self, d):
        self.text(d, 320, 38, "ALL PAIRS FOUND" if self.over else f"Find the pairs: {len(self.found) // 2} of 6", 24)
        for i, c in enumerate(self.cards):
            a, up = (70 + i % 4 * 128, 80 + i // 4 * 128), i in self.found or i in self.open
            d.rounded_rectangle((*a, a[0] + 116, a[1] + 116), 10, fill="#2a9d8f" if i in self.found else "#e9c46a" if up else "#46606e")
            self.text(d, a[0] + 58, a[1] + 58, c if up else "?", 48, "#1d2b33" if up else "#90a4ae")

    def any_move(self, r): return ["click", r.randint(110, 900), r.randint(170, 950)]
    def good(self): return len(self.found) / 12


class Boxes(Game):
    """Push the box onto the mark (Sokoban)."""
    moves = 26
    LEVELS = (("#######", "#.    #", "#  $  #", "#   @ #", "#######"), ("########", "#   #  #", "#  $   #", "# @ # .#", "#      #", "########"),
              ("########", "#      #", "# .##$ #", "#  @   #", "#      #", "########"))

    def start(self):
        rows = self.LEVELS[self.r.randrange(len(self.LEVELS))]
        self.wall = {(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == "#"}
        find = lambda c: next((x, y) for y, row in enumerate(rows) for x, v in enumerate(row) if v == c)  # noqa: E731
        self.me, self.box, self.mark = find("@"), find("$"), find(".")
        self.pushed = False

    def key(self, k):
        step = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.get(k)
        if step is None:
            return
        to = (self.me[0] + step[0], self.me[1] + step[1])
        if to in self.wall:
            return
        if to == self.box:
            beyond = (to[0] + step[0], to[1] + step[1])
            if beyond in self.wall:
                return
            self.box, self.pushed = beyond, True
        self.me = to
        self.over = self.box == self.mark

    def draw(self, d):
        self.text(d, 320, 30, "SOLVED!" if self.over else "Push the box onto the X", 24)
        for x, y in self.wall:
            d.rectangle((40 + x * 64, 60 + y * 64, 102 + x * 64, 122 + y * 64), fill="#7f8c8d")
        at = lambda p: (40 + p[0] * 64, 60 + p[1] * 64)  # noqa: E731
        x, y = at(self.mark)
        self.text(d, x + 31, y + 31, "X", 40, "#e63946")
        x, y = at(self.box)
        d.rectangle((x + 8, y + 8, x + 54, y + 54), fill="#b5651d", outline="#ffd9a0", width=4)
        x, y = at(self.me)
        d.ellipse((x + 10, y + 10, x + 52, y + 52), fill="#4cc9f0")

    def any_move(self, r): return ["key", r.choice(("up", "down", "left", "right"))]
    def good(self): return 1.0 if self.over else 0.2 * self.pushed


class Smallest(Game):
    """A made-up game with a rule that is written nowhere: only the smallest number scores, all others cost a point."""
    moves = 14

    def start(self):
        self.points = self.right = 0
        self.deal()

    def deal(self): self.n = self.r.sample(range(10, 99), 5)

    def click(self, x, y):
        i = (x - 45) // 112
        if 0 <= i < 5 and 190 <= y <= 300:
            hit = self.n[i] == min(self.n)
            self.points += 1 if hit else -1
            self.right += hit
            self.deal()

    def draw(self, d):
        self.text(d, 320, 70, f"POINTS: {self.points}", 34, "#ffd166")
        self.text(d, 320, 130, "Which one is it?", 22)
        for i, n in enumerate(self.n):
            d.rounded_rectangle((45 + i * 112, 190, 145 + i * 112, 300), 12, fill="#457b9d")
            self.text(d, 95 + i * 112, 245, n, 40)

    def any_move(self, r): return ["click", r.randint(80, 930), r.randint(400, 620)]
    def good(self): return self.right / max(1, self.made)


class Key(Game):
    """Top view: fetch the key, then go to the door; lava ends the game."""
    moves = 26

    def start(self):
        while True:
            cells = [(x, y) for x in range(7) for y in range(6)]
            self.r.shuffle(cells)
            self.me, self.item, self.door, *rest = cells
            self.lava = set(rest[:7])
            if self._way(self.me, self.item) and self._way(self.item, self.door):
                break
        self.has, self.end = False, ""

    def _way(self, a, b):
        seen, todo = {a}, [a]
        while todo:
            x, y = todo.pop()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= n[0] < 7 and 0 <= n[1] < 6 and n not in self.lava and n not in seen:
                    seen.add(n)
                    todo.append(n)
        return b in seen

    def key(self, k):
        s = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.get(k)
        to = (self.me[0] + s[0], self.me[1] + s[1]) if s else None
        if to is None or not (0 <= to[0] < 7 and 0 <= to[1] < 6):
            return
        self.me = to
        if to in self.lava:
            self.end = "YOU BURNED"
        elif to == self.item:
            self.has = True
        elif to == self.door and self.has:
            self.end = "ESCAPED!"
        self.over = bool(self.end)

    def draw(self, d):
        self.text(d, 320, 26, self.end or ("You have the key" if self.has else "Get the key, then the door"), 22)
        for x in range(7):
            for y in range(6):
                a = (96 + x * 64, 50 + y * 70)
                d.rectangle((*a, a[0] + 60, a[1] + 66), fill="#e85d04" if (x, y) in self.lava else "#4a5a63")
        at = lambda p: (96 + p[0] * 64, 50 + p[1] * 70)  # noqa: E731
        x, y = at(self.door)
        d.rectangle((x + 14, y + 6, x + 46, y + 62), fill="#8d5a2b", outline="#ffd9a0", width=3)
        if not self.has:
            x, y = at(self.item)
            d.ellipse((x + 10, y + 22, x + 30, y + 42), outline="#ffe066", width=5)
            d.line((x + 30, y + 32, x + 52, y + 32), fill="#ffe066", width=5)
        x, y = at(self.me)
        d.ellipse((x + 10, y + 12, x + 50, y + 54), fill="#4cc9f0")
        self.text(d, x + 30, y + 33, "ME", 16, "#10202a")

    def any_move(self, r): return ["key", r.choice(("up", "down", "left", "right"))]
    def good(self): return 1.0 if self.end == "ESCAPED!" else 0.4 * self.has


GAMES = {"2048": Twenty48, "row": Grid, "lights": Lights, "pairs": Pairs, "boxes": Boxes, "smallest": Smallest, "key": Key}


def randomly(name: str, seeds: int = 40) -> float:
    total = 0.0
    for s in range(seeds):
        g, r = GAMES[name](s), random.Random(1000 + s)
        while g.made < g.moves and not g.over:
            g.do(g.any_move(r))
        total += g.good()
    return total / seeds


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", nargs="+", choices=GAMES, default=list(GAMES))
    ap.add_argument("--seeds", type=int, nargs="+", default=[1])
    ap.add_argument("--random", action="store_true")
    ap.add_argument("--talk", action="store_true", help="show what it thinks")
    a = ap.parse_args()
    if a.random:
        print({n: round(randomly(n), 2) for n in a.games})
        return 0
    from games.anygame import AnyGame
    from model_client import LocalModelClient
    client, rows = LocalModelClient(), []
    for name in a.games:
        for seed in a.seeds:
            g, t0 = GAMES[name](seed), time.perf_counter()
            p = AnyGame(client, g, sleep=lambda s: None, say=(lambda t: print("     ", t, flush=True)) if a.talk else (lambda t: None))
            p.learn()
            while g.made < g.moves and not g.over and len(p.thinking_s) < g.moves * 1.5:
                if p.move() in ("stuck", "over"):
                    break
            rows.append({"game": name, "seed": seed, "good": round(g.good(), 2), "moves": g.made, "seconds": round(time.perf_counter() - t0, 1),
                         "studies": len(p.studied_s), "per_move_s": round(sum(p.thinking_s) / max(1, len(p.thinking_s)), 1), "random": round(randomly(name), 2)})
            print(rows[-1], "|", p.book.name, "|", p.book.goal[:80], "|", p.book.rules[-3:], flush=True)
    print("general player", round(sum(r["good"] for r in rows) / len(rows), 2), "random", round(sum(r["random"] for r in rows) / len(rows), 2))
    out = ROOT / "reports" / "runs" / f"g0_arena_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
