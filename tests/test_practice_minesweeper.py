"""Unit tests for the pure-Python rules and truth export of practice.minesweeper."""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from practice.minesweeper.app import parse_args
from practice.minesweeper.core import (
    CELL_SIZE_PX,
    DIFFICULTY_SPECS,
    THEMES,
    CellSize,
    Difficulty,
    GameStatus,
    MinesweeperGame,
    ThemeName,
    write_truth_json,
)


def test_difficulty_presets_and_themes_and_sizes() -> None:
    assert DIFFICULTY_SPECS[Difficulty.BEGINNER][:3] == (9, 9, 10)
    assert DIFFICULTY_SPECS[Difficulty.INTERMEDIATE][:3] == (16, 16, 40)
    assert set(THEMES.keys()) == {ThemeName.CLASSIC, ThemeName.DARK, ThemeName.COLOR}
    assert set(CELL_SIZE_PX.keys()) == {CellSize.SMALL, CellSize.MEDIUM, CellSize.LARGE}
    assert len(set(CELL_SIZE_PX.values())) == 3


def test_first_click_is_never_a_mine() -> None:
    for seed in range(50):
        game = MinesweeperGame.from_difficulty(Difficulty.BEGINNER, seed=seed)
        r, c = seed % 9, (seed * 3) % 9
        assert game.reveal(r, c) is True
        assert game.status in (GameStatus.PLAYING, GameStatus.WON)
        assert isinstance(game.cell_state(r, c), int)

    # Tight board: only 1 safe cell possible.
    tight = MinesweeperGame(rows=2, cols=2, mines=3, seed=7)
    assert tight.reveal(1, 1) is True
    assert tight.status == GameStatus.WON


def test_seed_reproducibility() -> None:
    g1 = MinesweeperGame.from_difficulty(Difficulty.BEGINNER, seed=2026)
    g2 = MinesweeperGame.from_difficulty(Difficulty.BEGINNER, seed=2026)
    g3 = MinesweeperGame.from_difficulty(Difficulty.BEGINNER, seed=2027)

    assert g1.reveal(4, 4) is True
    assert g2.reveal(4, 4) is True
    assert g3.reveal(4, 4) is True

    assert g1.visible_board() == g2.visible_board()
    assert g1._mines == g2._mines
    assert g1._mines != g3._mines


def test_flag_prevents_reveal_and_cannot_flag_revealed() -> None:
    game = MinesweeperGame(rows=5, cols=5, mines=3, seed=1)
    assert game.toggle_flag(0, 0) is True
    assert game.cell_state(0, 0) == "flag"
    assert game.mines_remaining == 2
    assert game.reveal(0, 0) is False
    assert game.toggle_flag(0, 0) is True
    assert game.cell_state(0, 0) == "hidden"
    assert game.mines_remaining == 3

    assert game.reveal(2, 2) is True
    assert game.toggle_flag(2, 2) is False


def test_zero_flood_fill_stops_at_numbers_and_flags() -> None:
    game = MinesweeperGame(rows=5, cols=5, mines=1, seed=10)
    # Place mines deterministically after initializing.
    game._mines = {(4, 4)}
    game._mines_placed = True
    game._counts = [[0] * 5 for _ in range(5)]
    for nr, nc in game._neighbors(4, 4):
        game._counts[nr][nc] = 1
    game.status = GameStatus.PLAYING
    game.toggle_flag(0, 4)

    assert game.reveal(0, 0) is True
    # (0, 4) stays flagged; (4, 4) stays hidden; every other cell revealed.
    assert game.cell_state(0, 4) == "flag"
    assert game.cell_state(4, 4) == "hidden"
    assert game.cell_state(3, 3) == 1
    assert game.cell_state(0, 0) == 0


def test_win_and_lose_conditions() -> None:
    win_game = MinesweeperGame(rows=3, cols=3, mines=1, seed=5)
    win_game._mines = {(0, 0)}
    win_game._mines_placed = True
    win_game._counts = [[0] * 3 for _ in range(3)]
    for nr, nc in win_game._neighbors(0, 0):
        win_game._counts[nr][nc] = 1
    win_game.status = GameStatus.PLAYING

    assert win_game.reveal(2, 2) is True
    assert win_game.status == GameStatus.WON
    # Winning keeps unrevealed mine hidden.
    assert win_game.cell_state(0, 0) == "hidden"

    lose_game = MinesweeperGame(rows=3, cols=3, mines=1, seed=5)
    lose_game._mines = {(0, 0)}
    lose_game._mines_placed = True
    lose_game._counts = [[0] * 3 for _ in range(3)]
    for nr, nc in lose_game._neighbors(0, 0):
        lose_game._counts[nr][nc] = 1
    lose_game.status = GameStatus.PLAYING

    assert lose_game.reveal(0, 0) is True
    assert lose_game.status == GameStatus.LOST
    assert lose_game.exploded_cell == (0, 0)
    assert lose_game.cell_state(0, 0) == "mine"
    assert lose_game.reveal(1, 1) is False


def test_export_truth_never_leaks_unrevealed_mines(tmp_path: Path) -> None:
    g1 = MinesweeperGame(rows=4, cols=4, mines=2, seed=1)
    g2 = MinesweeperGame(rows=4, cols=4, mines=2, seed=2)
    g1._mines = {(0, 0), (3, 3)}
    g2._mines = {(0, 3), (3, 0)}
    g1._mines_placed = g2._mines_placed = True
    g1.status = g2.status = GameStatus.PLAYING
    g1.toggle_flag(0, 0)
    g2.toggle_flag(0, 0)

    t1 = g1.export_truth(origin_x=120, origin_y=240, cell_size=32)
    t2 = g2.export_truth(origin_x=120, origin_y=240, cell_size=32)
    assert t1 == t2
    assert t1["grid_origin"] == {"x": 120, "y": 240}
    assert t1["cell_size"] == 32
    assert set(t1.keys()) == {"rows", "cols", "mines", "status", "flags", "cell_size", "grid_origin", "board"}

    flat = [cell for row in t1["board"] for cell in row]
    assert "mine" not in flat

    out_path = tmp_path / "truth.json"
    write_truth_json(out_path, t1)
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded == t1


def test_invalid_board_and_bounds() -> None:
    with pytest.raises(ValueError):
        MinesweeperGame(rows=0, cols=5, mines=1)
    with pytest.raises(ValueError):
        MinesweeperGame(rows=3, cols=3, mines=9)
    game = MinesweeperGame(rows=3, cols=3, mines=1)
    with pytest.raises(IndexError):
        game.reveal(3, 0)


def test_parse_args_and_core_does_not_import_tkinter() -> None:
    diff, theme, size, seed, truth = parse_args(
        ["--difficulty", "intermediate", "--theme", "dark", "--size", "large", "--seed", "99", "--truth", "t.json"]
    )
    assert diff == Difficulty.INTERMEDIATE
    assert theme == ThemeName.DARK
    assert size == CellSize.LARGE
    assert seed == 99
    assert truth == Path("t.json")

    core_src = Path("practice/minesweeper/core.py").read_text(encoding="utf-8")
    tree = ast.parse(core_src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "tkinter" not in imported
