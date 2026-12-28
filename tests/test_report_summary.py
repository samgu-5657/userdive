"""Unit tests for scripts/report_summary.py using temporary fake report files."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "report_summary.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("report_summary", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rs = _load_module()


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_parse_pytest_utf8_and_utf16(tmp_path: Path) -> None:
    utf8_file = tmp_path / "pytest_launch_20261227_225827.txt"
    utf8_file.write_text("....... [100%]\n7 passed, 15 deselected in 10.38s\n", encoding="utf-8")

    utf16_file = tmp_path / "pytest_regression_20261225_190353.txt"
    utf16_file.write_text(
        "..............s. [100%]\n15 passed, 1 skipped in 3.18s\n",
        encoding="utf-16",
    )

    utf16_fail = tmp_path / "pytest_safety_fixes_20261225_202300.txt"
    utf16_fail.write_text(
        ".........F\n1 failed, 9 passed, 1 error in 2.46s\nEXIT 1\n",
        encoding="utf-16",
    )

    result = rs.summarize_dir(tmp_path)
    assert result.unparsed == []
    assert [r.filename for r in result.rows] == [
        "pytest_regression_20261225_190353.txt",
        "pytest_safety_fixes_20261225_202300.txt",
        "pytest_launch_20261227_225827.txt",
    ]

    reg, safety, launch = result.rows
    assert (reg.test_type, reg.passed, reg.failed, reg.skipped) == ("pytest_regression", 15, 0, 1)
    assert reg.timestamp == "2026-12-25 19:03:53"
    assert (safety.passed, safety.failed, safety.skipped) == (9, 2, 0)
    assert (launch.test_type, launch.passed, launch.failed, launch.skipped) == ("pytest_launch", 7, 0, 0)


def test_parse_pytest_utf16_without_bom(tmp_path: Path) -> None:
    raw = "3 passed in 1.20s\n".encode("utf-16-le")
    path = tmp_path / "pytest_capture_20261226_100000.txt"
    path.write_bytes(raw)

    row = rs.parse_report_file(path)
    assert isinstance(row, rs.ReportRow)
    assert (row.test_type, row.passed, row.failed, row.skipped) == ("pytest_capture", 3, 0, 0)
    assert row.timestamp == "2026-12-26 10:00:00"


def test_parse_pytest_exit_banner_after_summary(tmp_path: Path) -> None:
    path = tmp_path / "pytest_takeover_sim_20261225_203117.txt"
    path.write_text(
        "...\n3 passed in 1.61s\n! _pytest.outcomes.Exit: halted !\n",
        encoding="utf-16",
    )

    row = rs.parse_report_file(path)
    assert isinstance(row, rs.ReportRow)
    assert (row.passed, row.failed, row.skipped) == (3, 0, 0)


def test_parse_json_report_formats(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "m2_locate_combined_20261228_044927.json",
        {
            "run_id": "20261228_044927",
            "mode": "combined",
            "summary": {
                "present": {"n": 35, "correct": 30, "rate": 0.857},
                "absent": {"n": 6, "correct": 5, "rate": 0.833},
            },
        },
    )
    _write_json(
        tmp_path / "phase25_manual_takeover_20261225_221709.json",
        {
            "run_id": "20261225_221709",
            "passed": 6,
            "total": 7,
            "results": [],
        },
    )
    _write_json(
        tmp_path / "phase25_round1_trace_20261225_205022_test_live_actions_1.json",
        {
            "suite": "test_live_actions",
            "outcomes": [
                {"when": "call", "outcome": "passed"},
                {"when": "call", "outcome": "failed"},
                {"when": "setup", "outcome": "skipped"},
                {"when": "call", "outcome": "error"},
            ],
        },
    )

    result = rs.summarize_dir(tmp_path)
    assert result.unparsed == []
    assert [r.filename for r in result.rows] == [
        "phase25_round1_trace_20261225_205022_test_live_actions_1.json",
        "phase25_manual_takeover_20261225_221709.json",
        "m2_locate_combined_20261228_044927.json",
    ]

    trace, manual, locate = result.rows
    assert (trace.test_type, trace.passed, trace.failed, trace.skipped) == (
        "trace_test_live_actions",
        1,
        2,
        1,
    )
    assert (manual.test_type, manual.passed, manual.failed, manual.skipped) == (
        "phase25_manual_takeover",
        6,
        1,
        0,
    )
    assert (locate.test_type, locate.passed, locate.failed, locate.skipped) == (
        "m2_locate_combined",
        35,
        6,
        0,
    )


def test_unreadable_and_non_summary_files_are_listed(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("{not valid json", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("", encoding="utf-8")
    (tmp_path / "bad_bytes.txt").write_bytes(b"\xff\xfe\x00\xd8")
    (tmp_path / "unknown.txt").write_text("just some random log\n", encoding="utf-8")
    _write_json(tmp_path / "array.json", [1, 2, 3])
    _write_json(tmp_path / "phase2_live_actions_20261227_225804.json", {"steps": {"a": {"success": False}}})
    (tmp_path / "ignore.md").write_text("not a report", encoding="utf-8")
    _write_json(
        tmp_path / "archived_m2.json",
        {
            "mode": "vision",
            "summary": {"present": {"n": 2, "correct": 2}, "absent": {"n": 1, "correct": 1}},
        },
    )

    result = rs.summarize_dir(tmp_path)
    assert len(result.rows) == 1
    assert result.rows[0].filename == "archived_m2.json"
    assert result.rows[0].timestamp is None

    unparsed_names = {u.filename for u in result.unparsed}
    assert unparsed_names == {
        "array.json",
        "bad_bytes.txt",
        "broken.json",
        "empty.txt",
        "phase2_live_actions_20261227_225804.json",
        "unknown.txt",
    }

    md = rs.render_markdown(result)
    assert "| 测试类型 | 时间 | 通过 | 失败 | 跳过 | 文件名 |" in md
    assert "## 无法解析或未汇总的文件" in md
    for name in unparsed_names:
        assert f"`{name}`" in md


def test_does_not_modify_files_and_cli_outputs_markdown(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = tmp_path / "pytest_regression_20261227_010203.txt"
    content = "2 passed in 0.12s\n"
    report.write_text(content, encoding="utf-16")
    before_bytes = report.read_bytes()

    exit_code = rs.main(["--dir", str(tmp_path)])
    assert exit_code == 0
    assert report.read_bytes() == before_bytes

    out = capsys.readouterr().out
    assert "# 测试报告汇总" in out
    assert "pytest_regression_20261227_010203.txt" in out


def test_missing_dir_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        rs.summarize_dir(tmp_path / "does_not_exist")
