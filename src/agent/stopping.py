"""Is the user telling the AI to stop or pause? Decided by rules, never by the model: it must be instant and also
work when the model is down.

A sentence is cut at its punctuation. A part counts only if ALL of it is a stop request ("快停下", "把当前任务终止掉"),
so "点一下暂停按钮" or "打开停车场的网页" do not. When in doubt while a task runs, stopping is the harmless mistake.
"""
from __future__ import annotations

import re

_WORK = r"(?:任务|操作|步骤|执行|动作|运行|工作|程序|控制)"
_WHICH = r"(?:所有|全部|当前|目前|正在|现在|这一?[轮个次]|自动|的)*"
_LEAD = (r"(?:请|麻烦|快点?|马上|立刻|立即|赶紧|赶快|先|暂时|帮我|给我|替我|我说|你|都|全部|紧急|嗯|呃|哎呀?|喂|哦|啊|那个"
         r"|好了|不对|算了|我接手了|我来|把?" + _WHICH + _WORK + r")*")
_TAIL = (r"(?:掉|住|我|刚才|一下下?|一会儿?|了|吧|啊|呀|嘛|哦|啦|再|往下|走|做|继续|急|点|动|弄|手|" + _WHICH + _WORK
         + r"|[一二两三几]?(?:秒|分)钟?|" + r"[一二两三几半]?个?小时)*")
_NO = r"(?:别|不要|不用|甭)(?:再|替我|帮我|继续)*(?:动|点|弄|做|继续|往下|走|控制|操作|执行)"
_STOP = r"(?:停(?!顿)(?:下来?|止|住|掉|手)?|住手|终止|中止|打住|放手|结束|取消|不做|够|" + _NO + r"|stop)"
_PAUSE = r"(?:暂停|(?:稍|再)?等(?:一?等|一下下?|会儿?)|稍等|先等|挂起|歇(?:一?歇|一下|会儿?|一会儿?)|停顿|缓一?缓|慢点|别急|pause)"
_IS_STOP = re.compile(f"(?:{_LEAD}{_STOP}{_TAIL})+", re.I)
_IS_PAUSE = re.compile(f"(?:{_LEAD}{_PAUSE}{_TAIL})+", re.I)
_IS_LEAD = re.compile(_LEAD, re.I)
_CUT = re.compile(r"[\s,，。.!！?？;；、~～—…-]+")
# What recognisers write for these words. Used only while a task runs, and only if the whole part then is a request.
_SOUNDS = [(re.compile(a), b) for a, b in (
    (r"[占赞站战暂展][停挺听亭廷庭]", "暂停"), (r"[挺听亭廷庭]", "停"), (r"[主助住注][手守首]", "住手"), (r"[中终][指纸止址]", "终止"),
    (r"别[冻洞栋]", "别动"), (r"[取曲去][销肖]", "取消"), (r"[凳灯登]一下", "等一下"), (r"[凳灯登]等", "等等"), (r"挂[气器]", "挂起"))]


def _judge(text: str) -> str | None:
    parts = [p for p in _CUT.split(text.strip()) if p and len(p) <= 25]
    if any(_IS_STOP.fullmatch(p) for p in parts):
        return "stop"
    rest = [p for p in parts if not _IS_LEAD.fullmatch(p)]            # "嗯，先暂停": the first part says nothing
    return "pause" if rest and _IS_PAUSE.fullmatch(rest[0]) else None


def quick_command(text: str, running: bool = False) -> str | None:
    """"stop", "pause" or None. running: a task is being carried out right now, so listen more eagerly."""
    kind = _judge(text)
    if kind is None and running:
        for pattern, word in _SOUNDS:
            text = pattern.sub(word, text)
        kind = _judge(text)
    return kind
