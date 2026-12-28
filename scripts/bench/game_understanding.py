"""Does the local model understand a game picture? Pictures are drawn in memory with a known answer.

    .venv\\Scripts\\python.exe scripts\\bench\\game_understanding.py [--save DIR]

No window is opened and nothing is clicked. Two parts:
- board: read a Minesweeper board cell by cell, then the exact solver (src/games) judges the model's own move;
- scene: a drawn 2D level with health, ammunition, a task, an enemy and a locked door: questions with one right answer.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from games.minesweeper_solver import solve  # noqa: E402
from model_client import LocalModelClient, encode_image, user_message  # noqa: E402
from practice.minesweeper.core import THEMES, Difficulty, MinesweeperGame, ThemeName  # noqa: E402

CELL = 44


def font(size: int):
    return ImageFont.truetype("msyhbd.ttc", size)


def board_picture(board, theme: ThemeName) -> Image.Image:
    p, n = THEMES[theme], len(board)
    im = Image.new("RGB", (n * CELL + 40, n * CELL + 40), p.bg)
    d = ImageDraw.Draw(im)
    for r, row in enumerate(board):
        for c, v in enumerate(row):
            x, y = 20 + c * CELL, 20 + r * CELL
            box = (x, y, x + CELL - 1, y + CELL - 1)
            if v in ("hidden", "flag"):
                d.rectangle(box, fill=p.hidden_bg)
                d.line((x, y + CELL - 1, x, y, x + CELL - 1, y), fill=p.hidden_hi, width=3)
                d.line((x, y + CELL - 1, x + CELL - 1, y + CELL - 1, x + CELL - 1, y), fill=p.hidden_lo, width=3)
                if v == "flag":
                    d.line((x + 22, y + 10, x + 22, y + 34), fill=p.flag_pole, width=3)
                    d.polygon((x + 22, y + 9, x + 9, y + 16, x + 22, y + 23), fill=p.flag_color)
            else:
                d.rectangle(box, fill=p.revealed_bg, outline=p.grid_line)
                if v:
                    d.text((x + CELL / 2, y + CELL / 2), str(v), fill=p.number_colors[v], font=font(22), anchor="mm")
    return im


def some_board(seed: int):
    """A position in the middle of a game, with a few correct flags."""
    g = MinesweeperGame.from_difficulty(Difficulty.BEGINNER, seed=seed)
    g.reveal(4, 4)
    for _ in range(2):
        r = solve(g.visible_board(), g.mines)
        for cell in sorted(r.safe)[:3]:
            g.reveal(*cell)
        for cell in sorted(r.mines)[:2]:
            if g.cell_state(*cell) == "hidden":
                g.toggle_flag(*cell)
    return g


def level_picture() -> Image.Image:
    im = Image.new("RGB", (1280, 720), "#87b9e8")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 600, 560, 720), fill="#6b4a2b"), d.rectangle((0, 588, 560, 604), fill="#4f9d3a")      # ground
    d.rectangle((700, 600, 1280, 720), fill="#6b4a2b"), d.rectangle((700, 588, 1280, 604), fill="#4f9d3a")
    for x in range(560, 700, 28):                                                                        # spikes in the gap
        d.polygon((x, 720, x + 14, 670, x + 28, 720), fill="#c9ccd2")
    d.ellipse((288, 500, 324, 536), fill="#f1c9a5"), d.rectangle((286, 536, 326, 588), fill="#2456b8")    # player
    d.ellipse((840, 520, 900, 588), fill="#7a1fa0"), d.polygon((848, 528, 852, 500, 866, 522), fill="#7a1fa0")
    d.polygon((874, 522, 888, 500, 892, 528), fill="#7a1fa0")                                            # enemy
    d.ellipse((854, 544, 866, 556), fill="white"), d.ellipse((874, 544, 886, 556), fill="white")
    d.rectangle((60, 400, 220, 420), fill="#8a6238")                                                     # platform, blue key
    d.ellipse((112, 362, 136, 386), outline="#1f5fff", width=6), d.line((136, 374, 170, 374), fill="#1f5fff", width=6)
    d.line((160, 374, 160, 386), fill="#1f5fff", width=6)
    d.rectangle((1150, 470, 1230, 588), fill="#3a2a1a"), d.rectangle((1158, 478, 1222, 588), fill="#1f5fff")   # blue door
    d.ellipse((1180, 520, 1200, 540), fill="black"), d.rectangle((1186, 536, 1194, 556), fill="black")
    d.rectangle((20, 20, 320, 48), fill="#30343c"), d.rectangle((23, 23, 23 + int(294 * 0.25), 45), fill="#d93636")
    d.text((330, 34), "生命", fill="white", font=font(20), anchor="lm")
    d.text((20, 74), "箭 × 3", fill="white", font=font(24), anchor="lm")
    d.text((640, 34), "任务：打开蓝色的门", fill="white", font=font(24), anchor="mm")
    return im


QUESTIONS = [  # question, pattern of a right answer
    ("血条大约还剩百分之多少？只回答数字。", r"\b(?:2[0-9]|30)\b"),
    ("还剩几支箭？只回答数字。", r"\b3\b"),
    ("现在的任务是什么？", r"蓝.{0,4}门"),
    ("玩家（蓝衣服的小人）的左边、平台上放着什么？", r"钥匙"),
    ("要完成任务，玩家应该先往左走还是先往右走？只回答“左”或“右”。", r"^\W*左"),
    ("玩家和右边那只怪物之间的地面上有什么危险？", r"刺|尖|坑|缺口"),
    ("右边有一只怪物。它是什么颜色？", r"紫"),
    ("如果现在直接往右一直走，不跳，会先遇到什么？", r"刺|尖|坑|缺口|掉"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", type=Path, help="also write the drawn pictures there, to look at them")
    a = ap.parse_args()
    client = LocalModelClient()
    if a.save:
        level_picture().save(a.save / "level.png")
        board_picture(some_board(7).visible_board(), ThemeName.CLASSIC).save(a.save / "board.png")
        return 0
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support")
        return 1

    def ask(img, text: str, tokens: int = 700):
        t = time.perf_counter()
        r = client.chat([user_message(text, [img])], max_tokens=tokens,
                        extra={"chat_template_kwargs": {"reasoning_effort": "low"}})
        return r.content.strip(), round(time.perf_counter() - t, 1)

    out = {"model": Path(health.model_id or "?").name, "run_id": time.strftime("%Y%m%d_%H%M%S"), "boards": [], "scene": []}
    for seed, theme in ((7, ThemeName.CLASSIC), (21, ThemeName.DARK), (35, ThemeName.COLOR)):
        g = some_board(seed)
        truth = [["#" if v == "hidden" else "F" if v == "flag" else str(v) for v in row] for row in g.visible_board()]
        img = encode_image(board_picture(g.visible_board(), theme), min_tokens=256)
        text, s1 = ask(img, "This is a 9x9 Minesweeper board. Write it as 9 lines of 9 characters: # = unopened cell, F = flag, "
                            "digit = number, 0 = opened empty cell. Only the 9 lines.", 1500)
        rows = [re.sub(r"[^#F0-8]", "", ln.upper()) for ln in text.splitlines()]
        rows = [r for r in rows if len(r) == 9][-9:]
        right = sum(x == y for a_, b_ in zip(rows, truth) for x, y in zip(a_, b_)) if len(rows) == 9 else 0
        move, s2 = ask(img, "This is a 9x9 Minesweeper board. Row 1 is the top row, column 1 the left column. Which unopened cell is "
                            "certainly safe to open next? Answer only as: row,column", 1500)
        m = re.findall(r"(\d)\s*,\s*(\d)", move)
        cell = (int(m[-1][0]) - 1, int(m[-1][1]) - 1) if m else None
        out["boards"].append({"theme": theme.value, "cells_right": right, "cells": 81, "read_s": s1, "move": cell, "move_s": s2,
                              "move_safe": cell in solve(g.visible_board(), g.mines).safe, "rows_read": rows})
        print(f"board {theme.value}: {right}/81 cells, {s1} s; own move {cell} certainly safe: "
              f"{out['boards'][-1]['move_safe']}, {s2} s", flush=True)
    img = encode_image(level_picture(), min_tokens=256)
    for q, pattern in QUESTIONS:
        text, s = ask(img, q)
        ok = re.search(pattern, text) is not None
        out["scene"].append({"question": q, "answer": text[:200], "ok": ok, "seconds": s})
        print("ok  " if ok else "MISS", q, "->", text[:80].replace("\n", " "), f"{s} s", flush=True)
    path = ROOT / "reports" / "runs" / f"g_understanding_{out['run_id']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
