"""Reads and writes glTF 2.0 in one file (.glb, .vrm) with numpy only."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

KIND = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read(path):
    """-> the JSON and the numbers behind it."""
    b = Path(path).read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    return json.loads(b[20:20 + n]), b[28 + n:]


def view(doc, blob, i):
    v = doc["bufferViews"][i]
    o = v.get("byteOffset", 0)
    return blob[o:o + v["byteLength"]]


def numbers(doc, blob, i):
    a = doc["accessors"][i]
    w, t = WIDTH[a["type"]], np.dtype(KIND[a["componentType"]])
    if "bufferView" not in a:
        return np.zeros((a["count"], w), t)
    v = doc["bufferViews"][a["bufferView"]]
    o, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride", 0) or w * t.itemsize
    raw = np.frombuffer(blob, "u1", step * (a["count"] - 1) + w * t.itemsize, o)
    return np.lib.stride_tricks.as_strided(raw, (a["count"], w * t.itemsize), (step, 1)).copy().view(t).reshape(a["count"], w)


class Writer:
    """Collects numbers and pictures, and writes them behind a JSON."""

    def __init__(self):
        self.blob, self.views, self.accessors, self.images = bytearray(), [], [], []

    def data(self, raw, target=None):
        self.blob += b"\0" * (-len(self.blob) % 4)
        self.views.append(dict(buffer=0, byteOffset=len(self.blob), byteLength=len(raw), **({"target": target} if target else {})))
        self.blob += raw
        return len(self.views) - 1

    def put(self, a, kind, code=5126, target=34962, ends=False):
        a = np.ascontiguousarray(a, KIND[code])
        flat = a.reshape(len(a), -1)
        more = dict(min=flat.min(0).tolist(), max=flat.max(0).tolist()) if ends else {}
        self.accessors.append(dict(bufferView=self.data(a.tobytes(), target), componentType=code, count=a.size if kind == "SCALAR" else len(a), type=kind, **more))
        return len(self.accessors) - 1

    def picture(self, raw, name, mime="image/png"):
        self.images.append(dict(name=name, mimeType=mime, bufferView=self.data(raw)))
        return len(self.images) - 1

    def write(self, path, doc):
        blob = bytes(self.blob) + b"\0" * (-len(self.blob) % 4)
        doc = dict(doc, buffers=[dict(byteLength=len(blob))], bufferViews=self.views, accessors=self.accessors, images=self.images)
        text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
        text += b" " * (-len(text) % 4)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob)) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
