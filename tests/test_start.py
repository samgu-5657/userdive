"""The start menu: its syntax and what it starts. Nothing is started here."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_the_menu_starts_files_that_exist_and_windows_can_read_it():
    raw = (ROOT / "scripts" / "start.ps1").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")               # Windows PowerShell 5.1 reads Chinese text only with a BOM
    names = re.findall(r"scripts\\(\w+\.py)", raw.decode("utf-8-sig"))
    assert len(names) == 5 and all((ROOT / "scripts" / n).exists() for n in names)
    assert b"start.ps1" in (ROOT / "start.cmd").read_bytes()
    if shutil.which("powershell"):
        code = ("$e=$null;[void][Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e);$e.Count" % (ROOT / "scripts" / "start.ps1"))
        r = subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, text=True, timeout=60)
        assert r.stdout.strip() == "0", r.stdout + r.stderr
