"""Unit tests for src/speech/normalize.py."""
from __future__ import annotations

import json
from pathlib import Path
import pytest

from speech.normalize import APP_NAME_MAP, NormalizedText, normalize

COMMANDS_PATH = Path(__file__).resolve().parent / "data" / "commands_zh.json"


# Cases that MUST be modified to the expected string (35 cases).
CHANGE_CASES: list[tuple[str, str]] = [
    ("嗯，打开记事本", "打开记事本"),
    ("呃，帮我打开计算器", "帮我打开计算器"),
    ("那个那个打开浏览器", "打开浏览器"),
    ("就是说把文件保存一下", "把文件保存一下"),
    ("嗯，呃，那个那个，打开记事本", "打开记事本"),
    ("打开嗯记事本", "打开记事本"),
    ("帮我呃刷新一下页面", "帮我刷新一下页面"),
    ("保存，就是说，保存一下", "保存，保存一下"),
    ("打开打开记事本", "打开记事本"),
    ("打开打开打开记事本", "打开记事本"),
    ("关闭关闭当前窗口", "关闭当前窗口"),
    ("保存保存一下文档", "保存一下文档"),
    ("点击点击刷新按钮", "点击刷新按钮"),
    ("帮我帮我打开终端", "帮我打开终端"),
    ("请请打开计算器", "请打开计算器"),
    ("把把文件删掉", "把文件删掉"),
    ("打开 example 点 com 斜杠 docs", "打开 example.com/docs"),
    ("访问 example 点 org", "访问 example.org"),
    ("去 example 点 net 斜杠 status", "去 example.net/status"),
    ("打开 三 W 点 example 点 com", "打开 www.example.com"),
    ("打开 3W 点 example 点 org", "打开 www.example.org"),
    ("打开 localhost 冒号三千", "打开 localhost:3000"),
    ("访问 localhost 冒号八千", "访问 localhost:8000"),
    ("访问 localhost 冒号八零八零", "访问 localhost:8080"),
    ("访问 127 点 0 点 0 点 1 冒号八千斜杠 help", "访问 127.0.0.1:8000/help"),
    ("打开 https 冒号斜杠斜杠 example 点 com", "打开 https://example.com"),
    ("打开 http 冒号双斜杠 example 点 org 斜杠 notes", "打开 http://example.org/notes"),
    ("打开 VS 扣的", "打开 VS Code"),
    ("启动微艾斯扣德", "启动VS Code"),
    ("打开维艾斯扣德", "打开VS Code"),
    ("打开艾奇浏览器", "打开Edge 浏览器"),
    ("用埃奇浏览器访问 docs.example.org", "用Edge 浏览器访问 docs.example.org"),
    ("打开克洛姆浏览器", "打开Chrome 浏览器"),
    ("打开派查姆", "打开PyCharm"),
    ("嗯，打开打开 VS 扣的", "打开 VS Code"),
    ("嗯，访问 三 W 点 example 点 com 斜杠 guide", "访问 www.example.com/guide"),
    ("嗯，在记事本里写上：嗯，那个那个今天开会", "在记事本里写上：嗯，那个那个今天开会"),
]

# Cases that MUST remain completely unchanged (30 cases).
UNCHANGED_CASES: list[str] = [
    "帮我看看这个网页",
    "先试试能不能打开",
    "点点看右上角按钮",
    "再等等再继续",
    "我想听听这段说明",
    "查查今天有没有更新",
    "把文件好好保存",
    "慢慢往下滑一点",
    "帮我打开那个东西",
    "点右边那个按钮",
    "切回刚才那个浏览器窗口",
    "三点开会",
    "今天五点下班",
    "斜杠青年是什么意思",
    "冒号后面要加内容",
    "点一下刷新按钮",
    "写上：嗯，呃，那个那个就是说",
    "输入“嗯，打开打开记事本”",
    "打上“VS 扣的”",
    "填嗯，这个测试文本",
    "写一句 example 点 com 斜杠 docs",
    "打开“嗯，测试”文件夹",
    "打开 https://example.com",
    "访问 http://127.0.0.1:8000/help",
    "加载 localhost:3000 预览页面",
    "访问 www.example.com/docs",
    "停停停",
    "谢谢谢谢",
    "帮帮忙把文件找出来",
    "打开记事本看看",
]


@pytest.mark.parametrize("raw,expected", CHANGE_CASES)
def test_normalize_applies_expected_changes(raw: str, expected: str) -> None:
    res = normalize(raw)
    assert isinstance(res, NormalizedText)
    assert isinstance(res.changes, list)
    assert res.text == expected
    assert len(res.changes) >= 1
    # Idempotence: normalizing twice yields the same result with no new changes.
    res2 = normalize(res.text)
    assert res2.text == res.text
    assert res2.changes == []


@pytest.mark.parametrize("raw", UNCHANGED_CASES)
def test_normalize_leaves_valid_and_ambiguous_text_unchanged(raw: str) -> None:
    res = normalize(raw)
    assert res.text == raw
    assert res.changes == []
    res2 = normalize(res.text)
    assert res2.text == raw
    assert res2.changes == []


def test_case_counts_meet_minimum() -> None:
    assert len(CHANGE_CASES) + len(UNCHANGED_CASES) >= 60
    assert len(UNCHANGED_CASES) >= 25


def test_empty_input() -> None:
    res = normalize("")
    assert res.text == ""
    assert res.changes == []


def test_app_name_map_is_exposed_dict() -> None:
    assert isinstance(APP_NAME_MAP, dict)
    assert APP_NAME_MAP["VS 扣的"] == "VS Code"
    assert APP_NAME_MAP["艾奇浏览器"] == "Edge 浏览器"


def test_commands_zh_100_entries_remain_unchanged() -> None:
    commands = json.loads(COMMANDS_PATH.read_text(encoding="utf-8"))
    assert len(commands) == 100
    changed = []
    for item in commands:
        res = normalize(item["text"])
        if res.text != item["text"]:
            changed.append((item["id"], item["text"], res.text, res.changes))
    assert changed == [], f"Unexpected changes on commands_zh.json: {changed}"
