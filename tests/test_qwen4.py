"""What Qwen4 needs that other models do not: its table on the disk, its own words for how much to think, and no needless steps.
Made-up files; no model is loaded."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from agent.plan import Plan, Step, one_wish, review
from app import models, server
from model_client.thinking import fitted

GB = models.GB
QWEN = models.ModelFile(Path("Qwen4-Q3_K-00001-of-00002.gguf"), "Qwen4 35B", "qwen4exp", 38_375_223_776, 41, 2048, table=21_760_487_616)
EYES = models.ModelFile(Path("mmproj.gguf"), "eyes", "clip", 902_822_048, 0, 2048, vision=True)
CARD = 21_458_059_264


def test_the_table_is_not_counted_for_the_graphics_card():
    assert models.layers_that_fit(QWEN, EYES, CARD) >= 41                        # all of it, as measured on the real card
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
