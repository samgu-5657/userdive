"""Check the benchmark's web pages and target lists against each other, without a browser."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "scripts" / "bench"
PAGES = sorted((BENCH / "pages").glob("*.html"))


class Names(HTMLParser):
    """aria-labels, and the text of buttons and labels without one."""

    def __init__(self):
        super().__init__()
        self.names, self.open, self.canvas = [], None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("aria-label"):
            self.names.append(a["aria-label"])
            self.open = None                      # a <label> around a named control is not a second control
        self.canvas += tag == "canvas" and a.get("aria-label") == "bench-canvas"
        if tag in ("button", "label") and not a.get("aria-label"):
            self.open = ""

    def handle_data(self, data):
        if self.open is not None:
            self.open += data

    def handle_endtag(self, tag):
        if tag in ("button", "label") and self.open is not None:
            self.names.append(self.open.strip())
            self.open = None


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.stem)
def test_page_and_targets_agree(page):
    html = page.read_text(encoding="utf-8")
    seen = Names()
    seen.feed(html)
    assert "<title>__TITLE__</title>" in html and seen.canvas == 1
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//|url\(|@import""", html)
    truth = json.loads(re.search(r'id="truth">(.*?)</script>', html, re.S).group(1))
    width, height = (int(re.search(rf'<canvas[^>]*\b{k}="(\d+)"', html).group(1)) for k in ("width", "height"))
    assert all(x >= 0 and y >= 0 and x + w <= width and y + h <= height for x, y, w, h in truth.values())
    targets = json.loads(page.with_suffix(".targets.json").read_text(encoding="utf-8"))
    assert len({t["phrase"] for t in targets}) == len(targets)
    assert sum(bool(t.get("absent")) for t in targets) >= 4
    for t in targets:
        assert t["scene"] == page.stem and sum(k in t for k in ("is", "extra", "absent")) == 1
        if "extra" in t:
            assert t["extra"] in truth
        if "is" in t and not re.fullmatch(r"3 月 \d+ 日", t["is"]["name"]):        # the calendar is built by script
            assert seen.names.count(t["is"]["name"]) == 1, t["phrase"]


def test_every_scene_has_its_own_name():
    files = [BENCH / "targets.json", BENCH / "notepad.targets.json", *(BENCH / "pages").glob("*.targets.json")]
    owners = {}
    for f in files:
        for t in json.loads(f.read_text(encoding="utf-8")):
            owners.setdefault(t["scene"], set()).add(f.name)
    assert all(len(v) == 1 for v in owners.values())
