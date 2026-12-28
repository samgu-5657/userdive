"""Unit tests for scripts/gen_action_docs.py and docs/ACTIONS.md."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sys
import pytest

from executor.actions import ACTIONS, ActionSpec, ParamSpec
from executor.validator import ActionValidator
from screen.coordinate_mapper import Region

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT_PATH = _REPO_ROOT / "scripts" / "gen_action_docs.py"
_DOCS_PATH = _REPO_ROOT / "docs" / "ACTIONS.md"
_JSON_BLOCK_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)


def _load_module():
    spec = importlib.util.spec_from_file_location("gen_action_docs", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


gad = _load_module()


class _FakeScreen:
    """Offline fake screen covering standard 2560x1440 monitor."""

    def __init__(self) -> None:
        self._monitors = [Region(0, 0, 2560, 1440)]

    def virtual_screen(self) -> Region:
        return Region(0, 0, 2560, 1440)

    def monitors(self) -> list[Region]:
        return list(self._monitors)

    def dpi_aware(self) -> bool:
        return True


def test_every_action_has_description_and_example() -> None:
    gad.validate_doc_coverage(ACTIONS)
    assert set(gad.ACTION_DOCS_ZH.keys()) == set(ACTIONS.keys())
    assert set(gad.ACTION_EXAMPLES.keys()) == set(ACTIONS.keys())


def test_all_examples_pass_action_validator() -> None:
    validator = ActionValidator(_FakeScreen())
    content = gad.generate_markdown(ACTIONS)
    blocks = _JSON_BLOCK_RE.findall(content)
    assert len(blocks) == len(ACTIONS)

    seen_actions: set[str] = set()
    for raw_json in blocks:
        payload = json.loads(raw_json)
        validated = validator.validate(payload)
        assert validated.action in ACTIONS
        seen_actions.add(validated.action)

    assert seen_actions == set(ACTIONS.keys())


def test_committed_docs_match_generated_output() -> None:
    assert _DOCS_PATH.exists(), "docs/ACTIONS.md does not exist"
    committed = _DOCS_PATH.read_text(encoding="utf-8")
    generated = gad.generate_markdown(ACTIONS)
    assert committed == generated


def test_missing_action_description_raises_and_exits_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    extra_actions = dict(ACTIONS)
    extra_actions["mystery_action"] = ActionSpec(
        name="mystery_action",
        category="control",
        params={"x": ParamSpec(int)},
        side_effect=False,
        risk="low",
    )

    with pytest.raises(ValueError, match="mystery_action"):
        gad.generate_markdown(extra_actions)

    monkeypatch.setattr(gad, "ACTIONS", extra_actions)
    out_file = tmp_path / "ACTIONS.md"
    code = gad.main(["--output", str(out_file)])
    assert code != 0
    assert not out_file.exists()
    assert "mystery_action" in capsys.readouterr().err
