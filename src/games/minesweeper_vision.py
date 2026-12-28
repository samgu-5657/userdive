"""Pure Pillow + numpy vision parser for LCA Minesweeper boards.

This module never reads the screen, never runs any ML model, and never imports
``practice``. Theme palettes matching ``practice/minesweeper/core.py`` are defined
locally below. Unrecognized images or cells return ``None`` instead of guessing.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any

import numpy as np
from PIL import Image

CellValue = int | str | None
Board = list[list[CellValue]]

SUPPORTED_CELL_SIZES: tuple[int, ...] = (24, 32, 44)
SUPPORTED_DIMS: tuple[tuple[int, int], ...] = ((9, 9), (16, 16))


def _hex_to_rgb(value: str) -> np.ndarray:
    v = value.lstrip("#")
    return np.array([int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)], dtype=np.float32)


@dataclass(frozen=True)
class _ThemeColors:
    name: str
    bg: np.ndarray
    hidden_bg: np.ndarray
    hidden_hi: np.ndarray
    hidden_lo: np.ndarray
    revealed_bg: np.ndarray
    grid_line: np.ndarray
    flag_color: np.ndarray
    flag_pole: np.ndarray
    mine_color: np.ndarray
    mine_bg: np.ndarray
    exploded_bg: np.ndarray
    number_colors: dict[int, np.ndarray]


@dataclass(frozen=True)
class BoardLocation:
    """Detected board rectangle and grid dimensions inside a window screenshot."""

    x: int
    y: int
    width: int
    height: int
    rows: int
    cols: int
    cell_size: int
    theme: str

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.width, self.height)


# Copied from practice/minesweeper/core.py THEMES (no import from practice).
_THEMES: tuple[_ThemeColors, ...] = (
    _ThemeColors(
        name="classic",
        bg=_hex_to_rgb("#c0c0c0"),
        hidden_bg=_hex_to_rgb("#c6c6c6"),
        hidden_hi=_hex_to_rgb("#ffffff"),
        hidden_lo=_hex_to_rgb("#7b7b7b"),
        revealed_bg=_hex_to_rgb("#d8d8d8"),
        grid_line=_hex_to_rgb("#8c8c8c"),
        flag_color=_hex_to_rgb("#d92121"),
        flag_pole=_hex_to_rgb("#111111"),
        mine_color=_hex_to_rgb("#111111"),
        mine_bg=_hex_to_rgb("#d8d8d8"),
        exploded_bg=_hex_to_rgb("#ef4444"),
        number_colors={
            1: _hex_to_rgb("#0000ff"),
            2: _hex_to_rgb("#008000"),
            3: _hex_to_rgb("#ff0000"),
            4: _hex_to_rgb("#000080"),
            5: _hex_to_rgb("#800000"),
            6: _hex_to_rgb("#008080"),
            7: _hex_to_rgb("#000000"),
            8: _hex_to_rgb("#666666"),
        },
    ),
    _ThemeColors(
        name="dark",
        bg=_hex_to_rgb("#111827"),
        hidden_bg=_hex_to_rgb("#334155"),
        hidden_hi=_hex_to_rgb("#475569"),
        hidden_lo=_hex_to_rgb("#0f172a"),
        revealed_bg=_hex_to_rgb("#1e293b"),
        grid_line=_hex_to_rgb("#0f172a"),
        flag_color=_hex_to_rgb("#fb7185"),
        flag_pole=_hex_to_rgb("#e2e8f0"),
        mine_color=_hex_to_rgb("#f8fafc"),
        mine_bg=_hex_to_rgb("#334155"),
        exploded_bg=_hex_to_rgb("#b91c1c"),
        number_colors={
            1: _hex_to_rgb("#60a5fa"),
            2: _hex_to_rgb("#4ade80"),
            3: _hex_to_rgb("#f87171"),
            4: _hex_to_rgb("#a78bfa"),
            5: _hex_to_rgb("#fb923c"),
            6: _hex_to_rgb("#2dd4bf"),
            7: _hex_to_rgb("#e2e8f0"),
            8: _hex_to_rgb("#94a3b8"),
        },
    ),
    _ThemeColors(
        name="color",
        bg=_hex_to_rgb("#f8fafc"),
        hidden_bg=_hex_to_rgb("#cbd5e1"),
        hidden_hi=_hex_to_rgb("#f8fafc"),
        hidden_lo=_hex_to_rgb("#64748b"),
        revealed_bg=_hex_to_rgb("#ffffff"),
        grid_line=_hex_to_rgb("#94a3b8"),
        flag_color=_hex_to_rgb("#e11d48"),
        flag_pole=_hex_to_rgb("#1e293b"),
        mine_color=_hex_to_rgb("#0f172a"),
        mine_bg=_hex_to_rgb("#fee2e2"),
        exploded_bg=_hex_to_rgb("#ef4444"),
        number_colors={
            1: _hex_to_rgb("#2563eb"),
            2: _hex_to_rgb("#16a34a"),
            3: _hex_to_rgb("#dc2626"),
            4: _hex_to_rgb("#7c3aed"),
            5: _hex_to_rgb("#ea580c"),
            6: _hex_to_rgb("#0891b2"),
            7: _hex_to_rgb("#be185d"),
            8: _hex_to_rgb("#475569"),
        },
    ),
)

_THEME_BY_NAME = {t.name: t for t in _THEMES}


def _rgb_dist_sq(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Squared Euclidean RGB distance (avoids expensive sqrt)."""
    diff = a - b
    return np.einsum("...i,...i->...", diff, diff)


def _mean_colour(patch: np.ndarray) -> np.ndarray:
    """Mean colour of a small patch; much less overhead than ndarray.mean, which counts with 256 cells to read."""
    return np.add.reduce(patch, axis=(0, 1)) / np.float32(patch.shape[0] * patch.shape[1])


def _rgb_dist(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Euclidean RGB distance."""
    return np.sqrt(_rgb_dist_sq(a, b))


def _between(values: np.ndarray, share: float) -> float:
    """np.percentile for one row of numbers, without its overhead."""
    at = share * (len(values) - 1)
    low = int(at)
    ordered = np.partition(values, (low, min(low + 1, len(values) - 1)))
    a, b = float(ordered[low]), float(ordered[min(low + 1, len(values) - 1)])
    return a + (b - a) * (at - low)


def _column_medians(values: np.ndarray) -> np.ndarray:
    n = len(values)
    ordered = np.partition(values, (n // 2 - 1, n // 2) if n > 1 else 0, axis=0)
    return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2


def _dist_scalar(a: np.ndarray, b: np.ndarray) -> float:
    diff = a - b
    return float(math.sqrt(float(diff[0] * diff[0] + diff[1] * diff[1] + diff[2] * diff[2])))


def _detect_theme(arr: np.ndarray, rows: int, cols: int) -> _ThemeColors | None:
    """Pick the best matching theme by sampling cell interiors."""
    h, w, _ = arr.shape
    ch = h / float(rows)
    cw = w / float(cols)
    if ch < 12 or cw < 12:
        return None

    # Vectorized sampling of 4 safe interior corner points per cell.
    y_off = max(3, int(ch * 0.22))
    x_off = max(3, int(cw * 0.22))
    r_idx = np.arange(rows, dtype=np.float32)
    c_idx = np.arange(cols, dtype=np.float32)
    y1s = np.clip(np.rint(r_idx * ch).astype(np.int32) + y_off, 0, h - 1)
    y2s = np.clip(np.rint((r_idx + 1) * ch).astype(np.int32) - y_off - 1, 0, h - 1)
    x1s = np.clip(np.rint(c_idx * cw).astype(np.int32) + x_off, 0, w - 1)
    x2s = np.clip(np.rint((c_idx + 1) * cw).astype(np.int32) - x_off - 1, 0, w - 1)
    ys = np.concatenate([y1s, y2s])
    xs = np.concatenate([x1s, x2s])
    samples = arr[np.ix_(ys, xs)].reshape(-1, 3)

    best_theme: _ThemeColors | None = None
    best_score = math.inf
    thresh_sq = 28.0 * 28.0
    for theme in _THEMES:
        d_min_sq = np.minimum(
            np.minimum(_rgb_dist_sq(samples, theme.hidden_bg), _rgb_dist_sq(samples, theme.revealed_bg)),
            np.minimum(_rgb_dist_sq(samples, theme.mine_bg), _rgb_dist_sq(samples, theme.exploded_bg)),
        )
        if float(np.mean(d_min_sq <= thresh_sq)) < 0.80:
            continue
        score = float(np.mean(np.sqrt(d_min_sq)))
        if score < best_score:
            best_score = score
            best_theme = theme

    if best_theme is None or best_score > 20.0:
        return None
    return best_theme


def _estimate_shift(arr: np.ndarray, rows: int, cols: int, theme: _ThemeColors) -> tuple[int, int]:
    """Small global offset (dx, dy) in {-2..2} at which every cell's border lines lie where they belong.

    The first line of a cell is a highlight or a grid line. The last one is a shadow or, in an open cell, plain
    background: Tk draws the closing grid line on the first pixel of the next cell. Judging by colour instead of by
    edge strength matters: an aligned picture must never be shifted, or hidden cells read as empty.
    """
    h, w, _ = arr.shape
    firsts = (theme.hidden_hi, theme.grid_line)
    lasts = (theme.hidden_lo, theme.grid_line, theme.revealed_bg, theme.mine_bg, theme.exploded_bg)

    def misfit(lines: np.ndarray, shades: tuple[np.ndarray, ...]) -> float:
        return float(np.mean(np.minimum.reduce([_rgb_dist_sq(lines, c) for c in shades])))

    def best(size: int, count: int, take) -> int:
        step, found = size / float(count), (math.inf, 0)
        for d in (0, -1, 1, -2, 2):
            first = np.rint(np.arange(count) * step).astype(np.int32) + d
            last = np.rint((np.arange(count) + 1) * step).astype(np.int32) - 1 + d
            first, last = first[(first >= 0) & (first < size)], last[(last >= 0) & (last < size)]
            score = misfit(take(first), firsts)
            if score >= found[0] * 0.98:                   # the other half can only make it worse
                continue
            score += misfit(take(last), lasts)
            if score < found[0] * 0.98:                    # clearly better, so 0 wins a tie
                found = (score, d)
        return found[1]

    return best(w, cols, lambda i: arr[:, i]), best(h, rows, lambda i: arr[i])


def _cell_crop(arr: np.ndarray, r: int, c: int, ch: float, cw: float, dx: int, dy: int) -> np.ndarray:
    h, w, _ = arr.shape
    y0 = max(0, min(h - 1, int(round(r * ch)) + dy))
    y1 = max(y0 + 1, min(h, int(round((r + 1) * ch)) + dy))
    x0 = max(0, min(w - 1, int(round(c * cw)) + dx))
    x1 = max(x0 + 1, min(w, int(round((c + 1) * cw)) + dx))
    return arr[y0:y1, x0:x1]


def _classify_cell(cell: np.ndarray, theme: _ThemeColors, rim: tuple[np.ndarray, ...] | None = None) -> CellValue:
    """Classify one cropped cell array using theme colors and geometric features.

    rim: background and the four border colours, if _plain_cells has measured them already.
    """
    sh, sw, _ = cell.shape
    if sh < 12 or sw < 12:
        return None

    margin = max(3, min(sh, sw) // 7)
    inner = cell[margin : sh - margin, margin : sw - margin]
    if inner.size == 0:
        return None

    if rim is None:
        # Fast corner-sample background estimation (4 single corner patches, mean of 2x2).
        c_off = max(2, min(sh, sw) // 8)
        c_sz = 2
        p0 = _mean_colour(cell[c_off : c_off + c_sz, c_off : c_off + c_sz])
        p1 = _mean_colour(cell[c_off : c_off + c_sz, sw - c_off - c_sz : sw - c_off])
        p2 = _mean_colour(cell[sh - c_off - c_sz : sh - c_off, c_off : c_off + c_sz])
        p3 = _mean_colour(cell[sh - c_off - c_sz : sh - c_off, sw - c_off - c_sz : sw - c_off])
        ordered = np.sort(np.array((p0, p1, p2, p3)), axis=0)
        bg_med = (ordered[1] + ordered[2]) / 2                                     # the median of four
    else:
        bg_med = rim[0]

    # Fast exploded mine check using bg_med before scanning full inner area.
    if _dist_scalar(bg_med, theme.exploded_bg) < 35.0:
        if float(np.mean(_rgb_dist_sq(inner, theme.exploded_bg) <= 32.0 * 32.0)) > 0.40:
            return "mine"

    d_bg_hidden = _dist_scalar(bg_med, theme.hidden_bg)
    d_bg_rev = _dist_scalar(bg_med, theme.revealed_bg)
    d_bg_mine = _dist_scalar(bg_med, theme.mine_bg)

    if min(d_bg_hidden, d_bg_rev, d_bg_mine) > 30.0:
        # Rare fallback: exploded mine with edge pixels in corners.
        if float(np.mean(_rgb_dist_sq(inner, theme.exploded_bg) <= 32.0 * 32.0)) > 0.40:
            return "mine"
        return None

    # Check bevel signature (top/left = hidden_hi, bottom/right = hidden_lo).
    pad = max(3, min(sh, sw) // 6)
    if rim is None:
        top_med = _mean_colour(cell[0:2, pad : sw - pad])
        left_med = _mean_colour(cell[pad : sh - pad, 0:2])
        bot_med = _mean_colour(cell[sh - 2 : sh, pad : sw - pad])
        right_med = _mean_colour(cell[pad : sh - pad, sw - 2 : sw])
    else:
        _, top_med, left_med, bot_med, right_med = rim

    hi_err = 0.5 * (_dist_scalar(top_med, theme.hidden_hi) + _dist_scalar(left_med, theme.hidden_hi))
    lo_err = 0.5 * (_dist_scalar(bot_med, theme.hidden_lo) + _dist_scalar(right_med, theme.hidden_lo))

    tl_lum = float(top_med[0] + top_med[1] + top_med[2] + left_med[0] + left_med[1] + left_med[2]) / 6.0
    br_lum = float(bot_med[0] + bot_med[1] + bot_med[2] + right_med[0] + right_med[1] + right_med[2]) / 6.0
    has_bevel = hi_err < 35.0 and lo_err < 35.0 and (tl_lum - br_lum) > 15.0
    one_side_hi = min(_dist_scalar(top_med, theme.hidden_hi), _dist_scalar(left_med, theme.hidden_hi)) < 25.0
    one_side_lo = min(_dist_scalar(bot_med, theme.hidden_lo), _dist_scalar(right_med, theme.hidden_lo)) < 25.0
    bg_is_hidden = d_bg_hidden + 4.0 < d_bg_rev

    is_hidden_like = has_bevel or (bg_is_hidden and (one_side_hi or one_side_lo))

    if is_hidden_like and not (d_bg_mine < 16.0 and d_bg_mine + 10.0 < d_bg_hidden):
        # Single vectorized diff vs hidden_bg covers both plain hidden and flag checks.
        d_inner_hidden_sq = _rgb_dist_sq(inner, theme.hidden_bg)
        non_bg_mask = d_inner_hidden_sq > 28.0 * 28.0
        non_bg_count = int(np.sum(non_bg_mask))
        inner_area = inner.shape[0] * inner.shape[1]
        if non_bg_count <= int(inner_area * 0.10):
            return "hidden"

        non_bg_pixels = inner[non_bg_mask]
        flag_pixels = int(np.sum(_rgb_dist_sq(non_bg_pixels, theme.flag_color) <= 48.0 * 48.0))
        min_flag_px = max(6, int(inner_area * 0.03))
        if flag_pixels >= min_flag_px and non_bg_count < int(inner_area * 0.55):
            return "flag"
        return None

    # Now handle revealed cells: empty (0), digit (1..8), or unexploded mine.
    if d_bg_rev > 28.0 and d_bg_mine > 28.0:
        return None

    ref_bg = theme.mine_bg if d_bg_mine + 12.0 < d_bg_rev else theme.revealed_bg
    d_fg_sq = _rgb_dist_sq(inner, ref_bg)
    fg_mask = d_fg_sq > 32.0 * 32.0
    fg_count = int(np.sum(fg_mask))
    inner_area = inner.shape[0] * inner.shape[1]

    # Empty revealed cell (0) fast path.
    if fg_count <= max(2, int(inner_area * 0.012)):
        if d_bg_rev <= 28.0 and fg_count <= int(inner_area * 0.06):
            return 0
        return None

    # Unexploded mine detection: filled circular disk centered on the cell + matching mine_color.
    if fg_count >= max(10, int(inner_area * 0.08)):
        fg_pixels_check = inner[fg_mask]
        if float(np.mean(_rgb_dist_sq(fg_pixels_check, theme.mine_color) <= 45.0 * 45.0)) > 0.65:
            ih, iw = inner.shape[:2]
            yy, xx = np.ogrid[:ih, :iw]
            cy = (ih - 1) * 0.5
            cx = (iw - 1) * 0.5
            disk_r = min(sh, sw) * 0.16
            disk_mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= disk_r ** 2
            disk_fill = float(np.mean(fg_mask[disk_mask])) if np.any(disk_mask) else 0.0
            if disk_fill >= 0.85:
                return "mine"

    if theme.name == "color" and d_bg_mine < 16.0 and d_bg_mine + 20.0 < d_bg_rev:
        if fg_count >= max(10, int(inner_area * 0.08)):
            return "mine"

    if d_bg_rev > 28.0 or fg_count > int(inner_area * 0.62):
        return None

    # Digit matching using core foreground pixels (strongest contrast vs revealed_bg).
    fg_pixels = inner[fg_mask]
    fg_dists_sq = d_fg_sq[fg_mask]
    thresh_sq = _between(fg_dists_sq, 0.65)
    core_pixels = fg_pixels[fg_dists_sq >= thresh_sq]
    if core_pixels.shape[0] < 3:
        core_pixels = fg_pixels

    digits = tuple(theme.number_colors)
    colors = np.array([theme.number_colors[d] for d in digits])
    scores = _column_medians(_rgb_dist_sq(core_pixels[:, None, :], colors))            # all digits at once
    best = int(np.argmin(scores))
    if not scores[best] <= 48.0 * 48.0:
        return None
    return digits[best]


def _plain_cells(arr: np.ndarray, rows: int, cols: int, dx: int, dy: int, theme: _ThemeColors) -> tuple[dict, dict]:
    """The cells that are plainly hidden or plainly empty, all judged at once by the rules of _classify_cell.

    Most of a board is such cells. Whatever is not plain in every respect is left out, and is then looked at one by
    one: so this only saves time and decides nothing differently. Second result: the rim colours of the other cells.
    """
    h, w, _ = arr.shape
    if h % rows or w % cols or h // rows != w // cols or h // rows < 12:
        return {}, {}
    size = h // rows
    r0, r1 = (1 if dy < 0 else 0), rows - (1 if dy > 0 else 0)                 # cells that a shift cuts off are left out
    c0, c1 = (1 if dx < 0 else 0), cols - (1 if dx > 0 else 0)
    part = arr[r0 * size + dy : r1 * size + dy, c0 * size + dx : c1 * size + dx]
    cells = part.reshape(r1 - r0, size, c1 - c0, size, 3).transpose(0, 2, 1, 3, 4)

    def far(patch: np.ndarray, color: np.ndarray, limit: float) -> np.ndarray:
        return (_rgb_dist_sq(patch, color) > limit * limit).sum(axis=(2, 3))
    margin, pad, off = max(3, size // 7), max(3, size // 6), max(2, size // 8)
    area = (size - 2 * margin) ** 2
    corners = np.stack([cells[:, :, y : y + 2, x : x + 2] for y in (off, size - off - 2) for x in (off, size - off - 2)], axis=2)
    first = [cells[:, :, 0:2, pad : size - pad], cells[:, :, pad : size - pad, 0:2]]
    last = [cells[:, :, size - 2 : size, pad : size - pad], cells[:, :, pad : size - pad, size - 2 : size]]
    if np.linalg.norm(theme.hidden_bg - theme.revealed_bg) <= 8.0 or np.linalg.norm(theme.hidden_hi - theme.hidden_lo) <= 90.0:
        return {}, {}
    ordered = np.sort(np.add.reduce(corners, axis=(3, 4)) / np.float32(4), axis=2)
    colours = [(ordered[:, :, 1] + ordered[:, :, 2]) / 2] + [np.add.reduce(e, axis=(2, 3)) / np.float32(e.shape[2] * e.shape[3])
                                                             for e in first + last]
    out: dict[tuple[int, int], CellValue] = {}

    def add(maybe: np.ndarray, bg: np.ndarray, limit: float, most: int, value: CellValue) -> None:
        """Of the cells whose rim says so, those whose inside shows nothing else."""
        rr, cc = np.nonzero(maybe)
        inside = cells[rr, cc, margin : size - margin, margin : size - margin]
        plain = (_rgb_dist_sq(inside, bg) > limit * limit).sum(axis=(1, 2)) <= most
        out.update({(int(r) + r0, int(c) + c0): value for r, c in zip(rr[plain], cc[plain])})
    edges = [(e, theme.hidden_hi) for e in first] + [(e, theme.hidden_lo) for e in last]
    bevel = np.logical_and.reduce([far(e, color, 12.0) == 0 for e, color in edges])
    add(bevel & ((_rgb_dist_sq(corners, theme.hidden_bg) > 9.0).sum(axis=(2, 3, 4)) == 0), theme.hidden_bg, 28.0, int(area * 0.10), "hidden")
    no_bevel = ~np.logical_or.reduce([far(e, color, 45.0) == 0 for e, color in edges])
    add(no_bevel & ((_rgb_dist_sq(corners, theme.revealed_bg) > 9.0).sum(axis=(2, 3, 4)) == 0), theme.revealed_bg, 32.0, 0, 0)
    rims = {(r + r0, c + c0): tuple(x[r, c] for x in colours) for r in range(r1 - r0) for c in range(c1 - c0) if (r + r0, c + c0) not in out}
    return out, rims


def read_board(image: Image.Image, rows: int, cols: int) -> Board:
    """Parse an exact Minesweeper board crop into a 2D list of cell states.

    Each cell is ``0..8``, ``"hidden"``, ``"flag"``, ``"mine"``, or ``None`` if
    unrecognized. When no cell is ``None`` or ``"mine"``, the return value can be
    passed directly to ``games.minesweeper_solver.solve``.
    """
    if rows < 1 or cols < 1:
        raise ValueError(f"rows and cols must be positive, got {rows}x{cols}")

    rgb = image.convert("RGB")
    arr = np.asarray(rgb, dtype=np.float32)
    h, w, _ = arr.shape
    ch = h / float(rows)
    cw = w / float(cols)

    theme = _detect_theme(arr, rows, cols)
    if theme is None:
        return [[None for _ in range(cols)] for _ in range(rows)]

    dx, dy = _estimate_shift(arr, rows, cols, theme)
    plain, rims = _plain_cells(arr, rows, cols, dx, dy, theme)
    board: Board = []
    for r in range(rows):
        row_out: list[CellValue] = []
        for c in range(cols):
            if (r, c) in plain:
                row_out.append(plain[r, c])
                continue
            row_out.append(_classify_cell(_cell_crop(arr, r, c, ch, cw, dx, dy), theme, rims.get((r, c))))
        board.append(row_out)
    return board


def _aligned(arr: np.ndarray, loc: BoardLocation) -> BoardLocation:
    """The same board with its last pixel of misplacement removed."""
    crop = arr[loc.y : loc.y + loc.height, loc.x : loc.x + loc.width]
    dx, dy = _estimate_shift(crop, loc.rows, loc.cols, _THEME_BY_NAME[loc.theme])
    x = min(max(0, loc.x + dx), arr.shape[1] - loc.width)
    y = min(max(0, loc.y + dy), arr.shape[0] - loc.height)
    return replace(loc, x=x, y=y)


def find_board(image: Image.Image) -> BoardLocation | None:
    """Locate the Minesweeper board rectangle, dimensions, and theme inside a screenshot.

    Uses periodic gradient edges including outer board boundaries (invariant to
    uniform window background color in all three themes) and validates candidates
    with ``_classify_cell``. Returns ``None`` if no valid board can be identified.
    """
    rgb = image.convert("RGB")
    arr = np.asarray(rgb, dtype=np.float32)
    h, w, _ = arr.shape
    min_side = min(SUPPORTED_CELL_SIZES) * 9
    if h < min_side or w < min_side:
        return None

    # Gradient magnitudes are 0 on uniform window background and high on cell borders.
    row_diff = np.mean(np.abs(arr[1:, :, :] - arr[:-1, :, :]), axis=2)  # (h-1, w)
    col_diff = np.mean(np.abs(arr[:, 1:, :] - arr[:, :-1, :]), axis=2)  # (h, w-1)
    row_energy = np.sum(row_diff > 15.0, axis=1)  # (h-1,)
    col_energy = np.sum(col_diff > 15.0, axis=0)  # (w-1,)

    # Compute the tight bounding box of strong horizontal and vertical edge lines
    # to eliminate 1-cell phase-shift ambiguity against flat window padding.
    strong_rows = np.where(row_energy >= min_side * 0.45)[0]
    strong_cols = np.where(col_energy >= min_side * 0.45)[0]
    if strong_rows.size < 2 or strong_cols.size < 2:
        return None

    best_loc: BoardLocation | None = None
    best_valid_ratio = 0.0

    # Check larger grids and cell sizes first so a 16x16 board is not matched as 9x9.
    for rows, cols in sorted(SUPPORTED_DIMS, reverse=True):
        for s in sorted(SUPPORTED_CELL_SIZES, reverse=True):
            bh = rows * s
            bw = cols * s
            if bh > h or bw > w:
                continue

            n_y = h - bh + 1
            n_x = w - bw + 1
            r_score = np.zeros(n_y, dtype=np.int32)
            # Include all interior horizontal boundaries (y + ri*s - 1) and outer bottom edge.
            for ri in range(1, rows):
                idx0 = ri * s - 1
                r_score += row_energy[idx0 : idx0 + n_y]
            # Include outer top edge when y > 0 (y - 1) and outer bottom edge when y + bh < h.
            y_idx = np.arange(n_y)
            top_pad = np.where(y_idx > 0, row_energy[np.maximum(0, y_idx - 1)], 0)
            bot_pad = np.where(y_idx + bh < h, row_energy[np.minimum(h - 2, y_idx + bh - 1)], 0)
            r_score += top_pad + bot_pad

            c_score = np.zeros(n_x, dtype=np.int32)
            for ci in range(1, cols):
                idx0 = ci * s - 1
                c_score += col_energy[idx0 : idx0 + n_x]
            x_idx = np.arange(n_x)
            left_pad = np.where(x_idx > 0, col_energy[np.maximum(0, x_idx - 1)], 0)
            right_pad = np.where(x_idx + bw < w, col_energy[np.minimum(w - 2, x_idx + bw - 1)], 0)
            c_score += left_pad + right_pad

            if int(np.max(r_score)) < int(bw * (rows - 1) * 0.30):
                continue
            if int(np.max(c_score)) < int(bh * (cols - 1) * 0.30):
                continue

            y_top_k = np.argsort(r_score)[-5:][::-1]
            x_top_k = np.argsort(c_score)[-5:][::-1]

            # Try exact periodic gradient peak FIRST before checking neighbor offsets.
            y_cands: list[int] = []
            for yc in [*(int(v) for v in y_top_k), int(strong_rows[0] + 1), int(strong_rows[0])]:
                if 0 <= yc <= h - bh and yc not in y_cands:
                    y_cands.append(yc)
            for yc in [int(y_top_k[0])]:
                for d in (-1, 1):
                    yy = yc + d
                    if 0 <= yy <= h - bh and yy not in y_cands:
                        y_cands.append(yy)

            x_cands: list[int] = []
            for xc in [*(int(v) for v in x_top_k), int(strong_cols[0] + 1), int(strong_cols[0])]:
                if 0 <= xc <= w - bw and xc not in x_cands:
                    x_cands.append(xc)
            for xc in [int(x_top_k[0])]:
                for d in (-1, 1):
                    xx = xc + d
                    if 0 <= xx <= w - bw and xx not in x_cands:
                        x_cands.append(xx)

            best_cand_score = -math.inf
            for yy in y_cands[:8]:
                for xx in x_cands[:8]:
                    # Reject candidates shifted into uniform window padding: each outer row/column
                    # of cells must contain actual vertical/horizontal cell-border edges.
                    top_strip_edges = int(np.sum(col_diff[yy + 2 : yy + s - 2, xx : xx + bw - 1] > 15.0))
                    bot_strip_edges = int(np.sum(col_diff[yy + bh - s + 2 : yy + bh - 2, xx : xx + bw - 1] > 15.0))
                    left_strip_edges = int(np.sum(row_diff[yy : yy + bh - 1, xx + 2 : xx + s - 2] > 15.0))
                    right_strip_edges = int(np.sum(row_diff[yy : yy + bh - 1, xx + bw - s + 2 : xx + bw - 2] > 15.0))
                    min_strip_edges = max(4, int(s * 0.5))
                    if min(top_strip_edges, bot_strip_edges, left_strip_edges, right_strip_edges) < min_strip_edges:
                        continue

                    crop = arr[yy : yy + bh, xx : xx + bw]
                    theme = _detect_theme(crop, rows, cols)
                    if theme is None:
                        continue
                    valid = 0
                    total = rows * cols
                    for r in range(rows):
                        for c in range(cols):
                            cell = crop[r * s : (r + 1) * s, c * s : (c + 1) * s]
                            if _classify_cell(cell, theme) is not None:
                                valid += 1
                    ratio = valid / float(total)
                    if ratio >= 0.99:
                        # Exact 4-edge outer border alignment score: top/left sit on hidden_hi or
                        # grid_line; bottom/right sit on hidden_lo or grid_line. Checking all 4 edges
                        # uniquely locks (x, y) across all three themes even when bg == hidden_hi or grid_line.
                        top_row = crop[0, :]
                        left_col = crop[:, 0]
                        bot_row = crop[-1, :]
                        right_col = crop[:, -1]
                        top_err = float(
                            np.mean(
                                np.minimum(
                                    _rgb_dist_sq(top_row, theme.hidden_hi),
                                    _rgb_dist_sq(top_row, theme.grid_line),
                                )
                            )
                        )
                        left_err = float(
                            np.mean(
                                np.minimum(
                                    _rgb_dist_sq(left_col, theme.hidden_hi),
                                    _rgb_dist_sq(left_col, theme.grid_line),
                                )
                            )
                        )
                        bot_err = float(
                            np.mean(
                                np.minimum(
                                    _rgb_dist_sq(bot_row, theme.hidden_lo),
                                    _rgb_dist_sq(bot_row, theme.grid_line),
                                )
                            )
                        )
                        right_err = float(
                            np.mean(
                                np.minimum(
                                    _rgb_dist_sq(right_col, theme.hidden_lo),
                                    _rgb_dist_sq(right_col, theme.grid_line),
                                )
                            )
                        )
                        align_score = -(top_err + left_err + bot_err + right_err)
                        if (
                            ratio > best_valid_ratio
                            or (ratio == best_valid_ratio and align_score > best_cand_score)
                        ):
                            best_valid_ratio = ratio
                            best_cand_score = align_score
                            best_loc = BoardLocation(
                                x=xx,
                                y=yy,
                                width=bw,
                                height=bh,
                                rows=rows,
                                cols=cols,
                                cell_size=s,
                                theme=theme.name,
                            )
            if best_loc is not None and best_valid_ratio == 1.0:
                return _aligned(arr, best_loc)

    return _aligned(arr, best_loc) if best_loc is not None else None
