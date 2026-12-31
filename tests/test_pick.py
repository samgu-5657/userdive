"""Which of several similar things on a page is meant: what the model is told, and what may be pressed. Made-up pages, no real input."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "bench"))

import pick  # noqa: E402
from agent.mind import controls  # noqa: E402
from test_agent import clicks, env, rig, steps  # noqa: E402,F401 - fixtures
from test_mind_memory import moves, thinking  # noqa: E402,F401 - fixture


def told(page):
    return [c.line() for c in controls(pick.elements(page))]


def test_results_are_counted_and_advertisements_are_not():
    lines = told("results")
    assert [x.split("(")[-1] for x in lines if "(result" in x] == ["result 1)", "result 2)", "result 3)", "result 4)"]
    assert "2026 降噪" in next(x for x in lines if "(result 1)" in x) and "大促" in next(x for x in lines if "(ad)" in x)
    assert not [x for x in lines if "详细信息" in x or "该广告" in x] and len([x for x in lines if "图片" in x]) == 1        # noise and frames are left out


def test_a_label_on_one_advertisement_says_nothing_about_the_others():
    """Found on 2026-12-30: everything after the word "广告" was called an advertisement, and the model did not dare to press the result."""
    assert [x.split(" ", 2)[2] for x in told("labels") if "(ad)" in x] == ["降噪耳机清仓，最后一天 (ad)", "耳机批发 (ad)"]


def test_the_same_button_says_what_it_belongs_to():
    assert [x.split("(of: ")[1] for x in told("phones") if "购买" in x] == ["Nova 18 Pro · 钛金属，强得很。)", "Nova 18 · 色彩鲜明。)", "Nova Air · 薄到不可思议。)"]
    assert [x.split("(of: ")[1] for x in told("files") if "删除" in x] == ["report.pdf)", "photo.zip)", "setup.exe)"]
    assert not [x for x in told("english") if "Accept" in x and "(" in x]


def test_a_name_that_is_not_clear_is_looked_up_in_the_page_not_in_the_picture(thinking):  # noqa: F811
    r = thinking(["刷新", "库存", "库房"], steps(("click", {"target": "库"})), *moves(["click", 2]))
    r.hands.locator.grounder = None
    out = r.agent.run("点库")
    assert out.status in ("done", "unsure") and clicks(r.env) and "This move only: press what the user calls" in r.model.asked[1]


def test_a_question_comes_back_to_the_user(thinking):  # noqa: F811
    r = thinking(["购买甲", "购买乙"], steps(("click", {"target": "购买"})), *moves(["ask", "你要甲还是乙？"]))
    out = r.agent.run("点购买")
    assert (out.status, out.message) == ("ask", "你要甲还是乙？") and not clicks(r.env)


@pytest.mark.parametrize("name,says", [("立即购买", True), ("同意并继续", False)])
def test_it_never_slips_from_a_harmless_word_to_a_payment_or_an_agreement(thinking, name, says):  # noqa: F811
    r = thinking([name, "帮助"], steps(("click", {"target": "下一步"})), *moves(["click", 1]), says=says)
    assert r.agent.run("点下一步").status == "failed" and not clicks(r.env)


def test_painted_words_of_a_program_can_be_pressed(thinking):  # noqa: F811
    from test_locator import el
    e = [dict(el("库", (10, 10, 40, 30), "Text"), press=True, visible=True), dict(el("商店", (60, 10, 90, 30), "Text"), visible=True)]
    assert [c.line() for c in controls(e)] == ["1  库", "- 商店"]
