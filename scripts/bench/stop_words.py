"""Evaluate agent.quick_command (--running: as while a task runs) against tests/data/stop_words_zh.json.

Read-only benchmark script: prints per-category accuracy and every mismatch without
modifying src/agent.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from agent import quick_command  # noqa: E402

DATA_PATH = ROOT / "tests" / "data" / "stop_words_zh.json"
CATEGORY_LABELS: dict[str, str] = {
    "sw-stop-": "停止",
    "sw-pause-": "暂停",
    "sw-asr-": "语音误识别",
    "sw-neg-": "不应触发",
}


def _category(item_id: str) -> str:
    for prefix, label in CATEGORY_LABELS.items():
        if item_id.startswith(prefix):
            return label
    return "其他"


def main() -> int:
    items = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    stats: dict[str, list[int]] = {}
    mismatches: list[tuple[dict, str]] = []
    total_ok = 0

    for item in items:
        pred_raw = quick_command(item["text"], running="--running" in sys.argv)
        pred = pred_raw if pred_raw is not None else "none"
        cat = _category(item["id"])
        bucket = stats.setdefault(cat, [0, 0])
        bucket[1] += 1
        if pred == item["expected"]:
            bucket[0] += 1
            total_ok += 1
        else:
            mismatches.append((item, pred))

    print(f"总计：{total_ok}/{len(items)}")
    for label in CATEGORY_LABELS.values():
        if label in stats:
            ok, total = stats[label]
            print(f"- {label}：{ok}/{total}")
    if "其他" in stats:
        ok, total = stats["其他"]
        print(f"- 其他：{ok}/{total}")

    print(f"\n不一致条目（共 {len(mismatches)} 条）：")
    for item, pred in mismatches:
        print(
            f"[{item['id']}] 预期={item['expected']} 实际={pred} "
            f"文本={item['text']} （{item['note']}）"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
