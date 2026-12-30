"""Her own voice comes back through the microphone. What was heard while she was reading aloud is compared with what she was
reading: the part that is hers is taken out, and what is left was said by somebody in the room.

Words are compared, not sound: that needs no echo canceller and works with loudspeakers as well as with headphones. The
recogniser writes some of her words wrongly, so a short stretch that does not fit counts as hers too.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .chatter import names_something

_UNIT = re.compile(r"[a-z0-9']+|[\u4e00-\u9fff]", re.I)
SURE = 4                                     # so many words in a row that she did not say: somebody else speaks
LIKELY = 2                                   # enough if they name an action ("打开", "别说了")


def units(text: str) -> list[str]:
    """Chinese characters and whole Latin words."""
    return _UNIT.findall(text.lower())


def without_echo(heard: str, spoken: str) -> str:
    """What is left of heard after her own words are taken out; "" if all of it may be hers."""
    marks = [(m.group().lower(), m.start(), m.end()) for m in _UNIT.finditer(heard)]
    h, s = [m[0] for m in marks], units(spoken)
    if not s:
        return heard
    hers = [False] * len(h)
    at = 0
    for a, b, n in SequenceMatcher(None, h, s, autojunk=False).get_matching_blocks():
        gap = a - at                                       # did not match: misheard, unless it is long or asks for something
        if 0 < gap and not _somebody(heard[marks[at][1]:marks[a - 1][2]], gap):
            hers[at:a] = [True] * gap
        if n == 1 and len(h) > 3 and 0 < a < len(h) - 1 and not hers[a - 1]:
            pass                                           # one common character in the middle of somebody's words proves nothing
        else:
            hers[a:a + n] = [True] * n
        at = a + n
    rest = [i for i, x in enumerate(hers) if not x]
    if not rest:
        return ""
    return heard[marks[rest[0]][1]:marks[rest[-1]][2]] if _somebody(heard[marks[rest[0]][1]:marks[rest[-1]][2]], len(rest)) else ""


def _somebody(piece: str, n: int) -> bool:
    return n >= SURE or (n >= LIKELY and names_something(piece))
