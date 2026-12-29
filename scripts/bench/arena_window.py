"""One of the arena's small games in a real window, for the live test (scripts/live_daily.py) or to try it by hand.

    .venv\\Scripts\\python.exe scripts\\bench\\arena_window.py lights --seed 2 [--truth state.json]

It only reacts to mouse and keys inside its own window. With --truth it writes its true state for the judge.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "bench")]

from arena import GAMES, Game  # noqa: E402

TITLE = "LCA Arena"
KEYS = {"Up": "up", "Down": "down", "Left": "left", "Right": "right", "Return": "enter", "space": "space"}


def as_move(kind: str, *at, size=(640, 480)) -> list | None:
    """What was pressed in the window -> a move of the arena, or None."""
    if kind == "key":
        return ["key", KEYS[at[0]]] if at[0] in KEYS else None
    x, y = at
    return ["click", x * 1000 // size[0], y * 1000 // size[1]] if 0 <= x < size[0] and 0 <= y < size[1] else None


def write_truth(path: Path, game: Game) -> None:
    """Replaced in one go, so that a reader never finds half of it."""
    new = path.with_suffix(".new")
    new.write_text(json.dumps({"good": game.good(), "over": game.over, "made": game.made}), encoding="utf-8")
    try:
        os.replace(new, path)
    except PermissionError:                  # being read at this moment; the next move writes it again
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("game", choices=GAMES)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--truth", type=Path)
    a = ap.parse_args()
    from PIL import ImageTk

    from practice.minesweeper.app import enable_dpi_awareness
    enable_dpi_awareness()
    game, root = GAMES[a.game](a.seed), tk.Tk()
    root.title(f"{TITLE} - {a.game}")
    root.resizable(False, False)
    board = tk.Label(root, borderwidth=0)
    board.pack()

    def show() -> None:
        board.image = ImageTk.PhotoImage(game.look())
        board.configure(image=board.image)
        if a.truth:
            write_truth(a.truth, game)

    def pressed(move: list | None) -> None:
        if move:
            game.do(move)
            show()
    board.bind("<Button-1>", lambda e: pressed(as_move("click", e.x, e.y, size=(game.W, game.H))))
    root.bind("<Key>", lambda e: pressed(as_move("key", e.keysym)))
    show()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
