"""Tests for install.cmd, scripts/install.ps1, and scripts/check_setup.py.

Uses temporary directories, fake sizes/disk usage, and PowerShell parser checks.
Never accesses the network, installs packages, or depends on local models.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
INSTALL_CMD = ROOT / "install.cmd"
INSTALL_PS1 = ROOT / "scripts" / "install.ps1"
CHECK_SETUP = ROOT / "scripts" / "check_setup.py"

sys.path.insert(0, str(ROOT / "scripts"))
import check_setup  # noqa: E402


def _create_complete_layout(base: Path) -> tuple[Path, Path, Path, Path]:
    rocm = base / "rocm"
    speech = rocm / "speech"
    model = base / check_setup.MUSE_MODEL_NAME
    req = base / "requirements.txt"

    rocm.mkdir(parents=True, exist_ok=True)
    speech.mkdir(parents=True, exist_ok=True)
    (rocm / "llama-server.exe").write_bytes(b"exe")
    model.write_bytes(b"m")
    (rocm / check_setup.MUSE_MMPROJ_NAME).write_bytes(b"v")
    (speech / check_setup.X_ASR_FOLDER).mkdir(parents=True, exist_ok=True)
    (speech / check_setup.KWS_FOLDER).mkdir(parents=True, exist_ok=True)
    req.write_text("# comment\nhttpx>=0.27\npillow>=10.0  # inline\n", encoding="utf-8")
    return rocm, model, speech, req


def _fake_sizes(model: Path, rocm: Path) -> dict[Path, int]:
    return {
        model: check_setup.MUSE_MODEL_SIZE,
        rocm / check_setup.MUSE_MMPROJ_NAME: check_setup.MUSE_MMPROJ_SIZE,
    }


def _status_by_id(report: check_setup.SetupReport) -> dict[str, check_setup.CheckItem]:
    return {item.id: item for item in report.checks}


def test_check_setup_all_present_passes(tmp_path: Path) -> None:
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    sizes = _fake_sizes(model, rocm)
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 40 * 1024**3,
    )
    assert report.ok is True
    assert report.typing_ready is True
    assert report.voice_ready is True
    assert report.only_speech_missing is False
    assert all(item.status == "ok" for item in report.checks)
    text = check_setup.format_report_text(report)
    assert "[通过]" in text
    assert report.summary in text


def test_check_setup_missing_core_file(tmp_path: Path) -> None:
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    sizes = _fake_sizes(model, rocm)
    (rocm / "llama-server.exe").unlink()
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 40 * 1024**3,
    )
    by_id = _status_by_id(report)
    assert report.ok is False
    assert report.only_speech_missing is False
    assert by_id["llama_server"].status == "missing"
    assert check_setup.URL_LLAMA_CPP in by_id["llama_server"].fix
    assert "打字可以用，语音不能用" not in report.summary


def test_check_setup_wrong_model_size_reports_problem(tmp_path: Path) -> None:
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    sizes = _fake_sizes(model, rocm)
    sizes[model] = check_setup.MUSE_MODEL_SIZE - 123
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 40 * 1024**3,
    )
    by_id = _status_by_id(report)
    assert report.ok is False
    assert by_id["muse_model"].status == "problem"
    assert str(check_setup.MUSE_MODEL_SIZE) in by_id["muse_model"].detail
    assert str(check_setup.MUSE_MODEL_SIZE - 123) in by_id["muse_model"].detail
    assert check_setup.URL_MUSE_MAIN in by_id["muse_model"].fix


def test_check_setup_sparse_or_small_real_file_wrong_size(tmp_path: Path) -> None:
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    # Real small file on disk verifies default stat()-based size checking.
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        disk_free_fn=lambda _p: 40 * 1024**3,
    )
    by_id = _status_by_id(report)
    assert by_id["muse_model"].status == "problem"
    assert by_id["muse_mmproj"].status == "problem"


def test_check_setup_only_speech_missing_explains_typing_ok(tmp_path: Path) -> None:
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    sizes = _fake_sizes(model, rocm)
    shutil.rmtree(speech / check_setup.X_ASR_FOLDER)
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 40 * 1024**3,
    )
    by_id = _status_by_id(report)
    assert report.ok is False
    assert report.typing_ready is True
    assert report.only_speech_missing is True
    assert by_id["speech_x_asr"].status == "missing"
    assert check_setup.URL_X_ASR in by_id["speech_x_asr"].fix
    assert by_id["speech_kws"].status == "ok"
    assert "打字可以用，语音不能用" in report.summary
    assert "打字可以用，语音不能用" in check_setup.format_report_text(report)


def test_check_setup_paths_with_spaces_and_chinese(tmp_path: Path) -> None:
    fancy_base = tmp_path / "测试 目录 桌面"
    rocm, model, speech, req = _create_complete_layout(fancy_base)
    sizes = _fake_sizes(model, rocm)
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 30 * 1024**3,
    )
    assert report.ok is True
    data = report.to_dict()
    encoded = json.dumps(data, ensure_ascii=False)
    assert "测试 目录 桌面" in encoded


def test_check_setup_low_disk_python_and_missing_package(tmp_path: Path) -> None:
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    sizes = _fake_sizes(model, rocm)
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 11, 9),
        dist_exists_fn=lambda name: name != "pillow",
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 10 * 1024**3,
    )
    by_id = _status_by_id(report)
    assert report.ok is False
    assert by_id["python"].status == "problem"
    assert by_id["pkg:httpx"].status == "ok"
    assert by_id["pkg:pillow"].status == "missing"
    disk_items = [item for item in report.checks if item.id.startswith("disk:")]
    assert disk_items and all(item.status == "notice" for item in disk_items)
    assert all("25.0 GB" in item.detail for item in disk_items)


def test_low_disk_alone_is_only_a_reminder(tmp_path: Path) -> None:
    """Whoever has all files in place needs no more room for them."""
    rocm, model, speech, req = _create_complete_layout(tmp_path)
    sizes = _fake_sizes(model, rocm)
    report = check_setup.run_checks(
        rocm_dir=rocm,
        model_path=model,
        speech_dir=speech,
        requirements_path=req,
        python_version=(3, 12, 0),
        dist_exists_fn=lambda _name: True,
        file_size_fn=lambda p: sizes[p],
        disk_free_fn=lambda _p: 10 * 1024**3,
    )
    assert report.ok and report.typing_ready
    assert "[提醒]" in check_setup.format_report_text(report)


def test_check_setup_cli_json_and_exit_code(tmp_path: Path) -> None:
    base = tmp_path / "空目录 测试"
    proc = subprocess.run(
        [
            sys.executable,
            str(CHECK_SETUP),
            "--rocm",
            str(base / "rocm"),
            "--model",
            str(base / check_setup.MUSE_MODEL_NAME),
            "--speech",
            str(base / "rocm" / "speech"),
            "--json",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["ok"] is False
    assert isinstance(payload["checks"], list)
    ids = {item["id"] for item in payload["checks"]}
    assert {"python", "llama_server", "muse_model", "muse_mmproj", "speech_x_asr", "speech_kws"}.issubset(ids)


def test_install_cmd_calls_install_ps1_and_pauses() -> None:
    text = INSTALL_CMD.read_text(encoding="utf-8")
    assert "scripts\\install.ps1" in text
    assert re.search(r"(?im)^\s*pause\s*$", text)


def test_install_ps1_bom_safety_and_syntax() -> None:
    raw = INSTALL_PS1.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "scripts/install.ps1 must be saved as UTF-8 with BOM"
    text = raw.decode("utf-8-sig")

    forbidden = [
        r"\bInvoke-WebRequest\b",
        r"\bcurl\b",
        r"\bStart-BitsTransfer\b",
        r"\bSet-ExecutionPolicy\b",
        r"\breg\s+add\b",
        r"\bsetx\b",
        r"\bRemove-Item\b",
        r"\brmdir\b",
        r"\bClear-Item\b",
    ]
    for pattern in forbidden:
        assert re.search(pattern, text, re.IGNORECASE) is None, f"forbidden pattern found: {pattern}"

    assert "https://www.python.org/downloads/" in text
    assert "py -3.12 --version" in text
    assert "check_setup.py" in text

    ps = shutil.which("powershell.exe") or shutil.which("powershell")
    if not ps:
        pytest.skip("PowerShell is not available in this environment")

    script_literal = str(INSTALL_PS1).replace("'", "''")
    parse_cmd = (
        "$e=$null;"
        f"[void][Management.Automation.Language.Parser]::ParseFile('{script_literal}',[ref]$null,[ref]$e);"
        "$e.Count"
    )
    proc = subprocess.run([ps, "-NoProfile", "-Command", parse_cmd], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "0", f"PowerShell syntax errors: {proc.stdout}\n{proc.stderr}"
