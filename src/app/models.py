"""Model files on this computer: which ones there are, what belongs together, and how much fits on the graphics card."""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from locator import VisionOptions

from .gguf import NotGguf, read_header

GB = 1024 ** 3
# Kept free on the graphics card besides the weights: the desktop, the conversation, and working space for pictures.
# Measured 2026-12-28 with Muse on 20 GB: 50 of 53 layers is the most that keeps the vision part on the card.
KEEP_FREE = 4.0 * GB
ALL_LAYERS = 99
_PART = re.compile(r"-(\d{5})-of-(\d{5})$")


@dataclass(frozen=True)
class ModelFile:
    path: Path
    title: str                               # the name in the file, or the file name
    kind: str                                # architecture, e.g. "muse-glimmer"
    size: int                                # all parts
    blocks: int
    width: int                               # a vision file belongs to models of the same width
    vision: bool = False                     # True: a vision file (mmproj), no model by itself
    problem: str = ""

    @property
    def usable(self) -> bool:
        return not self.vision and not self.problem


def look_at(path: Path) -> ModelFile:
    size, part, problem = path.stat().st_size, _PART.search(path.stem), ""
    if part:
        others = [path.with_name(f"{path.stem[:part.start()]}-{i:05d}-of-{part[2]}.gguf") for i in range(1, int(part[2]) + 1)]
        missing = [p for p in others if not p.exists()]
        size = sum(p.stat().st_size for p in others if p.exists())
        problem = f"还缺 {len(missing)} 个分卷文件" if missing else ""
    try:
        h = read_header(path)
    except (NotGguf, OSError):
        return ModelFile(path, path.stem, "", size, 0, 0, problem="文件打不开，可能没有下载完整")
    kind = str(h.get("general.architecture", ""))
    vision = kind == "clip" or h.get("general.type") == "mmproj"
    width = h.get("clip.vision.projection_dim" if vision else f"{kind}.embedding_length", 0)
    title = str(h.get("general.name") or path.stem)
    return ModelFile(path, title, kind, size, int(h.get(f"{kind}.block_count", 0)), int(width or 0), vision, problem)


def find_models(folders: list[Path]) -> list[ModelFile]:
    """Folders are searched directly; the one for new models also one level down. Every file once."""
    seen, out = set(), []
    for i, folder in enumerate(folders):
        for path in [p for pattern in (("*.gguf", "*/*.gguf") if i == 0 else ("*.gguf",)) for p in sorted(folder.glob(pattern))]:
            part = _PART.search(path.stem)
            if (part and int(part[1]) != 1) or path.resolve() in seen or not path.is_file():
                continue
            seen.add(path.resolve())
            out.append(look_at(path))
    return out


def vision_for(model: ModelFile, files: list[ModelFile], chosen: str = "") -> ModelFile | None:
    """The vision file for a model: the one chosen by hand, else one of the same width with the most similar name."""
    eyes = [f for f in files if f.vision and not f.problem]
    if chosen:
        hit = next((f for f in eyes if str(f.path) == chosen), None)
        if hit:
            return hit
    words = lambda text: set(re.findall(r"[a-z]+|\d+", text.lower()))  # noqa: E731
    fits = [f for f in eyes if f.width and f.width == model.width]
    return max(fits, key=lambda f: len(words(f.path.stem) & words(model.path.stem)), default=None)


def card_memory() -> int:
    """Memory of the best graphics card in bytes, as Windows knows it; 0 if unknown. Built-in graphics do not count."""
    if sys.platform != "win32":
        return 0
    import winreg
    base, best = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}", 0
    for i in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{base}\{i:04d}") as key:
                name, size = winreg.QueryValueEx(key, "DriverDesc")[0], winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")[0]
        except OSError:
            continue
        if "intel" not in name.lower() and isinstance(size, int):
            best = max(best, size)
    return best


def layers_that_fit(model: ModelFile, vision: ModelFile | None, card: int) -> int:
    """How many layers to put on the graphics card. The rest runs on the processor, much slower."""
    if not card or not model.blocks:
        return ALL_LAYERS
    each = model.size / (model.blocks + 1)
    room = (card - KEEP_FREE - (vision.size if vision else 0)) / each
    return ALL_LAYERS if room >= model.blocks + 1 else max(0, int(room))


def looking(model: ModelFile | None) -> VisionOptions:
    """How to ask this model where something is on a picture."""
    name = f"{model.title} {model.path.stem}".lower() if model else ""
    if "ui-tars" in name or "ui tars" in name:
        return VisionOptions(check_name=True)
    if "reflex" in name:
        return VisionOptions(style="reflex", check_name=True)
    return VisionOptions(style="point", effort="low", answer_tokens=500, check_name=True)
