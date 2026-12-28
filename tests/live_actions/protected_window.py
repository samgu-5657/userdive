"""A stand-in for a protected application (such as the IDE hosting the agent), so that live tests do not
depend on, or touch, a real one. It is the normal test window run by a copy of python.exe under its own
process name, because the policy protects windows by process name."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from executor import win32

NAME = "lca_protected_standin.exe"
WINDOW_APP = Path(__file__).with_name("win32_test_window.py")


@contextmanager
def protected_window(*controllers):
    """Yields the window handle; the process is protected in the given controllers while the window exists."""
    base = Path(sys.base_prefix)
    folder = Path(tempfile.mkdtemp(prefix="lca_protected_"))
    exe = folder / NAME
    shutil.copy2(base / "python.exe", exe)
    proc = subprocess.Popen([str(exe), str(WINDOW_APP), "--title", "LCA protected stand-in"], stdout=subprocess.PIPE,
                            text=True, env={**os.environ, "PYTHONHOME": str(base),
                                            "PATH": f"{base}{os.pathsep}{os.environ['PATH']}"})
    added = [c for c in controllers if NAME not in c.safety._protected]
    try:
        line = proc.stdout.readline()
        assert line.startswith("READY"), f"stand-in window did not start: {line!r}"
        for c in added:
            c.safety._protected.add(NAME)
        yield int(re.search(r"hwnd=(\d+)", line).group(1))
    finally:
        for c in added:
            c.safety._protected.discard(NAME)
        proc.kill()
        proc.wait(5)
        shutil.rmtree(folder, ignore_errors=True)
