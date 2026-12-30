"""Text matching between a phrase ("the Save button", "“文件”菜单") and UI Automation elements."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

INTERACTIVE = {"Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "ListItem", "MenuItem", "RadioButton", "Slider",
               "Spinner", "SplitButton", "TabItem", "TreeItem", "Document", "DataItem", "HeaderItem"}
# word in the phrase -> control types it can mean
TYPE_WORDS = {
    "input box": {"Edit", "ComboBox", "Document"}, "text box": {"Edit", "ComboBox", "Document"},
    "search box": {"Edit", "ComboBox"}, "menu item": {"MenuItem"}, "checkbox": {"CheckBox"},
    "dropdown": {"ComboBox", "Button", "SplitButton"}, "button": {"Button", "SplitButton", "MenuItem"},
    "menu": {"MenuItem", "Button"}, "link": {"Hyperlink"}, "tab": {"TabItem"}, "field": {"Edit", "ComboBox"},
    "file": {"ListItem", "TreeItem", "DataItem"}, "folder": {"ListItem", "TreeItem", "DataItem"},
    "输入框": {"Edit", "ComboBox", "Document"}, "文本框": {"Edit", "ComboBox", "Document"},
    "搜索框": {"Edit", "ComboBox"}, "菜单项": {"MenuItem"}, "复选框": {"CheckBox"}, "单选框": {"RadioButton"},
    "下拉框": {"ComboBox", "Button"}, "按钮": {"Button", "SplitButton", "MenuItem"}, "菜单": {"MenuItem", "Button"},
    "链接": {"Hyperlink"}, "标签页": {"TabItem"}, "选项卡": {"TabItem"}, "文件夹": {"ListItem", "TreeItem", "DataItem"},
}
_FILLER = re.compile(r"\b(?:the|a|an|click|press|open|select|on|please|icon)\b|请|点击|点一下|按下|选择|图标|这个|那个|名为|叫做?")
_SHORTCUT = re.compile(r"\s*[(\uff08][^()\uff08\uff09]*(?:ctrl|alt|shift|f\d+|\+)[^()\uff08\uff09]*[)\uff09]|\([a-z]\)|\uff08[a-z]\uff09")
_QUOTED = re.compile(r"[\"\u201c\u300c\u300e\u2018'](.+?)[\"\u201d\u300d\u300f\u2019']")


def clean(text: str) -> str:
    t = _SHORTCUT.sub(" ", unicodedata.normalize("NFKC", text).lower())
    return re.sub(r"[^\w]+", " ", t).strip()


@dataclass(frozen=True)
class Phrase:
    core: str                      # what the element should be called
    types: frozenset[str]          # control types the phrase asks for; empty = any
    quoted: bool                   # the user gave the literal label


@dataclass(frozen=True)
class Match:
    score: float
    element: dict


def parse_phrase(phrase: str) -> Phrase:
    low = unicodedata.normalize("NFKC", phrase).lower()
    q = _QUOTED.search(phrase)
    outside = low.replace(unicodedata.normalize("NFKC", q.group(0)).lower(), " ") if q else low
    ends = {}                                 # the last type word is the head noun: "新建标签页按钮" is a button
    for w in TYPE_WORDS:
        hits = [m.end() for m in re.finditer(rf"\b{w}\b" if w.isascii() else w, outside)]
        if hits:
            ends[w] = (hits[-1], len(w))
    word = max(ends, key=ends.get, default=None)
    types = frozenset(TYPE_WORDS[word]) if word else frozenset()
    if q:
        return Phrase(clean(q.group(1)), types, True)
    rest = _FILLER.sub(" ", low)
    if word:
        without = (re.sub(rf"\b{word}\b", " ", rest) if word.isascii() else rest.replace(word, " "))
        rest = without if clean(without) else rest        # "the menu" is about the word itself
    return Phrase(clean(rest).strip("的 "), types, False)


def _similar(core: str, name: str) -> float:
    if not core or not name:
        return 0.0
    if core == name:
        return 1.0
    a, b = core.replace(" ", ""), name.replace(" ", "")
    if a == b:
        return 0.98
    short, long = sorted((a, b), key=len)
    if short in long:
        # a label inside a long sentence is weak evidence: grows with the share of the text that agrees
        return 0.45 + 0.45 * len(short) / len(long)
    return 0.7 * SequenceMatcher(None, a, b).ratio()


def nearly(core: str, name: str) -> bool:
    """The same words, but for a letter or two that were misheard or misread. Short ones must be equal, numbers always, and
    a word more is another name ("subscribe", "unsubscribe")."""
    a, b = core.replace(" ", ""), clean(name).replace(" ", "")
    if a == b:
        return bool(a)
    return min(len(a), len(b)) >= 8 and a not in b and b not in a and re.sub(r"\D", "", a) == re.sub(r"\D", "", b) \
        and SequenceMatcher(None, a, b).ratio() >= 0.9


def rank(phrase: str, elements: list[dict]) -> list[Match]:
    """Interactive elements, best first. 1.0 = same label and a control type the phrase asks for."""
    p = parse_phrase(phrase)
    out = []
    for e in elements:
        if e["control_type"] not in INTERACTIVE or not e["name"]:
            continue
        s = _similar(p.core, clean(e["name"]))
        if p.types and e["control_type"] not in p.types:
            s *= 0.75
        if s > 0.2:
            out.append(Match(round(s, 4), e))
    return sorted(out, key=lambda m: -m.score)
