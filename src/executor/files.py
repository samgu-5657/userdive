"""Basic file-manager operations restricted to configured root folders. There is no delete."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import guard

from . import win32
from .results import NotFound, SafetyBlocked, ValidationError


class FileManager:
    def __init__(self, roots: list[str | Path]):
        self.roots = [Path(win32.expand_path(str(r))).resolve() for r in roots]

    def _resolve(self, path: str | Path, *, must_exist: bool = True) -> Path:
        raw = Path(win32.expand_path(str(path)))
        if not raw.is_absolute():
            raise ValidationError(f"path must be absolute: {path!r}")
        p = raw.resolve()
        if not any(p == r or p.is_relative_to(r) for r in self.roots):
            raise SafetyBlocked(f"{p} is outside the allowed file roots {[str(r) for r in self.roots]}")
        if must_exist and not p.exists():
            raise NotFound(f"{p} does not exist")
        return p

    @staticmethod
    def _entry(p: Path) -> dict:
        st = p.stat()
        return {"name": p.name, "path": str(p), "is_dir": p.is_dir(), "size": st.st_size, "modified": st.st_mtime}

    def list_dir(self, path: str, pattern: str = "*", limit: int = 500) -> list[dict]:
        d = self._resolve(path)
        if not d.is_dir():
            raise ValidationError(f"{d} is not a folder")
        return [self._entry(p) for p in sorted(d.glob(pattern))[:limit]]

    def find_files(self, root: str, pattern: str, limit: int = 200, max_depth: int = 6) -> list[dict]:
        r = self._resolve(root)
        out = []
        for p in r.rglob(pattern):
            if len(p.relative_to(r).parts) > max_depth:
                continue
            out.append(self._entry(p))
            if len(out) >= limit:
                break
        return out

    def create_folder(self, path: str) -> dict:
        p = self._resolve(path, must_exist=False)
        self._resolve(p.parent)
        guard.require()
        p.mkdir(exist_ok=False)
        return {"created": str(p)}

    def copy(self, src: str, dst: str) -> dict:
        s, d = self._resolve(src), self._resolve(dst, must_exist=False)
        if d.exists():
            raise ValidationError(f"destination exists: {d}")
        self._resolve(d.parent)
        guard.require()
        (shutil.copytree if s.is_dir() else shutil.copy2)(s, d)
        return {"copied": str(s), "to": str(d)}

    def move(self, src: str, dst: str) -> dict:
        s, d = self._resolve(src), self._resolve(dst, must_exist=False)
        if d.exists():
            raise ValidationError(f"destination exists: {d}")
        self._resolve(d.parent)
        guard.require()
        shutil.move(str(s), str(d))
        return {"moved": str(s), "to": str(d)}

    def rename(self, path: str, new_name: str) -> dict:
        if not new_name or any(c in new_name for c in '\\/:*?"<>|') or new_name in (".", ".."):
            raise ValidationError(f"invalid file name {new_name!r}")
        s = self._resolve(path)
        return self.move(str(s), str(s.with_name(new_name)))

    def open_in_explorer(self, path: str) -> dict:
        p = self._resolve(path)
        args = ["explorer.exe", str(p)] if p.is_dir() else ["explorer.exe", "/select,", str(p)]
        guard.require()
        subprocess.Popen(args, shell=False, close_fds=True)
        return {"opened": str(p)}
