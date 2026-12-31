"""Builds the engine of her voice (tts-server.exe of qwentts.cpp) for the Windows package, from one fixed version of its source.

    python packaging/voice_engine.py       # needs git, CMake, Ninja and a MinGW gcc in the PATH; a build machine of GitHub has them

It runs on the processor only and needs AVX2, which every PC since about 2015 has. The model comes from packed_models.py.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from changelog import ROOT

SOURCE, COMMIT = "https://github.com/ServeurpersoCom/qwentts.cpp", "f7e9ad57e01b2fb6a3f55785d683e09a19cc0153"
CACHE = ROOT / "frontend" / "artifacts" / "cache" / f"voice-engine-{COMMIT[:8]}"
FLAGS = {"CMAKE_BUILD_TYPE": "Release", "CMAKE_C_COMPILER": "gcc", "CMAKE_CXX_COMPILER": "g++", "BUILD_SHARED_LIBS": "OFF", "GGML_NATIVE": "OFF",
         "GGML_AVX2": "ON", "GGML_FMA": "ON", "GGML_F16C": "ON", "GGML_BMI2": "ON", "GGML_OPENMP": "OFF", "CMAKE_EXE_LINKER_FLAGS": "-static"}


def run(*command: object, cwd: Path | None = None) -> None:
    print("+", *command, flush=True)
    subprocess.run([str(c) for c in command], check=True, cwd=cwd)


def engine() -> Path:
    """The folder with tts-server.exe and the licences; built once, then kept."""
    ready = CACHE / "ready"
    if (ready / "tts-server.exe").is_file():
        return ready
    source = CACHE / "source"
    if not (source / ".git").exists():
        source.mkdir(parents=True, exist_ok=True)
        run("git", "init", "-q", cwd=source)
        run("git", "remote", "add", "origin", SOURCE, cwd=source)
    run("git", "fetch", "-q", "--depth", "1", "origin", COMMIT, cwd=source)
    run("git", "-c", "advice.detachedHead=false", "checkout", "-q", "--force", COMMIT, cwd=source)
    run("git", "submodule", "update", "-q", "--init", "--recursive", "--depth", "1", cwd=source)
    run("cmake", "-S", ".", "-B", "build", "-G", "Ninja", *(f"-D{k}={v}" for k, v in FLAGS.items()), cwd=source)
    run("cmake", "--build", "build", "--target", "tts-server", "-j", "8", cwd=source)
    new = CACHE / "new"
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir()
    shutil.copy2(source / "build" / "tts-server.exe", new)
    shutil.copy2(source / "LICENSE", new / "LICENSE-qwentts.txt")
    shutil.copy2(source / "ggml" / "LICENSE", new / "LICENSE-ggml.txt")
    shutil.rmtree(ready, ignore_errors=True)
    new.rename(ready)
    return ready


if __name__ == "__main__":
    print(engine())
    sys.exit(0)
