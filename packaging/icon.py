"""Makes the icons of all three systems from one square picture of 聆汐. Needs Pillow; run it at home and commit the result.

    .venv\\Scripts\\python.exe packaging\\icon.py face.png [face-small.png]

The second picture, a simpler one, is used for 48 pixels and less.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "icon" / "lingxi"
SIZES, SMALL = (16, 20, 24, 32, 40, 48, 64, 128, 256), 48


def rounded(picture: Image.Image, size: int) -> Image.Image:
    """Cut to the shape that icons have today; drawn four times as large, so that the edge is smooth."""
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1), size * 4 * 0.225, fill=255)
    out = picture.convert("RGBA").resize((size, size), Image.LANCZOS)
    out.putalpha(mask.resize((size, size), Image.LANCZOS))
    return out


def make(picture: Path, to: Path = OUT, small: Path | None = None) -> None:
    big = Image.open(picture)
    if big.width != big.height or big.width < 1024:
        raise SystemExit(f"{picture}: a square picture of at least 1024 pixels is needed, this one is {big.width} x {big.height}")
    little = Image.open(small) if small else big
    to.parent.mkdir(parents=True, exist_ok=True)
    images = [rounded(little if s <= SMALL else big, s) for s in SIZES]
    images[-1].save(to.with_suffix(".ico"), sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    rounded(big, 1024).save(to.with_suffix(".icns"))
    rounded(big, 512).save(to.with_suffix(".png"))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    make(Path(sys.argv[1]), small=Path(sys.argv[2]) if len(sys.argv) == 3 else None)
