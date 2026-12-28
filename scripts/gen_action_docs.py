"""Generate docs/ACTIONS.md from src/executor/actions.py (ACTIONS).

Chinese descriptions and JSON examples live in ACTION_DOCS_ZH and
ACTION_EXAMPLES below. If ACTIONS gains an action that is missing a Chinese
description or example, this script raises an error and exits non-zero.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from executor.actions import ACTIONS, ActionSpec, ParamSpec  # noqa: E402

DEFAULT_OUTPUT = REPO_ROOT / "docs" / "ACTIONS.md"

CATEGORY_TITLES_ZH: dict[str, str] = {
    "mouse": "鼠标操作（mouse）",
    "keyboard": "键盘操作（keyboard）",
    "window": "窗口操作（window）",
    "app": "应用操作（app）",
    "uia": "界面自动化（uia）",
    "screen": "屏幕截图（screen）",
    "file": "文件操作（file）",
    "control": "流程控制（control）",
}

RISK_LABELS_ZH: dict[str, str] = {
    "low": "低（low）",
    "medium": "中（medium）",
    "high": "高（high，非自有窗口需确认）",
}

ACTION_DOCS_ZH: dict[str, str] = {
    # mouse
    "move": "将鼠标光标移动到指定坐标位置。",
    "click": "在指定坐标处点击鼠标按键，可设置按键类型和点击次数。",
    "double_click": "在指定坐标处双击鼠标按键。",
    "right_click": "在指定坐标处单击鼠标右键。",
    "drag": "从起始坐标按住鼠标按键并拖动到目标坐标。",
    "scroll": "在指定坐标处滚动鼠标滚轮，支持垂直和水平方向。",
    "mouse_down": "按下指定鼠标按键并保持按住状态。",
    "mouse_up": "松开指定的鼠标按键。",
    # keyboard
    "type_text": "输入一段非空文本，可指定输入间隔和输入方式。",
    "press": "按下并松开单个按键，可重复指定次数。",
    "key_down": "按下指定按键并保持按住状态。",
    "key_up": "松开指定的按键。",
    "hotkey": "按顺序同时按下 1 到 4 个组合键。",
    # window
    "list_windows": "列出当前可见的窗口信息，默认不包含无标题窗口。",
    "get_active_window": "获取当前处于前台焦点的活动窗口信息。",
    "get_window_bounds": "查询指定窗口句柄的位置和尺寸边界。",
    "focus_window": "将指定窗口切到前台并获取焦点。",
    "minimize_window": "最小化指定窗口。",
    "maximize_window": "最大化指定窗口。",
    "restore_window": "将最小化或最大化的窗口还原。",
    "move_window": "移动指定窗口并调整其宽度和高度。",
    "close_window": "关闭指定窗口。",
    # app
    "launch_application": "启动配置中允许的应用程序，可附带命令行参数。",
    "find_application": "查找指定应用 ID 对应的程序路径和来源。",
    "is_application_running": "检查指定应用当前是否正在运行。",
    "activate_application": "激活并切换到正在运行的指定应用窗口。",
    # uia
    "uia_find": "在指定窗口内按名称、自动化 ID、控件类型或类名查找界面控件。",
    "uia_tree": "读取指定窗口的 UI Automation 控件树。",
    "uia_snapshot": "采集指定窗口的 UI Automation 元素快照。",
    "uia_get_state": "读取指定界面控件的当前状态信息。",
    "uia_get_text": "读取指定界面控件的文本内容。",
    "uia_invoke": "调用指定界面控件的默认触发操作（如点击按钮）。",
    "uia_select": "选中指定的界面控件（如列表项或标签页）。",
    "uia_set_value": "设置指定界面控件的值（如向输入框写入文本）。",
    "uia_focus": "将键盘焦点设置到指定的界面控件。",
    "uia_click": "定位指定界面控件并执行鼠标点击。",
    # screen
    "screenshot": "截取整个屏幕、指定窗口区域或指定矩形区域的画面。",
    # file
    "file_list": "列出允许目录下匹配通配符的文件和子目录。",
    "file_find": "在指定根目录内按通配符查找文件。",
    "file_create_folder": "在允许目录下创建新文件夹。",
    "file_copy": "将文件从源路径复制到目标路径（仅限允许目录）。",
    "file_move": "将文件从源路径移动到目标路径（仅限允许目录）。",
    "file_rename": "重命名指定文件或文件夹（仅限允许目录）。",
    "file_open_in_explorer": "在资源管理器中打开或定位指定路径。",
    # control
    "wait": "等待指定的毫秒数，不产生桌面副作用。",
}

ACTION_EXAMPLES: dict[str, dict[str, Any]] = {
    # mouse
    "move": {"action": "move", "parameters": {"x": 800, "y": 450}},
    "click": {"action": "click", "parameters": {"x": 800, "y": 450, "button": "left", "clicks": 1}},
    "double_click": {"action": "double_click", "parameters": {"x": 800, "y": 450}},
    "right_click": {"action": "right_click", "parameters": {"x": 800, "y": 450}},
    "drag": {
        "action": "drag",
        "parameters": {"x": 200, "y": 200, "end_x": 600, "end_y": 400, "duration_ms": 300},
    },
    "scroll": {"action": "scroll", "parameters": {"x": 800, "y": 450, "amount": -3}},
    "mouse_down": {"action": "mouse_down", "parameters": {"button": "left"}},
    "mouse_up": {"action": "mouse_up", "parameters": {"button": "left"}},
    # keyboard
    "type_text": {"action": "type_text", "parameters": {"text": "你好，世界", "method": "auto"}},
    "press": {"action": "press", "parameters": {"key": "enter", "repeat": 1}},
    "key_down": {"action": "key_down", "parameters": {"key": "shift"}},
    "key_up": {"action": "key_up", "parameters": {"key": "shift"}},
    "hotkey": {"action": "hotkey", "parameters": {"keys": ["ctrl", "s"]}},
    # window
    "list_windows": {"action": "list_windows", "parameters": {"include_untitled": False}},
    "get_active_window": {"action": "get_active_window", "parameters": {}},
    "get_window_bounds": {"action": "get_window_bounds", "parameters": {"hwnd": 123456}},
    "focus_window": {"action": "focus_window", "parameters": {"hwnd": 123456}},
    "minimize_window": {"action": "minimize_window", "parameters": {"hwnd": 123456}},
    "maximize_window": {"action": "maximize_window", "parameters": {"hwnd": 123456}},
    "restore_window": {"action": "restore_window", "parameters": {"hwnd": 123456}},
    "move_window": {
        "action": "move_window",
        "parameters": {"hwnd": 123456, "x": 100, "y": 100, "width": 1280, "height": 720},
    },
    "close_window": {"action": "close_window", "parameters": {"hwnd": 123456}},
    # app
    "launch_application": {"action": "launch_application", "parameters": {"app_id": "notepad"}},
    "find_application": {"action": "find_application", "parameters": {"app_id": "notepad"}},
    "is_application_running": {"action": "is_application_running", "parameters": {"app_id": "notepad"}},
    "activate_application": {"action": "activate_application", "parameters": {"app_id": "notepad"}},
    # uia
    "uia_find": {
        "action": "uia_find",
        "parameters": {"hwnd": 123456, "name": "保存", "control_type": "Button"},
    },
    "uia_tree": {"action": "uia_tree", "parameters": {"hwnd": 123456, "max_depth": 4}},
    "uia_snapshot": {"action": "uia_snapshot", "parameters": {"hwnd": 123456, "max_elements": 1000}},
    "uia_get_state": {
        "action": "uia_get_state",
        "parameters": {"hwnd": 123456, "name": "确定", "control_type": "Button"},
    },
    "uia_get_text": {
        "action": "uia_get_text",
        "parameters": {"hwnd": 123456, "control_type": "Document"},
    },
    "uia_invoke": {
        "action": "uia_invoke",
        "parameters": {"hwnd": 123456, "name": "确定", "control_type": "Button"},
    },
    "uia_select": {
        "action": "uia_select",
        "parameters": {"hwnd": 123456, "name": "设置", "control_type": "TabItem"},
    },
    "uia_set_value": {
        "action": "uia_set_value",
        "parameters": {"hwnd": 123456, "control_type": "Edit", "value": "示例文本"},
    },
    "uia_focus": {
        "action": "uia_focus",
        "parameters": {"hwnd": 123456, "control_type": "Edit"},
    },
    "uia_click": {
        "action": "uia_click",
        "parameters": {"hwnd": 123456, "name": "打开", "control_type": "Button", "button": "left"},
    },
    # screen
    "screenshot": {"action": "screenshot", "parameters": {"region": [0, 0, 1280, 720]}},
    # file
    "file_list": {"action": "file_list", "parameters": {"path": "docs", "pattern": "*.md"}},
    "file_find": {"action": "file_find", "parameters": {"root": "docs", "pattern": "*.md"}},
    "file_create_folder": {"action": "file_create_folder", "parameters": {"path": "notes/demo"}},
    "file_copy": {"action": "file_copy", "parameters": {"src": "a.txt", "dst": "b.txt"}},
    "file_move": {"action": "file_move", "parameters": {"src": "a.txt", "dst": "archive/a.txt"}},
    "file_rename": {"action": "file_rename", "parameters": {"path": "a.txt", "new_name": "b.txt"}},
    "file_open_in_explorer": {"action": "file_open_in_explorer", "parameters": {"path": "docs"}},
    # control
    "wait": {"action": "wait", "parameters": {"ms": 500}},
}


def _format_type(param_type: type | tuple[type, ...]) -> str:
    types = param_type if isinstance(param_type, tuple) else (param_type,)
    return " / ".join(t.__name__ for t in types)


def _format_default(spec: ParamSpec) -> str:
    if spec.required:
        return "-"
    return f"`{json.dumps(spec.default, ensure_ascii=False)}`"


def _format_constraints(spec: ParamSpec) -> str:
    parts: list[str] = []
    if spec.choices is not None:
        choices_text = ", ".join(json.dumps(c, ensure_ascii=False) for c in spec.choices)
        parts.append(f"可选值：`{choices_text}`")
    if spec.min is not None or spec.max is not None:
        low = "-∞" if spec.min is None else str(spec.min)
        high = "+∞" if spec.max is None else str(spec.max)
        parts.append(f"范围：`[{low}, {high}]`")
    return "；".join(parts) if parts else "-"


def validate_doc_coverage(
    actions: dict[str, ActionSpec],
    docs_zh: dict[str, str] = ACTION_DOCS_ZH,
    examples: dict[str, dict[str, Any]] = ACTION_EXAMPLES,
) -> None:
    """Raise ValueError if any action lacks a Chinese description or JSON example."""
    missing_desc = sorted(
        name for name in actions if not isinstance(docs_zh.get(name), str) or not docs_zh[name].strip()
    )
    missing_examples = sorted(name for name in actions if name not in examples)
    errors: list[str] = []
    if missing_desc:
        errors.append(f"缺少中文说明：{', '.join(missing_desc)}")
    if missing_examples:
        errors.append(f"缺少 JSON 示例：{', '.join(missing_examples)}")
    if errors:
        raise ValueError("；".join(errors))


def generate_markdown(
    actions: dict[str, ActionSpec] = ACTIONS,
    docs_zh: dict[str, str] = ACTION_DOCS_ZH,
    examples: dict[str, dict[str, Any]] = ACTION_EXAMPLES,
) -> str:
    """Render the full Markdown documentation for all actions."""
    validate_doc_coverage(actions, docs_zh, examples)

    lines: list[str] = [
        "# 执行器动作说明",
        "",
        "> 本文档由 `scripts/gen_action_docs.py` 从 `src/executor/actions.py` 的 `ACTIONS` 自动生成，请勿手工修改。",
        "",
        f"共收录 **{len(actions)}** 个动作。每个动作均支持公共参数 `allow_repeat` 与 `timeout_s`。",
        "",
        "## 目录",
        "",
    ]

    grouped: dict[str, list[ActionSpec]] = {}
    for spec in actions.values():
        grouped.setdefault(spec.category, []).append(spec)

    for category, specs in grouped.items():
        title = CATEGORY_TITLES_ZH.get(category, category)
        names = "、".join(f"[`{s.name}`](#{s.name})" for s in specs)
        lines.append(f"- **{title}**：{names}")

    for category, specs in grouped.items():
        title = CATEGORY_TITLES_ZH.get(category, category)
        lines.extend(["", f"## {title}"])
        for spec in specs:
            readonly_text = "是（只读，可在 dry-run 下运行）" if not spec.side_effect else "否（有副作用）"
            risk_text = RISK_LABELS_ZH.get(spec.risk, spec.risk)
            meta_parts = [f"是否只读：{readonly_text}", f"风险等级：{risk_text}"]
            if spec.pointer:
                meta_parts.append(f"指针检查：`{spec.pointer}`")

            lines.extend(
                [
                    "",
                    f"### `{spec.name}`",
                    "",
                    docs_zh[spec.name],
                    "",
                    f"- 类别：`{spec.category}` | " + " | ".join(meta_parts),
                    "",
                    "| 参数 | 类型 | 必填 | 默认值 | 取值范围 |",
                    "| --- | --- | :---: | --- | --- |",
                ]
            )
            for param_name, param_spec in spec.params.items():
                required_text = "是" if param_spec.required else "否"
                lines.append(
                    f"| `{param_name}` | `{_format_type(param_spec.type)}` | {required_text} "
                    f"| {_format_default(param_spec)} | {_format_constraints(param_spec)} |"
                )

            example_json = json.dumps(examples[spec.name], ensure_ascii=False, indent=2)
            lines.extend(
                [
                    "",
                    "示例：",
                    "",
                    "```json",
                    example_json,
                    "```",
                ]
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point to generate docs/ACTIONS.md."""
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="根据 ACTIONS 自动生成 docs/ACTIONS.md")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="输出 Markdown 文件路径（默认：docs/ACTIONS.md）",
    )
    args = parser.parse_args(argv)

    try:
        content = generate_markdown(ACTIONS)
    except ValueError as exc:
        print(f"生成失败：{exc}", file=sys.stderr)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(content, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
