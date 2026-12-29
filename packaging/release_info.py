"""Writes down for the web page what the latest release offers.

    gh api repos/OWNER/NAME/releases/latest | python packaging/release_info.py frontend/src/Userdive.Landing/release.json

Without a release nothing is written, and the page says so.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SYSTEMS = {".msi": "windows", ".dmg": "macos", ".AppImage": "linux"}


def info(release: dict) -> dict | None:
    files = [{"system": SYSTEMS[Path(a["name"]).suffix], "name": a["name"], "address": a["browser_download_url"], "size": a["size"]}
             for a in release.get("assets", []) if Path(a["name"]).suffix in SYSTEMS]
    if not files or not release.get("tag_name"):
        return None
    return {"version": release["tag_name"].removeprefix("v"), "files": sorted(files, key=lambda f: f["name"])}


def main() -> int:
    try:
        found = info(json.load(sys.stdin))
    except ValueError:
        found = None
    if found:
        Path(sys.argv[1]).write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"release: {found['version'] if found else 'none yet'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
