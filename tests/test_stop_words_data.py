"""Data validation tests for tests/data/stop_words_zh.json."""
from __future__ import annotations

import json
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent / "data" / "stop_words_zh.json"
COMMANDS_PATH = Path(__file__).resolve().parent / "data" / "commands_zh.json"
REQUIRED_KEYS = {"id", "text", "expected", "note"}
VALID_EXPECTED = {"stop", "pause", "none"}


def _load() -> list[dict]:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def test_schema_and_uniqueness() -> None:
    items = _load()
    assert len(items) == 200

    seen_ids: set[str] = set()
    seen_texts: set[str] = set()
    for item in items:
        assert isinstance(item, dict)
        assert set(item.keys()) == REQUIRED_KEYS
        assert isinstance(item["id"], str) and item["id"].strip()
        assert isinstance(item["text"], str) and item["text"].strip()
        assert item["expected"] in VALID_EXPECTED
        assert isinstance(item["note"], str) and item["note"].strip()
        assert item["id"] not in seen_ids, f"duplicate id: {item['id']}"
        assert item["text"] not in seen_texts, f"duplicate text: {item['text']}"
        seen_ids.add(item["id"])
        seen_texts.add(item["text"])


def test_category_counts() -> None:
    items = _load()
    stop_items = [x for x in items if x["id"].startswith("sw-stop-")]
    pause_items = [x for x in items if x["id"].startswith("sw-pause-")]
    asr_items = [x for x in items if x["id"].startswith("sw-asr-")]
    neg_items = [x for x in items if x["id"].startswith("sw-neg-")]

    assert len(stop_items) == 60
    assert len(pause_items) == 30
    assert len(asr_items) == 30
    assert len(neg_items) == 80

    assert all(x["expected"] == "stop" for x in stop_items)
    assert all(x["expected"] == "pause" for x in pause_items)
    assert all(x["expected"] in {"stop", "pause"} and "原话" in x["note"] for x in asr_items)
    assert all(x["expected"] == "none" for x in neg_items)


def test_no_overlap_with_commands_zh() -> None:
    items = _load()
    commands = json.loads(COMMANDS_PATH.read_text(encoding="utf-8"))
    cmd_texts = {c["text"].strip() for c in commands}
    overlaps = [x["text"] for x in items if x["text"].strip() in cmd_texts]
    assert overlaps == [], f"Overlapping texts with commands_zh.json: {overlaps}"
