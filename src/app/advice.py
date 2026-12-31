"""Which big model to recommend for a graphics card, and the files of it on Hugging Face. The table is picks.json, which the website shows
too; nothing is asked of the internet.

What has to lie on the card is worked out as in models.layers_that_fit: the weights without the table, what the model needs besides them, the
vision file and the desktop."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

GB = 1024 ** 3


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


def read(file: Path = Path(__file__).with_name("picks.json")) -> tuple[Pick, ...]:
    """The one for the most memory first."""
    return tuple(Pick(**{**p, "files": tuple(File(**f) for f in p["files"]), "eyes": File(**p["eyes"])})
                 for p in json.loads(file.read_text(encoding="utf-8"))["picks"])


PICKS = read()
SMALLEST = 7.5                               # GB; with less even the smallest does not fit as a whole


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
