"""What the assistant has learned from this user: words they use, web sites they go to, and ways that worked.

Kept in one file on this computer; the user can see and delete every line in the home window. Never kept: what was
written down, passwords, text that was only read from the screen. A way holds the names of the buttons that were pressed.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .plan import SECRET
from .sounds import ALIKE, alike, meant, words

VERSION = 2                                  # 1 kept what was only heard, and "the first page" as a name: not read any more
WORDS, SITES, WAYS = 40, 60, 60              # how many of each are kept; the least recently used go first
NO = re.compile(r"^\W*(不是|不对|不要|错了|我说的是|不是这个|no\b|wrong)", re.I)
# "the first one", "that page" mean something else every time
VAGUE = re.compile(r"第\s*[一二三四五六七八九十\d]+\s*[个条项页]|最[上下前后]面?|这个|那个|这条|那条|这里|那里|上面|下面|刚才|再|继续|上一|下一|\bfirst\b|\bthis\b|\bthat\b", re.I)
GOES = re.compile(r"^(?:请|帮我|你|再|把|给我|\s)*(?:打开|进入|进|去|上|访问|登录|到)\s*(.+?)(?:的)?(?:官网|网站|网页|主页|首页|页面)?(?:看看|看一下|吧|一下|\s|[，。,.!！])*$")


def key(text: str) -> str:
    return re.sub(r"\W|的|官网|网站|网页|主页|一下|帮我|请", "", text.lower())


class Memory:
    def __init__(self, file: Path, on: bool = True):
        self.file, self.on, self._lock = file, on, threading.Lock()
        self.words: dict[str, float] = {}                    # word -> last used
        self.sites: dict[str, list] = {}                     # key -> [name, address, last used]
        self.ways: dict[str, list] = {}                      # key -> [goal, [moves], last used]
        self._new: list = []                                 # learned from the last task; kept unless the user says it was wrong
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            if data["version"] != VERSION:
                raise ValueError("an older memory")
            known = {str(k): float(v) for k, v in data["words"].items()}
            sites = {str(k): [str(v[0]), str(v[1]), float(v[2])] for k, v in data["sites"].items() if address(str(v[1])) == str(v[1])}
            ways = {str(k): [str(v[0]), [str(m) for m in v[1]], float(v[2])] for k, v in data["ways"].items()}
            self.words, self.sites, self.ways = known, sites, ways
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            pass                             # missing or damaged: start with an empty memory

    def save(self) -> None:
        with self._lock:
            for table, most in ((self.words, WORDS), (self.sites, SITES), (self.ways, WAYS)):
                when = (lambda k: table[k]) if table is self.words else (lambda k: table[k][2])
                for old in sorted(table, key=when)[:max(0, len(table) - most)]:
                    del table[old]
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_suffix(".tmp")
                new.write_text(json.dumps({"version": VERSION, "words": self.words, "sites": self.sites, "ways": self.ways}, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(new, self.file)
            except OSError:
                pass

    # ------------------------------------------------------------ learning
    def heard(self, text: str) -> None:
        """Before a new command: was the last one right? "不是，……" throws away what was learned from it."""
        new, self._new = self._new, []
        if not self.on or NO.match(text):
            return
        for table, name, value in new:
            getattr(self, table)[name] = value
        if new:
            self.save()

    def learn_word(self, said: str, title: str) -> None:
        """A name, spelled as on the page that was reached: "merlin campus" on the page "MarlinCampus" teaches "Marlin Campus".
        What was only heard is never kept, it may be a mishearing."""
        found = {w for h in words(said) if len(h) >= 4 for w in words(title) if len(w) >= 4 and alike(h, w) >= ALIKE}
        name = " ".join(w for w in dict.fromkeys(words(title)) if w in found)
        if self.on and name and not SECRET.search(said + title):
            self._new.append(("words", name[:40], time.time()))

    def learn_site(self, said: str, url: str, title: str) -> None:
        """Only if the page is called what the user said."""
        m, clean = GOES.match(said), address(url)
        name = meant(m[1], title) if m and not VAGUE.search(m[1]) else None
        if self.on and name and clean and len(key(name)) >= 2 and not SECRET.search(said):
            self._new.append(("sites", key(name), [name, clean, time.time()]))

    def learn_way(self, goal: str, moves: list[str]) -> None:
        if self.on and moves and len(moves) <= 8 and len(key(goal)) >= 4 and not VAGUE.search(goal) and not SECRET.search(goal):
            self._new.append(("ways", key(goal), [goal[:80], [m[:80] for m in moves], time.time()]))

    # ------------------------------------------------------------ using
    def site(self, said: str) -> tuple[str, str] | None:
        """(name, address) if the user only wants to go to a place that is known."""
        m = GOES.match(said) if self.on else None
        hit = self.sites.get(key(m[1])) if m else None
        if m and not hit and words(m[1]):    # misheard again, but it sounds like a place that is known
            hit = next((v for v in self.sites.values() if meant(m[1], v[0]) and len(words(v[0])) == len(words(m[1]))), None)
        if hit:
            hit[2] = time.time()
        return (hit[0], hit[1]) if hit else None

    def way(self, goal: str) -> list[str]:
        hit = self.ways.get(key(goal)) if self.on else None
        return hit[1] if hit else []

    def vocabulary(self) -> list[str]:
        return sorted(self.words, key=self.words.get, reverse=True)[:20] if self.on else []

    def lines(self) -> list[tuple[str, str, str]]:
        """(table, key, text) for the home window, latest first."""
        out = [(v, "words", k, f"常说的词：{k}") for k, v in self.words.items()]
        out += [(v[2], "sites", k, f"网站：{v[0]} → {v[1]}") for k, v in self.sites.items()]
        out += [(v[2], "ways", k, f"做法：{v[0]} → {'，'.join(v[1])}") for k, v in self.ways.items()]
        return [(t, k, text) for _, t, k, text in sorted(out, reverse=True)]

    def forget(self, table: str, name: str) -> None:
        getattr(self, table).pop(name, None)
        self.save()

    def forget_all(self) -> None:
        self.words, self.sites, self.ways, self._new = {}, {}, {}, []
        self.save()


def address(url: str) -> str | None:
    """Where a site starts: without anything that may belong to one visit or one account."""
    url = url.strip()
    p = urlsplit(url if "://" in url else "https://" + url)
    try:
        if p.scheme not in ("http", "https") or not p.hostname or "." not in p.hostname or p.username or p.port:
            return None
    except ValueError:
        return None
    if re.search(r"translate\.goog$|webcache|\.proxy\.", p.hostname):
        return None                          # somebody else's copy of a page
    if re.search(r"(^|\.)(google|bing|baidu|duckduckgo)\.", p.hostname) and re.search(r"search|/s$", p.path):
        return None                          # a page of search results is no site
    path = p.path if re.fullmatch(r"(/[A-Za-z][A-Za-z_-]{0,20}){0,2}/?", p.path) else "/"
    return f"https://{p.hostname}{path}" if p.scheme == "https" else f"http://{p.hostname}{path}"
