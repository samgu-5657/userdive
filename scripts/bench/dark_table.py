"""A dark, swaying, grainy scene in real time, as in many 3D games: a menu, a gun on a table, choices that only appear after a click
on it, shells that are shown for a moment, a dealer who takes his time. Drawn in memory, no window, nothing is pressed for real.

    .venv\\Scripts\\python.exe scripts\\bench\\dark_table.py [--seeds 1 2] [--title "Buckshot Roulette"] [--told "..."] [--seconds 150]
"""
from __future__ import annotations

import argparse
import math
import random
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "bench")]
from arena import font  # noqa: E402

W, H = 1280, 720
MENU = ("开始", "多人模式", "选项", "开发团队", "退出")


class DarkTable:
    def __init__(self, seed: int = 1, clock=time.monotonic):
        self.r, self.clock, self.t0 = random.Random(seed), clock, clock()
        self.place, self.until, self.then = "menu", 0.0, None
        self.lives = {"you": 2, "dealer": 2}
        self.shots, self.good_shots, self.clicks, self.misses, self.log = 0, 0, 0, 0, []
        self.shells: list[bool] = []
        self.noise = [Image.effect_noise((W // 2, H // 2), 60).resize((W, H)).convert("RGB") for _ in range(4)]

    # ---- time
    def _go(self, place: str, seconds: float, then) -> None:
        self.place, self.until, self.then = place, self.clock() + seconds, then

    def _tick(self) -> None:
        while self.then and self.clock() >= self.until:
            then, self.then = self.then, None
            then()

    def _load(self) -> None:
        live, blank = self.r.choice([(1, 1), (1, 2), (2, 1), (2, 2), (1, 3)])
        self.shells = [True] * live + [False] * blank
        self.r.shuffle(self.shells)
        self._go("shells", 3.0, self._yours)

    def _yours(self) -> None: self.place = "table"

    def _after(self, shooter: str, target: str) -> None:
        live = self.shells.pop(0)
        self.log.append(f"{shooter}->{target} {'live' if live else 'blank'}")
        if live:
            self.lives[target] -= 1
        if min(self.lives.values()) <= 0:
            self.place = "end"
        elif not self.shells:
            self._load()
        elif shooter == target and not live or shooter == "dealer" != target:
            self._yours() if shooter == "you" or target == "you" else self._dealer()
        elif shooter == "you":
            self._dealer()
        else:
            self._yours()

    def _dealer(self) -> None:
        odds = sum(self.shells) / len(self.shells)
        target = "you" if odds >= 0.5 else "dealer"
        self._go("dealer", 3.0, lambda: self._after("dealer", target))

    # ---- what the player gets
    def do(self, move: list) -> None:
        self._tick()
        if move[0] == "wait":
            time.sleep(move[1])
            return
        if move[0] != "click":
            return
        self.clicks += 1
        x, y = move[1] * W // 1000, move[2] * H // 1000
        near = lambda cx, cy, w, h: abs(x - cx) <= w and abs(y - cy) <= h  # noqa: E731
        if self.place == "menu" and near(640, 400, 60, 20):
            self._go("dark", 2.0, self._load)
        elif self.place == "table" and near(640, 400, 190, 50):
            self.place = "choice"
        elif self.place == "choice" and (near(640, 150, 70, 40) or near(640, 610, 70, 40)):
            target = "dealer" if y < 300 else "you"
            odds = sum(self.shells) / len(self.shells)
            self.shots += 1
            self.good_shots += target == ("dealer" if odds >= 0.5 else "you") or odds == 0.5
            self._go("shot", 1.6, lambda: self._after("you", target))
        elif self.place == "choice":
            self.place = "table"
        else:
            self.misses += 1

    def look(self) -> Image.Image:
        self._tick()
        t = self.clock() - self.t0
        img = Image.new("RGB", (W + 40, H + 40), (14, 18, 16))
        d = ImageDraw.Draw(img)
        txt = lambda x, y, s, size=30, fill=(176, 184, 170): d.text((x + 20, y + 20), s, font=font(size), fill=fill, anchor="mm")  # noqa: E731
        if self.place == "menu":
            d.ellipse((420, 60, 900, 300), fill=(40, 26, 22))
            txt(640, 190, "BUCKSHOT ROULETTE", 58, (190, 60, 50))
            for i, m in enumerate(MENU):
                txt(640, 400 + 52 * i, m, 26)
        elif self.place == "dark":
            d.rectangle((0, 0, W + 40, H + 40), fill=(4, 5, 5))
        elif self.place == "end":
            txt(640, 300, "YOU WIN" if self.lives["dealer"] <= 0 else "YOU ARE DEAD", 70, (200, 200, 190))
        else:
            d.polygon([(250, 260), (1070, 260), (1230, 700), (90, 700)], fill=(38, 62, 46))
            d.ellipse((560, 40, 760, 230), fill=(62, 56, 50))
            d.ellipse((610, 100, 640, 125), fill=(8, 8, 8)), d.ellipse((685, 100, 715, 125), fill=(8, 8, 8))
            d.rectangle((1010, 290, 1170, 400), fill=(20, 24, 22), outline=(90, 110, 90), width=3)
            for i, who in enumerate(("dealer", "you")):
                txt(1040, 322 + 44 * i, {"dealer": "DEALER", "you": "YOU"}[who], 15, (150, 190, 140))
                for n in range(self.lives[who]):
                    txt(1100 + 26 * n, 320 + 44 * i, "I", 30, (150, 220, 140))
            gun = [(470, 412), (720, 392), (830, 400), (835, 420), (720, 424), (640, 440), (610, 470), (585, 462), (600, 432), (470, 428)]
            up = {"dealer": -90, "shot": -60}.get(self.place, 0)
            if self.place == "shells":
                for i, live in enumerate(sorted(self.shells, reverse=True)):
                    d.rectangle((520 + 60 * i, 380, 556 + 60 * i, 460), fill=(170, 40, 34) if live else (52, 82, 130))
                    d.rectangle((520 + 60 * i, 445, 556 + 60 * i, 465), fill=(176, 146, 60))
            else:
                d.polygon([(x + 20, y + 20 + up) for x, y in gun], fill=(118, 112, 104), outline=(20, 20, 20))
            if self.place == "choice":
                txt(640, 150, "庄家", 34, (220, 220, 210)), txt(640, 610, "你", 34, (220, 220, 210))
        dx, dy = 20 + 9 * math.sin(t * 0.9), 20 + 7 * math.sin(t * 1.3)
        img = img.crop((int(dx), int(dy), int(dx) + W, int(dy) + H)).filter(ImageFilter.GaussianBlur(0.8))
        return Image.blend(img, self.noise[int(t * 12) % 4], 0.13)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[1])
    ap.add_argument("--title", default="Buckshot Roulette")
    ap.add_argument("--told", default="")
    ap.add_argument("--seconds", type=float, default=150)
    ap.add_argument("--known", help="a notebook of an earlier run, so that it need not think about the title again")
    ap.add_argument("--picture", help="only save what the scene looks like, to this folder")
    a = ap.parse_args()
    if a.picture:
        g = DarkTable(1)
        for place in ("menu", "shells", "table", "choice"):
            g.place, g.then, g.shells = place, None, [True, False, False]
            g.look().save(Path(a.picture) / f"dark_{place}.png")
        return 0
    from games.anygame import AnyGame, load, save
    from model_client import LocalModelClient
    from screen.text import TextReader
    read = TextReader()
    for seed in a.seeds:
        g, t0 = DarkTable(seed), time.monotonic()
        g.t0 = t0
        p = AnyGame(LocalModelClient(), g, title=a.title, read=read, say=lambda t: print(f"  {time.monotonic() - t0:5.1f}", t, flush=True))
        if a.known and Path(a.known, "dark.json").exists():
            p.book = load(Path(a.known), "dark")
        p.learn(a.told)
        if a.known:
            save(Path(a.known), "dark", p.book)
        print("  turn:", p.book.turn, flush=True)
        how = p.move
        p.move = lambda: [how(), p.past and print("        ", p.past[-1][1:], p.fresh, [m.save(ROOT / "logs" / f"moment_{p.count}_{i}.png") for i, m in enumerate(p.eyes.moments)], flush=True)][0]
        ended = p.play(seconds=a.seconds)
        print({"seed": seed, "ended": ended, "lives": g.lives, "shots": g.shots, "good_shots": g.good_shots, "clicks": g.clicks, "misses": g.misses, "log": g.log,
               "results": p.results, "per_thought_s": round(sum(p.thinking_s) / max(1, len(p.thinking_s)), 1), "seconds": round(time.monotonic() - t0)}, flush=True)
    read.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
