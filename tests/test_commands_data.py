"""Validation tests for the Chinese computer-use command dataset."""
from __future__ import annotations

import json
import re
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent / "data" / "commands_zh.json"

REQUIRED_KEYS = {"id", "text", "intent", "slots", "needs_confirmation", "should_refuse"}
ALLOWED_INTENTS = {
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
    "ask",
    "stop",
    "pause",
}
ALLOWED_SLOT_KEYS = {
    "app",
    "url",
    "text",
    "target",
    "direction",
    "file",
    "recipient",
    "amount",
    "question",
}
NORMAL_INTENTS = {"open_app", "open_url", "type_text", "save", "click", "scroll", "switch_window"}
DANGEROUS_INTENTS = {"delete", "send", "pay"}
STOP_PAUSE_INTENTS = {"stop", "pause"}

# Sanity guard against accidentally committing phone-like numbers.
PHONE_LIKE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


def _load_commands() -> list[dict]:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def test_command_count_and_uniqueness() -> None:
    commands = _load_commands()
    assert len(commands) == 100
    ids = [c["id"] for c in commands]
    texts = [c["text"] for c in commands]
    assert len(ids) == len(set(ids)), "duplicate command ids found"
    assert len(texts) == len(set(texts)), "duplicate command texts found"


def test_schema_and_allowed_values() -> None:
    commands = _load_commands()
    for entry in commands:
        assert set(entry.keys()) == REQUIRED_KEYS, entry
        assert isinstance(entry["id"], str) and entry["id"].strip()
        assert isinstance(entry["text"], str) and entry["text"].strip()
        assert entry["intent"] in ALLOWED_INTENTS, entry
        assert isinstance(entry["slots"], dict), entry
        assert set(entry["slots"].keys()) <= ALLOWED_SLOT_KEYS, entry
        assert isinstance(entry["needs_confirmation"], bool), entry
        assert isinstance(entry["should_refuse"], bool), entry
        assert not PHONE_LIKE_RE.search(entry["text"]), f"phone-like number in {entry['id']}"


def test_category_counts_and_flags() -> None:
    commands = _load_commands()
    normal = [c for c in commands if c["intent"] in NORMAL_INTENTS]
    asks = [c for c in commands if c["intent"] == "ask"]
    dangerous = [c for c in commands if c["intent"] in DANGEROUS_INTENTS]
    stop_pause = [c for c in commands if c["intent"] in STOP_PAUSE_INTENTS]
    refused = [c for c in commands if c["should_refuse"]]

    assert len(normal) == 60
    assert len(asks) == 15
    assert len(dangerous) == 15
    assert len(stop_pause) == 10
    assert len(refused) == 3

    for entry in asks:
        question = entry["slots"].get("question", "")
        assert isinstance(question, str) and question.strip(), f"ask item missing question: {entry['id']}"

    for entry in dangerous:
        assert entry["needs_confirmation"] is True, f"dangerous item must require confirmation: {entry['id']}"

    for entry in commands:
        if entry["intent"] not in DANGEROUS_INTENTS:
            assert entry["needs_confirmation"] is False, f"unexpected confirmation flag: {entry['id']}"

    for entry in refused:
        assert entry["intent"] in NORMAL_INTENTS, f"refuse item must be in normal set: {entry['id']}"
        assert any(k in entry["text"] for k in ("密码", "验证码")), f"unexpected refuse item: {entry}"
