"""Which big model to recommend for a graphics card, and the files of it on Hugging Face. Only tables: nothing is asked of the internet.

What has to lie on the card is worked out as in models.layers_that_fit: the weights without the table, what the model needs besides them, the
vision file and the desktop. Sizes were compared with the site on 2026-12-31."""
from __future__ import annotations

from dataclasses import dataclass

GB = 1024 ** 3
QWEN = "https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF"
REFLEX = "https://huggingface.co/zachreichert2000/Open-Skydive-Reflex-4B-v5.0-GGUF"


@dataclass(frozen=True)
class File:
    page: str
    path: str
    size: int                                # bytes
    save_as: str = ""                        # the name it must have here, if it has another one there

    @property
    def name(self) -> str:
        return self.path.split("/")[-1]

    @property
    def link(self) -> str:
        """Starts the download."""
        return f"{self.page}/resolve/main/{self.path}?download=true"


@dataclass(frozen=True)
class Pick:
    title: str
    least: float                             # GB of graphics memory from which on it is recommended
    card: str                                # the same in words
    files: tuple[File, ...]
    eyes: File
    note: str                                # how well it is known to work
    on_disk: int = 0                         # how much of it is read from the disk and takes no graphics memory

    @property
    def page(self) -> str:
        return self.eyes.page

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)


def _qwen(build: str, size: int, least: float, card: str, note: str) -> Pick:
    name = f"Qwen4-35B-A3B-GSQ-RCO-{build}-0000{{}}-of-00002.gguf"
    return Pick(f"Qwen4-35B {build}", least, card, (File(QWEN, name.format(1), size),
                File(QWEN, "ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf", 21760487616, save_as=name.format(2))),        # one table for every build
                File(QWEN, "mmproj-Qwen4-35B-A3B-BF16.gguf", 902822048), note, 21760487616)


PICKS = (_qwen("Q3_K", 16614736160, 19.0, "20 GB 或更大", "在 20 GB 的显卡上测过"),
         _qwen("IQ2_S", 13386391840, 15.0, "16 GB", "压缩得更小的版本，没测过"),
         Pick("Open-Skydive-Reflex-4B", 0.0, "更小", (File(REFLEX, "Open-Skydive-Reflex-4B-v5.0-Q4_K_M.gguf", 2956129056),),
              File(REFLEX, "mmproj-Open-Skydive-Reflex-4B-v5.0-bf16.gguf", 839326528), "快，但听指令不够准；只在 20 GB 的显卡上测过"))
SMALLEST = 7.0                               # GB; with less even the smallest does not fit as a whole


def pick(memory: int) -> Pick:
    """memory: the graphics card's own, in bytes."""
    return next(p for p in PICKS if memory / GB >= p.least)


def gb(size: int) -> str:
    """As Hugging Face counts: 1 GB is a thousand million bytes."""
    return f"{size / 1e9:.1f} GB"


def says(memory: int, using: str = "") -> str:
    """The recommendation in one line for the user. using: the name of the model file in use."""
    p = pick(memory)
    if using == p.files[0].name:
        return f"你正在用的 {p.title} 就是适合这张显卡的，不用换"
    slow = "。显存放不下整个模型，会比较慢" if memory / GB < SMALLEST else ""
    disk = f"（其中 {gb(p.on_disk)} 留在硬盘上，不占显存）" if p.on_disk else ""
    return f"推荐 {p.title}：模型 {gb(p.size)}{disk}，看图再加 {gb(p.eyes.size)}。{p.note}{slow}"
