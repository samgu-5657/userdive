"""Is this only talk, said near the microphone while a task runs? Then it must not take the place of a command.

Decided by rules, at once and without the model, which is busy with the task. In doubt it is no chatter: whatever names an
action, a place or a correction counts as meant for the assistant.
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


def only_talk(text: str) -> bool:
    return bool(_TALK.search(text)) and not _MEANT.search(text)
