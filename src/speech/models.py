"""The speech models in the speech folder: which are there, which can be used, and a try before one is taken into use.

A model is an unpacked folder of sherpa-onnx. Only streaming transducers can be used, they write along while one speaks.

    python -m speech.models DIR            # loads the model in DIR once; 0 if it works
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

USUAL = "x-asr"                              # measured best of those tried (docs/MILESTONES.md, M4)
BUILT_IN = Path(__file__).resolve().parents[2] / "speech"       # the ones that come with the Windows package
PARTS = ("encoder", "decoder", "joiner")


@dataclass(frozen=True)
class EarModel:
    path: Path
    kind: str                                # hear | stop
    size: int                                # of the files that are used
    problem: str = ""

    @property
    def title(self) -> str:
        """The folder's name without what says nothing to the user."""
        name = self.path.name.removeprefix("sherpa-onnx-")
        return {"x-asr": "X-ASR", "rumble": "Rumble"}.get(next((k for k in ("x-asr", "rumble") if k in name), ""), "") or name

    @property
    def usable(self) -> bool:
        return not self.problem


def parts(folder: Path) -> dict[str, Path] | None:
    """The files of a transducer; the small (int8) encoder and joiner first. None if one is missing."""
    found = {}
    for part in PARTS:
        files = sorted(folder.glob(f"{part}*.onnx"), key=lambda p: (("int8" in p.name) is (part == "decoder"), p.name))
        if not files:
            return None
        found[part] = files[0]
    tokens = folder / "tokens.txt"
    return {**found, "tokens": tokens} if tokens.is_file() else None


def look_at(folder: Path) -> EarModel | None:
    """None if there is no model in it."""
    onnx = list(folder.glob("*.onnx"))
    if not onnx:
        return None
    kind, files = "stop" if "kws" in folder.name else "hear", parts(folder)
    if files is None:
        whole = "encoder" in " ".join(p.name for p in onnx)
        return EarModel(folder, kind, sum(p.stat().st_size for p in onnx),
                        "这种模型要等你说完才能写字，现在还不支持" if whole else "文件不全，或者不是听写模型")
    return EarModel(folder, kind, sum(p.stat().st_size for p in files.values()))


def folders(folder: Path) -> list[Path]:
    """The folders inside the user's own speech folder, then those that came with the package and are not there already."""
    out: dict[str, Path] = {}
    for place in (folder, BUILT_IN):
        try:
            for p in sorted(place.iterdir()):
                if p.is_dir():
                    out.setdefault(p.name, p)
        except OSError:
            pass
    return list(out.values())


def find(folder: Path) -> list[EarModel]:
    return [m for m in map(look_at, folders(folder)) if m]


def stop_words(folder: Path) -> Path | None:
    """The model that knows only the stop words."""
    return next((p for p in folders(folder) if "kws" in p.name), None)


def in_use(models: list[EarModel], chosen: str = "") -> EarModel | None:
    """The one the user chose (by the name of its folder), else the usual one, else the first that can be used."""
    hear = [m for m in models if m.kind == "hear" and m.usable]
    return next((m for m in hear if m.path.name == chosen), None) or next((m for m in hear if USUAL in m.path.name), None) or next(iter(hear), None)


def load(folder: Path, *, threads: int = 2, **more):
    import sherpa_onnx
    f = parts(folder)
    if f is None:
        raise FileNotFoundError(f"no streaming transducer in {folder.name}")
    return sherpa_onnx.OnlineRecognizer.from_transducer(str(f["tokens"]), str(f["encoder"]), str(f["decoder"]), str(f["joiner"]),
                                                        num_threads=threads, **more)


def works(folder: Path, timeout_s: float = 60.0) -> bool:
    """Load it in a process of its own: a model of the wrong kind may end the whole process, not only raise an error."""
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    try:
        return subprocess.run([sys.executable, "-m", "speech.models", str(folder)], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=timeout_s, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main(folder: str) -> int:
    import numpy as np
    r = load(Path(folder))
    s = r.create_stream()
    s.accept_waveform(16000, np.zeros(16000, dtype=np.float32))       # a second of silence, nothing is recorded
    while r.is_ready(s):
        r.decode_stream(s)
    r.get_result(s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
