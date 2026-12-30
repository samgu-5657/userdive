"""One file with everything that went wrong, for finding out why: logs/errors.log. It stays on this computer.

An entry says when, where, and what; for a crash also how the program got there. Text from the screen and the user's
sentences beyond the command itself are not written down.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

LARGEST = 1_000_000                          # bytes; then the file becomes errors.old.log and a new one begins


class ErrorLog:
    def __init__(self, folder: Path):
        self.file, self._lock = folder / "errors.log", threading.Lock()

    def write(self, where: str, what: str) -> None:
        """Never raises: what tells of trouble must not make any."""
        with self._lock:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                if self.file.exists() and self.file.stat().st_size > LARGEST:
                    self.file.replace(self.file.with_name("errors.old.log"))
                with open(self.file, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  [{where}]  {what.strip()}\n")
            except OSError:
                pass
