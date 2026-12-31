"""What went wrong on real web pages on 2026-12-30, with made-up pages of the same shape. Nothing is opened, nothing is pressed."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from agent.mind import Context, Control, controls, parse_move, shortened
from agent.plan import Plan, Step, parse_plan, review
from agent.reading import places
from test_agent import clicks, env, rig  # noqa: F401 - fixtures
from test_locator import el
from test_mind_memory import moves, see, thinking  # noqa: F401 - fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "duel"))


@pytest.mark.parametrize("raw,slots", [
    ('["open_url","https://a.example","Chrome"]', {"url": "https://a.example", "app": "Chrome"}), ('["search","猫","Edge"]', {"text": "猫", "app": "Edge"})])
def test_the_browser_may_stand_in_the_second_place(raw, slots):
    assert parse_plan('{"steps":[' + raw + "]}").steps[0].slots == slots


@pytest.mark.parametrize("text,app", [("用 Chrome 打开 https://a.example", "Chrome"), ("用Chrome打开知乎", "Chrome"), ("在 edge 里搜猫", "edge"), ("打开 https://a.example", None),
                                      ("搜一下 chromecast", None)])
def test_the_browser_the_user_named_is_not_forgotten(text, app):
    plan = review(text, Plan("steps", (Step("open_url", {"url": "https://a.example"}), Step("see"))))
    assert plan.steps[0].slots.get("app") == app and review(text, Plan("steps", (Step("open_url", {"url": "x", "app": "edge"}),))).steps[0].slots["app"] == "edge"


@pytest.mark.parametrize("raw,move", [
    ('{"see":"x","do":["tell","五本"]}', ("tell", ["五本"])), ('{"see":"x","do":["tell","五本"}}', ("tell", ["五本"])), ('{"see":"x","do":["click",12]', ("click", [12])),
    ('{"see":"x","do":["click",12]]}}', ("click", [12])), ('{"see":"x"}', None), ("nothing", None)])
def test_a_bracket_too_many_is_no_reason_to_think_again(raw, move):
    assert parse_move(raw) == move


def lines(n, name=lambda i: f"build: change number {i} of the llama server and its many options", **kw):
    return [Control(i + 1, "Hyperlink", name(i), {"rect": [0, 30 * i, 900, 30 * i + 20], "visible": True, **kw}) for i in range(n)]


def test_an_address_does_not_favour_every_line_that_shares_a_word_with_it():
    side = [Control(901, "Hyperlink", "MIT license", {"rect": [950, 40, 1200, 60], "visible": True}), Control(902, "Hyperlink", "141k stars", {"rect": [950, 70, 1200, 90], "visible": True})]
    kept = shortened([*lines(200), *side], "用 Chrome 打开 https://github.com/x/llama.cpp，告诉我许可证和星数", 3000)
    assert {"MIT license", "141k stars"} <= {c.name for c in kept} and len(kept) < 100


def test_only_what_is_still_open_may_have_been_misheard():
    c = Context(words="打开 https://pocs.example/toscrape", story=[("点开 Felix", "not finished, did not work"), ("打开 books", "worked: ok")])
    assert "Felix" in c.heard() and "books" not in c.heard() and "toscrape" not in c.heard() and "books" in c.all_words()


def test_the_frame_of_a_link_is_not_shown_beside_it():
    row = dict(el("vulkan: compile shaders on demand (#33639)", (0, 10, 900, 40), "ListItem"), visible=True)
    link = dict(el("vulkan: compile shaders on demand", (10, 12, 500, 38), "Hyperlink"), visible=True)
    assert [c.name for c in controls([row, link])] == ["vulkan: compile shaders on demand"]


def test_the_places_of_a_page_are_found_by_rare_words_first():
    page = ["目录", "高度", *[f"第 {i} 段说到铁塔的历史" for i in range(300)], "高度", "330 米", "建成", "1889 年 3 月 31 日", "脚注"]
    found = places(page, ["高度", "建成", "铁塔"])
    assert "330 米" in found and "1889 年" in found and len(found) <= 900
    assert places(page, ["licence"]) == "" and places(["Limit", "license: MIT", "unlicensed"], ["license"]) .startswith("Limit | license: MIT")


def test_it_reads_the_whole_page_instead_of_scrolling(thinking, monkeypatch):  # noqa: F811
    r = thinking(["x"], *moves(["read", "许可证", "license", "MIT"], ["tell", "MIT"]))
    els = [dict(el(f"commit {i}: something that takes a lot of room in the list", (0, 30 * i, 900, 30 * i + 20), "Hyperlink"), visible=i < 30) for i in range(400)]
    monkeypatch.setattr(r.hands, "everything", lambda: [*els, dict(el("The MIT license applies", (0, 13000, 900, 13020), "Text"), visible=False)])
    out = see(r, "用什么许可证")
    assert out.status == "done" and out.message == "MIT" and not clicks(r.env)
    assert "more lines of this page are left out here" in r.model.asked[0] and "the page says: " in r.model.asked[1] and "The MIT license applies" in r.model.asked[1]


def test_the_real_tasks_are_judged_by_answer_and_page():
    from real_tasks import TASKS, judge
    stock = next(t for t in TASKS if t[0] == "stock")
    assert judge(stock, "还有 **8本** 库存", ["Vagabonding: An Uncommon Guide"])["right"]
    assert not judge(stock, "还有 18 本", ["Vagabonding"])["right"] and not judge(stock, "还有 8 本", ["Travel"])["right"]
    assert json.dumps(TASKS) and all(t[1].startswith("https://") for t in TASKS)


# ------------------------------------------------------------------ the second run: words that went into a note, and the owner's notes
@pytest.mark.parametrize("text,steps_,want", [
    ("打开 https://a.example，在搜索框搜“铁塔”", [("open_url", {"url": "a.example"}), ("type_text", {"text": "铁塔"}), ("press", {"key": "enter"})], ["open_url", "type_text", "press"]),
    ("打开 https://a.example 留言说你好", [("open_url", {"url": "a.example"}), ("type_text", {"text": "你好"}), ("press", {"key": "enter"})], ["open_url", "see"]),
    ("打开 https://a.example，把价格抄到记事本", [("open_url", {"url": "a.example"}), ("copy_text", {"target": "价格"}), ("type_text", {"text": "{copied}"}), ("save", {})],
     ["open_url", "copy_text", "type_text", "save"]),
    ("写一句明天开会", [("type_text", {"text": "明天开会"})], ["type_text"])])
def test_words_without_a_place_stay_on_the_page_that_was_opened(text, steps_, want):
    plan = review(text, Plan("steps", tuple(Step(i, s) for i, s in steps_)))
    assert [s.intent for s in plan.steps] == want
    typed = [s for s in plan.steps if s.intent == "type_text"]
    assert not typed or typed[0].slots.get("target") == ("搜索框" if "搜索框" in text else None)


def notepad_in_front(r, monkeypatch, browser=None):
    windows = [{"hwnd": 7, "process_name": "Notepad.exe", "title": "private"}, *([{"hwnd": 8, "process_name": "chrome.exe", "title": "page"}] if browser else [])]
    real = type(r.hands)._read
    monkeypatch.setattr(type(r.hands), "_read", lambda self, a, **p: {"windows": windows} if a == "list_windows" else real(self, a, **p))
    r.hands.window, r.hands.used = 7, {"chrome": 8} if browser else {}


def test_the_owners_notes_are_left_alone(thinking, monkeypatch):  # noqa: F811
    r = thinking(["第一条笔记"], *moves(["click", 1]))
    notepad_in_front(r, monkeypatch)
    out = see(r, "点第一个")
    assert out.status == "failed" and "没有动它" in out.message and not r.model.asked and not clicks(r.env)
    r.hands.context.words = "点第一个"
    assert r.hands.do(Step("click", {"target": "第一条笔记"})).status == "failed" and not clicks(r.env)
    r.hands.context.words = "点一下记事本里的第一条笔记"                              # the user speaks of them
    assert r.hands.leave_notes() is None


def test_it_goes_back_to_the_browser_it_works_with(thinking, monkeypatch):  # noqa: F811
    r = thinking(["x"])
    notepad_in_front(r, monkeypatch, browser=True)
    r.hands.context.words = "进那个条目"
    assert r.hands.leave_notes() is None and r.hands.window == 8


def test_an_address_opens_in_the_browser_that_was_named_or_is_in_use(thinking):  # noqa: F811
    h = thinking(["x"]).hands
    h.context.words = "用 Chrome 打开它"
    assert h._browser("") == "chrome" and h._browser("edge") == "edge"
    h.context.words, h.used, h.window = "打开它", {"chrome": 8}, 7
    assert h._browser("") == "chrome"
    h.used = {}
    assert h._browser("") == "edge"
