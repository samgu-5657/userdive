"""Read-only screen capture, kept in memory only.

A capture covers a screen Region in physical pixels, one image pixel per screen pixel, so a point found
in the image (or in the resized image sent to the model) maps straight back to mouse coordinates.
Pixels are never written to disk or logs here: a screenshot can show anything the user has open, and
repr() / describe() only give its size and position.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

import mss
from PIL import Image

from .coordinate_mapper import CoordinateError, Region, pixels_to_screen, virtual_screen


@dataclass(frozen=True)
class Capture:
    image: Image.Image = field(repr=False)
    region: Region
    taken_at: float                     # time.time()

    def to_screen(self, x: float, y: float, image_size: tuple[int, int] | None = None) -> tuple[float, float]:
        """Point in the image (or in a resized copy of image_size, e.g. ImageInput.sent_size) -> screen."""
        return pixels_to_screen(x, y, image_size or self.image.size, self.region)

    def describe(self) -> dict:
        r = self.region
        return {"region": [r.left, r.top, r.width, r.height], "size": list(self.image.size),
                "taken_at": self.taken_at}


def clip(region: Region, bounds: Region) -> Region:
    left, top = max(region.left, bounds.left), max(region.top, bounds.top)
    right, bottom = min(region.right, bounds.right), min(region.bottom, bounds.bottom)
    if right <= left or bottom <= top:
        raise CoordinateError("the area to capture is outside the screen")
    return Region.from_ltrb(left, top, right, bottom)


def capture(region: Region | None = None, *, grabber: Callable = mss.MSS) -> Capture:
    """Capture a region (clipped to the virtual screen) or, by default, the whole virtual screen."""
    bounds = virtual_screen()
    r = clip(region, bounds) if region is not None else bounds
    with grabber() as s:                # mss handles are bound to a thread: one per call
        shot = s.grab({"left": r.left, "top": r.top, "width": r.width, "height": r.height})
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    if img.size != (r.width, r.height):
        raise CoordinateError(f"captured {img.size} for a {r.width}x{r.height} region (process not DPI aware?)")
    return Capture(img, r, time.time())
