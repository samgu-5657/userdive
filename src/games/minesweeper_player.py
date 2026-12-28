"""Play Minesweeper from the picture alone: look, work out what is certain, click, look again.

The player knows nothing but pictures and where it clicked. It never clicks on a guess about what it SEES: a cell it
cannot read stops the game. When the board leaves no certain cell it takes the least dangerous one and says so.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from PIL import Image

from .minesweeper_solver import solve
from .minesweeper_vision import BoardLocation, find_board, read_board

MINES = {(9, 9): 10, (16, 16): 40}


@dataclass
class GameResult:
    outcome: str                         # won | lost | stopped
    why: str = ""
    clicks: int = 0
    guesses: int = 0
    lost_on_guess: bool = False          # a loss without this means something was seen, worked out or clicked wrongly
    risk_taken: float = 0.0              # of the last guess
    seconds: float = 0.0


class Player:
    def __init__(self, look: Callable[[], Image.Image | None], click: Callable[[int, int], str | None], *,
                 wait_s: float = 1.0, poll_s: float = 0.03, on_board: Callable[[list], None] = lambda board: None):
        """look() gives a picture of the game window, or None if it is not visible. click(x, y) takes a point in that
        picture and returns a problem, or None. on_board(board) hears what was read, before anything is done about it."""
        self.look, self.click = look, click
        self.wait_s, self.poll_s, self.on_board = wait_s, poll_s, on_board
        self.where: BoardLocation | None = None

    def _read(self) -> list | None:
        """The board as it looks now; None if it cannot be read completely (it may just be redrawing)."""
        image = self.look()
        if image is None:
            return None
        for _ in range(2):
            if self.where is None:
                self.where = find_board(image)
                if self.where is None:
                    return None
            w = self.where
            box = (w.x, w.y, w.x + w.width, w.y + w.height)
            if box[2] <= image.width and box[3] <= image.height:
                board = read_board(image.crop(box), w.rows, w.cols)
                if not any(v is None for row in board for v in row):
                    return board
            self.where = None            # the window may have moved or changed: look for the board once more
        return None

    def _read_until(self, good: Callable[[list], bool]) -> list | None:
        end, last = time.monotonic() + self.wait_s, None
        while True:
            board = self._read()
            if board is not None:
                last = board
                if good(board):
                    return board
            if time.monotonic() >= end:
                return last
            time.sleep(self.poll_s)

    def play(self) -> GameResult:
        t0, r = time.monotonic(), GameResult("stopped")

        def end(outcome: str, why: str = "") -> GameResult:
            r.outcome, r.why, r.seconds = outcome, why, round(time.monotonic() - t0, 2)
            return r
        board = self._read_until(lambda b: True)
        if board is None:
            return end("stopped", "没有看清棋盘")
        rows, cols = len(board), len(board[0])
        mines = MINES.get((rows, cols))
        if mines is None:
            return end("stopped", f"不认识 {rows}x{cols} 的棋盘")
        certain: list[tuple[int, int]] = []
        for _ in range(rows * cols):
            self.on_board(board)
            flat = [v for row in board for v in row]
            if "mine" in flat:
                return end("lost")
            if flat.count("hidden") + flat.count("flag") == mines:
                return end("won")
            certain = [c for c in certain if board[c[0]][c[1]] == "hidden"]
            guess, risk = False, 0.0
            if not certain:
                if "hidden" in flat and flat.count("hidden") + flat.count("flag") == rows * cols:
                    certain = [(rows // 2, cols // 2)]                 # the first click is always safe in this game
                else:
                    try:
                        s = solve(board, mines)
                    except ValueError:
                        return end("stopped", "读出来的数字互相矛盾，可能看错了")
                    certain = sorted(s.safe)
                    if not certain:
                        if s.best_guess is None:
                            return end("stopped", "没有可以点的格子")
                        guess, risk = True, s.probabilities[s.best_guess]
                        certain = [s.best_guess]
            row, col = certain.pop(0)
            w = self.where
            problem = self.click(w.x + col * w.cell_size + w.cell_size // 2, w.y + row * w.cell_size + w.cell_size // 2)
            if problem:
                return end("stopped", problem)
            r.clicks += 1
            if guess:
                r.guesses, r.risk_taken = r.guesses + 1, round(risk, 3)
            after = self._read_until(lambda b: b[row][col] != "hidden")
            if after is None:
                return end("stopped", "点击之后没有看清棋盘")
            if after[row][col] == "hidden":
                return end("stopped", "点了格子，但它没有变化")
            r.lost_on_guess = guess and any("mine" in x for x in after)
            board = after
        return end("stopped", "点击次数超过上限")
