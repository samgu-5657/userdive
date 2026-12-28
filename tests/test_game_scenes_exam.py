"""Marking of the game picture exam: only the last line counts, units do not hide a number."""
from __future__ import annotations

import pytest

from scripts.bench.game_scenes_exam import is_right, numbered, table


@pytest.mark.parametrize("pattern,answer,ok", [
    (r"\b420\b", "420金币", True), (r"\b420\b", "共有420", True), (r"\b42\b", "420", False), (r"\b3\b", "看到 3 件\n5", False),
    (r"左", "背包在右边\n左边", True), (r"没有|无", "没有", True), (r"没有|无", "", False), (r"\b3\b", "不知道", False)])
def test_marking(pattern, answer, ok):
    assert is_right(pattern, answer) is ok


def test_table():
    assert table([{"k": "a", "ok": True}, {"k": "a", "ok": False}, {"k": "b", "ok": True}], "k") == {"a": "1/2", "b": "1/1"}


def test_numbered_answers():
    assert numbered("1. 85%\n**2.** 左\n3、打开门\n5: 没有", 5) == ["85%", "** 左", "打开门", "", "没有"]
    assert numbered("1. 3\n2. 42", 2) == ["3", "42"] and numbered("", 2) == ["", ""]
