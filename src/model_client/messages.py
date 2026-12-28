"""Helpers to build OpenAI-compatible chat messages (text and multimodal)."""
from __future__ import annotations

from typing import Iterable

from .images import ImageInput


def system_message(text: str) -> dict:
    return {"role": "system", "content": text}


def assistant_message(text: str) -> dict:
    return {"role": "assistant", "content": text}


def user_message(text: str | None = None, images: Iterable[ImageInput] = (), *, image_first: bool = True) -> dict:
    """Plain string content for text-only; a list of content parts when images are attached.

    Images must be ImageInput objects (from encode_image) so they are always sent as image_url
    parts with a validated data URL, never pasted into the text.
    """
    imgs = list(images)
    if not imgs:
        if text is None:
            raise ValueError("user_message needs text or images")
        return {"role": "user", "content": text}
    parts = []
    for img in imgs:
        if not isinstance(img, ImageInput):
            raise TypeError("images must be ImageInput objects; use model_client.encode_image()")
        parts.append(img.content_part())
    if text:
        tp = {"type": "text", "text": text}
        parts = parts + [tp] if image_first else [tp] + parts
    return {"role": "user", "content": parts}
