"""What a sentence is, as far as rules can tell at once and without the model: only talk, a mere filler, unfinished, something
that comes after the running task, or the running task taken back.

In doubt it is a command: whatever names an action, a place or a correction counts as meant for the assistant.
"""
from __future__ import annotations

import re

# An action somebody could ask for, or a word that corrects or points at something.
_MEANT = re.compile(
    r"点|按|摁|打开|开一?下|关|搜|查|找|切换|切到|回到|返回|回去|滚|翻|拉到|写|输入|填|保存|存|播放|放一?首|音量|声音|静音|大一?点|小一?点|截图|下载|刷新|登录|选|勾|删|发给|发送"
    r"|复制|粘贴|提醒|帮我|给我|替我|最大化|最小化|全屏|退出|启动|运行|继续|再来|重新|试试|用一?下|去一?下"
    r"|不是|不对|错了|而是|上面|下面|左|右|旁边|中间|第.|那个|这个|另一个|里面|前面|后面"
    r"|\b(click|open|close|search|find|scroll|press|type|write|go|back|use|play|pause|select|choose|switch|save|download|refresh|show|try|enter|copy|run|start|not|no|other|next|first|second|third)\b", re.I)
_TALK = re.compile(
    r"[吗呢吧啊呀哇哦嘛耶啦]|什么|怎么|为什么|干嘛|太慢|好慢|慢了|太蠢|好蠢|蠢|没事|没关系|不应该|应该|哈哈|嘿|操|靠|妈的|谢谢|感谢|好的|行了|可以了|真的|觉得|知道|理解|记得"
    r"|\b(ok|okay|thanks?|thank you|wow|hello|hi|yeah|well)\b", re.I)


_FILLER = re.compile(r"(?!\W*你好)(?:我们?|你们?|他们?|她|它|嗯+|呃+|额|哦+|噢|喔|啊+|哎+呀?|唉|诶|欸|嘿+|哈+|那个?|这个?|在那个|就是|然后|对+|好+的?|是的?|行|ok(?:ay)?|oh|um+|uh+|yeah|the|i|a|\W)+", re.I)
_OPEN_END = re.compile(r"(?:在那个|就是|然后|还有|以及|或者|因为|所以|如果|但是|和|跟|把|(?<![现正存实])在|往|向|从|叫"
                       r"|\b(?:the|a|an|to|on|in|at|of|for|with|and|or|my|your|click|open))[\s，,…]*$", re.I)
_AFTER = re.compile(r"^(?:嗯|好的?|那|\s|[，,])*(?:然后|接着(?!做|来)|之后|随后|再(?!见|往|来|试|说|点一|加|写|添|补|多)|还有|另外|顺便|最后|等(?:你|它|这)?.{0,6}(?:完|好)了?(?:以?后|再|就)|做完|弄完|完了(?:以?后|再)|and then\b|then\b|after that\b|also\b)", re.I)
_TAKE_BACK = re.compile(r"(?:哎呀?|唉|呃|嗯|哦|那|还是|就|\s|[，,。.!！~])*(?:算了|不用了?|不要了|不必了?|别弄了|别做了|别点了|别搞了|没事儿?了?|当我没说|不需要了?|never ?mind|forget it|cancel(?: that| it)?)"
                        r"(?:吧|啦|了|哈|谢谢|你|不用了?|别弄了|别做了|没事了?|\s|[，,。.!！~])*", re.I)


_ASKS = re.compile(r"点击|点开|点一?下|按一?下|打开|关掉|关闭|搜索|搜一?下|查一?下|切换|切到|返回|滚动|往[上下]|输入|写上|保存|播放|音量|声音|截图|下载|刷新|提醒我|帮我|给我|停"
                   r"|\b(?:click|open|close|search|scroll|press|type|play|pause|save|download|stop)\b", re.I)


def asks_for_something(text: str) -> bool:
    """Names an action outright. Stricter than names_something, for sounds that hardly come from the user."""
    return bool(_ASKS.search(text))


def names_something(text: str) -> bool:
    """An action, a place on the screen, or a correction."""
    return bool(_MEANT.search(text))


def only_talk(text: str) -> bool:
    return bool(_TALK.search(text)) and not _MEANT.search(text)


def filler(text: str) -> bool:
    """"我", "嗯", "在那个": nothing anybody could answer."""
    return bool(_FILLER.fullmatch(text))


def unfinished(text: str) -> bool:
    """Broken off in the middle: more is coming ("点击那个")."""
    return bool(_OPEN_END.search(text))


def comes_after(text: str) -> bool:
    """Says itself that the running task is to be finished first ("然后保存")."""
    return bool(_AFTER.search(text))


def takes_back(text: str) -> bool:
    """The whole sentence only takes back what was said before ("算了，不用了")."""
    return bool(_TAKE_BACK.fullmatch(text))
