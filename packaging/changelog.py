"""CHANGELOG.md for the release workflow.

    python packaging/changelog.py check v0.1.0        # is everything ready for this tag? 0 or 1, with the reason
    python packaging/changelog.py notes 0.1.0         # the text of the release
"""
from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEAD = re.compile(r"^## \[([^\]]+)\](?: - (\d{4}-\d{2}-\d{2}))?\s*$", re.M)


def section(text: str, version: str) -> tuple[str | None, str]:
    """(date, text) of one version; the text is empty if there is no such version or nothing is written about it."""
    heads = list(HEAD.finditer(text))
    for i, h in enumerate(heads):
        if h[1] == version:
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            body = re.sub(r"^\[[^\]]+\]: \S+\s*$", "", text[h.end():end], flags=re.M)              # the addresses at the end of the file
            return h[2], body.strip()
    return None, ""


def version_of_the_program(root: Path = ROOT) -> str:
    m = re.search(r"<Version>([^<]+)</Version>", (root / "frontend" / "Directory.Build.props").read_text(encoding="utf-8"))
    return m[1] if m else ""


def problems(tag: str, root: Path = ROOT) -> list[str]:
    m = re.fullmatch(r"v(\d+\.\d+\.\d+)", tag)
    if not m:
        return [f"标签 {tag} 不是 vX.Y.Z 的样子"]
    version, out = m[1], []
    date, notes = section((root / "CHANGELOG.md").read_text(encoding="utf-8"), version)
    if not notes:
        out.append(f"CHANGELOG.md 里没有写 [{version}] 这一节")
    elif not date:
        out.append(f"CHANGELOG.md 的 [{version}] 还没有写日期")
    if version_of_the_program(root) != version:
        out.append(f"frontend/Directory.Build.props 里的版本是 {version_of_the_program(root)}，不是 {version}")
    ours = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if ours != version:
        out.append(f"pyproject.toml 里的版本是 {ours}，不是 {version}")
    return out


def main(args: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    match args:
        case ["check", tag]:
            found = problems(tag)
            print("\n".join(f"::error::{p}" for p in found) or f"{tag} 可以发布")
            return 1 if found else 0
        case ["notes", version]:
            _, notes = section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), version)
            print(notes)
            return 0 if notes else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
