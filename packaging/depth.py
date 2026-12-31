"""How near each part of a figure is, so that she turns like a body and not like a sheet of paper.

    python packaging/depth.py        # writes depth.png for every outfit, those in frontend/art/outfits too

A guess from the outline: the figure is blown up like a balloon, and the head is a flat-fronted ball in front of the hair. The front of
the face is flat on purpose: both eyes stay equally big when she turns.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
PORTRAITS, STORED = ROOT / "frontend/src/Userdive.App/Assets/Portrait", ROOT / "frontend/art/outfits"
SCALE = 8                                        # one value for a square of so many pixels


def faces() -> dict[str, tuple[int, int]]:
    text = "".join((ROOT / "frontend" / f).read_text(encoding="utf-8") for f in ("src/Userdive.App/Controls/Wardrobe.cs", "tests/Userdive.Tests/Stored.cs"))
    return {m[1]: (int(m[2]), int(m[3])) for m in re.finditer(r'new\("(\w+)", "[^"]+", new\((\d+), (\d+)\)', text)}


def depth(alpha: Image.Image, face: tuple[int, int]) -> Image.Image:
    width, height = alpha.size
    small = alpha.resize((width // SCALE, height // SCALE), Image.BOX)
    room = Image.new("L", (small.width + 120, small.height + 120))                  # so that nothing counts as solid beyond the edge
    room.paste(small, (60, 60))
    balloon = np.zeros((small.height, small.width))
    for radius in (4, 9, 16, 26):
        soft = np.asarray(room.filter(ImageFilter.GaussianBlur(radius)), float)[60:-60, 60:-60] / 255
        balloon += np.sqrt(np.clip(soft * 2 - 1, 0, 1)) / 4
    y, x = np.mgrid[:small.height, :small.width] * SCALE + SCALE / 2
    out = np.sqrt(((x - face[0]) / 138) ** 2 + ((y - face[1] + 8) / 142) ** 2)
    edge = np.clip((out - 0.55) / np.where(y > face[1], 1.05, 0.7), 0, 1)           # slowly from the chin over the neck
    head = 1 - edge * edge * (3 - 2 * edge)                                          # quite flat as far as the eyes reach
    hair = 0.75 * balloon * (1 - 0.45 * np.clip(1.9 - out, 0, 1))                    # around the head the hair lies further back
    near = hair * (1 - head) + 0.86 * head
    blurred = Image.fromarray((np.clip(near, 0, 1) * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(3))
    return blurred


def main() -> None:
    for name, face in faces().items():
        home = next(p / name for p in (PORTRAITS, STORED) if (p / name).is_dir())
        with Image.open(home / "figure.webp") as figure:
            depth(figure.getchannel("A"), face).save(home / "depth.png", optimize=True)


if __name__ == "__main__":
    main()
