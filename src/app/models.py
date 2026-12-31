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
# The same without the desktop: what the model needs besides its weights, whatever else is on the card. Measured 2026-12-30 with
# 3.4 GB in use by other programs: 42 layers, a new picture takes 10 s; 46 layers, 28 s, because the vision part spills into RAM.
OWN_NEEDS = 2.7 * GB
ALL_LAYERS = 99
# Kinds of models with a big table of word pairs in their last part. It is read from the disk row by row and never lies on the
# graphics card. The number: what such a model needs there besides its weights (measured 2026-12-30 with 16384 tokens of context: 1.0 GB,
# with pictures and its own drafts). One layer too many costs more than one too few: with 32768 tokens all layers were slower than 41 of 42.
TABLE = {"qwen4exp": 1.4 * GB}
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
    table: int = 0                           # how much of the size stays on the disk
    drafts: bool = False                     # it can guess its own next words, which the server uses to be quicker

    @property
    def usable(self) -> bool:
        return not self.vision and not self.problem


def look_at(path: Path) -> ModelFile:
    size, part, problem, last = path.stat().st_size, _PART.search(path.stem), "", 0
    if part:
        others = [path.with_name(f"{path.stem[:part.start()]}-{i:05d}-of-{part[2]}.gguf") for i in range(1, int(part[2]) + 1)]
        missing = [p for p in others if not p.exists()]
        size = sum(p.stat().st_size for p in others if p.exists())
        last = others[-1].stat().st_size if len(others) > 1 and not missing else 0
        problem = f"还缺 {len(missing)} 个分卷文件" if missing else ""
    try:
        h = read_header(path)
    except (NotGguf, OSError):
        return ModelFile(path, path.stem, "", size, 0, 0, problem="文件打不开，可能没有下载完整")
    kind = str(h.get("general.architecture", ""))
    vision = kind == "clip" or h.get("general.type") == "mmproj"
    width = h.get("clip.vision.projection_dim" if vision else f"{kind}.embedding_length", 0)
    title = str(h.get("general.name") or path.stem)
    return ModelFile(path, title, kind, size, int(h.get(f"{kind}.block_count", 0)), int(width or 0), vision, problem,
                     last if kind in TABLE else 0, bool(h.get(f"{kind}.nextn_predict_layers")))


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


def memory_in_use() -> int:
    """How much of the graphics card's own memory all programs use at this moment, in bytes; 0 if Windows does not say."""
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    class Item(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_longlong)]
    try:
        pdh, query, counter = ctypes.WinDLL("pdh"), ctypes.c_void_p(), ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)):
            return 0
        try:
            if pdh.PdhAddEnglishCounterW(query, r"\GPU Adapter Memory(*)\Dedicated Usage", None, ctypes.byref(counter)) or pdh.PdhCollectQueryData(query):
                return 0
            size, count = wintypes.DWORD(0), wintypes.DWORD(0)
            pdh.PdhGetFormattedCounterArrayW(counter, 0x400, ctypes.byref(size), ctypes.byref(count), None)          # 0x400: as a large number
            if not size.value:
                return 0
            room = (ctypes.c_byte * size.value)()
            if pdh.PdhGetFormattedCounterArrayW(counter, 0x400, ctypes.byref(size), ctypes.byref(count), room):
                return 0
            return max((i.value for i in ctypes.cast(room, ctypes.POINTER(Item * count.value)).contents), default=0)
        finally:
            pdh.PdhCloseQuery(query)
    except (OSError, AttributeError):
        return 0


def layers_that_fit(model: ModelFile, vision: ModelFile | None, card: int, in_use: int = 0) -> int:
    """How many layers to put on the graphics card. The rest runs on the processor, much slower.
    in_use: what other programs occupy there now; a browser and a game shop can take several GB."""
    if not card or not model.blocks:
        return ALL_LAYERS
    each = (model.size - model.table) / (model.blocks + 1)
    others = max(KEEP_FREE - OWN_NEEDS, in_use)                 # the desktop alone, if Windows does not say
    room = (card - others - TABLE.get(model.kind, OWN_NEEDS) - (vision.size if vision else 0)) / each
    return ALL_LAYERS if room >= model.blocks + 1 else max(0, int(room))


def looking(model: ModelFile | None) -> VisionOptions:
    """How to ask this model where something is on a picture."""
    name = f"{model.title} {model.path.stem}".lower() if model else ""
    if "ui-tars" in name or "ui tars" in name:
        return VisionOptions(check_name=True)
    if "reflex" in name:
        return VisionOptions(style="reflex", check_name=True)
    return VisionOptions(style="point", effort="low", answer_tokens=500, check_name=True, begun=True)
