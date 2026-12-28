"""Coordinate conversion between model images and the Windows desktop.

Coordinate spaces
-----------------
* **Screen space**: Windows virtual-desktop coordinates in *physical* pixels. This is what
  SendInput (with absolute virtual-desk mapping), UI Automation BoundingRectangle and mss use
  **when the process is per-monitor-DPI-aware (v2)**. Call
  :func:`enable_per_monitor_dpi_awareness` once at process start; otherwise Windows virtualizes
  coordinates for DPI-unaware processes and every conversion below is off by the scale factor.
  The virtual desktop origin can be negative (monitors left of / above the primary).
* **Capture space**: pixels of the screenshot. For a DPI-aware capture of a screen ``Region``
  the capture size equals the region size, but the functions accept a different capture size
  so that logical/physical mismatches are handled explicitly instead of silently.
* **Model-input space**: pixels of the (possibly resized) image actually sent to the model.
  Qwen2.5-VL based models (UI-TARS-1.5) emit *absolute pixel coordinates in this space*.
* **Relative-1000 space**: 0..1000 normalized coordinates (Qwen2-VL / UI-TARS 1.0 convention).

Calibrated result for UI-TARS-1.5-7B on llama.cpp: see reports/coordinate_calibration.json.
The calibration decides which ``CoordSpace`` to use; nothing here hardcodes the answer.
"""
from __future__ import annotations

import ctypes
import math
from dataclasses import dataclass
from enum import Enum

IMAGE_FACTOR = 28  # Qwen2.5-VL: patch 14 x spatial merge 2
TOKEN_PIXELS = IMAGE_FACTOR * IMAGE_FACTOR  # one visual token covers 28x28 input pixels
MAX_RATIO = 200


class CoordinateError(ValueError):
    """Raised when a coordinate cannot be mapped to a valid on-screen position."""


class CoordSpace(str, Enum):
    MODEL_PIXELS = "model_pixels"      # absolute pixels of the image sent to the model
    RELATIVE_1000 = "relative_1000"    # 0..1000 normalized
    CAPTURE_PIXELS = "capture_pixels"  # absolute pixels of the original screenshot


@dataclass(frozen=True)
class Region:
    """Axis-aligned rectangle in screen space (physical pixels). right/bottom are exclusive."""
    left: int
    top: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"Region must have positive size, got {self.width}x{self.height}")

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @classmethod
    def from_ltrb(cls, left: int, top: int, right: int, bottom: int) -> "Region":
        return cls(left, top, right - left, bottom - top)

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom

    def center(self) -> tuple[float, float]:
        return (self.left + self.width / 2.0, self.top + self.height / 2.0)


# ---------------------------------------------------------------- model input sizing
def _round_by(n: float, f: int) -> int:
    return round(n / f) * f


def _floor_by(n: float, f: int) -> int:
    return math.floor(n / f) * f


def _ceil_by(n: float, f: int) -> int:
    return math.ceil(n / f) * f


def smart_resize(height: int, width: int, factor: int = IMAGE_FACTOR,
                 min_pixels: int = 100 * TOKEN_PIXELS,
                 max_pixels: int = 16384 * TOKEN_PIXELS) -> tuple[int, int]:
    """Qwen2.5-VL / UI-TARS official smart_resize. Returns (height, width), both multiples of factor."""
    if min(height, width) <= 0:
        raise ValueError("image size must be positive")
    if max(height, width) / min(height, width) > MAX_RATIO:
        raise ValueError(f"aspect ratio must be < {MAX_RATIO}")
    h_bar = max(factor, _round_by(height, factor))
    w_bar = max(factor, _round_by(width, factor))
    if h_bar * w_bar > max_pixels:
        beta = math.sqrt((height * width) / max_pixels)
        h_bar = _floor_by(height / beta, factor)
        w_bar = _floor_by(width / beta, factor)
    elif h_bar * w_bar < min_pixels:
        beta = math.sqrt(min_pixels / (height * width))
        h_bar = _ceil_by(height * beta, factor)
        w_bar = _ceil_by(width * beta, factor)
    return h_bar, w_bar


def model_input_size(width: int, height: int, max_tokens: int = 2116,
                     min_tokens: int = 1024) -> tuple[int, int]:
    """Size (width, height) to pre-resize a capture to before sending it to the model.

    Pre-resizing to exact multiples of 28 inside the server's token limits means llama.cpp does
    not resize or pad the image again, so the model-input space is known exactly.
    Defaults: llama.cpp caps Qwen-VL images at 2116 tokens; grounding needs >= 1024 tokens.
    """
    h, w = smart_resize(height, width, min_pixels=min_tokens * TOKEN_PIXELS,
                        max_pixels=max_tokens * TOKEN_PIXELS)
    return w, h


def image_tokens(width: int, height: int) -> int:
    """Visual tokens for an image whose sides are multiples of 28."""
    return (width // IMAGE_FACTOR) * (height // IMAGE_FACTOR)


# ---------------------------------------------------------------- conversions
def _check_finite(x: float, y: float) -> None:
    if not (math.isfinite(x) and math.isfinite(y)):
        raise CoordinateError(f"non-finite coordinate ({x}, {y})")


def normalize_to_screen(x: float, y: float, region: Region, scale: float = 1000.0) -> tuple[float, float]:
    """Relative coordinates (0..scale) over the captured region -> screen space."""
    _check_finite(x, y)
    return (region.left + x / scale * region.width, region.top + y / scale * region.height)


def pixels_to_screen(x: float, y: float, image_size: tuple[int, int], region: Region) -> tuple[float, float]:
    """Absolute pixels on an image of ``image_size`` (w, h) that shows ``region`` -> screen space.

    Use with the model-input size for UI-TARS-1.5 output, or with the capture size for capture
    pixels. Handles resize in both axes independently and the region (monitor/crop) origin.
    """
    _check_finite(x, y)
    iw, ih = image_size
    if iw <= 0 or ih <= 0:
        raise CoordinateError(f"invalid image size {image_size}")
    return (region.left + x * region.width / iw, region.top + y * region.height / ih)


def crop_to_screen(x: float, y: float, crop_box: tuple[int, int, int, int],
                   capture_region: Region, capture_size: tuple[int, int] | None = None,
                   model_size: tuple[int, int] | None = None) -> tuple[float, float]:
    """Point inside a crop of a screenshot -> screen space.

    crop_box: (left, top, right, bottom) in *capture* pixels of the full screenshot.
    capture_region: screen region the full screenshot shows.
    capture_size: (w, h) of the full screenshot; defaults to the region size (DPI-aware capture).
    model_size: if the crop was resized before being sent to the model, its (w, h) as sent;
                (x, y) are then in that resized space.
    """
    _check_finite(x, y)
    cl, ct, cr, cb = crop_box
    cw, ch = cr - cl, cb - ct
    if cw <= 0 or ch <= 0:
        raise CoordinateError(f"invalid crop box {crop_box}")
    if model_size is not None:
        x, y = x * cw / model_size[0], y * ch / model_size[1]
    cap_w, cap_h = capture_size or (capture_region.width, capture_region.height)
    return pixels_to_screen(cl + x, ct + y, (cap_w, cap_h), capture_region)


def model_to_screen(x: float, y: float, space: CoordSpace, region: Region,
                    model_size: tuple[int, int], capture_size: tuple[int, int] | None = None) -> tuple[float, float]:
    """Dispatch on the coordinate space the model uses."""
    if space is CoordSpace.MODEL_PIXELS:
        return pixels_to_screen(x, y, model_size, region)
    if space is CoordSpace.RELATIVE_1000:
        return normalize_to_screen(x, y, region, 1000.0)
    if space is CoordSpace.CAPTURE_PIXELS:
        return pixels_to_screen(x, y, capture_size or (region.width, region.height), region)
    raise CoordinateError(f"unknown coordinate space {space}")


def logical_to_physical(x: float, y: float, scale: float) -> tuple[float, float]:
    """DPI-unaware (logical) coordinates -> physical, for a monitor scale such as 1.25 (120 DPI)."""
    _check_finite(x, y)
    if scale <= 0:
        raise CoordinateError(f"invalid DPI scale {scale}")
    return (x * scale, y * scale)


def validate_coordinates(x: float, y: float, bounds: Region) -> tuple[int, int]:
    """Round to an integer pixel and ensure it lies inside ``bounds`` (e.g. the virtual desktop).

    Raises CoordinateError instead of clamping, so a wrong mapping is never silently "fixed".
    """
    _check_finite(x, y)
    ix, iy = math.floor(x + 0.5), math.floor(y + 0.5)
    if not bounds.contains(ix, iy):
        raise CoordinateError(f"({ix}, {iy}) outside bounds {bounds}")
    return ix, iy


# ---------------------------------------------------------------- Windows helpers
def enable_per_monitor_dpi_awareness() -> bool:
    """Make the process per-monitor-DPI-aware v2 so all Win32/UIA/capture coordinates are physical."""
    try:
        return bool(ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)))
    except (AttributeError, OSError):
        return False


def virtual_screen() -> Region:
    """Virtual desktop bounds (all monitors) in physical pixels. Requires DPI awareness."""
    u = ctypes.windll.user32
    return Region(u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79))
