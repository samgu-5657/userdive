"""Pure-algorithm Minesweeper solver using standard library only.

This module never reads the screen, moves the mouse, or imports third-party packages.
It uses exact constraint propagation, connected-component enumeration, and global
mine-count convolution to compute definitely safe cells, definite mines, and exact
per-cell mine probabilities. Any contradictory input raises ``ValueError``.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Sequence

Cell = tuple[int, int]
CellValue = int | str
Board = Sequence[Sequence[CellValue]]


@dataclass(frozen=True)
class SolveResult:
    """Exact deduction result for a single Minesweeper board state."""

    safe: frozenset[Cell]
    mines: frozenset[Cell]
    probabilities: dict[Cell, float]
    best_guess: Cell | None


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_and_parse(
    board: Board,
    total_mines: int,
) -> tuple[int, int, int, list[Cell], list[tuple[frozenset[Cell], int]]]:
    """Validate board structure and return parsed hidden cells and constraints."""
    if not _is_strict_int(total_mines):
        raise ValueError(f"total_mines must be an integer, got {total_mines!r}")
    if not isinstance(board, Sequence) or isinstance(board, (str, bytes)) or len(board) == 0:
        raise ValueError("board must be a non-empty 2D sequence")

    rows = len(board)
    first_row = board[0]
    if not isinstance(first_row, Sequence) or isinstance(first_row, (str, bytes)) or len(first_row) == 0:
        raise ValueError("board rows must be non-empty sequences")
    cols = len(first_row)

    if total_mines < 0 or total_mines > rows * cols:
        raise ValueError(f"total_mines {total_mines} out of range [0, {rows * cols}]")

    hidden_cells: list[Cell] = []
    flag_count = 0
    numbered: list[tuple[int, int, int]] = []

    for r in range(rows):
        row = board[r]
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or len(row) != cols:
            raise ValueError(f"board must be rectangular; row {r} has unexpected length")
        for c in range(cols):
            val = row[c]
            if val == "hidden":
                hidden_cells.append((r, c))
            elif val == "flag":
                flag_count += 1
            elif _is_strict_int(val) and 0 <= val <= 8:
                numbered.append((r, c, int(val)))
            else:
                raise ValueError(f"Invalid cell value {val!r} at ({r}, {c})")

    remaining_mines = total_mines - flag_count
    if remaining_mines < 0 or remaining_mines > len(hidden_cells):
        raise ValueError(
            f"Contradictory mine count: total_mines={total_mines}, flags={flag_count}, "
            f"hidden={len(hidden_cells)}"
        )

    constraints: list[tuple[frozenset[Cell], int]] = []
    for r, c, number in numbered:
        adj_flags = 0
        adj_hidden: list[Cell] = []
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols:
                    nv = board[nr][nc]
                    if nv == "flag":
                        adj_flags += 1
                    elif nv == "hidden":
                        adj_hidden.append((nr, nc))
        needed = number - adj_flags
        if needed < 0 or needed > len(adj_hidden):
            raise ValueError(
                f"Contradictory number {number} at ({r}, {c}): "
                f"{adj_flags} flags, {len(adj_hidden)} hidden neighbors"
            )
        if adj_hidden:
            constraints.append((frozenset(adj_hidden), needed))

    return rows, cols, remaining_mines, hidden_cells, constraints


def _propagate_and_reduce(
    hidden_cells: list[Cell],
    remaining_mines: int,
    raw_constraints: list[tuple[frozenset[Cell], int]],
) -> tuple[set[Cell], set[Cell], list[Cell], int, list[tuple[frozenset[Cell], int]]]:
    """Iteratively apply exact single-constraint and subset reductions."""
    forced_safe: set[Cell] = set()
    forced_mines: set[Cell] = set()
    assigned: dict[Cell, int] = {}

    # Map constraint cell sets -> required mine counts for deduplication.
    constraints: dict[frozenset[Cell], int] = {}
    for cells, needed in raw_constraints:
        prev = constraints.get(cells)
        if prev is not None and prev != needed:
            raise ValueError(f"Contradictory constraints on {sorted(cells)}: {prev} vs {needed}")
        constraints[cells] = needed

    changed = True
    while changed:
        changed = False
        new_constraints: dict[frozenset[Cell], int] = {}

        # Step 1: substitute assigned variables and resolve trivial constraints.
        for cells, needed in constraints.items():
            rem_cells = []
            rem_needed = needed
            for cell in cells:
                val = assigned.get(cell)
                if val is None:
                    rem_cells.append(cell)
                else:
                    rem_needed -= val
            if rem_needed < 0 or rem_needed > len(rem_cells):
                raise ValueError(
                    f"Contradictory constraint after propagation: need {rem_needed} "
                    f"in {len(rem_cells)} cells"
                )
            if not rem_cells:
                continue
            if rem_needed == 0:
                for cell in rem_cells:
                    if cell in assigned:
                        if assigned[cell] != 0:
                            raise ValueError(f"Contradictory assignment for {cell}")
                    else:
                        assigned[cell] = 0
                        forced_safe.add(cell)
                        changed = True
            elif rem_needed == len(rem_cells):
                for cell in rem_cells:
                    if cell in assigned:
                        if assigned[cell] != 1:
                            raise ValueError(f"Contradictory assignment for {cell}")
                    else:
                        assigned[cell] = 1
                        forced_mines.add(cell)
                        changed = True
            else:
                key = frozenset(rem_cells)
                prev = new_constraints.get(key)
                if prev is not None and prev != rem_needed:
                    raise ValueError(
                        f"Contradictory constraints on {sorted(key)}: {prev} vs {rem_needed}"
                    )
                new_constraints[key] = rem_needed

        constraints = new_constraints

        # Check remaining global mine count consistency.
        rem_mines_now = remaining_mines - len(forced_mines)
        rem_hidden_count = len(hidden_cells) - len(assigned)
        if rem_mines_now < 0 or rem_mines_now > rem_hidden_count:
            raise ValueError(
                f"Contradictory remaining mine count after propagation: "
                f"need {rem_mines_now} in {rem_hidden_count} hidden cells"
            )

        if rem_hidden_count > 0 and (rem_mines_now == 0 or rem_mines_now == rem_hidden_count):
            fill_val = 0 if rem_mines_now == 0 else 1
            for cell in hidden_cells:
                if cell not in assigned:
                    assigned[cell] = fill_val
                    if fill_val == 0:
                        forced_safe.add(cell)
                    else:
                        forced_mines.add(cell)
                    changed = True
            continue

        # Step 2: lossless subset reduction (if A is a strict subset of B).
        if not changed and len(constraints) > 1:
            items = sorted(constraints.items(), key=lambda kv: len(kv[0]))
            reduced = False
            additions: dict[frozenset[Cell], int] = {}
            removals: set[frozenset[Cell]] = set()
            for i in range(len(items)):
                a_cells, a_need = items[i]
                for j in range(i + 1, len(items)):
                    b_cells, b_need = items[j]
                    if len(a_cells) < len(b_cells) and a_cells.issubset(b_cells):
                        diff = b_cells - a_cells
                        d_need = b_need - a_need
                        if d_need < 0 or d_need > len(diff):
                            raise ValueError(
                                f"Contradictory subset constraints: need {d_need} "
                                f"in {len(diff)} cells"
                            )
                        prev = constraints.get(diff)
                        if prev is None:
                            prev = additions.get(diff)
                        if prev is not None and prev != d_need:
                            raise ValueError(
                                f"Contradictory constraints on {sorted(diff)}: {prev} vs {d_need}"
                            )
                        if diff not in constraints:
                            additions[diff] = d_need
                        removals.add(b_cells)
                        reduced = True
            if reduced:
                for key in removals:
                    constraints.pop(key, None)
                constraints.update(additions)
                changed = True

    unassigned = [cell for cell in hidden_cells if cell not in assigned]
    rem_mines_final = remaining_mines - len(forced_mines)
    final_constraints = list(constraints.items())
    return forced_safe, forced_mines, unassigned, rem_mines_final, final_constraints


def _build_components(
    constraints: list[tuple[frozenset[Cell], int]],
) -> tuple[list[tuple[list[Cell], list[tuple[list[int], int]]]], set[Cell]]:
    """Split remaining frontier variables into independent connected components."""
    var_to_cons: dict[Cell, list[int]] = {}
    for ci, (cells, _) in enumerate(constraints):
        for cell in cells:
            var_to_cons.setdefault(cell, []).append(ci)

    frontier_set = set(var_to_cons.keys())
    visited_vars: set[Cell] = set()
    visited_cons: set[int] = set()
    components: list[tuple[list[Cell], list[tuple[list[int], int]]]] = []

    for start in sorted(frontier_set):
        if start in visited_vars:
            continue
        comp_vars: list[Cell] = []
        comp_cons_idx: list[int] = []
        q: deque[Cell] = deque([start])
        visited_vars.add(start)
        while q:
            v = q.popleft()
            comp_vars.append(v)
            for ci in var_to_cons[v]:
                if ci not in visited_cons:
                    visited_cons.add(ci)
                    comp_cons_idx.append(ci)
                    for nb in constraints[ci][0]:
                        if nb not in visited_vars:
                            visited_vars.add(nb)
                            q.append(nb)

        # Order variables by highest constraint degree first for faster pruning.
        comp_vars.sort(key=lambda cell: (-len(var_to_cons[cell]), cell))
        index_of = {cell: idx for idx, cell in enumerate(comp_vars)}
        local_cons = [
            ([index_of[cell] for cell in constraints[ci][0]], constraints[ci][1])
            for ci in comp_cons_idx
        ]
        components.append((comp_vars, local_cons))

    return components, frontier_set


def _enumerate_component(
    num_vars: int,
    local_cons: list[tuple[list[int], int]],
    min_k: int,
    max_k: int,
) -> tuple[dict[int, int], dict[int, list[int]]]:
    """Exhaustively enumerate all valid assignments for one connected component.

    Returns:
        count_by_k: mapping k -> number of valid assignments with exactly k mines.
        mine_counts_by_k: mapping k -> list where entry v is how many of those
            assignments place a mine at variable v.
    """
    num_cons = len(local_cons)
    var_cons: list[list[int]] = [[] for _ in range(num_vars)]
    rem_needed = [0] * num_cons
    rem_unassigned = [0] * num_cons
    for ci, (vars_idx, need) in enumerate(local_cons):
        rem_needed[ci] = need
        rem_unassigned[ci] = len(vars_idx)
        for v in vars_idx:
            var_cons[v].append(ci)

    assignment = [0] * num_vars
    count_by_k: dict[int, int] = {}
    mine_counts_by_k: dict[int, list[int]] = {}

    def backtrack(idx: int, mines_used: int) -> None:
        if mines_used > max_k:
            return
        if mines_used + (num_vars - idx) < min_k:
            return
        if idx == num_vars:
            count_by_k[mines_used] = count_by_k.get(mines_used, 0) + 1
            mc = mine_counts_by_k.get(mines_used)
            if mc is None:
                mc = [0] * num_vars
                mine_counts_by_k[mines_used] = mc
            for v in range(num_vars):
                if assignment[v]:
                    mc[v] += 1
            return

        cons_list = var_cons[idx]

        # Try safe (0) then mine (1) with immediate feasibility checks.
        for val in (0, 1):
            feasible = True
            for ci in cons_list:
                new_need = rem_needed[ci] - val
                new_un = rem_unassigned[ci] - 1
                if new_need < 0 or new_need > new_un:
                    feasible = False
                    break
            if not feasible:
                continue

            assignment[idx] = val
            for ci in cons_list:
                rem_needed[ci] -= val
                rem_unassigned[ci] -= 1

            backtrack(idx + 1, mines_used + val)

            for ci in cons_list:
                rem_needed[ci] += val
                rem_unassigned[ci] += 1

    backtrack(0, 0)
    if not count_by_k:
        raise ValueError("Contradictory constraints: component has no valid assignment")
    return count_by_k, mine_counts_by_k


def _convolve(
    a: dict[int, int],
    b: dict[int, int],
    max_sum: int,
) -> dict[int, int]:
    """Multiply two sparse count-by-mine-count distributions capped at max_sum."""
    out: dict[int, int] = {}
    for ka, va in a.items():
        if va == 0:
            continue
        for kb, vb in b.items():
            s = ka + kb
            if s <= max_sum and vb != 0:
                out[s] = out.get(s, 0) + va * vb
    return out


def solve(board: Board, total_mines: int) -> SolveResult:
    """Solve a Minesweeper board exactly using constraint enumeration and total mines.

    Args:
        board: 2D list where each cell is int ``0..8``, ``"hidden"``, or ``"flag"``.
        total_mines: Total number of mines on the entire board.

    Returns:
        ``SolveResult`` containing definite safe cells, definite mine cells, exact
        mine probability for every ``"hidden"`` cell, and ``best_guess`` (lowest-risk
        hidden cell when no definite safe cell exists, else ``None``).

    Raises:
        ValueError: If the board format is invalid or constraints are contradictory.
    """
    _, _, remaining_mines, hidden_cells, raw_constraints = _validate_and_parse(
        board, total_mines
    )
    if not hidden_cells:
        return SolveResult(
            safe=frozenset(),
            mines=frozenset(),
            probabilities={},
            best_guess=None,
        )

    forced_safe, forced_mines, unassigned, rem_mines, reduced_constraints = (
        _propagate_and_reduce(hidden_cells, remaining_mines, raw_constraints)
    )

    probabilities: dict[Cell, float] = {}
    for cell in forced_safe:
        probabilities[cell] = 0.0
    for cell in forced_mines:
        probabilities[cell] = 1.0

    safe_cells = set(forced_safe)
    mine_cells = set(forced_mines)

    if unassigned:
        components, frontier_set = _build_components(reduced_constraints)
        interior_vars = [cell for cell in unassigned if cell not in frontier_set]
        num_interior = len(interior_vars)

        # Enumerate each connected component with global mine-count bounds.
        comp_dists: list[dict[int, int]] = []
        comp_mine_counts: list[dict[int, list[int]]] = []
        comp_vars_list: list[list[Cell]] = []
        for comp_vars, local_cons in components:
            other_max = len(unassigned) - len(comp_vars)
            min_k = max(0, rem_mines - other_max)
            max_k = min(len(comp_vars), rem_mines)
            dist, mcounts = _enumerate_component(len(comp_vars), local_cons, min_k, max_k)
            comp_dists.append(dist)
            comp_mine_counts.append(mcounts)
            comp_vars_list.append(comp_vars)

        # Build prefix and suffix distributions across components.
        num_comps = len(comp_dists)
        prefix: list[dict[int, int]] = [{0: 1}]
        for dist in comp_dists:
            prefix.append(_convolve(prefix[-1], dist, rem_mines))

        interior_dist = {
            m: math.comb(num_interior, m)
            for m in range(0, min(num_interior, rem_mines) + 1)
        }
        suffix: list[dict[int, int]] = [dict() for _ in range(num_comps + 1)]
        suffix[num_comps] = interior_dist
        for i in range(num_comps - 1, -1, -1):
            suffix[i] = _convolve(comp_dists[i], suffix[i + 1], rem_mines)

        total_ways = suffix[0].get(rem_mines, 0)
        if total_ways == 0:
            raise ValueError(
                "Contradictory board: no valid assignment matches total_mines"
            )

        # Exact probabilities for every frontier variable.
        for i in range(num_comps):
            other_ways = _convolve(prefix[i], suffix[i + 1], rem_mines)
            dist = comp_dists[i]
            mcounts = comp_mine_counts[i]
            comp_vars = comp_vars_list[i]
            var_mine_ways = [0] * len(comp_vars)

            for k, count_k in dist.items():
                if count_k == 0:
                    continue
                w = other_ways.get(rem_mines - k, 0)
                if w == 0:
                    continue
                mc = mcounts[k]
                for v in range(len(comp_vars)):
                    if mc[v]:
                        var_mine_ways[v] += mc[v] * w

            for v, cell in enumerate(comp_vars):
                mw = var_mine_ways[v]
                if mw == 0:
                    safe_cells.add(cell)
                    probabilities[cell] = 0.0
                elif mw == total_ways:
                    mine_cells.add(cell)
                    probabilities[cell] = 1.0
                else:
                    probabilities[cell] = mw / total_ways

        # Exact probability for every symmetric interior variable.
        if num_interior > 0:
            front_dist = prefix[num_comps]
            interior_mine_ways = 0
            for k, ways_k in front_dist.items():
                m = rem_mines - k
                if 1 <= m <= num_interior and ways_k:
                    interior_mine_ways += ways_k * math.comb(num_interior - 1, m - 1)
            if interior_mine_ways == 0:
                for cell in interior_vars:
                    safe_cells.add(cell)
                    probabilities[cell] = 0.0
            elif interior_mine_ways == total_ways:
                for cell in interior_vars:
                    mine_cells.add(cell)
                    probabilities[cell] = 1.0
            else:
                p_int = interior_mine_ways / total_ways
                for cell in interior_vars:
                    probabilities[cell] = p_int

    best_guess: Cell | None = None
    if not safe_cells and probabilities:
        best_guess = min(probabilities.keys(), key=lambda cell: (probabilities[cell], cell))

    return SolveResult(
        safe=frozenset(safe_cells),
        mines=frozenset(mine_cells),
        probabilities=probabilities,
        best_guess=best_guess,
    )
