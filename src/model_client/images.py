"""Image encoding for multimodal requests (PNG / JPEG base64 data URLs).

By default the image is pre-resized with Qwen2.5-VL smart_resize to the llama.cpp token budget, so
the server does not rescale or pad it again and the size the model sees is exactly ``sent_size``.
UI-TARS coordinates are absolute pixels in that space (see reports/coordinate_calibration.json);
convert them with screen.coordinate_mapper.pixels_to_screen(x, y, image.sent_size, region).
"""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from screen.coordinate_mapper import IMAGE_FACTOR, image_tokens, model_input_size

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
ALLOWED_MIME = ("image/png", "image/jpeg")


def sniff_mime(data: bytes) -> str | None:
    if data.startswith(PNG_MAGIC):
        return "image/png"
    if data.startswith(JPEG_MAGIC):
        return "image/jpeg"
    return None


@dataclass
class ImageInput:
    data_url: str = field(repr=False)
    mime: str
    original_size: tuple[int, int]
    sent_size: tuple[int, int]
    byte_size: int
    source: str
    resized: bool
    aligned_to_patch_grid: bool         # both sides multiples of 28
    expected_tokens: int | None         # visual tokens if the server does not rescale
    server_may_rescale: bool            # True -> model-input size is NOT guaranteed to equal sent_size

    def content_part(self) -> dict:
        return {"type": "image_url", "image_url": {"url": self.data_url}}

    def describe(self) -> dict:
        return {"mime": self.mime, "original_size": list(self.original_size), "sent_size": list(self.sent_size),
                "bytes": self.byte_size, "source": self.source, "resized": self.resized,
                "expected_tokens": self.expected_tokens, "server_may_rescale": self.server_may_rescale}


def encode_image(source: str | Path | bytes | Image.Image, *, fmt: str | None = None, resize: bool = True,
                 max_tokens: int = 2116, min_tokens: int = 1024, jpeg_quality: int = 90) -> ImageInput:
    """Encode a local image as a data URL.

    fmt: "png" | "jpeg" | None (keep the source format; PIL images default to PNG).
    resize: pre-resize to the model token budget (recommended). With resize=False the original
            pixels are sent; if they are not on the 28 px grid llama.cpp rescales internally.
    Original bytes are forwarded untouched when no resize/format change is needed.
    """
    data: bytes | None = None
    if isinstance(source, (str, Path)):
        data, src = Path(source).read_bytes(), str(source)
    elif isinstance(source, (bytes, bytearray)):
        data, src = bytes(source), "<bytes>"
    elif isinstance(source, Image.Image):
        src = "<PIL.Image>"
    else:
        raise TypeError(f"unsupported image source {type(source).__name__}")

    in_mime = None
    if data is not None:
        in_mime = sniff_mime(data)
        img = Image.open(io.BytesIO(data))
        img.load()
    else:
        img = source  # type: ignore[assignment]

    ow, oh = img.size
    target = model_input_size(ow, oh, max_tokens=max_tokens, min_tokens=min_tokens) if resize else (ow, oh)

    out = (fmt or ("jpeg" if in_mime == "image/jpeg" else "png")).lower()
    out = "jpeg" if out == "jpg" else out
    if out not in ("png", "jpeg"):
        raise ValueError(f"unsupported output format {fmt!r}; use 'png' or 'jpeg'")
    out_mime = f"image/{out}"

    if data is not None and target == (ow, oh) and in_mime == out_mime:
        payload = data
    else:
        im = img.resize(target, Image.BICUBIC) if target != (ow, oh) else img
        if out == "jpeg" and im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        elif out == "png" and im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            im = im.convert("RGB")
        buf = io.BytesIO()
        if out == "jpeg":
            im.save(buf, format="JPEG", quality=jpeg_quality)
        else:
            im.save(buf, format="PNG")
        payload = buf.getvalue()

    aligned = target[0] % IMAGE_FACTOR == 0 and target[1] % IMAGE_FACTOR == 0
    tokens = image_tokens(*target) if aligned else None
    rescale = not (aligned and tokens is not None and min_tokens <= tokens <= max_tokens)
    return ImageInput(
        data_url=f"data:{out_mime};base64,{base64.b64encode(payload).decode('ascii')}",
        mime=out_mime, original_size=(ow, oh), sent_size=target, byte_size=len(payload), source=src,
        resized=target != (ow, oh), aligned_to_patch_grid=aligned, expected_tokens=tokens,
        server_may_rescale=rescale)


def describe_data_url(url: str) -> dict:
    """Decode a data URL header + pixels to report what is actually sent. Validates the MIME type."""
    head, sep, b64 = url.partition(",")
    if not sep or not head.startswith("data:") or ";base64" not in head:
        raise ValueError("image must be a base64 data URL")
    declared = head[5:].split(";")[0]
    if declared not in ALLOWED_MIME:
        raise ValueError(f"unsupported image type {declared!r}; only PNG and JPEG are allowed")
    raw = base64.b64decode(b64)
    actual = sniff_mime(raw)
    if actual != declared:
        raise ValueError(f"data URL declares {declared} but the bytes are {actual or 'not PNG/JPEG'}")
    with Image.open(io.BytesIO(raw)) as im:
        w, h = im.size
    aligned = w % IMAGE_FACTOR == 0 and h % IMAGE_FACTOR == 0
    return {"mime": declared, "width": w, "height": h, "bytes": len(raw),
            "aligned_to_patch_grid": aligned, "tokens_if_not_rescaled": image_tokens(w, h) if aligned else None}
