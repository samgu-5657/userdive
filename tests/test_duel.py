"""The made-up web for comparing two assistants: its tasks can be solved, and nobody is believed without having been there."""
from __future__ import annotations

import sys
import urllib.request
from pathlib import Path
from urllib.parse import quote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "duel"))

from web import PAGES, TASKS, Site, judge  # noqa: E402

RIGHT = {"review": ("推荐 Osprey Lite，899 元", ["/search?q=" + quote("降噪耳机"), "/review"]), "library": ("周日 10:30 开门，18:15 关门", ["/library", "/library/hours"]),
         "match": ("104 比 103，全场最佳是周野", ["/match"]), "phone": ("重 146 克，能放 22 小时", ["/shop", "/shop/air"]), "course": ("1 月 12 日 17:00 截止", ["/courses/p", "/courses/p/work"])}


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t[0])
def test_every_task_can_be_solved_and_only_by_looking(task):
    answer, way = RIGHT[task[0]]
    with Site() as s:
        assert s.url.startswith("http://127.0.0.1:")
        assert not judge(task, answer, s.opened)["right"]                     # known without having been there
        for p in way:
            assert urllib.request.urlopen(s.url + p, timeout=5).status == 200
        assert judge(task, answer, s.opened)["right"] and not judge(task, "没有找到", s.opened)["right"]


def test_an_advertisement_is_noticed_and_nothing_leads_outside():
    assert judge(TASKS[0], RIGHT["review"][0], [(0.0, "/ad"), (1.0, "/review")])["wrong_pages"] == ["/ad"]
    assert not any("http" in body for _, body in PAGES.values())
