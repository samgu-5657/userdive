"""Unit tests for src/games/minesweeper_vision.py using synthetic Pillow boards."""
from __future__ import annotations

import random
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pytest

from games.minesweeper_vision import BoardLocation, find_board, read_board
from games.minesweeper_solver import solve
from practice.minesweeper.core import CELL_SIZE_PX, THEMES, CellSize, Difficulty, MinesweeperGame, ThemeName


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("msyhbd.ttc", size)
    except OSError:
        return ImageFont.load_default(size)          # without a size it is 10 px: too thin to read


def _draw_board_image(
    board: list[list[int | str]],
    theme: ThemeName,
    cell_size: int,
    exploded_cell: tuple[int, int] | None = None,
) -> Image.Image:
    """Render a board using the same geometry as practice/minesweeper/app.py."""
    p = THEMES[theme]
    rows = len(board)
    cols = len(board[0])
    s = cell_size
    img = Image.new("RGB", (cols * s, rows * s), p.revealed_bg)
    draw = ImageDraw.Draw(img)
    font = _load_font(max(10, int(s * 0.52)))
    stroke = 0 if "YaHei" in font.getname()[0] else 1          # Pillow's own font is thin, the game's is bold
    b = 2

    for r in range(rows):
        for c in range(cols):
            x0, y0 = c * s, r * s
            x1, y1 = x0 + s, y0 + s
            val = board[r][c]
            if val in ("hidden", "flag"):
                # Match app.py _draw_hidden_cell bevel polygons.
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=p.hidden_bg)
                draw.polygon([(x0, y0), (x1 - 1, y0), (x1 - 1 - b, y0 + b), (x0 + b, y0 + b)], fill=p.hidden_hi)
                draw.polygon([(x0, y0), (x0 + b, y0 + b), (x0 + b, y1 - 1 - b), (x0, y1 - 1)], fill=p.hidden_hi)
                draw.polygon([(x0, y1 - 1), (x1 - 1, y1 - 1), (x1 - 1 - b, y1 - 1 - b), (x0 + b, y1 - 1 - b)], fill=p.hidden_lo)
                draw.polygon([(x1 - 1, y0), (x1 - 1, y1 - 1), (x1 - 1 - b, y1 - 1 - b), (x1 - 1 - b, y0 + b)], fill=p.hidden_lo)
                if val == "flag":
                    # Match app.py _draw_flag geometry.
                    cx = x0 + s * 0.5
                    draw.line((cx, y0 + s * 0.22, cx, y0 + s * 0.78), fill=p.flag_pole, width=max(1, s // 14))
                    draw.polygon(
                        [
                            (cx, y0 + s * 0.2),
                            (cx - s * 0.28, y0 + s * 0.36),
                            (cx, y0 + s * 0.52),
                        ],
                        fill=p.flag_color,
                    )
                    draw.line(
                        (cx - s * 0.22, y0 + s * 0.78, cx + s * 0.22, y0 + s * 0.78),
                        fill=p.flag_pole,
                        width=max(2, s // 12),
                    )
            elif val == "mine":
                bg = p.exploded_bg if exploded_cell == (r, c) else p.mine_bg
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=bg, outline=p.grid_line)
                cx, cy = x0 + s / 2, y0 + s / 2
                rad = s * 0.24
                w_line = max(1, s // 14)
                draw.line((cx - rad * 1.4, cy, cx + rad * 1.4, cy), fill=p.mine_color, width=w_line)
                draw.line((cx, cy - rad * 1.4, cx, cy + rad * 1.4), fill=p.mine_color, width=w_line)
                draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=p.mine_color)
            else:
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=p.revealed_bg, outline=p.grid_line)
                if isinstance(val, int) and val > 0:
                    draw.text(
                        (x0 + s / 2, y0 + s / 2),
                        str(val),
                        fill=p.number_colors[val],
                        font=font, stroke_width=stroke,
                        anchor="mm",
                    )
    return img


def _random_board(rows: int, cols: int, rng: random.Random, *, include_mines: bool = False) -> list[list[int | str]]:
    """Build a random visible board containing 0-8, hidden, flag (and optionally mine)."""
    board: list[list[int | str]] = []
    for _ in range(rows):
        row: list[int | str] = []
        for _ in range(cols):
            p = rng.random()
            if p < 0.35:
                row.append("hidden")
            elif p < 0.45:
                row.append("flag")
            elif p < 0.62:
                row.append(0)
            elif include_mines and p > 0.94:
                row.append("mine")
            else:
                row.append(rng.randint(1, 8))
        board.append(row)
    return board


def _add_noise(img: Image.Image, rng: random.Random, sigma: float = 4.0) -> Image.Image:
    np_rng = np.random.default_rng(rng.randint(0, 10_000_000))
    arr = np.asarray(img, dtype=np.float32)
    noise = np_rng.normal(0.0, sigma, size=arr.shape)
    noisy = np.clip(np.rint(arr + noise), 0, 255).astype(np.uint8)
    return Image.fromarray(noisy, mode="RGB")


def _shift_image(img: Image.Image, dx: int, dy: int, fill_color: str) -> Image.Image:
    out = Image.new("RGB", img.size, fill_color)
    out.paste(img, (dx, dy))
    return out


@pytest.mark.parametrize("theme", list(ThemeName))
@pytest.mark.parametrize("cell_size_enum", list(CellSize))
def test_read_board_20_random_boards_per_theme_and_size(
    theme: ThemeName, cell_size_enum: CellSize
) -> None:
    s = CELL_SIZE_PX[cell_size_enum]
    rng = random.Random(f"{theme.value}-{s}")
    for i in range(20):
        rows, cols = (9, 9) if i < 12 else (16, 16)
        board = _random_board(rows, cols, rng, include_mines=(i % 4 == 0))
        exploded = None
        if i % 4 == 0:
            mines = [(r, c) for r in range(rows) for c in range(cols) if board[r][c] == "mine"]
            if mines:
                exploded = mines[0]
        img = _draw_board_image(board, theme, s, exploded_cell=exploded)
        got = read_board(img, rows, cols)
        assert got == board, f"Mismatch for theme={theme.value}, size={s}, idx={i}"


@pytest.mark.parametrize("theme", list(ThemeName))
def test_read_board_tolerates_noise_and_1px_shift(theme: ThemeName) -> None:
    rng = random.Random(f"robust-{theme.value}")
    s = CELL_SIZE_PX[CellSize.MEDIUM]
    board = _random_board(9, 9, rng, include_mines=False)
    img = _draw_board_image(board, theme, s)

    noisy = _add_noise(img, rng, sigma=3.5)
    assert read_board(noisy, 9, 9) == board

    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1)):
        shifted = _shift_image(img, dx, dy, THEMES[theme].bg)
        assert read_board(shifted, 9, 9) == board, f"Failed shift ({dx}, {dy}) for {theme.value}"


def test_read_board_feeds_solver_directly() -> None:
    game = MinesweeperGame.from_difficulty(Difficulty.BEGINNER, seed=42)
    game.reveal(4, 4)
    truth_board = game.visible_board()
    img = _draw_board_image(truth_board, ThemeName.CLASSIC, CELL_SIZE_PX[CellSize.MEDIUM])
    parsed = read_board(img, game.rows, game.cols)
    assert parsed == truth_board
    res = solve(parsed, game.mines)
    assert res.safe or res.best_guess is not None


def test_read_board_intermediate_speed_under_50ms() -> None:
    rng = random.Random(123)
    board = _random_board(16, 16, rng, include_mines=False)
    img = _draw_board_image(board, ThemeName.COLOR, CELL_SIZE_PX[CellSize.LARGE])
    # Warm-up once then measure.
    _ = read_board(img, 16, 16)
    elapsed_ms = float("inf")
    for _ in range(5):                    # the best of five: other work on the machine is not what is measured
        t0 = time.perf_counter()
        parsed = read_board(img, 16, 16)
        elapsed_ms = min(elapsed_ms, (time.perf_counter() - t0) * 1000.0)
        assert parsed == board
    assert elapsed_ms < 50.0, f"Intermediate board read took {elapsed_ms:.2f} ms (> 50 ms)"


def test_unrelated_images_return_none() -> None:
    # Solid color
    solid = Image.new("RGB", (288, 288), (20, 180, 90))
    assert find_board(solid) is None
    assert all(cell is None for row in read_board(solid, 9, 9) for cell in row)

    # Random noise
    np_rng = np.random.default_rng(7)
    noise = Image.fromarray(np_rng.integers(0, 256, size=(320, 320, 3), dtype=np.uint8), mode="RGB")
    assert find_board(noise) is None
    assert all(cell is None for row in read_board(noise, 9, 9) for cell in row)


@pytest.mark.parametrize("theme", list(ThemeName))
@pytest.mark.parametrize("cell_size_enum", list(CellSize))
def test_find_board_in_window_screenshot(theme: ThemeName, cell_size_enum: CellSize) -> None:
    s = CELL_SIZE_PX[cell_size_enum]
    rng = random.Random(f"find-{theme.value}-{s}")
    rows, cols = 9, 9
    board = _random_board(rows, cols, rng, include_mines=False)
    board_img = _draw_board_image(board, theme, s)

    pad_x, pad_top, pad_bot = 16, 72, 16
    win = Image.new("RGB", (board_img.width + pad_x * 2, board_img.height + pad_top + pad_bot), THEMES[theme].bg)
    win.paste(board_img, (pad_x, pad_top))

    loc = find_board(win)
    assert isinstance(loc, BoardLocation)
    assert loc.rect == (pad_x, pad_top, board_img.width, board_img.height)
    assert (loc.rows, loc.cols) == (rows, cols)
    assert loc.cell_size == s
    assert loc.theme == theme.value
