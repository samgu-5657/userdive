"""Summarize JSON and TXT test reports under reports/runs/ as a Markdown table.

This script is strictly read-only and never modifies any report file.
Files that cannot be decoded or do not contain unambiguous pass/fail/skip
counts are explicitly listed at the end instead of being skipped silently.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from typing import Any

DEFAULT_REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports" / "runs"

_FILENAME_TS_RE = re.compile(r"(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})")
_PYTEST_SUMMARY_RE = re.compile(
    r"^(?:=+\s*)?(?P<body>.+?)\s+in\s+\d+(?:\.\d+)?s(?:\s*\([^)]*\))?(?:\s*=+)?$"
)
_PYTEST_TOKEN_RE = re.compile(
    r"(?<![A-Za-z_])(\d+)\s+(passed|failed|skipped|errors?|xfailed|xpassed|deselected|warnings?)(?![A-Za-z_])"
)
_NO_TESTS_RE = re.compile(r"\bno tests ran\b")

_PYTEST_TYPE_PREFIXES = (
    ("archived_pytest_phase2_live", "pytest_phase2_live"),
    ("pytest_regression", "pytest_regression"),
    ("pytest_safety_fixes", "pytest_safety_fixes"),
    ("pytest_takeover_sim", "pytest_takeover_sim"),
    ("pytest_mock_phase25", "pytest_mock_phase25"),
    ("pytest_launch", "pytest_launch"),
    ("pytest_capture", "pytest_capture"),
    ("pytest_notepad", "pytest_notepad"),
)

_SUPPORTED_SUFFIXES = {".json", ".txt"}


@dataclass(frozen=True)
class ReportRow:
    """Single summarized test report row."""

    test_type: str
    timestamp: str | None
    passed: int
    failed: int
    skipped: int
    filename: str


@dataclass(frozen=True)
class UnparsedFile:
    """A report file that could not be summarized into pass/fail/skip counts."""

    filename: str
    reason: str


@dataclass(frozen=True)
class SummaryResult:
    """Combined summary output for a directory scan."""

    rows: list[ReportRow]
    unparsed: list[UnparsedFile]


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _format_ts_match(match: re.Match[str]) -> str | None:
    try:
        dt = datetime(
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)),
            int(match.group(4)),
            int(match.group(5)),
            int(match.group(6)),
        )
    except ValueError:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def extract_timestamp(filename: str, data: dict[str, Any] | None = None) -> str | None:
    """Extract a human-readable timestamp from report data or filename."""
    if data:
        run_id = data.get("run_id")
        if isinstance(run_id, str):
            match = _FILENAME_TS_RE.search(run_id)
            if match:
                formatted = _format_ts_match(match)
                if formatted:
                    return formatted
        for key in ("session_start", "observer_start"):
            value = data.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                try:
                    return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")
                except (OSError, OverflowError, ValueError):
                    pass
    match = _FILENAME_TS_RE.search(filename)
    if match:
        return _format_ts_match(match)
    return None


def read_text_auto(path: Path) -> str:
    """Read text supporting UTF-8, UTF-8 with BOM, and UTF-16 (with or without BOM)."""
    raw = path.read_bytes()
    if not raw:
        return ""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    if b"\x00" in raw and len(raw) >= 2 and len(raw) % 2 == 0:
        even_zeros = sum(1 for i in range(0, len(raw), 2) if raw[i] == 0)
        odd_zeros = sum(1 for i in range(1, len(raw), 2) if raw[i] == 0)
        half = len(raw) // 2
        if odd_zeros > half * 0.6 and even_zeros < half * 0.2:
            return raw.decode("utf-16-le")
        if even_zeros > half * 0.6 and odd_zeros < half * 0.2:
            return raw.decode("utf-16-be")
    return raw.decode("utf-8")


def _classify_pytest_type(filename: str) -> str:
    stem = Path(filename).stem
    for prefix, label in _PYTEST_TYPE_PREFIXES:
        if stem.startswith(prefix):
            return label
    return "pytest"


def _parse_pytest_text(path: Path, text: str) -> ReportRow | UnparsedFile:
    if not text.strip():
        return UnparsedFile(path.name, "文件为空")

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in reversed(lines):
        match = _PYTEST_SUMMARY_RE.match(line)
        if not match:
            continue
        body = match.group("body").strip()
        tokens = _PYTEST_TOKEN_RE.findall(body)
        if tokens:
            counts = {
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "error": 0,
                "errors": 0,
            }
            recognized_outcome = False
            for num_str, label in tokens:
                if label in counts:
                    counts[label] += int(num_str)
                    recognized_outcome = True
            if recognized_outcome:
                return ReportRow(
                    test_type=_classify_pytest_type(path.name),
                    timestamp=extract_timestamp(path.name),
                    passed=counts["passed"],
                    failed=counts["failed"] + counts["error"] + counts["errors"],
                    skipped=counts["skipped"],
                    filename=path.name,
                )
        if _NO_TESTS_RE.search(body):
            return ReportRow(
                test_type=_classify_pytest_type(path.name),
                timestamp=extract_timestamp(path.name),
                passed=0,
                failed=0,
                skipped=0,
                filename=path.name,
            )

    if path.name.startswith("phase2_demo_live"):
        return UnparsedFile(path.name, "演示运行日志（含预期拦截步骤，未按通过/失败计数）")
    if path.name.startswith("phase25_round1_summary"):
        return UnparsedFile(path.name, "观测摘要文本（不含 pytest 通过/失败统计）")
    return UnparsedFile(path.name, "未找到 pytest 汇总行或文本格式无法识别")


def _explain_non_summary_json(filename: str, data: dict[str, Any]) -> str:
    if "steps" in data and isinstance(data["steps"], dict):
        return "动作明细 JSON（部分 success=false 为预期拦截，未计为失败）"
    if filename.startswith("phase2_live_launch") or (
        "tests" in data and "halted_at_end" in data
    ):
        return "启动测试明细 JSON（不含统一通过/失败计数）"
    if filename.startswith("phase2_live_safety_fixes") or filename.startswith(
        "phase25_live_takeover_sim"
    ):
        return "实机测试明细 JSON（不含统一通过/失败计数，请查看对应 pytest TXT）"
    if "observer_start" in data or "physical_event_counts" in data:
        return "输入观测记录 JSON（不含通过/失败统计）"
    if "decisions_per_s" in data:
        return "游戏速度性能数据 JSON（不含通过/失败统计）"
    if "max_tokens" in data and "rows" in data and "size" in data:
        return "坐标校准数据 JSON（不含通过/失败统计）"
    if "positions" in data and "screen" in data:
        return "截图与坐标实测明细 JSON（不含统一通过/失败计数）"
    if filename.startswith("archived_phase1_live_tests") or (
        "health" in data and "text_chat" in data
    ):
        return "Phase 1 接口实测明细 JSON（不含统一通过/失败计数）"
    return "未识别的 JSON 报告格式"


def _parse_json_report(path: Path) -> ReportRow | UnparsedFile:
    try:
        text = read_text_auto(path)
    except UnicodeDecodeError as exc:
        return UnparsedFile(path.name, f"文本编码无法解码（{exc.reason}）")
    except OSError as exc:
        return UnparsedFile(path.name, f"文件读取失败（{exc.strerror or exc}）")

    if not text.strip():
        return UnparsedFile(path.name, "文件为空")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return UnparsedFile(path.name, f"JSON 解析失败（第 {exc.lineno} 行）")

    if not isinstance(data, dict):
        return UnparsedFile(path.name, "JSON 顶层不是对象")

    ts = extract_timestamp(path.name, data)

    # 1. m2_locate_* JSON: summary.present / summary.absent with n & correct
    summary = data.get("summary")
    if isinstance(summary, dict):
        present = summary.get("present")
        absent = summary.get("absent")
        if (
            isinstance(present, dict)
            and isinstance(absent, dict)
            and _is_int(present.get("n"))
            and _is_int(present.get("correct"))
            and _is_int(absent.get("n"))
            and _is_int(absent.get("correct"))
            and 0 <= present["correct"] <= present["n"]
            and 0 <= absent["correct"] <= absent["n"]
        ):
            mode = data.get("mode")
            test_type = f"m2_locate_{mode}" if isinstance(mode, str) and mode else "m2_locate"
            passed = present["correct"] + absent["correct"]
            failed = (present["n"] - present["correct"]) + (absent["n"] - absent["correct"])
            return ReportRow(
                test_type=test_type,
                timestamp=ts,
                passed=passed,
                failed=failed,
                skipped=0,
                filename=path.name,
            )

    # 2. phase25_manual_takeover_* JSON: passed & total counts
    if _is_int(data.get("passed")) and _is_int(data.get("total")):
        passed = data["passed"]
        total = data["total"]
        if 0 <= passed <= total:
            return ReportRow(
                test_type="phase25_manual_takeover",
                timestamp=ts,
                passed=passed,
                failed=total - passed,
                skipped=0,
                filename=path.name,
            )

    # 3. phase25_round1_trace_* JSON: pytest hook outcomes list
    outcomes = data.get("outcomes")
    if isinstance(outcomes, list) and outcomes:
        valid_outcomes = {"passed", "failed", "skipped", "error"}
        if all(
            isinstance(item, dict) and item.get("outcome") in valid_outcomes
            for item in outcomes
        ):
            passed = sum(1 for item in outcomes if item["outcome"] == "passed")
            failed = sum(
                1 for item in outcomes if item["outcome"] in ("failed", "error")
            )
            skipped = sum(1 for item in outcomes if item["outcome"] == "skipped")
            suite = data.get("suite")
            test_type = (
                f"trace_{suite}" if isinstance(suite, str) and suite else "phase25_round1_trace"
            )
            return ReportRow(
                test_type=test_type,
                timestamp=ts,
                passed=passed,
                failed=failed,
                skipped=skipped,
                filename=path.name,
            )

    return UnparsedFile(path.name, _explain_non_summary_json(path.name, data))


def parse_report_file(path: Path) -> ReportRow | UnparsedFile:
    """Parse a single JSON or TXT report file without modifying it."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        return _parse_json_report(path)
    if suffix == ".txt":
        try:
            text = read_text_auto(path)
        except UnicodeDecodeError as exc:
            return UnparsedFile(path.name, f"文本编码无法解码（{exc.reason}）")
        except OSError as exc:
            return UnparsedFile(path.name, f"文件读取失败（{exc.strerror or exc}）")
        return _parse_pytest_text(path, text)
    return UnparsedFile(path.name, f"不支持的文件扩展名：{suffix or '(无)'}")


def summarize_dir(reports_dir: Path) -> SummaryResult:
    """Scan direct JSON and TXT children of reports_dir and sort rows by date."""
    if not reports_dir.exists():
        raise FileNotFoundError(f"报告目录不存在：{reports_dir}")
    if not reports_dir.is_dir():
        raise NotADirectoryError(f"路径不是目录：{reports_dir}")

    rows: list[ReportRow] = []
    unparsed: list[UnparsedFile] = []

    for entry in sorted(reports_dir.iterdir(), key=lambda p: p.name):
        if not entry.is_file():
            continue
        if entry.suffix.lower() not in _SUPPORTED_SUFFIXES:
            continue
        result = parse_report_file(entry)
        if isinstance(result, ReportRow):
            rows.append(result)
        else:
            unparsed.append(result)

    rows.sort(key=lambda r: (r.timestamp is None, r.timestamp or "", r.filename))
    unparsed.sort(key=lambda u: u.filename)
    return SummaryResult(rows=rows, unparsed=unparsed)


def render_markdown(result: SummaryResult) -> str:
    """Render a SummaryResult into a Chinese Markdown report."""
    total = len(result.rows) + len(result.unparsed)
    lines = [
        "# 测试报告汇总",
        "",
        f"共扫描 {total} 个报告文件：已汇总 {len(result.rows)} 个，无法解析/未汇总 {len(result.unparsed)} 个。",
        "",
    ]

    if result.rows:
        lines.extend(
            [
                "| 测试类型 | 时间 | 通过 | 失败 | 跳过 | 文件名 |",
                "| --- | --- | ---: | ---: | ---: | --- |",
            ]
        )
        for row in result.rows:
            ts = row.timestamp or "-"
            lines.append(
                f"| {row.test_type} | {ts} | {row.passed} | {row.failed} | {row.skipped} | `{row.filename}` |"
            )
    else:
        lines.append("暂无可汇总的测试报告。")

    if result.unparsed:
        lines.extend(
            [
                "",
                "## 无法解析或未汇总的文件",
                "",
            ]
        )
        for item in result.unparsed:
            lines.append(f"- `{item.filename}`：{item.reason}")

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for generating a Markdown summary of test reports."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="汇总 reports/runs/ 下的 JSON 和 TXT 测试报告")
    parser.add_argument(
        "--dir",
        type=Path,
        default=DEFAULT_REPORTS_DIR,
        help="报告目录路径（默认：reports/runs/）",
    )
    args = parser.parse_args(argv)

    result = summarize_dir(args.dir)
    print(render_markdown(result), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
