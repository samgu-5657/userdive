"""Her own words in the microphone, and the rules for what a sentence is. Only text, no sound."""
import pytest

from speech.chatter import comes_after, filler, takes_back, unfinished
from speech.echo import without_echo

HERS = "哈哈，别急呀，我正在找那个按钮呢，马上就好。"


@pytest.mark.parametrize("heard,left", [
    ("哈哈别急呀我正在找那个按钮呢马上就好", ""), ("哈哈，别鸡呀，我正在早那个按钮", ""), ("马上就好", ""), ("", ""),
    ("哈哈别急呀打开记事本", "打开记事本"), ("打开记事本", "打开记事本"), ("马上就好 点击右边那个", "点击右边那个"),
    ("不是我说的是选购", "不是我说的是选购"), ("哈哈 click on the continue button", "click on the continue button")])
def test_only_what_is_not_hers_is_left(heard, left):
    assert without_echo(heard, HERS) == left


def test_the_kinds_of_sentences():
    assert all(map(filler, ["我", "嗯嗯", "Okay ok", "在那个", "对对", "好的"])) and not any(map(filler, ["你好", "打开", "继续", "下一个", "ok打开"]))
    assert all(map(unfinished, ["帮我把", "打开微信然后", "click on the", "如果"])) and not any(map(unfinished, ["点击那个", "你在做什么", "现在", "打开记事本"]))
    assert all(map(comes_after, ["然后保存", "再帮我打开微信", "等你弄完再打开微信", "顺便关掉"])) and not any(map(comes_after, ["再往下", "不对，点右边", "打开微信", "再来一次"]))
    assert all(map(takes_back, ["算了，不用了", "没事了", "那不用了谢谢", "never mind"])) and not any(map(takes_back, ["算了点选购", "不用保存", "没事找事"]))
