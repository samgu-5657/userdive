"""Unit tests for the standalone HTML benchmark pages in scripts/bench/pages/."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

PAGES_DIR = Path(__file__).resolve().parents[1] / "scripts" / "bench" / "pages"
EXPECTED_PAGES = ("image_editor", "music_player", "mail", "game_menu")

EXTERNAL_URL_RE = re.compile(
    r"""(?:https?:|ftp:|//)[^\s"'<>)]+""",
    re.IGNORECASE,
)


class _PageInspector(HTMLParser):
    """Collect structural facts from a benchmark HTML page using only stdlib."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.titles: list[str] = []
        self._in_title = False
        self._in_button = False
        self._btn_attrs: dict[str, str] = {}
        self._btn_has_svg = False
        self._btn_text_parts: list[str] = []
        self._in_svg = 0
        self.buttons: list[dict] = []
        self.canvases: list[dict[str, str]] = []
        self.external_attrs: list[tuple[str, str, str]] = []
        self._in_truth_script = False
        self.truth_scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        for k, v in attr_map.items():
            if k in {"src", "href", "action", "poster", "data", "xlink:href"}:
                val = v.strip()
                if val.startswith(("http://", "https://", "//", "ftp://")):
                    self.external_attrs.append((t, k, val))
        if t == "title":
            self._in_title = True
        elif t == "button":
            self._in_button = True
            self._btn_attrs = attr_map
            self._btn_has_svg = False
            self._btn_text_parts = []
        elif t == "svg":
            self._in_svg += 1
            if self._in_button:
                self._btn_has_svg = True
        elif t == "canvas":
            self.canvases.append(attr_map)
        elif t == "script" and attr_map.get("id") == "truth" and attr_map.get("type") == "application/json":
            self._in_truth_script = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        elif t == "svg" and self._in_svg > 0:
            self._in_svg -= 1
        elif t == "button" and self._in_button:
            self.buttons.append({
                "attrs": self._btn_attrs,
                "aria_label": self._btn_attrs.get("aria-label", "").strip(),
                "has_svg": self._btn_has_svg,
                "text": "".join(self._btn_text_parts).strip(),
            })
            self._in_button = False
            self._btn_attrs = {}
            self._btn_has_svg = False
            self._btn_text_parts = []
        elif t == "script" and self._in_truth_script:
            self._in_truth_script = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.titles.append(data)
        if self._in_button and self._in_svg == 0:
            self._btn_text_parts.append(data)
        if self._in_truth_script:
            self.truth_scripts.append(data)


def _parse_page(name: str) -> tuple[str, _PageInspector]:
    html_path = PAGES_DIR / f"{name}.html"
    assert html_path.is_file(), f"missing page: {html_path}"
    raw = html_path.read_text(encoding="utf-8")
    parser = _PageInspector()
    parser.feed(raw)
    return raw, parser


def _parse_truth(parser: _PageInspector) -> dict[str, list[int | float]]:
    assert len(parser.truth_scripts) == 1, "expected exactly one #truth JSON script"
    truth = json.loads(parser.truth_scripts[0])
    assert isinstance(truth, dict)
    return truth


def _rects_overlap(a: list[int | float], b: list[int | float]) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


def test_all_expected_files_exist() -> None:
    for name in EXPECTED_PAGES:
        assert (PAGES_DIR / f"{name}.html").is_file()
        assert (PAGES_DIR / f"{name}.targets.json").is_file()


def test_title_placeholder_and_no_external_resources() -> None:
    for name in EXPECTED_PAGES:
        raw, parser = _parse_page(name)
        assert "".join(parser.titles).strip() == "__TITLE__", name
        assert not parser.external_attrs, f"{name} has external attrs: {parser.external_attrs}"
        # Strip JS line comments just in case, then scan for any URL schemes.
        no_line_comments = re.sub(r"^\s*//.*$", "", raw, flags=re.MULTILINE)
        hits = [m.group(0) for m in EXTERNAL_URL_RE.finditer(no_line_comments)]
        assert not hits, f"{name} contains external URLs: {hits}"
        assert "?theme=" in raw or 'get("theme")' in raw, f"{name} missing ?theme= switch"
        assert 'data-theme="dark"' in raw, f"{name} missing dark theme styles"


def test_icon_only_buttons_minimum_and_unique_labels() -> None:
    for name in EXPECTED_PAGES:
        _, parser = _parse_page(name)
        icon_buttons = [
            b for b in parser.buttons
            if b["has_svg"] and b["text"] == "" and b["aria_label"]
        ]
        assert len(icon_buttons) >= 15, f"{name} has only {len(icon_buttons)} icon-only buttons"
        labels = [b["aria_label"] for b in icon_buttons]
        assert len(labels) == len(set(labels)), f"{name} has duplicate icon button aria-labels"


def test_canvas_unscaled_and_truth_valid() -> None:
    for name in EXPECTED_PAGES:
        raw, parser = _parse_page(name)
        assert len(parser.canvases) == 1, f"{name} must have exactly one canvas"
        cv = parser.canvases[0]
        assert cv.get("role") == "img", name
        assert cv.get("aria-label") == "bench-canvas", name
        cw = int(cv["width"])
        ch = int(cv["height"])
        assert cw > 0 and ch > 0
        # Ensure canvas has no CSS scaling via inline style or stylesheet rules.
        inline_style = cv.get("style", "").lower()
        assert "width" not in inline_style and "height" not in inline_style and "transform" not in inline_style
        canvas_css_blocks = re.findall(r"canvas[^{]*\{([^}]*)\}", raw, flags=re.IGNORECASE)
        for block in canvas_css_blocks:
            low = block.lower()
            assert not re.search(r"\b(max-)?(width|height)\s*:", low), f"{name} scales canvas via CSS: {block}"
            assert "transform" not in low, f"{name} transforms canvas via CSS: {block}"

        truth = _parse_truth(parser)
        assert len(truth) >= 5, f"{name} needs at least 5 canvas truth buttons"
        items = list(truth.items())
        for key, rect in items:
            assert isinstance(rect, list) and len(rect) == 4, (name, key, rect)
            x, y, w, h = rect
            assert w > 0 and h > 0, (name, key, rect)
            assert 0 <= x and x + w <= cw and 0 <= y and y + h <= ch, (name, key, rect, cw, ch)
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                assert not _rects_overlap(items[i][1], items[j][1]), (name, items[i][0], items[j][0])


def test_targets_match_page_elements_and_truth() -> None:
    for name in EXPECTED_PAGES:
        _, parser = _parse_page(name)
        truth = _parse_truth(parser)
        targets_path = PAGES_DIR / f"{name}.targets.json"
        targets = json.loads(targets_path.read_text(encoding="utf-8"))
        assert isinstance(targets, list) and len(targets) >= 20, f"{name} needs >= 20 targets"

        button_labels = [b["aria_label"] or b["text"] for b in parser.buttons]
        absent_count = 0
        seen_phrases: set[str] = set()
        for entry in targets:
            assert entry.get("scene") == name, (name, entry)
            phrase = entry.get("phrase", "").strip()
            assert phrase, (name, entry)
            assert phrase not in seen_phrases, f"{name} duplicate phrase: {phrase}"
            seen_phrases.add(phrase)

            if entry.get("absent"):
                absent_count += 1
                assert "is" not in entry and "extra" not in entry, (name, entry)
            elif "extra" in entry:
                assert entry["extra"] in truth, f"{name} missing truth key: {entry['extra']}"
            elif "is" in entry:
                spec = entry["is"]
                assert spec.get("control_type") == "Button", (name, entry)
                target_name = spec.get("name", "")
                assert target_name, (name, entry)
                # Description must sound human and not copy aria-label verbatim.
                assert phrase != target_name, f"{name} phrase copies aria-label verbatim: {phrase}"
                matches = [lbl for lbl in button_labels if lbl == target_name]
                assert matches, f"{name} target not found on page: {target_name}"
                if not entry.get("any"):
                    assert len(matches) == 1, f"{name} target matches {len(matches)} buttons: {target_name}"
            else:
                raise AssertionError(f"{name} invalid target entry: {entry}")

        assert absent_count == 4, f"{name} expected exactly 4 absent targets, got {absent_count}"
