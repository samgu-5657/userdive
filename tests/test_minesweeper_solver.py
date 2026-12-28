"""Unit tests for the pure-algorithm Minesweeper solver."""
from __future__ import annotations

from collections import deque
from itertools import combinations
import math
import random
import time

import pytest

from games.minesweeper_solver import solve


def _brute_force_solve(
    board: list[list[int | str]],
    total_mines: int,
) -> tuple[set[tuple[int, int]], set[tuple[int, int]], dict[tuple[int, int], float]]:
    """Independent exhaustive brute-force reference oracle for small boards."""
    rows, cols = len(board), len(board[0])
    hidden: list[tuple[int, int]] = []
    flags: set[tuple[int, int]] = set()
    clues: list[tuple[int, int, int]] = []
    for r in range(rows):
        for c in range(cols):
            val = board[r][c]
            if val == "hidden":
                hidden.append((r, c))
            elif val == "flag":
                flags.add((r, c))
            else:
                assert isinstance(val, int)
                clues.append((r, c, val))

    rem = total_mines - len(flags)
    if rem < 0 or rem > len(hidden):
        raise ValueError("invalid mine count")

    valid_count = 0
    mine_hits = {cell: 0 for cell in hidden}

    for mine_combo in combinations(hidden, rem):
        mine_set = flags | set(mine_combo)
        ok = True
        for r, c, need in clues:
            adj = 0
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr == 0 and dc == 0:
                        continue
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) in mine_set:
                        adj += 1
            if adj != need:
                ok = False
                break
        if ok:
            valid_count += 1
            for cell in mine_combo:
                mine_hits[cell] += 1

    if valid_count == 0:
        raise ValueError("no valid assignments")

    probs = {cell: mine_hits[cell] / valid_count for cell in hidden}
    safe = {cell for cell, p in probs.items() if p == 0.0}
    mines = {cell for cell, p in probs.items() if p == 1.0}
    return safe, mines, probs


def test_classic_1_2_1_pattern() -> None:
    board: list[list[int | str]] = [
        [0, 0, 0],
        [1, 2, 1],
        ["hidden", "hidden", "hidden"],
    ]
    res = solve(board, total_mines=2)
    assert res.mines == {(2, 0), (2, 2)}
    assert res.safe == {(2, 1)}
    assert res.best_guess is None


def test_global_mine_count_deduces_safe_cells() -> None:
    # One mine left, and the 1 forces that mine into {(0, 1), (1, 1)}.
    # Therefore (0, 2) and (1, 2) MUST be safe due to total_mines=1.
    board: list[list[int | str]] = [
        [1, "hidden", "hidden"],
        [1, "hidden", "hidden"],
    ]
    res = solve(board, total_mines=1)
    assert res.safe == {(0, 2), (1, 2)}
    assert res.mines == set()
    assert math.isclose(res.probabilities[(0, 1)], 0.5)
    assert math.isclose(res.probabilities[(1, 1)], 0.5)


def test_global_mine_count_deduces_mine_cells() -> None:
    # Three mines total; the 1 at (0, 0) puts exactly 1 mine in {(0, 1), (1, 0), (1, 1)}.
    # Only two cells remain outside that group: (0, 2) and (1, 2), so both must be mines.
    board: list[list[int | str]] = [
        [1, "hidden", "hidden"],
        ["hidden", "hidden", "hidden"],
    ]
    res = solve(board, total_mines=3)
    assert {(0, 2), (1, 2)}.issubset(res.mines)
    assert math.isclose(res.probabilities[(0, 2)], 1.0)
    assert math.isclose(res.probabilities[(1, 2)], 1.0)


def test_completed_board_and_stdlib_only() -> None:
    res = solve([[0, 1, "flag"], [0, 1, 1]], total_mines=1)
    assert res.safe == set()
    assert res.mines == set()
    assert res.probabilities == {}
    assert res.best_guess is None

    import ast
    from pathlib import Path
    import sys

    src = Path("src/games/minesweeper_solver.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= sys.stdlib_module_names


def test_all_hidden_probabilities_and_best_guess() -> None:
    board: list[list[int | str]] = [["hidden"] * 9 for _ in range(9)]
    res = solve(board, total_mines=10)
    assert res.safe == set()
    assert res.mines == set()
    assert len(res.probabilities) == 81
    assert all(math.isclose(p, 10 / 81) for p in res.probabilities.values())
    assert res.best_guess is not None
    assert res.best_guess in res.probabilities


def test_50_50_returns_probabilities_and_best_guess() -> None:
    board: list[list[int | str]] = [
        [0, 1, "hidden"],
        [0, 1, "hidden"],
    ]
    res = solve(board, total_mines=1)
    assert res.safe == set()
    assert res.mines == set()
    assert math.isclose(res.probabilities[(0, 2)], 0.5)
    assert math.isclose(res.probabilities[(1, 2)], 0.5)
    assert res.best_guess in {(0, 2), (1, 2)}


def test_contradictions_raise_value_error() -> None:
    # Too many flags around a 1.
    with pytest.raises(ValueError):
        solve([[1, "flag"], ["flag", "hidden"]], total_mines=2)

    # Impossible remaining mine count (clue says 2, only 1 hidden neighbor).
    with pytest.raises(ValueError):
        solve([[2, "hidden"], [0, 0]], total_mines=2)

    # Contradiction between total mine count and coupled clues.
    with pytest.raises(ValueError):
        solve([[1, "hidden"], [1, "hidden"]], total_mines=0)

    # Contradiction across coupled constraints (even with valid local counts).
    with pytest.raises(ValueError):
        solve(
            [
                [0, 1, "hidden", "hidden"],
                [0, 2, "hidden", "hidden"],
            ],
            total_mines=1,
        )

    # Total flags exceed total_mines.
    with pytest.raises(ValueError):
        solve([["flag", "flag"]], total_mines=1)

    # Invalid cell value.
    with pytest.raises(ValueError):
        solve([[9, "hidden"]], total_mines=1)

    # Non-boolean int check.
    with pytest.raises(ValueError):
        solve([[True, "hidden"]], total_mines=1)


def test_matches_brute_force_on_small_boards() -> None:
    rng = random.Random(2026)
    checked = 0
    for _ in range(120):
        rows = rng.randint(2, 4)
        cols = rng.randint(2, 4)
        if rows * cols > 14:
            continue
        total_mines = rng.randint(1, min(4, rows * cols - 1))
        all_cells = [(r, c) for r in range(rows) for c in range(cols)]
        mines = set(rng.sample(all_cells, total_mines))

        counts = [[0] * cols for _ in range(rows)]
        for r, c in all_cells:
            if (r, c) in mines:
                continue
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if (dr or dc) and (r + dr, c + dc) in mines:
                        counts[r][c] += 1

        safe_cells = [c for c in all_cells if c not in mines]
        reveal_n = rng.randint(1, len(safe_cells))
        revealed = set(rng.sample(safe_cells, reveal_n))
        flag_n = rng.randint(0, len(mines))
        flagged = set(rng.sample(list(mines), flag_n))

        board: list[list[int | str]] = []
        for r in range(rows):
            row: list[int | str] = []
            for c in range(cols):
                if (r, c) in revealed:
                    row.append(counts[r][c])
                elif (r, c) in flagged:
                    row.append("flag")
                else:
                    row.append("hidden")
            board.append(row)

        expected_safe, expected_mines, expected_probs = _brute_force_solve(board, total_mines)
        actual = solve(board, total_mines)
        assert actual.safe == expected_safe
        assert actual.mines == expected_mines
        assert set(actual.probabilities.keys()) == set(expected_probs.keys())
        for cell, exp_p in expected_probs.items():
            assert math.isclose(actual.probabilities[cell], exp_p, abs_tol=1e-9)
        if not actual.safe and expected_probs:
            assert actual.best_guess is not None
            min_p = min(expected_probs.values())
            assert math.isclose(expected_probs[actual.best_guess], min_p, abs_tol=1e-9)
        checked += 1

    assert checked >= 80


def _simulate_beginner_game(seed: int) -> tuple[bool, float]:
    """Simulate one 9x9/10-mine game using only the solver's public deductions."""
    rows, cols, total_mines = 9, 9, 10
    rng = random.Random(seed)
    all_cells = [(r, c) for r in range(rows) for c in range(cols)]

    def neighbors(r: int, c: int) -> list[tuple[int, int]]:
        return [
            (r + dr, c + dc)
            for dr in (-1, 0, 1)
            for dc in (-1, 0, 1)
            if (dr or dc) and 0 <= r + dr < rows and 0 <= c + dc < cols
        ]

    # First click at (4, 4) with safe 3x3 opening (matches practice/minesweeper rules).
    start = (4, 4)
    excluded = {start, *neighbors(*start)}
    mines = set(rng.sample([cell for cell in all_cells if cell not in excluded], total_mines))
    counts = [[0] * cols for _ in range(rows)]
    for mr, mc in mines:
        for nr, nc in neighbors(mr, mc):
            counts[nr][nc] += 1

    board: list[list[int | str]] = [["hidden"] * cols for _ in range(rows)]
    revealed: set[tuple[int, int]] = set()
    flagged: set[tuple[int, int]] = set()

    def reveal(cell: tuple[int, int]) -> bool:
        if cell in mines:
            return False
        q: deque[tuple[int, int]] = deque([cell])
        while q:
            cr, cc = q.popleft()
            if (cr, cc) in revealed or (cr, cc) in flagged:
                continue
            revealed.add((cr, cc))
            board[cr][cc] = counts[cr][cc]
            if counts[cr][cc] == 0:
                for nb in neighbors(cr, cc):
                    if nb not in revealed and nb not in flagged and nb not in mines:
                        q.append(nb)
        return True

    reveal(start)
    max_step_ms = 0.0

    while len(revealed) < rows * cols - total_mines:
        t0 = time.perf_counter()
        result = solve(board, total_mines)
        step_ms = (time.perf_counter() - t0) * 1000.0
        if step_ms > max_step_ms:
            max_step_ms = step_ms

        for mr, mc in result.mines:
            if board[mr][mc] == "hidden":
                board[mr][mc] = "flag"
                flagged.add((mr, mc))

        if result.safe:
            for cell in sorted(result.safe):
                if cell not in revealed:
                    assert reveal(cell), f"Solver marked a mine safe in seed={seed}: {cell}"
        elif result.best_guess is not None:
            if not reveal(result.best_guess):
                return False, max_step_ms
        else:
            break

    return len(revealed) == rows * cols - total_mines, max_step_ms


def test_500_beginner_games_win_rate_and_speed() -> None:
    games = 500
    wins = 0
    worst_step_ms = 0.0
    for seed in range(games):
        won, max_ms = _simulate_beginner_game(seed)
        if won:
            wins += 1
        if max_ms > worst_step_ms:
            worst_step_ms = max_ms

    win_rate = wins / games
    print(
        f"\n[A-3] 500 beginner games (9x9/10): {wins}/{games} wins "
        f"({win_rate * 100:.1f}%), worst single step = {worst_step_ms:.2f} ms"
    )
    assert worst_step_ms < 100.0, f"Single step exceeded 100 ms: {worst_step_ms:.2f} ms"
    assert win_rate >= 0.75, f"Unexpectedly low beginner win rate: {win_rate:.3f}"
