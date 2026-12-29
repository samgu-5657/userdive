"""Unit tests for procedural VRM/GLB generation, CharacterStudio import check, and Blender bake script."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_generated_avatar_assets_exist_and_have_mit_vrm_meta() -> None:
    manifest = json.loads((ROOT / "assets" / "avatar" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["license"] == "MIT"
    assert "full" in manifest["variants"] and "bust" in manifest["variants"]
    assert "Legs" in manifest["variants"]["full"]["parts"]
    assert "Legs" not in manifest["variants"]["bust"]["parts"]

    for variant in ("full", "bust"):
        vrm = ROOT / "assets" / "avatar" / f"{variant}.vrm"
        assert vrm.exists()
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools" / "character_studio" / "export_to_userdive.py"),
                "--input",
                str(vrm),
                "--variant",
                variant,
                "--require-vrm-meta",
                "--check-only",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        info = json.loads(proc.stdout)
        assert info["vrm_version"] == "1.0"
        assert "MIT" in info["license"]


def test_blender_bake_script_reports_missing_bpy_cleanly() -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "blender" / "bake_avatar.py"), "--probe-only"],
        capture_output=True,
        text=True,
    )
    # Without Blender installed, script exits cleanly with code 2 and helpful stderr guidance.
    assert proc.returncode in (0, 2)
    if proc.returncode == 2:
        assert "bpy" in proc.stderr


def test_generate_vrm_reproducible_to_temp_dir(tmp_path: Path) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "avatar_gen" / "generate_vrm.py"),
            "--output-dir",
            str(tmp_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    summary = json.loads(proc.stdout)
    assert (tmp_path / "full.vrm").exists()
    assert (tmp_path / "bust.vrm").exists()
    assert (tmp_path / "avatar_config.json").exists()
    assert summary["variants"]["full"]["triangles"] > summary["variants"]["bust"]["triangles"]
