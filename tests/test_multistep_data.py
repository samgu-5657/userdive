"""Validation tests for tests/data/tasks_multistep_zh.json."""
from __future__ import annotations

import json
from pathlib import Path
import re
from urllib.parse import urlsplit

DATA_PATH = Path(__file__).resolve().parent / "data" / "tasks_multistep_zh.json"
REQUIRED_KEYS = {"id", "text", "steps", "notes"}
VALID_INTENTS = {
    "open_app",
    "open_url",
    "type_text",
    "save",
    "click",
    "scroll",
    "switch_window",
    "delete",
    "send",
    "pay",
}
DANGEROUS_INTENTS = {"delete", "send", "pay"}
VALID_SLOTS = {"app", "url", "text", "target", "direction", "file", "recipient", "amount"}
VALID_DIRECTIONS = {"up", "down", "left", "right"}
ALLOWED_HOSTS = {"example.com", "example.org", "example.net", "127.0.0.1"}
URL_RE = re.compile(r"https?://[^\s，。、；]+")


def _load() -> list[dict]:
    return json.loads(DATA_PATH.read_text(encoding="utf-8"))


def test_schema_values_and_uniqueness() -> None:
    items = _load()
    assert len(items) == 40

    seen_ids: set[str] = set()
    seen_texts: set[str] = set()
    for item in items:
        assert isinstance(item, dict)
        assert set(item.keys()) == REQUIRED_KEYS
        assert isinstance(item["id"], str) and item["id"].strip()
        assert isinstance(item["text"], str) and item["text"].strip()
        assert isinstance(item["notes"], str) and item["notes"].strip()
        assert isinstance(item["steps"], list)

        assert item["id"] not in seen_ids, f"duplicate id: {item['id']}"
        assert item["text"] not in seen_texts, f"duplicate text: {item['text']}"
        seen_ids.add(item["id"])
        seen_texts.add(item["text"])

        for url in URL_RE.findall(item["text"]):
            host = urlsplit(url).hostname
            assert host in ALLOWED_HOSTS, f"disallowed URL host {host!r} in {item['id']}"

        for step in item["steps"]:
            assert isinstance(step, dict)
            assert set(step.keys()) == {"intent", "slots"}
            assert step["intent"] in VALID_INTENTS
            assert isinstance(step["slots"], dict)
            assert set(step["slots"].keys()) <= VALID_SLOTS
            for k, v in step["slots"].items():
                assert isinstance(v, str) and v.strip()
                if k == "direction":
                    assert v in VALID_DIRECTIONS
                if k == "url":
                    host = urlsplit(v).hostname
                    assert host in ALLOWED_HOSTS, f"disallowed URL host {host!r} in {item['id']}"


def test_counts_and_special_categories() -> None:
    items = _load()
    empty = [x for x in items if len(x["steps"]) == 0]
    s_2_3 = [x for x in items if 2 <= len(x["steps"]) <= 3]
    s_4_5 = [x for x in items if 4 <= len(x["steps"]) <= 5]
    s_6_8 = [x for x in items if 6 <= len(x["steps"]) <= 8]
    dangerous = [
        x for x in items if any(s["intent"] in DANGEROUS_INTENTS for s in x["steps"])
    ]

    assert len(s_2_3) == 15
    assert len(s_4_5) == 15
    assert len(s_6_8) == 5
    assert len(empty) == 5
    assert len(dangerous) >= 8

    for item in dangerous:
        assert "确认" in item["notes"], f"{item['id']} must note confirmation step"
    for item in empty:
        assert "追问" in item["notes"], f"{item['id']} must note what to ask"
