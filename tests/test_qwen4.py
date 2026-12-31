"""What Qwen4 needs that other models do not: its table on the disk, its own words for how much to think, and no needless steps.
Made-up files; no model is loaded."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.plan import Plan, Step, one_wish, review
from app import models, server
from model_client.thinking import fitted
from test_agent import env, rig  # noqa: F401 - fixtures
from test_mind_memory import moves, see, thinking  # noqa: F401 - fixture

GB = models.GB
QWEN = models.ModelFile(Path("Qwen4-Q3_K-00001-of-00002.gguf"), "Qwen4 35B", "qwen4exp", 38_375_223_776, 41, 2048, table=21_760_487_616, drafts=True)
EYES = models.ModelFile(Path("mmproj.gguf"), "eyes", "clip", 902_822_048, 0, 2048, vision=True)
CARD = 21_458_059_264


def test_the_table_is_not_counted_for_the_graphics_card():
    assert models.layers_that_fit(QWEN, EYES, CARD, int(1.6 * GB)) == models.ALL_LAYERS                  # as measured on the real card
    assert models.layers_that_fit(QWEN, EYES, CARD) == models.ALL_LAYERS
    assert 30 < models.layers_that_fit(QWEN, EYES, CARD, int(3.4 * GB)) < 41
    assert models.layers_that_fit(QWEN, EYES, 8 * GB) < 15


def test_the_last_part_of_such_a_model_is_its_table(tmp_path, monkeypatch):
    for i, n in ((1, 100), (2, 700)):
        (tmp_path / f"q-{i:05d}-of-00002.gguf").write_bytes(b"x" * n)
    header = {"general.architecture": "qwen4exp", "qwen4exp.block_count": 41, "qwen4exp.embedding_length": 2048}
    monkeypatch.setattr(models, "read_header", lambda p: header)
    m = models.look_at(tmp_path / "q-00001-of-00002.gguf")
    assert (m.size, m.table, m.usable) == (800, 700, True)
    header["general.architecture"] = "muse-glimmer"
    assert models.look_at(tmp_path / "q-00001-of-00002.gguf").table == 0           # an ordinary model in two parts
    (tmp_path / "q-00002-of-00002.gguf").unlink()
    assert "还缺 1 个" in models.look_at(tmp_path / "q-00001-of-00002.gguf").problem


def test_it_is_started_in_its_own_way_and_others_as_before():
    line = " ".join(server.command(Path("s.exe"), QWEN, EYES, 41))
    assert "--spec-type draft-mtp" in line
    assert "--spec-type" not in " ".join(server.command(Path("s.exe"), replace(QWEN, drafts=False), EYES, 41))        # a file without that layer
    assert "-lm mmap -lzm on" in line and "--image-min-tokens 1024" in line and "-ngl 41" in line
    other = " ".join(server.command(Path("s.exe"), models.ModelFile(Path("m.gguf"), "Muse", "muse-glimmer", 16 * GB, 52, 1), EYES, 50))
    assert "-lm none" in other and "-lzm" not in other and "min-tokens" not in other and "-c 4096" in other


def test_the_loading_is_measured_although_nothing_is_read(monkeypatch):
    s = server.ModelServer(Path("log"))
    s.state, s.model, s.vision, s._process = "starting", QWEN, EYES, SimpleNamespace()
    monkeypatch.setattr(server, "bytes_read", lambda p: 0)
    monkeypatch.setattr(server, "bytes_mapped", lambda p: 8_758_779_104)
    assert 0.49 < s.progress < 0.51


def test_how_much_to_think_is_said_in_the_model_s_own_words():
    low, ask, begun = {"chat_template_kwargs": {"reasoning_effort": "low"}}, [{"role": "user", "content": "x"}], [{"role": "user", "content": "x"}, {"role": "assistant", "content": "{"}]
    q = lambda m, e: fitted("C:\\models\\Qwen4-35B-A3B.gguf", m, e)["chat_template_kwargs"]  # noqa: E731
    assert q(ask, low) == {"enable_thinking": True, "reasoning_effort": "low"}
    assert q(ask, {"chat_template_kwargs": {"reasoning_effort": "medium"}})["reasoning_effort"] == "low"               # a level it does not know
    assert q(begun, low) == q(ask, None) == {"enable_thinking": False}
    assert fitted("Muse-Glimmer-1.5-30B.gguf", begun, low) is low and fitted("Muse", ask, None) is None
    assert fitted("D:\\Qwen4\\Muse.gguf", ask, low) is low                           # the folder says nothing
    small = lambda m, e: fitted("Qwen3.5-9B-Q4_K_M.gguf", m, e)["chat_template_kwargs"]  # noqa: E731 - knows only on and off
    assert small(ask, None) == small(ask, low) == small(begun, low) == {"enable_thinking": False}
    assert small(ask, {"chat_template_kwargs": {"reasoning_effort": "high"}}) == {"enable_thinking": True}
    assert fitted("Qwen3-VL-8B.gguf", ask, low) is low                                # an older kind, left as it was


@pytest.mark.parametrize("text,first,more", [
    ("去本地的帮助页 http://127.0.0.1:8000/help 看看", "open_url", False), ("敲一下导出图片那个按钮", "click", False), ("打开微信", "open_app", False),
    ("打开 steam 里面的库", "open_app", True), ("我要看任务管理器里哪个程序占内存", "open_app", True), ("点开第一个结果看看讲了什么", "click", True),
    ("打开设置把蓝牙关了", "settings", True), ("下滑到底部看看有没有说明", "scroll", True), ("打开微信给小王发消息", "open_app", True),
    ("是的， 在上面往上滚， 2140", "scroll", True), ("往上滚", "scroll", True), ("打开课程页，物理那门", "open_url", True), ("点开 2140", "click", True), ("open the page and tell me the price", "open_url", True)])
def test_a_second_look_only_if_there_is_something_to_find(text, first, more):
    assert [s.intent for s in review(text, Plan("steps", (Step(first, {}), Step("see")))).steps] == [first, *(["see"] if more else [])]


def test_one_wish_or_more():
    assert one_wish("打开记事本看看") and not one_wish("打开记事本写一句话")
    assert not one_wish("帮我在日历上看看下周二有没有安排") and not one_wish("登录我的学校邮箱")


def test_the_begun_answer_is_put_together_whatever_comes_back():
    from agent.plan import begun
    assert begun('steps":[["save"]]}') == begun('"steps":[["save"]]}') == begun(' {"steps":[["save"]]}') == '{"steps":[["save"]]}'


def test_a_second_slot_without_its_name_is_understood():
    from agent.plan import PlanError, parse_plan
    s = parse_plan('{"steps":[["type_text","昨晚球赛","搜索框"],["press","enter"],["send","小王","你好"]]}').steps
    assert s[0].slots == {"text": "昨晚球赛", "target": "搜索框"} and s[2].slots == {"recipient": "小王", "text": "你好"}
    for bad in ('[["press","enter","x"]]', '[["type_text","a","b","c"]]', '[["type_text","a","b",{"target":"c"}]]'):
        with pytest.raises(PlanError):
            parse_plan('{"steps":' + bad + "}")


# ------------------------------------------------------------------ boards as lists of places, whole pages
def test_a_board_is_put_together_from_places():
    from games.anygame import placed
    d = {"cols": 3, "rows": 2, "cells": [["#", 0, 1], ["@", 1, 0], ["door", 1, 0], ["key", 2, 1]]}
    assert placed(d, " ") == [[" ", "@", " "], ["#", " ", "key"]]                    # the figure stands on the door
    for bad in ({**d, "cols": 0}, {**d, "cells": None}, {**d, "cells": [["#", 3, 0]]}, {**d, "cells": [["#", 0]]}, {**d, "rows": "2"}):
        assert placed(bad, " ") is None


def roomy(*answers):
    """A player with a model that has much room, as Qwen4 has."""
    import json as j

    from test_anygame import player
    p, w, said = player(*[a if isinstance(a, str) else j.dumps(a, ensure_ascii=False) for a in answers])
    p.room = 8192
    p.whole = p.small = 1100
    return p, w


def test_the_first_goal_that_is_still_there_is_gone_to_first():
    board = {"cols": 3, "rows": 2, "cells": [["@", 1, 0], ["key", 0, 0], ["door", 2, 0], ["#", 1, 1]], "order": ["key", "door"], "over": False}
    p, w = roomy(board)
    p.book.family, p.book.goal = "walk", "fetch the key, then the door"
    p._calculated(p.settled())
    assert w.did[0] == ["key", "left"]
    p, w = roomy({**board, "cells": [["@", 1, 0], ["door", 2, 0]]})                 # the key has been fetched
    p.book.family, p.book.goal = "walk", "fetch the key, then the door"
    p._calculated(p.settled())
    assert w.did[0] == ["key", "right"]


def test_a_page_is_shown_whole_if_there_is_room():
    from agent.mind import Context, Control, Mind
    items = [Control(i, "Hyperlink", f"通知 {i} " + "字" * 20, {"rect": [0, 40 * i, 300, 40 * i + 30], "visible": i < 20}) for i in range(1, 151)]
    m = Mind(SimpleNamespace(capabilities=lambda: SimpleNamespace(n_ctx=8192)))
    few = Mind(SimpleNamespace())
    args = (Context(words="找一下"), [], [], "", "通知", items, [], [0, 0, 1000, 900], "找一下")
    assert len(m._fitting(*args)[0]) == 150 and len(few._fitting(*args)[0]) < 110


def test_an_option_is_chosen_by_pressing_it_and_a_page_that_opened_is_named(thinking, monkeypatch):  # noqa: F811
    from test_locator import el
    r = thinking(["课程 2140"], *moves(["click", 1], ["done", "打开了"]))
    title = ["我的课程"]
    monkeypatch.setattr(type(r.hands), "_title", lambda self, h: title[0])
    real = r.hands._click
    monkeypatch.setattr(r.hands, "_click", lambda s: (title.__setitem__(0, "PHYSICS 2140"), real(s))[1])
    see(r, "在上面，往上滚，2140")
    assert "has just opened this" not in r.model.asked[0] and "has just opened this: “PHYSICS 2140”" in r.model.asked[1]
    r = thinking(["x"], *moves(["set", 1, "on"], ["done", "好了"]))
    pressed = []
    monkeypatch.setattr(r.hands, "everything", lambda: [dict(el("深色", (10, 10, 90, 30), "RadioButton"), visible=True)])
    monkeypatch.setattr(r.hands, "_click", lambda s: pressed.append(s["target"]) or __import__("agent.hands", fromlist=["Outcome"]).Outcome("done", ""))
    see(r, "改成深色")
    assert pressed == ["深色"]
