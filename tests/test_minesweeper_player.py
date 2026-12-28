"""The player on drawn windows: it gets pictures, the real rules decide. No screen, no mouse."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from games.minesweeper_player import Player

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from practice.minesweeper.core import CELL_SIZE_PX, THEMES, CellSize, Difficulty, GameStatus, MinesweeperGame, ThemeName  # noqa: E402

LEFT, TOP = 17, 83


def font(size):
    try:
        return ImageFont.truetype("msyhbd.ttc", size)
    except OSError:
        return ImageFont.load_default(size)


class Window:
    """Draws the game the way its real window does and takes clicks. Tk's rectangles include their last pixel, so the
    right and lower grid line of a cell lies on the first pixel of the next one: checked against the real window."""

    def __init__(self, seed, theme=ThemeName.CLASSIC, size=CellSize.MEDIUM, difficulty=Difficulty.BEGINNER):
        self.g, self.p, self.s = MinesweeperGame.from_difficulty(difficulty, seed=seed), THEMES[theme], CELL_SIZE_PX[size]
        self.clicked, self.deaf, self.smudge, self.offset = [], False, None, (LEFT, TOP)

    def look(self):
        p, s, (x0, y0) = self.p, self.s, self.offset
        im = Image.new("RGB", (self.g.cols * s + 60, self.g.rows * s + 130), p.bg)
        d = ImageDraw.Draw(im)
        for r, row in enumerate(self.g.visible_board()):
            for c, v in enumerate(row):
                x, y = x0 + c * s, y0 + r * s
                box = (x, y, x + s - 1, y + s - 1)
                if v == "hidden":
                    d.rectangle(box, fill=p.hidden_bg)
                    d.rectangle((x, y, x + s - 1, y + 1), fill=p.hidden_hi), d.rectangle((x, y, x + 1, y + s - 1), fill=p.hidden_hi)
                    d.rectangle((x, y + s - 2, x + s - 1, y + s - 1), fill=p.hidden_lo)
                    d.rectangle((x + s - 2, y, x + s - 1, y + s - 1), fill=p.hidden_lo)
                elif v == "mine":
                    d.rectangle(box, fill=p.exploded_bg if self.g.exploded_cell == (r, c) else p.mine_bg, outline=p.grid_line)
                    q = s * 0.24
                    d.ellipse((x + s / 2 - q, y + s / 2 - q, x + s / 2 + q, y + s / 2 + q), fill=p.mine_color)
                else:
                    d.rectangle((x, y, x + s, y + s), fill=p.revealed_bg, outline=p.grid_line)
                    if v:
                        d.text((x + s / 2, y + s / 2), str(v), fill=p.number_colors[v], font=font(max(10, s // 2)), anchor="mm")
        if self.smudge:
            r, c = self.smudge
            d.rectangle((x0 + c * s, y0 + r * s, x0 + c * s + s - 1, y0 + r * s + s - 1), fill="#ff00ff")
        return im

    def click(self, x, y):
        cell = (y - self.offset[1]) // self.s, (x - self.offset[0]) // self.s
        self.clicked.append(cell)
        if not self.deaf:
            self.g.reveal(*cell)


def play(w, **kw):
    kw.setdefault("wait_s", 0.05)
    return Player(w.look, w.click, **kw).play()


@pytest.mark.parametrize("theme", list(ThemeName))
def test_whole_games_from_pictures(theme):
    won = 0
    for seed in range(5):
        w = Window(seed, theme, list(CellSize)[seed % 3])
        r = play(w)
        assert r.outcome == {GameStatus.WON: "won", GameStatus.LOST: "lost"}[w.g.status], (seed, r)
        assert r.outcome == "won" or r.lost_on_guess, (seed, r)                      # never lost by seeing wrongly
        won += r.outcome == "won"
    assert won >= 3


def test_a_large_board():
    w = Window(3, difficulty=Difficulty.INTERMEDIATE)
    r = play(w)
    assert r.outcome == "won" or r.lost_on_guess


def test_an_unreadable_cell_stops_the_game_without_a_click():
    w = Window(1)
    w.smudge = (2, 2)
    r = play(w)
    assert r.outcome == "stopped" and w.clicked == []


def test_a_click_without_effect_is_noticed_and_not_repeated():
    w = Window(1)
    w.deaf = True
    r = play(w)
    assert r.outcome == "stopped" and "没有变化" in r.why and len(w.clicked) == 1


def test_a_moved_window_is_found_again():
    w = Window(5)
    look = w.look

    def moving():
        if len(w.clicked) == 2:
            w.offset = (LEFT + 9, TOP + 14)
        return look()
    w.look = moving
    r = play(w)
    assert r.outcome == "won" or r.lost_on_guess


def test_a_refused_click_or_a_covered_window_ends_the_game():
    w = Window(1)
    assert Player(w.look, lambda x, y: "你接管了", wait_s=0.05).play().why == "你接管了"
    assert Player(lambda: None, w.click, wait_s=0.05).play().outcome == "stopped" and w.clicked == []


def test_an_aligned_picture_is_not_shifted():
    """Hidden cells were once read as empty because an aligned board was moved by one pixel."""
    from games.minesweeper_vision import read_board
    for theme in ThemeName:
        w = Window(0, theme, CellSize.SMALL)
        w.g.reveal(4, 4)
        for d in (-1, 0, 1):
            box = (LEFT + d, TOP + d, LEFT + d + 9 * w.s, TOP + d + 9 * w.s)
            assert read_board(w.look().crop(box), 9, 9) == w.g.visible_board()
