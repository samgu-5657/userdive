"""Read-only environment and model checker for Local Computer Agent.

Reads Python version, installed package metadata, local file/folder metadata, and free
disk space. Never starts processes, accesses the network, opens the microphone, or
modifies any files.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import asdict, dataclass
import importlib.metadata
import json
from pathlib import Path
import re
import shutil
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_ROCM_DIR = Path.home() / "Desktop" / "rocm"
DEFAULT_MODEL_PATH = Path.home() / "Desktop" / "Muse-Glimmer-1.5-30B-NVFP4.gguf"
DEFAULT_SPEECH_DIR = Path.home() / "Desktop" / "rocm" / "speech"

MUSE_MODEL_NAME = "Muse-Glimmer-1.5-30B-NVFP4.gguf"
MUSE_MODEL_SIZE = 16358746144
MUSE_MMPROJ_NAME = "mmproj-Muse-Glimmer-1.5-30B-INT4.gguf"
MUSE_MMPROJ_SIZE = 1664293760

X_ASR_FOLDER = "sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05"
KWS_FOLDER = "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"

MIN_FREE_DISK_BYTES = 25 * 1024 * 1024 * 1024

URL_PYTHON = "https://www.python.org/downloads/"
URL_MUSE_MAIN = "https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF"
URL_MUSE_MMPROJ = "https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF"
URL_X_ASR = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models"
URL_KWS = "https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models"
URL_LLAMA_CPP = "https://github.com/ggml-org/llama.cpp/releases"

STATUS_LABELS = {
    "ok": "通过",
    "missing": "缺少",
    "problem": "有问题",
    "notice": "提醒",
}

_REQ_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


@dataclass(frozen=True)
class CheckItem:
    """Single check result."""

    id: str
    name: str
    status: str  # "ok" | "missing" | "problem" | "notice" (does not stop anything from working)
    detail: str
    fix: str
    category: str = "core"  # "core" | "speech"

    @property
    def fine(self) -> bool:
        return self.status in ("ok", "notice")

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status_label"] = self.status_label
        return data


@dataclass(frozen=True)
class SetupReport:
    """Aggregated result of all setup checks."""

    checks: tuple[CheckItem, ...]

    @property
    def ok(self) -> bool:
        return all(item.fine for item in self.checks)

    @property
    def typing_ready(self) -> bool:
        return all(item.fine for item in self.checks if item.category != "speech")

    @property
    def voice_ready(self) -> bool:
        return self.ok

    @property
    def only_speech_missing(self) -> bool:
        speech_items = [item for item in self.checks if item.category == "speech"]
        return self.typing_ready and any(not item.fine for item in speech_items)

    @property
    def summary(self) -> str:
        if self.ok:
            return "全部检查通过，打字和语音都可以准备使用。"
        if self.only_speech_missing:
            return "只缺语音模型：打字可以用，语音不能用。"
        return "还有缺少或需要处理的问题，请按下方提示操作。"

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "typing_ready": self.typing_ready,
            "voice_ready": self.voice_ready,
            "summary": self.summary,
            "checks": [item.to_dict() for item in self.checks],
        }


def parse_requirements(requirements_path: Path) -> list[str]:
    """Extract package names from requirements.txt without importing them."""
    names: list[str] = []
    for raw_line in requirements_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = _REQ_NAME_RE.match(line)
        if match:
            names.append(match.group(1))
    return names


def _default_dist_exists(package_name: str) -> bool:
    try:
        importlib.metadata.distribution(package_name)
        return True
    except importlib.metadata.PackageNotFoundError:
        return False


def _default_file_size(path: Path) -> int:
    return path.stat().st_size


def _default_disk_free(path: Path) -> int:
    target = path
    while not target.exists():
        parent = target.parent
        if parent == target:
            break
        target = parent
    return shutil.disk_usage(target).free


def _format_gb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 ** 3):.1f} GB"


def _check_exact_file(
    *,
    item_id: str,
    name: str,
    path: Path,
    expected_size: int,
    fix_text: str,
    file_size_fn: Callable[[Path], int],
) -> CheckItem:
    if not path.exists():
        return CheckItem(
            id=item_id,
            name=name,
            status="missing",
            detail=f"未找到文件：{path}（需要 {expected_size} 字节，约 {_format_gb(expected_size)}）",
            fix=fix_text,
        )
    if not path.is_file():
        return CheckItem(
            id=item_id,
            name=name,
            status="problem",
            detail=f"该路径不是文件：{path}",
            fix=fix_text,
        )
    actual_size = file_size_fn(path)
    if actual_size != expected_size:
        return CheckItem(
            id=item_id,
            name=name,
            status="problem",
            detail=(
                f"文件大小不对：{path}（当前 {actual_size} 字节，"
                f"应为 {expected_size} 字节，约 {_format_gb(expected_size)}）"
            ),
            fix=fix_text,
        )
    return CheckItem(
        id=item_id,
        name=name,
        status="ok",
        detail=f"已找到，大小正确：{path}（{actual_size} 字节）",
        fix="",
    )


def _check_folder(
    *,
    item_id: str,
    name: str,
    path: Path,
    fix_text: str,
    category: str,
) -> CheckItem:
    if not path.exists():
        return CheckItem(
            id=item_id,
            name=name,
            status="missing",
            detail=f"未找到文件夹：{path}",
            fix=fix_text,
            category=category,
        )
    if not path.is_dir():
        return CheckItem(
            id=item_id,
            name=name,
            status="problem",
            detail=f"该路径不是文件夹：{path}",
            fix=fix_text,
            category=category,
        )
    return CheckItem(
        id=item_id,
        name=name,
        status="ok",
        detail=f"已找到：{path}",
        fix="",
        category=category,
    )


def _disk_group_key(path: Path) -> str:
    target = path
    while not target.exists():
        parent = target.parent
        if parent == target:
            break
        target = parent
    resolved = target.resolve()
    anchor = resolved.anchor
    return anchor.lower() if anchor else str(resolved)


def run_checks(
    *,
    rocm_dir: Path = DEFAULT_ROCM_DIR,
    model_path: Path = DEFAULT_MODEL_PATH,
    speech_dir: Path = DEFAULT_SPEECH_DIR,
    requirements_path: Path | None = None,
    python_version: tuple[int, int, int] | None = None,
    dist_exists_fn: Callable[[str], bool] = _default_dist_exists,
    file_size_fn: Callable[[Path], int] = _default_file_size,
    disk_free_fn: Callable[[Path], int] = _default_disk_free,
    min_free_bytes: int = MIN_FREE_DISK_BYTES,
) -> SetupReport:
    """Run all read-only setup checks and return a structured report."""
    req_path = requirements_path if requirements_path is not None else PROJECT_ROOT / "requirements.txt"
    py_ver = python_version if python_version is not None else (
        sys.version_info.major,
        sys.version_info.minor,
        sys.version_info.micro,
    )
    items: list[CheckItem] = []

    # 1. Python 3.12 check.
    py_text = f"Python {py_ver[0]}.{py_ver[1]}.{py_ver[2]}"
    if py_ver[:2] == (3, 12):
        items.append(CheckItem("python", "Python 版本", "ok", py_text, ""))
    else:
        items.append(
            CheckItem(
                "python",
                "Python 版本",
                "problem",
                f"当前是 {py_text}，需要 Python 3.12。",
                f"请从 {URL_PYTHON} 下载安装 Python 3.12，并用 .venv\\Scripts\\python.exe 运行。",
            )
        )

    # 2. Packages from requirements.txt via importlib.metadata (no imports).
    if not req_path.is_file():
        items.append(
            CheckItem(
                "requirements_file",
                "依赖清单文件",
                "missing",
                f"未找到 {req_path}",
                "请确认你在完整的项目文件夹中运行此脚本。",
            )
        )
    else:
        packages = parse_requirements(req_path)
        for pkg in packages:
            if dist_exists_fn(pkg):
                items.append(CheckItem(f"pkg:{pkg}", f"依赖包：{pkg}", "ok", "已安装", ""))
            else:
                items.append(
                    CheckItem(
                        f"pkg:{pkg}",
                        f"依赖包：{pkg}",
                        "missing",
                        "未在当前 Python 环境中找到该包",
                        "运行 install.cmd，或执行 .venv\\Scripts\\python.exe -m pip install -r requirements.txt",
                    )
                )

    # 3. llama-server.exe inside rocm folder.
    llama_server = rocm_dir / "llama-server.exe"        # or in a folder of its own, one per kind of graphics card
    if not llama_server.exists():
        llama_server = next(iter(sorted(rocm_dir.glob("*/llama-server.exe"))), llama_server)
    llama_fix = (
        f"请到 {URL_LLAMA_CPP} 下载适合你显卡的 Windows 版本（NVIDIA 用 CUDA，AMD 用 ROCm，其他用 Vulkan），"
        f"解压后确保存在：{llama_server}"
    )
    if not llama_server.exists():
        items.append(
            CheckItem(
                "llama_server",
                "llama-server.exe",
                "missing",
                f"未找到：{llama_server}",
                llama_fix,
            )
        )
    elif not llama_server.is_file():
        items.append(
            CheckItem(
                "llama_server",
                "llama-server.exe",
                "problem",
                f"该路径不是文件：{llama_server}",
                llama_fix,
            )
        )
    else:
        items.append(
            CheckItem(
                "llama_server",
                "llama-server.exe",
                "ok",
                f"已找到：{llama_server}",
                "",
            )
        )

    # 4. Muse main model (exact size).
    items.append(
        _check_exact_file(
            item_id="muse_model",
            name=f"Muse 主模型（{MUSE_MODEL_NAME}）",
            path=model_path,
            expected_size=MUSE_MODEL_SIZE,
            fix_text=(
                f"请从 {URL_MUSE_MAIN} 下载 {MUSE_MODEL_NAME}（{MUSE_MODEL_SIZE} 字节，约 {_format_gb(MUSE_MODEL_SIZE)}），"
                f"放到：{model_path}"
            ),
            file_size_fn=file_size_fn,
        )
    )

    # 5. Muse vision projector inside rocm folder (exact size).
    mmproj_path = rocm_dir / MUSE_MMPROJ_NAME
    items.append(
        _check_exact_file(
            item_id="muse_mmproj",
            name=f"Muse 视觉文件（{MUSE_MMPROJ_NAME}）",
            path=mmproj_path,
            expected_size=MUSE_MMPROJ_SIZE,
            fix_text=(
                f"请从 {URL_MUSE_MMPROJ} 下载 {MUSE_MMPROJ_NAME}（{MUSE_MMPROJ_SIZE} 字节，约 {_format_gb(MUSE_MMPROJ_SIZE)}），"
                f"放到：{mmproj_path}"
            ),
            file_size_fn=file_size_fn,
        )
    )

    # 6. Speech ASR model folder.
    x_asr_path = speech_dir / X_ASR_FOLDER
    items.append(
        _check_folder(
            item_id="speech_x_asr",
            name="语音识别模型（X-ASR）",
            path=x_asr_path,
            fix_text=(
                f"请从 {URL_X_ASR} 下载 X-ASR（134 MB）并解压，"
                f"确保文件夹路径为：{x_asr_path}"
            ),
            category="speech",
        )
    )

    # 7. Speech keyword spotting model folder.
    kws_path = speech_dir / KWS_FOLDER
    items.append(
        _check_folder(
            item_id="speech_kws",
            name="关键词模型（KWS）",
            path=kws_path,
            fix_text=(
                f"请从 {URL_KWS} 下载关键词模型（33 MB）并解压，"
                f"确保文件夹路径为：{kws_path}"
            ),
            category="speech",
        )
    )

    # 8. Disk free space (warn when below 25 GB).
    seen_disks: set[str] = set()
    for probe_path in (req_path.parent, rocm_dir, model_path, speech_dir):
        key = _disk_group_key(probe_path)
        if key in seen_disks:
            continue
        seen_disks.add(key)
        try:
            free_bytes = disk_free_fn(probe_path)
        except OSError as exc:
            items.append(
                CheckItem(
                    f"disk:{key}",
                    f"磁盘剩余空间（{key}）",
                    "problem",
                    f"无法读取剩余空间：{exc}",
                    "请检查磁盘或文件夹路径是否可访问。",
                )
            )
            continue
        if free_bytes < min_free_bytes:
            items.append(
                CheckItem(
                    f"disk:{key}",
                    f"磁盘剩余空间（{key}）",
                    "notice",
                    f"当前仅剩 {_format_gb(free_bytes)}，少于建议的 {_format_gb(min_free_bytes)}。",
                    "模型还没下载时，请先腾出 25 GB，或把模型放到别的磁盘；模型都已放好就不用管。",
                )
            )
        else:
            items.append(
                CheckItem(
                    f"disk:{key}",
                    f"磁盘剩余空间（{key}）",
                    "ok",
                    f"剩余 {_format_gb(free_bytes)}（满足至少 {_format_gb(min_free_bytes)}）",
                    "",
                )
            )

    return SetupReport(checks=tuple(items))


def format_report_text(report: SetupReport) -> str:
    """Format a SetupReport as readable Chinese plain text."""
    lines = ["检查结果："]
    for item in report.checks:
        lines.append(f"- [{item.status_label}] {item.name}：{item.detail}")
        if item.fix:
            lines.append(f"  怎么解决：{item.fix}")
    lines.append("")
    lines.append(report.summary)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="检查 Local Computer Agent 的运行环境和模型文件。")
    parser.add_argument("--rocm", type=Path, default=DEFAULT_ROCM_DIR, help="rocm 文件夹路径（默认：桌面\\rocm）")
    parser.add_argument(
        "--model",
        type=Path,
        default=DEFAULT_MODEL_PATH,
        help=f"Muse 主模型文件路径（默认：桌面\\{MUSE_MODEL_NAME}）",
    )
    parser.add_argument(
        "--speech",
        type=Path,
        default=DEFAULT_SPEECH_DIR,
        help="语音模型文件夹路径（默认：桌面\\rocm\\speech）",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="以 JSON 格式输出结果")
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    report = run_checks(
        rocm_dir=args.rocm,
        model_path=args.model,
        speech_dir=args.speech,
    )
    if args.as_json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(format_report_text(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
