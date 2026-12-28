"""Pure-Python rules, themes, sizes, and safe truth export for Minesweeper.

This module intentionally does not import tkinter or any desktop-control library.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
import json
import os
from pathlib import Path
import random
from typing import Any


class Difficulty(str, Enum):
    """Standard board presets."""

    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"


DIFFICULTY_SPECS: dict[Difficulty, tuple[int, int, int, str]] = {
    Difficulty.BEGINNER: (9, 9, 10, "初级"),
    Difficulty.INTERMEDIATE: (16, 16, 40, "中级"),
}


class CellSize(str, Enum):
    """Supported cell pixel sizes."""

    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


CELL_SIZE_PX: dict[CellSize, int] = {
    CellSize.SMALL: 24,
    CellSize.MEDIUM: 32,
    CellSize.LARGE: 44,
}


class ThemeName(str, Enum):
    """Available visual themes."""

    CLASSIC = "classic"
    DARK = "dark"
    COLOR = "color"


@dataclass(frozen=True)
class ThemePalette:
    """Color configuration for one Minesweeper theme."""

    label_zh: str
    bg: str
    panel_bg: str
    text: str
    hidden_bg: str
    hidden_hi: str
    hidden_lo: str
    revealed_bg: str
    grid_line: str
    flag_color: str
    flag_pole: str
    mine_color: str
    mine_bg: str
    exploded_bg: str
    number_colors: dict[int, str]


THEMES: dict[ThemeName, ThemePalette] = {
    ThemeName.CLASSIC: ThemePalette(
        label_zh="经典",
        bg="#c0c0c0",
        panel_bg="#bdbdbd",
        text="#111111",
        hidden_bg="#c6c6c6",
        hidden_hi="#ffffff",
        hidden_lo="#7b7b7b",
        revealed_bg="#d8d8d8",
        grid_line="#8c8c8c",
        flag_color="#d92121",
        flag_pole="#111111",
        mine_color="#111111",
        mine_bg="#d8d8d8",
        exploded_bg="#ef4444",
        number_colors={
            1: "#0000ff",
            2: "#008000",
            3: "#ff0000",
            4: "#000080",
            5: "#800000",
            6: "#008080",
            7: "#000000",
            8: "#666666",
        },
    ),
    ThemeName.DARK: ThemePalette(
        label_zh="深色",
        bg="#111827",
        panel_bg="#1f2937",
        text="#f3f4f6",
        hidden_bg="#334155",
        hidden_hi="#475569",
        hidden_lo="#0f172a",
        revealed_bg="#1e293b",
        grid_line="#0f172a",
        flag_color="#fb7185",
        flag_pole="#e2e8f0",
        mine_color="#f8fafc",
        mine_bg="#334155",
        exploded_bg="#b91c1c",
        number_colors={
            1: "#60a5fa",
            2: "#4ade80",
            3: "#f87171",
            4: "#a78bfa",
            5: "#fb923c",
            6: "#2dd4bf",
            7: "#e2e8f0",
            8: "#94a3b8",
        },
    ),
    ThemeName.COLOR: ThemePalette(
        label_zh="彩色数字",
        bg="#f8fafc",
        panel_bg="#e2e8f0",
        text="#0f172a",
        hidden_bg="#cbd5e1",
        hidden_hi="#f8fafc",
        hidden_lo="#64748b",
        revealed_bg="#ffffff",
        grid_line="#94a3b8",
        flag_color="#e11d48",
        flag_pole="#1e293b",
        mine_color="#0f172a",
        mine_bg="#fee2e2",
        exploded_bg="#ef4444",
        number_colors={
            1: "#2563eb",
            2: "#16a34a",
            3: "#dc2626",
            4: "#7c3aed",
            5: "#ea580c",
            6: "#0891b2",
            7: "#be185d",
            8: "#475569",
        },
    ),
}


class GameStatus(str, Enum):
    """Lifecycle states of a Minesweeper game."""

    READY = "ready"
    PLAYING = "playing"
    WON = "won"
    LOST = "lost"


STATUS_LABELS_ZH: dict[GameStatus, str] = {
    GameStatus.READY: "待开始",
    GameStatus.PLAYING: "进行中",
    GameStatus.WON: "胜利",
    GameStatus.LOST: "踩雷",
}


class MinesweeperGame:
    """Pure-Python Minesweeper state machine with safe first click."""

    def __init__(
        self,
        rows: int = 9,
        cols: int = 9,
        mines: int = 10,
        seed: int | None = None,
    ) -> None:
        if rows < 1 or cols < 1:
            raise ValueError(f"Board size must be positive, got {rows}x{cols}")
        if mines < 0 or mines >= rows * cols:
            raise ValueError(
                f"mines must satisfy 0 <= mines < rows*cols ({rows * cols}), got {mines}"
            )
        self.rows = rows
        self.cols = cols
        self.mines = mines
        self.seed = seed
        self._rng = random.Random(seed)
        self._mines: set[tuple[int, int]] = set()
        self._mines_placed = False
        self._revealed: set[tuple[int, int]] = set()
        self._flagged: set[tuple[int, int]] = set()
        self._counts: list[list[int]] = [[0] * cols for _ in range(rows)]
        self.status = GameStatus.READY
        self.exploded_cell: tuple[int, int] | None = None

    @classmethod
    def from_difficulty(
        cls,
        difficulty: Difficulty,
        seed: int | None = None,
    ) -> "MinesweeperGame":
        rows, cols, mines, _ = DIFFICULTY_SPECS[difficulty]
        return cls(rows=rows, cols=cols, mines=mines, seed=seed)

    @property
    def flags_count(self) -> int:
        return len(self._flagged)

    @property
    def mines_remaining(self) -> int:
        return self.mines - len(self._flagged)

    @property
    def revealed_count(self) -> int:
        return len(self._revealed)

    def _in_bounds(self, row: int, col: int) -> bool:
        return 0 <= row < self.rows and 0 <= col < self.cols

    def _check_bounds(self, row: int, col: int) -> None:
        if not self._in_bounds(row, col):
            raise IndexError(f"Cell ({row}, {col}) out of bounds for {self.rows}x{self.cols}")

    def _neighbors(self, row: int, col: int) -> list[tuple[int, int]]:
        result: list[tuple[int, int]] = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = row + dr, col + dc
                if self._in_bounds(nr, nc):
                    result.append((nr, nc))
        return result

    def _place_mines(self, safe_row: int, safe_col: int) -> None:
        all_cells = [(r, c) for r in range(self.rows) for c in range(self.cols)]
        # Prefer keeping the clicked cell and its 8 neighbors safe when space allows.
        neighborhood = {(safe_row, safe_col), *self._neighbors(safe_row, safe_col)}
        candidates = [cell for cell in all_cells if cell not in neighborhood]
        if len(candidates) < self.mines:
            candidates = [cell for cell in all_cells if cell != (safe_row, safe_col)]

        self._mines = set(self._rng.sample(candidates, self.mines))
        self._counts = [[0] * self.cols for _ in range(self.rows)]
        for mr, mc in self._mines:
            for nr, nc in self._neighbors(mr, mc):
                self._counts[nr][nc] += 1
        self._mines_placed = True

    def reveal(self, row: int, col: int) -> bool:
        """Left-click reveal on (row, col). Returns True if board state changed."""
        self._check_bounds(row, col)
        if self.status in (GameStatus.WON, GameStatus.LOST):
            return False
        cell = (row, col)
        if cell in self._flagged or cell in self._revealed:
            return False

        if not self._mines_placed:
            self._place_mines(row, col)
            self.status = GameStatus.PLAYING

        if cell in self._mines:
            self.exploded_cell = cell
            self.status = GameStatus.LOST
            self._revealed.update(self._mines)
            return True

        queue: deque[tuple[int, int]] = deque([cell])
        while queue:
            cr, cc = queue.popleft()
            if (cr, cc) in self._revealed or (cr, cc) in self._flagged:
                continue
            self._revealed.add((cr, cc))
            if self._counts[cr][cc] == 0:
                for nr, nc in self._neighbors(cr, cc):
                    if (nr, nc) not in self._revealed and (nr, nc) not in self._flagged:
                        if (nr, nc) not in self._mines:
                            queue.append((nr, nc))

        if len(self._revealed) == self.rows * self.cols - self.mines:
            self.status = GameStatus.WON
        return True

    def toggle_flag(self, row: int, col: int) -> bool:
        """Right-click flag toggle on (row, col). Returns True if state changed."""
        self._check_bounds(row, col)
        if self.status in (GameStatus.WON, GameStatus.LOST):
            return False
        cell = (row, col)
        if cell in self._revealed:
            return False
        if cell in self._flagged:
            self._flagged.remove(cell)
        else:
            self._flagged.add(cell)
        return True

    def cell_state(self, row: int, col: int) -> int | str:
        """Return only the player-visible state of (row, col).

        Values:
        - 0..8 (int): revealed safe cell with adjacent mine count
        - "hidden": unrevealed and unflagged
        - "flag": unrevealed and flagged
        - "mine": revealed mine (only possible after status == LOST)
        """
        self._check_bounds(row, col)
        cell = (row, col)
        if cell in self._revealed:
            if cell in self._mines:
                return "mine"
            return self._counts[row][col]
        if cell in self._flagged:
            return "flag"
        return "hidden"

    def visible_board(self) -> list[list[int | str]]:
        """Return the 2D matrix of player-visible cell states."""
        return [
            [self.cell_state(r, c) for c in range(self.cols)]
            for r in range(self.rows)
        ]

    def export_truth(self, origin_x: int, origin_y: int, cell_size: int) -> dict[str, Any]:
        """Build a truth JSON payload containing ONLY visible cell states.

        Mine positions of unrevealed cells are intentionally never read or exported.
        """
        if cell_size <= 0:
            raise ValueError(f"cell_size must be positive, got {cell_size}")
        board = self.visible_board()
        return {
            "rows": self.rows,
            "cols": self.cols,
            "mines": self.mines,
            "status": self.status.value,
            "flags": self.flags_count,
            "cell_size": cell_size,
            "grid_origin": {"x": int(origin_x), "y": int(origin_y)},
            "board": board,
        }


def write_truth_json(path: str | Path, payload: dict[str, Any]) -> None:
    """Atomically write the truth JSON payload to disk as UTF-8."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(target.suffix + ".tmp")
    content = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, target)
