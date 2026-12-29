"""The calculating part of board games: exact where a language model is not. Boards are rows of short texts; every function
returns the next move, or None if it sees no way. No pictures, no game in particular: one solver serves a whole family."""
from __future__ import annotations

import time
from collections import deque
from functools import lru_cache

STEPS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


def even(board) -> list[list[str]] | None:
    """The board as a rectangle of texts, or None if it is none."""
    if not isinstance(board, list) or not board:
        return None
    rows = [list(r) if isinstance(r, str) else [str(c) for c in r] if isinstance(r, list) else [] for r in board]
    return rows if rows[0] and all(len(r) == len(rows[0]) for r in rows) and len(rows) <= 40 and len(rows[0]) <= 40 else None


# ------------------------------------------------------------------ 2048 and its kind
def _slide(row):
    v, out, gain = [n for n in row if n], [], 0
    while v:
        if len(v) > 1 and v[0] == v[1]:
            out.append(2 * v[0])
            gain += 2 * v[0]
            v = v[2:]
        else:
            out.append(v.pop(0))
    return tuple(out + [0] * (len(row) - len(out))), gain


def _shift(g, way):
    if way in ("up", "down"):
        new, gain = _shift(tuple(zip(*g)), "left" if way == "up" else "right")
        return tuple(zip(*new)), gain
    rows = [_slide(r if way == "left" else r[::-1]) for r in g]
    return tuple(r if way == "left" else r[::-1] for r, _ in rows), sum(s for _, s in rows)


def _worth(g):
    """Free places, big tiles in a corner, neighbours that fit together."""
    free, h, w = sum(c == 0 for r in g for c in r), len(g), len(g[0])
    big = max(max(r) for r in g)
    rough = sum(abs(_log(g[y][x]) - _log(g[y][x + 1])) for y in range(h) for x in range(w - 1)) + \
        sum(abs(_log(g[y][x]) - _log(g[y + 1][x])) for y in range(h - 1) for x in range(w))
    return 27 * free - 10 * rough + (20 * _log(big) if big in (g[0][0], g[0][-1], g[-1][0], g[-1][-1]) else 0)


@lru_cache(64)
def _log(n): return n.bit_length() - 1 if n else 0


def merge(board, depth: int = 2) -> str | None:
    g = even(board)
    try:
        g = tuple(tuple(int(c or 0) if c.strip(" ._-") else 0 for c in r) for r in g or [])
    except ValueError:
        return None
    if not g:
        return None

    def best(g, d):
        found = [(gain + after(new, d), way) for way in STEPS for new, gain in [_shift(g, way)] if new != g]
        return max(found, default=(-1e4, None))

    def after(g, d):
        if d == 0:
            return _worth(g)
        free = [(y, x) for y, r in enumerate(g) for x, c in enumerate(r) if not c][:6]
        return sum(best(tuple(tuple(2 if (i, j) == (y, x) else c for j, c in enumerate(r)) for i, r in enumerate(g)), d - 1)[0] for y, x in free) / max(1, len(free))
    return best(g, depth - 1)[1]


# ------------------------------------------------------------------ so many in a line, with or without falling pieces
def line(board, me: str, need: int = 3, falls: bool = False, seconds: float = 1.5) -> tuple[int, int] | None:
    """(column, row) to play."""
    g = even(board)
    if not g:
        return None
    me = me.upper()
    g = [["." if not c.strip(" .-_") else c.strip().upper() for c in r] for r in g]
    others = {c for r in g for c in r if c not in (".", me)}
    if len(others) > 1 or not 3 <= need <= 6:
        return None
    foe, h, w, end = others.pop() if others else "\0", len(g), len(g[0]), time.monotonic() + seconds
    lines = [[(x + i * dx, y + i * dy) for i in range(need)] for y in range(h) for x in range(w) for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1))
             if 0 <= x + (need - 1) * dx < w and 0 <= y + (need - 1) * dy < h]
    through = {(x, y): [k for k in lines if (x, y) in k] for y in range(h) for x in range(w)}

    def places():
        free = [(x, y) for x in range(w) for y in range(h) if g[y][x] == "." and (not falls or y == h - 1 or g[y + 1][x] != ".")]
        if not falls and w * h > 16:         # a big board: only next to what is there
            near = [(x, y) for x, y in free if any(0 <= x + i < w and 0 <= y + j < h and g[y + j][x + i] != "." for i in (-1, 0, 1) for j in (-1, 0, 1))]
            free = near or [(w // 2, h // 2)]
        return sorted(free, key=lambda p: abs(2 * p[0] - w + 1) + abs(2 * p[1] - h + 1))

    def wins(p, who): return any(all(g[y][x] == who for x, y in k) for k in through[p])

    def value():
        total = 0
        for k in lines:
            here = [g[y][x] for x, y in k]
            a, b = here.count(me), here.count(foe)
            if a and not b:
                total += 8 ** a
            elif b and not a:
                total -= 8 ** b
        return total

    def search(who, depth, low, high):
        if time.monotonic() > end:
            raise TimeoutError
        spots = places()
        if not spots or depth == 0:
            return (value() if who == me else -value()) if spots else 0, None
        top, where = -10 ** 9, spots[0]
        for p in spots:
            x, y = p
            g[y][x] = who
            try:
                v = 10 ** 7 + depth if wins(p, who) else -search(foe if who == me else me, depth - 1, -high, -low)[0]
            finally:
                g[y][x] = "."
            if v > top:
                top, where = v, p
            low = max(low, v)
            if low >= high:
                break
        return top, where
    if any(all(g[y][x] == who for x, y in k) for k in lines for who in (me, foe)):
        return None                          # it is over
    choice = None
    try:
        for depth in range(1, w * h + 1):
            v, choice = search(me, depth, -10 ** 9, 10 ** 9)
            if abs(v) >= 10 ** 7 or depth >= sum(c == "." for r in g for c in r):
                break
    except TimeoutError:
        pass
    return choice


# ------------------------------------------------------------------ lamps that switch their neighbours
def lamps(board, wanted: str = "0") -> list[tuple[int, int]] | None:
    """(column, row) of every lamp to press; pressing changes it and the four beside it."""
    g = even(board)
    if not g or len(g) * len(g[0]) > 100 or any(c not in "01" for r in g for c in r):
        return None
    h, w = len(g), len(g[0])
    rows = []
    for y in range(h):
        for x in range(w):
            mask = sum(1 << (j * w + i) for i, j in ((x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if 0 <= i < w and 0 <= j < h)
            rows.append(mask | (g[y][x] != wanted) << (w * h))
    pivots, r = [], 0
    for c in range(w * h):
        k = next((i for i in range(r, len(rows)) if rows[i] >> c & 1), None)
        if k is None:
            continue
        rows[r], rows[k] = rows[k], rows[r]
        rows = [v ^ rows[r] if i != r and v >> c & 1 else v for i, v in enumerate(rows)]
        pivots.append(c)
        r += 1
    if any(v >> (w * h) and not v & ((1 << w * h) - 1) for v in rows):
        return None
    return [(c % w, c // w) for i, c in enumerate(pivots) if rows[i] >> (w * h) & 1]


# ------------------------------------------------------------------ walking and pushing
def walk(board, most: int = 200_000) -> list[str] | None:
    """The whole way, as keys. # not to be entered, @ the player, . where to go, $ boxes (then . is where they belong), * a box in its place."""
    g = even(board)
    if not g:
        return None
    at = lambda *cs: frozenset((x, y) for y, r in enumerate(g) for x, c in enumerate(r) if c in cs)  # noqa: E731
    me, boxes, marks, walls = at("@", "+"), at("$", "*"), at(".", "*", "+"), at("#")
    if len(me) != 1 or not marks or (boxes and len(boxes) < len(marks)):
        return None
    h, w, start = len(g), len(g[0]), (next(iter(me)), boxes)
    inside = lambda p: 0 <= p[0] < w and 0 <= p[1] < h and p not in walls  # noqa: E731
    seen, todo = {start}, deque([(start, ())])
    while todo and len(seen) < most:
        (p, bs), way = todo.popleft()
        if (marks <= bs) if boxes else p in marks:
            return list(way)
        for key, (dx, dy) in STEPS.items():
            q, now = (p[0] + dx, p[1] + dy), bs
            if not inside(q):
                continue
            if q in bs:
                r = (q[0] + dx, q[1] + dy)
                if not inside(r) or r in bs:
                    continue
                now = bs - {q} | {r}
            if (q, now) not in seen:
                seen.add((q, now))
                todo.append(((q, now), (*way, key)))
    return None
