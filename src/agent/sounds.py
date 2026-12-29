"""Words that sound alike. The speech recogniser writes "Felix 2140" for "Physics 2140": it cannot see the screen.
This compares what was heard with what is really there. No dictionary, only spelling reduced to rough English sounds."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

_DIGIT = {**{c: str(i) for i, c in enumerate("零一二三四五六七八九")}, "〇": "0", "幺": "1"}
_RULES = ((r"^kn", "n"), (r"^wr", "r"), (r"^ps", "s"), (r"^x", "s"), (r"ph", "f"), (r"gh", ""), (r"tch|ch|sh", "x"), (r"ck", "k"), (r"c(?=[eiy])", "s"),
          (r"[cq]", "k"), (r"x(?=.)|x$", "ks"), (r"z", "s"), (r"v", "f"), (r"th|d", "t"), (r"b", "p"), (r"g|j", "k"))
ALIKE = 0.62
ALIKE_WITH_NUMBER = 0.4                      # enough if the same number stands beside it: "Felix 2140", "PHYSICS 2140"


def digits(text: str) -> str:
    """"二幺四零" -> "2140": three or more digits read out one by one."""
    return re.sub(r"[零〇一二三四五六七八九幺]{3,}", lambda m: "".join(_DIGIT[c] for c in m[0]), text)


def code(word: str) -> str:
    w = re.sub(r"[^a-z]", "", word.lower())
    for pattern, sound in _RULES:
        w = re.sub(pattern, sound, w)
    w = w[:1] + re.sub(r"[aeiouyhw]", "", w[1:])
    return re.sub(r"(.)\1+", r"\1", w)


def alike(a: str, b: str) -> float:
    """0 to 1."""
    x, y = code(a), code(b)
    if not x or not y:
        return 0.0
    same = SequenceMatcher(None, x, y).ratio()
    spelled = SequenceMatcher(None, a.lower(), b.lower()).ratio()
    return 0.75 * same + 0.25 * spelled if x[0] == y[0] else 0.4 * same + 0.4 * spelled


def words(text: str) -> list[str]:
    """Words in Latin letters; "MarlinCampus" is two."""
    return re.findall(r"[A-Z]?[a-z]{2,}|[A-Z]{3,}", re.sub(r"([a-z])([A-Z])", r"\1 \2", text))


def misheard(said: str, there: list[str], most: int = 2) -> dict[str, list[str]]:
    """Heard words that are not on the screen -> what sounds like them there, the most similar first. If a name has the
    same number beside it as was said, that whole name is it."""
    seen = {w.lower(): w for text in there for w in words(text)}
    numbers = set(re.findall(r"\d{3,}", digits(said)))
    same_number = [t for t in dict.fromkeys(there) if numbers & set(re.findall(r"\d{3,}", t))]
    out = {}
    for heard in dict.fromkeys(words(said)):
        if len(heard) < 4 or heard.lower() in seen:
            continue
        hits = [t[:60] for t in same_number if any(alike(heard, w) >= ALIKE_WITH_NUMBER for w in words(t) if len(w) >= 4)][:most]
        if not hits:
            near = sorted(((alike(heard, w), w) for w in seen.values() if len(w) >= 4), reverse=True)
            hits = [w for score, w in near[:most] if score >= ALIKE]
        if hits:
            out[heard] = hits
    return out


_FILLER = re.compile(r"不是|我的意思是|我是说|我说的是|我想|我要|帮我|麻烦|请|你|您|给我|把|给|在|有|叫做|叫|名字|打开|点开|点击|点一下|点|按一下|按|摁|选择|选|找到|找|看看|看|进入|进|去|"
                     r"切换到|切到|切换|关掉|关闭|关|删掉|删了|删|搜索|搜|那个|这个|那|这|一个|一下|里面|里|上面|下面|中间|左边|右边|最上面|的|了|吧|呢|啊|和|网页|页面|标签页?|"
                     r"窗口|按钮|链接|浏览器|edge|chrome|第.个|[一二两三四五]个|整|现在|[\s，。、！？,.!?“”\"]+", re.I)


def on_screen(said: str, names: list[str], most: int = 5) -> list[str]:
    """The user's own words, as they said them, that also stand on the screen. Nothing else from the screen is passed on."""
    plain = [re.sub(r"\s", "", n.lower()) for n in names]
    out = []
    for piece in dict.fromkeys(p.strip() for p in _FILLER.split(said)):
        low = re.sub(r"\s", "", piece.lower())
        if len(low) >= 2 and any(low in n for n in plain):
            out.append(piece)
    return out[:most]


def meant(said: str, name: str) -> str | None:
    """If the name on a page is what was said, or sounds like it: the words of the name that match, spelled as there."""
    heard, there = words(said), words(name)
    if not heard:
        plain = re.sub(r"\W", "", said.lower())
        return said.strip() if len(plain) >= 2 and plain in re.sub(r"\W", "", name.lower()) else None
    found = []
    for h in heard:
        best = max(there, key=lambda w: alike(h, w), default=None)
        if best is None or alike(h, best) < ALIKE:
            return None
        found.append(best)
    return " ".join(dict.fromkeys(found))
