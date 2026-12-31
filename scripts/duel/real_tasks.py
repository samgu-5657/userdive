"""Six small tasks on real, public web pages. Only reading; no sign-in, nothing is sent or bought. The right answers were looked up by
hand on 2026-12-30: they change (a new Python, more stars), so look them up again before a new run."""
from __future__ import annotations

import re

# id, address, what is said, what the answer must contain, a page that must have been opened (part of address or title)
TASKS = [
    ("cheapest", "https://books.toscrape.com", "点进 Travel 分类，告诉我里面最便宜的那本书叫什么、多少钱", r"(?=[\s\S]*Little Dribbling)(?=[\s\S]*23\.21)", r"travel"),
    ("stock", "https://books.toscrape.com", "点进 Travel 分类，再点开 Vagabonding 那本，告诉我还有几本库存", r"(?<!\d)8(?!\d)", r"vagabonding"),
    ("python", "https://www.python.org", "进下载页，告诉我最新的 Python 是哪个版本", r"3\.15\.3", r"download"),
    ("tower", "https://zh.wikipedia.org", "在搜索框搜“埃菲尔铁塔”，进那个条目，告诉我它现在多高、哪一年建成", r"(?=[\s\S]*330)(?=[\s\S]*1889)", r"埃菲尔|艾菲尔|%E5%9F%83|%E8%89%BE"),
    ("licence", "https://github.com/ggml-org/llama.cpp", "告诉我这个项目用什么许可证，大概有多少颗星", r"(?=[\s\S]*MIT)(?=[\s\S]*14[01](?:\.\d)?\s?[kK,]|[\s\S]*14\.\d?\s?万|[\s\S]*14\s?万)", r"llama\.cpp"),
    ("pep", "https://www.bing.com", "在搜索框搜“PEP 8 python”，点开官方那篇，告诉我每行最多多少个字符", r"(?<!\d)79(?!\d)", r"pep-?\s?0*8"),
]


def judge(task, answer: str, seen: list[str]) -> dict:
    """seen: addresses or titles of the pages that were in front."""
    said, there = bool(re.search(task[3], answer or "")), any(re.search(task[4], s, re.I) for s in seen)
    return {"right": said and there, "answer_ok": said, "page_ok": there}
