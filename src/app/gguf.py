"""Read what a .gguf model file says about itself: name, kind, layers. Only the first part of the file, never the weights."""
from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, BinaryIO

MAGIC = b"GGUF"
_PLAIN = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}
_STRING, _ARRAY = 8, 9
MAX_KEYS, MAX_TEXT = 4096, 1 << 26


class NotGguf(ValueError):
    """Not a model file, or a damaged or unfinished one."""


def _read(f: BinaryIO, n: int) -> bytes:
    data = f.read(n)
    if len(data) != n:
        raise NotGguf("the file ends too early")
    return data


def _number(f: BinaryIO, code: str) -> Any:
    return struct.unpack("<" + code, _read(f, struct.calcsize("<" + code)))[0]


def _text(f: BinaryIO, keep: bool = True) -> str:
    n = _number(f, "Q")
    if n > MAX_TEXT:
        raise NotGguf("a text of impossible length")
    if keep:
        return _read(f, n).decode("utf-8", "replace")
    f.seek(n, 1)
    return ""


def _value(f: BinaryIO, kind: int) -> Any:
    if kind in _PLAIN:
        return _number(f, _PLAIN[kind])
    if kind == _STRING:
        return _text(f)
    if kind != _ARRAY:
        raise NotGguf(f"unknown kind of value: {kind}")
    inner, n = _number(f, "I"), _number(f, "Q")          # word lists and the like: stepped over
    if inner in _PLAIN:
        f.seek(n * struct.calcsize("<" + _PLAIN[inner]), 1)
    elif inner == _STRING:
        for _ in range(n):
            _text(f, keep=False)
    else:
        raise NotGguf("arrays inside arrays")
    return None


def read_header(path: Path) -> dict[str, Any]:
    """All single values of the header. Raises NotGguf or OSError."""
    with open(path, "rb") as f:
        if f.read(4) != MAGIC:
            raise NotGguf("not a .gguf file")
        version, _tensors, keys = _number(f, "I"), _number(f, "Q"), _number(f, "Q")
        if version not in (2, 3) or keys > MAX_KEYS:
            raise NotGguf(f"unknown version {version}")
        out = {}
        for _ in range(keys):
            key = _text(f)
            value = _value(f, _number(f, "I"))
            if value is not None:
                out[key] = value
        return out
