"""The calculating part of board games."""
import random

import pytest

from games import solvers as s


def test_boards_must_be_rectangles():
    assert s.even(["ab", "cd"]) == [["a", "b"], ["c", "d"]] and s.even([[1, 2]]) == [["1", "2"]]
    assert s.even([["a"], []]) is None and s.even("x") is None and s.even([]) is None and s.even([None]) is None


def test_merging():
    assert s.merge([[2, 2, 0, 0], [0] * 4, [0] * 4, [0] * 4]) in ("left", "right")
    assert s.merge([[2, 4], [4, 2]]) is None and s.merge([["a", "b"], ["c", "d"]]) is None
    assert s._shift(((2, 2, 4), (0, 0, 2), (0, 0, 2)), "down")[0] == ((0, 0, 0), (0, 0, 4), (2, 2, 4))


def test_a_line_is_finished_or_stopped():
    assert s.line(["XX.", "OO.", "..."], "X") == (2, 0)                    # win first
    assert s.line(["X..", "OO.", "X.."], "X") == (2, 1)                    # else do not lose
    assert s.line(["XXX", "OO.", "..."], "X") is None                     # over
    four = [".......", ".......", ".......", "...O...", "...O...", "X.XO.X."]
    assert s.line(four, "X", 4, falls=True) == (3, 2)
    assert s.line(["......."] * 6, "X", 4, falls=True, seconds=0.2) == (3, 5)                            # the middle, on the ground


def test_never_loses_at_tic_tac_toe():
    r = random.Random(1)
    for _ in range(15):
        b, turn = [["."] * 3 for _ in range(3)], r.choice("XO")
        while True:
            free = [(x, y) for x in range(3) for y in range(3) if b[y][x] == "."]
            p = s.line(b, "X") if turn == "X" and free else r.choice(free) if free else None
            if not p:
                break
            b[p[1]][p[0]] = turn
            turn = "O" if turn == "X" else "X"
            rows = ["".join(x) for x in b] + ["".join(c) for c in zip(*b)] + [b[0][0] + b[1][1] + b[2][2], b[0][2] + b[1][1] + b[2][0]]
            assert "OOO" not in rows
            if "XXX" in rows:
                break


@pytest.mark.parametrize("w,h", [(3, 3), (4, 3), (5, 5)])
def test_lamps_go_out(w, h):
    def press(on, x, y):
        for i, j in ((x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= i < w and 0 <= j < h:
                on[j][i] ^= 1
    r = random.Random(w * h)
    for _ in range(10):
        on = [[0] * w for _ in range(h)]
        for _ in range(6):
            press(on, r.randrange(w), r.randrange(h))
        for x, y in s.lamps(["".join(map(str, row)) for row in on]):
            press(on, x, y)
        assert not any(map(any, on))
    assert s.lamps(["1x"]) is None and s.lamps(["1"]) == [(0, 0)] and s.lamps(["10"]) is None


def test_walking_and_pushing():
    assert s.walk(["@ .", "## "]) == ["right", "right"] and s.walk(["@#."]) is None and s.walk(["  "]) is None
    assert s.walk(["@$ ."]) == ["right", "right"]
    assert s.walk(["#####", "#.$@#", "#####"]) == ["left"]
    way = s.walk(["########", "#      #", "# .##$ #", "#  @   #", "#      #", "########"])
    assert way and way[-1] == "up"
