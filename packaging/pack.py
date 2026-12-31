"""Builds one installer, with the .NET runtime, a whole Python and the back end inside. The same on a build machine and at home.

    python packaging/pack.py win-x64        # needs the .NET SDK and WiX 5:  dotnet tool install -g wix --version 5.0.2
                                            # and what voice_engine.py needs
    python packaging/pack.py linux-x64      # needs appimagetool (APPIMAGETOOL) and an icon (APPIMAGE_ICON)
    python packaging/pack.py osx-arm64      # on a Mac; also osx-x64
    ... --only-folder                       # stop before the installer

The result is in frontend/artifacts/. Each system is packed on that system: pip has to run in the Python that is packed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

import packed_models
import voice_engine
from changelog import ROOT, version_of_the_program

HERE, OUT = ROOT / "packaging", ROOT / "frontend" / "artifacts"
ICON = HERE / "icon" / "lingxi"                # .ico, .icns and .png, made by icon.py
NAMES = {"win-x64": "windows-x64.msi", "linux-x64": "linux-x86_64.AppImage", "osx-arm64": "macos-arm64.dmg", "osx-x64": "macos-x64.dmg"}
NOT_NEEDED = ("ensurepip", "idlelib", "turtledemo", "lib2to3", "test")          # of Python's own library


def run(*command: object, **more) -> None:
    print("+", *command, flush=True)
    subprocess.run([str(c) for c in command], check=True, **more)


def patiently(*command: object, times: int = 4, pause: float = 6) -> None:
    """For a program that now and then fails for no fault of ours: hdiutil, while macOS still looks through the new files."""
    for left in reversed(range(times)):
        print("+", *command, flush=True)
        done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
        if done.returncode == 0:
            return
        said = (done.stderr or done.stdout).strip()
        if not left:
            raise SystemExit(f"{command[0]} failed {times} times: {said}")
        print(f"{command[0]}: {said}; once more in {pause:g} s", flush=True)
        time.sleep(pause)


def python_of(target: str, cache: Path) -> Path:
    """The archive with Python, checked against the digest in python-runtime.json."""
    pins = json.loads((HERE / "python-runtime.json").read_text(encoding="utf-8"))
    kind, digest = pins["files"][target]
    name = f"cpython-{pins['version']}+{pins['release']}-{kind}-install_only_stripped.tar.gz"
    file = cache / name
    if not file.exists():
        cache.mkdir(parents=True, exist_ok=True)
        address = f"https://github.com/astral-sh/python-build-standalone/releases/download/{pins['release']}/{name.replace('+', '%2B')}"
        print("+ download", address, flush=True)
        with urllib.request.urlopen(address, timeout=120) as r, open(file, "wb") as f:
            shutil.copyfileobj(r, f)
    found = hashlib.sha256(file.read_bytes()).hexdigest()
    if found != digest:
        file.unlink()
        raise SystemExit(f"{name}: the digest is {found}, not {digest}")
    return file


def interpreter(python: Path, target: str) -> Path:
    return python / "python.exe" if target == "win-x64" else python / "bin" / "python3"


def library(python: Path, target: str) -> Path:
    return python / "Lib" if target == "win-x64" else next((python / "lib").glob("python3.*"))


def tracked(*folders: str) -> list[str]:
    """Only what is in the repository: settings, memories and logs of whoever builds this stay at home."""
    out = subprocess.run(["git", "ls-files", "-z", *folders], cwd=ROOT, check=True, capture_output=True).stdout.decode("utf-8")
    return [f for f in out.split("\0") if f]


def back_end(target: str, to: Path) -> None:
    to.mkdir(parents=True)
    with tarfile.open(python_of(target, OUT / "cache")) as t:
        t.extractall(to, filter="data")                                          # makes to/python
    python, exe = to / "python", interpreter(to / "python", target)
    clean = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    run(exe, "-m", "pip", "install", "--no-deps", "--only-binary", ":all:", "--no-compile", "--disable-pip-version-check",
        "--no-warn-script-location", "-r", HERE / "requirements.lock", env=clean)
    lib = library(python, target)
    for name in NOT_NEEDED:
        shutil.rmtree(lib / name, ignore_errors=True)
    for old in lib.glob("site-packages/pip*"):
        shutil.rmtree(old, ignore_errors=True)
    for file in tracked("src", "config", "practice/range3d"):                    # the range is what the assistant opens itself
        (to / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / file, to / file)
    if target == "win-x64":
        shutil.copytree(voice_engine.engine(), to / "voice")                     # what app/own_voice.py looks for
        packed_models.pack_into(to / "speech")                                   # what speech/models.py looks for
    # Compiled now, because the installed program does not write into its own folder. The source is never compared again.
    run(exe, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", "-s", to, "-p", "backend", to / "src", to / "practice", lib, env=clean)


def program(target: str, to: Path) -> None:
    dotnet = os.environ.get("DOTNET", "dotnet")
    run(dotnet, "publish", ROOT / "frontend" / "src" / "Userdive.Desktop", "-c", "Release", "-r", target, "-o", to, "-v", "quiet", "--nologo",
        cwd=ROOT / "frontend")                                                   # where global.json says which SDK
    for symbols in to.glob("*.pdb"):
        symbols.unlink()
    shutil.copy2(ROOT / "LICENSE", to / "LICENSE.txt")
    shutil.copy2(HERE / "THIRD-PARTY.md", to)


def msi(folder: Path, file: Path, version: str) -> None:
    extra = folder.parent / "extra"
    extra.mkdir()
    run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", HERE / "windows" / "shortcut.ps1", "-To", extra / "Userdive.lnk",
        *(["-OwnIcon"] if ICON.with_suffix(".ico").exists() else []))
    run(os.environ.get("USERDIVE_WIX", "wix"), "build", HERE / "windows" / "Userdive.wxs", "-arch", "x64", "-d", f"Version={version}",
        "-bindpath", f"app={folder}", "-bindpath", f"extra={extra}", "-o", file, *(["-d", f"Icon={ICON.with_suffix('.ico')}"] if ICON.with_suffix(".ico").exists() else []))
    file.with_suffix(".wixpdb").unlink(missing_ok=True)


def appimage(folder: Path, file: Path) -> None:
    root = folder.parent / "AppDir"
    (root / "usr" / "lib").mkdir(parents=True)
    folder.rename(root / "usr" / "lib" / "userdive")
    shutil.copy2(HERE / "linux" / "AppRun", root)
    (root / "AppRun").chmod(0o755)
    shutil.copy2(HERE / "linux" / "userdive.desktop", root)
    ours = ICON.with_suffix(".png")
    icon = ours if ours.exists() else Path(os.environ["APPIMAGE_ICON"])          # without a logo: the system's own icon for a program
    shutil.copy2(icon, root / f"application-x-executable{icon.suffix}")
    (root / ".DirIcon").symlink_to(f"application-x-executable{icon.suffix}")
    run(os.environ.get("APPIMAGETOOL", "appimagetool"), "--no-appstream", root, file, env={**os.environ, "ARCH": "x86_64"})
    file.chmod(0o755)


def dmg(folder: Path, file: Path, version: str) -> None:
    image = folder.parent / "image"
    app = image / "澪汐.app" / "Contents"
    (app / "Resources").mkdir(parents=True)
    (folder / "backend").rename(app / "Resources" / "backend")
    for name in ("LICENSE.txt", "THIRD-PARTY.md"):
        (folder / name).rename(app / "Resources" / name)
    folder.rename(app / "MacOS")
    with open(HERE / "macos" / "Info.plist", "rb") as f:
        info = plistlib.load(f)
    info["CFBundleShortVersionString"] = info["CFBundleVersion"] = version
    if ICON.with_suffix(".icns").exists():
        shutil.copy2(ICON.with_suffix(".icns"), app / "Resources" / "lingxi.icns")
        info["CFBundleIconFile"] = "lingxi.icns"
    with open(app / "Info.plist", "wb") as f:
        plistlib.dump(info, f)
    # Signed by nobody ("-"): Apple silicon starts nothing that has no signature at all. Everything beside the program counts as code.
    for part in sorted(p for p in (app / "MacOS").rglob("*") if p.is_file() and p.name != "Userdive"):
        signed = subprocess.run(["codesign", "--verify", str(part)], capture_output=True).returncode == 0
        if not signed:                                                           # what Microsoft has signed stays as it is
            part.chmod(part.stat().st_mode | 0o200)
            done = subprocess.run(["codesign", "--force", "--sign", "-", str(part)], capture_output=True, text=True)
            if done.returncode:
                raise SystemExit(f"codesign {part.name}: {done.stderr}")
    run("codesign", "--force", "--sign", "-", app.parent)
    run("codesign", "--verify", "--strict", app.parent)
    (image / "Applications").symlink_to("/Applications")
    patiently("hdiutil", "create", "-volname", "澪汐", "-srcfolder", image, "-ov", "-format", "UDZO", file)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("target", choices=NAMES)
    p.add_argument("--only-folder", action="store_true")
    a = p.parse_args()
    version, work = version_of_the_program(), OUT / a.target
    shutil.rmtree(work, ignore_errors=True)                                      # only ever this script's own output
    folder, file = work / "Userdive", OUT / f"Lingxi-{version}-{NAMES[a.target]}"
    program(a.target, folder)
    back_end(a.target, folder / "backend")
    if a.only_folder:
        print(folder)
        return 0
    file.unlink(missing_ok=True)
    if a.target == "win-x64":
        msi(folder, file, version)
    elif a.target == "linux-x64":
        appimage(folder, file)
    else:
        dmg(folder, file, version)
    print(f"{file}  {file.stat().st_size / 1048576:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
