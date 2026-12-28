"""Tests for scripts/bench/make_speech.ps1 (offline System.Speech WAV generation)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import wave

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "scripts" / "bench" / "make_speech.ps1"
COMMANDS_PATH = ROOT / "tests" / "data" / "commands_zh.json"
TARGET_VOICE = "Microsoft Huihui Desktop"


def _has_huihui_voice() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "非 Windows 平台，跳过 System.Speech 测试"
    ps = shutil.which("powershell.exe") or shutil.which("powershell")
    if not ps:
        return False, "未找到 powershell.exe，跳过 System.Speech 测试"
    probe = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try { "
        "$names = @($s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name }); "
        "if ($names -contains 'Microsoft Huihui Desktop') { Write-Output 'OK' } else { Write-Output 'MISSING' } "
        "} catch { Write-Output ('ERROR:' + $_.Exception.Message) } "
        "finally { $s.Dispose() }"
    )
    proc = subprocess.run(
        [ps, "-NoProfile", "-Command", probe],
        capture_output=True,
        text=True,
        timeout=15,
    )
    out = (proc.stdout or "").strip()
    if out == "OK":
        return True, ""
    if out == "MISSING":
        return False, f"系统未安装中文声音 {TARGET_VOICE}"
    return False, f"当前环境无法读取 Windows 语音列表（{out or proc.stderr.strip()}）"


def test_script_saved_as_utf8_bom_and_never_plays_audio() -> None:
    raw = SCRIPT_PATH.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "make_speech.ps1 must be saved as UTF-8 with BOM"
    text = raw.decode("utf-8-sig")
    assert "SetOutputToDefaultAudioDevice" not in text
    assert "SetOutputToWaveFile" in text
    assert TARGET_VOICE in text


def test_make_speech_generates_valid_wav_and_manifest(tmp_path: Path) -> None:
    available, reason = _has_huihui_voice()
    if not available:
        pytest.skip(reason)

    ps = shutil.which("powershell.exe") or shutil.which("powershell")
    assert ps is not None
    out_dir = tmp_path / "speech_out"
    proc = subprocess.run(
        [
            ps,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(SCRIPT_PATH),
            "-Commands",
            str(COMMANDS_PATH),
            "-Rates",
            "0",
            "-Limit",
            "2",
            "-Out",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"

    manifest_path = out_dir / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert isinstance(manifest, list)
    assert len(manifest) == 2

    commands = json.loads(COMMANDS_PATH.read_text(encoding="utf-8"))[:2]
    for entry, cmd in zip(manifest, commands):
        assert entry["id"] == cmd["id"]
        assert entry["text"] == cmd["text"]
        assert entry["rate"] == 0
        wav_path = out_dir / entry["file"]
        assert wav_path.is_file()
        assert hashlib.sha256(wav_path.read_bytes()).hexdigest() == entry["sha256"]
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getframerate() == 16000
            assert wf.getsampwidth() == 2
            assert wf.getnchannels() == 1
            duration = wf.getnframes() / float(wf.getframerate())
            assert duration > 0.0
            assert abs(duration - entry["duration_s"]) < 0.05
