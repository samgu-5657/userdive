"""The models for hearing and for her voice, for the Windows package, so that nobody has to look for them: about 1.5 GB, see speech-models.json.

    python packaging/packed_models.py      # downloads what is missing into frontend/artifacts/cache/speech and checks it
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

from changelog import ROOT

HERE = ROOT / "packaging"
CACHE = ROOT / "frontend" / "artifacts" / "cache" / "speech"


def listed() -> list[dict]:
    return json.loads((HERE / "speech-models.json").read_text(encoding="utf-8"))["models"]


def digest(file: Path) -> str:
    with open(file, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(address: str, to: Path) -> None:
    print("+ download", address, flush=True)
    to.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(address, timeout=120) as r, open(to, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def fetch(model: dict, folder: Path, get=download) -> None:
    """The files that are missing or wrong, once more."""
    missing = [name for name, right in model["files"].items() if not (folder / name).is_file() or digest(folder / name) != right]
    if not missing:
        return
    folder.mkdir(parents=True, exist_ok=True)
    if model["from"].endswith(".tar.bz2"):
        archive = folder.with_name(folder.name + ".tar.bz2")
        get(model["from"], archive)
        with tarfile.open(archive) as t:
            for name in missing:
                with t.extractfile(f"{model['folder']}/{name}") as source, open(folder / name, "wb") as f:
                    shutil.copyfileobj(source, f)
        archive.unlink()
    else:
        for name in missing:
            get(f"{model['from']}/{name}", folder / name)
    for name in missing:
        found = digest(folder / name)
        if found != model["files"][name]:
            (folder / name).unlink()
            raise SystemExit(f"{name}: the digest is {found}, not {model['files'][name]}")


def pack_into(to: Path, cache: Path = CACHE, get=download) -> None:
    """Exactly the listed files and their licence; whatever else lies in the cache stays there."""
    for model in listed():
        fetch(model, cache / model["folder"], get)
        (to / model["folder"]).mkdir(parents=True)
        for name in model["files"]:
            shutil.copy2(cache / model["folder"] / name, to / model["folder"])
    shutil.copy2(HERE / "licenses" / "Apache-2.0.txt", to / "LICENSE-Apache-2.0.txt")


if __name__ == "__main__":
    for m in listed():
        fetch(m, CACHE / m["folder"])
    print(CACHE)
    sys.exit(0)
