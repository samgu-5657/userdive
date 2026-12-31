"""Which graphics card is in this computer, and which of the model programs (llama-server) works with it.

There is one build of llama.cpp per kind of card: CUDA for NVIDIA, ROCm for AMD, Vulkan for nearly every card. They lie in the program
folder itself or each in a folder of its own inside it, under any name. Which one is taken is not guessed from names alone: every build is asked
which cards it can use, so that an old driver or a card it does not know leads to the next one."""
from __future__ import annotations

import ctypes
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

MAKERS = {0x10DE: "nvidia", 0x1002: "amd", 0x8086: "intel"}
NAMES = {"cuda": "CUDA", "rocm": "ROCm", "vulkan": "Vulkan", "sycl": "SYCL", "cpu": "只用处理器", "": "未知"}
ORDER = {"nvidia": ("cuda", "vulkan"), "amd": ("rocm", "vulkan"), "intel": ("sycl", "vulkan")}
LIBRARIES = {"cuda": "ggml-cuda.dll", "rocm": "ggml-hip.dll", "sycl": "ggml-sycl.dll", "vulkan": "ggml-vulkan.dll"}
BUILT_IN = 1.5 * 1024 ** 3                   # less memory of its own: graphics inside the processor, which borrows the computer's
ASK_S = 20.0
# CUDA 13 has given up the cards before the RTX 20 and GTX 16 series; Vulkan still knows them.
OLD_NVIDIA = re.compile(r"\bGTX (?:[4-9]\d\d|10\d\d)|\bGT \d|\bMX[1-3]\d\d|Quadro [KMP]\d|TITAN (?:X|V)|Tesla [KMPV]", re.I)
_DEVICE = re.compile(r"^\s+([A-Za-z]+\d+): (.+) \((\d+) MiB")
RELEASE = "https://github.com/ggml-org/llama.cpp/releases/tag/b13662"        # the version everything here was measured with
FILES = {"cuda": ("llama-b13662-bin-win-cuda-13.5-x64.zip", "cudart-llama-bin-win-cuda-13.5-x64.zip"),
         "rocm": ("llama-b13662-bin-win-rocm-10.0-x64.zip",), "vulkan": ("llama-b13662-bin-win-vulkan-x64.zip",)}


@dataclass(frozen=True)
class Card:
    name: str
    maker: str                               # nvidia | amd | intel | ""
    memory: int                              # its own, in bytes

    @property
    def built_in(self) -> bool:
        return self.memory < BUILT_IN


@dataclass(frozen=True)
class Engine:
    exe: Path
    kind: str = ""                           # cuda | rocm | vulkan | sycl | cpu | "" (not known)
    device: str = ""                         # which card to use, if the program sees several
    sees: bool = True                        # False: it cannot use the graphics card


class _Desc(ctypes.Structure):               # DXGI_ADAPTER_DESC1
    _fields_ = [("name", ctypes.c_wchar * 128), ("vendor", ctypes.c_uint), ("device", ctypes.c_uint), ("sub", ctypes.c_uint), ("revision", ctypes.c_uint),
                ("own", ctypes.c_size_t), ("system", ctypes.c_size_t), ("shared", ctypes.c_size_t), ("luid", ctypes.c_longlong), ("flags", ctypes.c_uint)]


def cards() -> list[Card]:
    """The graphics cards that are in the computer now, the one with the most memory first. Windows' registry also remembers cards that were
    taken out, and counts borrowed memory for built-in graphics; DXGI does neither."""
    if sys.platform != "win32":
        return []

    def call(thing, number, *types):
        table = ctypes.cast(ctypes.cast(thing, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[number])
    out = []
    try:
        factory, wanted = ctypes.c_void_p(), (ctypes.c_ubyte * 16)(*bytes.fromhex("78ae0a776ff2ba4da829253c83d1b387"))        # IDXGIFactory1
        if ctypes.WinDLL("dxgi").CreateDXGIFactory1(wanted, ctypes.byref(factory)) or not factory:
            return []
        try:
            for i in range(16):
                adapter, desc = ctypes.c_void_p(), _Desc()
                if call(factory, 12, ctypes.c_uint, ctypes.c_void_p)(factory, i, ctypes.byref(adapter)):         # EnumAdapters1
                    break
                try:
                    if not call(adapter, 10, ctypes.c_void_p)(adapter, ctypes.byref(desc)) and not desc.flags & 2:       # GetDesc1; 2: drawn by the processor
                        out.append(Card(desc.name.strip(), MAKERS.get(desc.vendor, ""), int(desc.own)))
                finally:
                    call(adapter, 2)(adapter)                                                                  # Release
        finally:
            call(factory, 2)(factory)
    except (OSError, AttributeError):
        return []
    return sorted(out, key=lambda c: -c.memory)


@lru_cache(1)
def best_card() -> Card | None:
    return next(iter(cards()), None)


def kind_of(exe: Path) -> str:
    return next((kind for kind, library in LIBRARIES.items() if (exe.parent / library).is_file()), "cpu" if (exe.parent / "ggml-base.dll").is_file() else "")


def found(folder: Path) -> list[Path]:
    """The programs in the folder itself and in the folders directly inside it."""
    try:
        return [p for p in (folder / "llama-server.exe", *sorted(folder.glob("*/llama-server.exe"))) if p.is_file()]
    except OSError:
        return []


def devices(exe: Path, run=subprocess.run) -> list[tuple[str, str, int]] | None:
    """What the program can calculate on: short name, name of the card, MiB. None: it did not say, for example because it is too old for the question."""
    try:
        done = run([str(exe), "--list-devices"], cwd=str(exe.parent), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                   timeout=ASK_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    text = done.stdout.decode("utf-8", "replace")
    if "Available devices" not in text:
        return None
    return [(m[1], m[2], int(m[3])) for m in map(_DEVICE.match, text.splitlines()) if m]


def choose(folder: Path, card: Card | None, ask=devices) -> Engine:
    """The program to start the model with. There is always an answer; sees=False means the graphics card would stay unused."""
    programs = [(exe, kind_of(exe)) for exe in found(folder)]
    if not programs:
        return Engine(folder / "llama-server.exe", sees=False)
    order = ORDER.get(card.maker if card else "", ("cuda", "rocm", "vulkan"))
    programs.sort(key=lambda p: order.index(p[1]) if p[1] in order else len(order))
    silent = None
    for exe, kind in programs:
        if kind == "cpu":
            continue
        seen = ask(exe)
        if seen is None:
            silent = silent or (Engine(exe, kind) if kind in order or not kind else None)
        elif seen:
            same = [d for d in seen if card and (d[1].lower() in card.name.lower() or card.name.lower() in d[1].lower())]
            best = max(same or seen, key=lambda d: d[2])
            return Engine(exe, kind, best[0] if len(seen) > 1 else "")
    if silent:
        return silent
    # none can use the card: rather one without demands than one for the wrong maker
    exe, kind = next((p for p in programs if p[1] in ("cpu", "vulkan", "")), programs[0])
    return Engine(exe, kind, sees=False)


def wanted(card: Card | None) -> str:
    """Which kind to download for this card."""
    if card and card.maker == "nvidia" and not OLD_NVIDIA.search(card.name):
        return "cuda"
    return "rocm" if card and card.maker == "amd" and not card.built_in else "vulkan"


def advice(card: Card | None) -> str:
    """What to download, in words for the user."""
    kind = wanted(card)
    what = " 和 ".join(FILES[kind])
    return (f"你的显卡是 {card.name}，用 {NAMES[kind]} 版。" if card else "没有认出显卡，先用 Vulkan 版。") + f"下载 {what}，" + \
        ("都" if len(FILES[kind]) > 1 else "") + f"解压到 {kind} 文件夹"


def why_not(engine: Engine, card: Card | None) -> str:
    """For the user, if the model would have to do without the graphics card."""
    if engine.sees or not engine.exe.is_file():
        return ""
    driver = "，或者先更新 NVIDIA 显卡驱动" if card and card.maker == "nvidia" and wanted(card) == "cuda" else ""
    return f"现有的模型程序用不了你的显卡，会非常慢。{advice(card)}{driver}"
