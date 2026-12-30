"""Brings what CharacterStudio exported (.vrm or .glb) into assets/avatar/: looks at it, sets the terms of use right, cuts the bust.

    python tools/character_studio/export_to_userdive.py --input lingxi.vrm --variant full --ours
    python tools/character_studio/export_to_userdive.py --input lingxi.vrm --variant bust --ours

CharacterStudio writes "redistribution prohibited" into every VRM it makes from VRM 1.0 parts, whatever the parts say. `--ours` says
that everything in the file is your own work or free (MIT, CC0) and writes the terms of lingxi.json into it. Leave it out for anything else.
For the bust, what lies below the hips is taken out of the same file, so that both always show the same person.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
HERE = Path(__file__).resolve().parent


def inspect_glb_vrm(path: Path) -> dict:
    import struct
    raw = path.read_bytes()
    if len(raw) < 20:
        raise ValueError(f"{path} is too short to be a valid GLB/VRM file.")
    magic, version, total = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC or version != 2:
        raise ValueError(f"{path} has invalid GLB header (magic=0x{magic:08X}, version={version}).")
    if total > len(raw):
        raise ValueError(f"{path} is truncated ({len(raw)} < {total}).")
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    if json_type != CHUNK_JSON or 20 + json_len > total:
        raise ValueError(f"{path} missing valid JSON chunk.")
    doc = json.loads(raw[20 : 20 + json_len].decode("utf-8"))

    ext = doc.get("extensions", {})
    vrm_version, license_info, bones, terms = "none", "", 0, {}
    if "VRMC_vrm" in ext:
        terms = ext["VRMC_vrm"].get("meta", {})
        vrm_version, license_info = "1.0", terms.get("otherLicenseUrl") or terms.get("licenseUrl", "")
        bones = len(ext["VRMC_vrm"].get("humanoid", {}).get("humanBones", {}))
    elif "VRM" in ext:
        terms = ext["VRM"].get("meta", {})
        vrm_version, license_info = "0.x", terms.get("otherLicenseUrl") or terms.get("licenseName", "")
        bones = len(ext["VRM"].get("humanoid", {}).get("humanBones", []))
    return {
        "path": str(path), "bytes": len(raw), "meshes": len(doc.get("meshes", [])), "materials": len(doc.get("materials", [])),
        "bones": bones, "vrm_version": vrm_version, "license": license_info,
        "redistribution": terms.get("allowRedistribution", terms.get("licenseName", "")),
    }


def our_terms(doc: dict, meta: dict) -> None:
    """The terms of lingxi.json in the words of the version the file has."""
    ext = doc["extensions"]
    if "VRMC_vrm" in ext:
        ext["VRMC_vrm"]["meta"] = {**ext["VRMC_vrm"].get("meta", {}), **meta}
    else:
        old = ext["VRM"].get("meta", {})
        ext["VRM"]["meta"] = {
            **old, "title": meta["name"], "version": meta["version"], "author": ", ".join(meta["authors"]), "reference": "; ".join(meta["references"]),
            "allowedUserName": "Everyone", "violentUssageName": "Allow" if meta["allowExcessivelyViolentUsage"] else "Disallow",
            "sexualUssageName": "Allow" if meta["allowExcessivelySexualUsage"] else "Disallow",
            "commercialUssageName": "Disallow" if meta["commercialUsage"] == "personalNonProfit" else "Allow", "licenseName": "Other", "otherLicenseUrl": meta["otherLicenseUrl"]}


def without_the_lower_half(doc: dict, blob: bytes, w) -> int:
    """Keeps the triangles that reach above the hips at rest. The numbers stay where they are; only the lists of corners get shorter."""
    import glb
    import numpy as np
    human = doc["extensions"].get("VRMC_vrm", doc["extensions"].get("VRM"))["humanoid"]["humanBones"]
    hips = human["hips"]["node"] if isinstance(human, dict) else next(b["node"] for b in human if b["bone"] == "hips")
    above = {c: i for i, n in enumerate(doc["nodes"]) for c in n.get("children", [])}
    level, node = 0.0, hips
    while node is not None:
        level += doc["nodes"][node].get("translation", [0, 0, 0])[1]
        node = above.get(node)
    left = 0
    for m in doc["meshes"]:
        for p in m["primitives"]:
            y = glb.numbers(doc, blob, p["attributes"]["POSITION"])[:, 1]
            f = glb.numbers(doc, blob, p["indices"]).reshape(-1, 3).astype(int)
            f = f[y[f].max(1) > level - 0.02]
            left += len(f)
            p["indices"] = w(f if len(f) else np.zeros((1, 3), int))
    return left


def rewrite(source: Path, target: Path, ours: dict | None, bust: bool) -> int | None:
    sys.path.insert(0, str(ROOT / "tools" / "avatar"))
    import glb
    doc, blob = glb.read(source)
    if ours and "extensions" in doc:
        our_terms(doc, ours)
    for m in doc.get("materials", []):
        if m.get("alphaMode", "OPAQUE") != "BLEND":
            m["doubleSided"] = True                       # merging forgets it, and then sleeves and skirts have no inside
    shapes = [len(m["primitives"][0].get("targets", [])) for m in doc.get("meshes", [])]
    for g in doc.get("extensions", {}).get("VRM", {}).get("blendShapeMaster", {}).get("blendShapeGroups", []):
        # merged into two meshes, solid and see-through, but the expressions name only the first: lashes would stay open
        have = {(b["mesh"], b["index"]) for b in g["binds"]}
        g["binds"] += [dict(b, mesh=m) for b in list(g["binds"]) for m, n in enumerate(shapes) if n == shapes[b["mesh"]] and (m, b["index"]) not in have]
    out = glb.Writer()
    out.blob, out.views, out.accessors, out.images = bytearray(blob), doc["bufferViews"], doc["accessors"], doc.get("images", [])
    left = without_the_lower_half(doc, blob, lambda f: out.put(f.ravel(), "SCALAR", 5125, 34963)) if bust else None
    for k in ("buffers", "bufferViews", "accessors", "images"):
        doc.pop(k, None)
    out.write(target, doc)
    return left


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and install CharacterStudio VRM/GLB exports.")
    parser.add_argument("--input", type=Path, required=True, help="Exported .vrm or .glb file.")
    parser.add_argument("--variant", choices=("full", "bust"), required=True)
    parser.add_argument("--target-dir", type=Path, default=ROOT / "assets" / "avatar")
    parser.add_argument("--ours", action="store_true", help="everything in it is our own or free: write our terms of use into it")
    parser.add_argument("--require-vrm-meta", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    info = inspect_glb_vrm(args.input)
    if args.require_vrm_meta and info["vrm_version"] == "none":
        raise SystemExit(f"Error: {args.input} is missing VRM metadata (extensions.VRM or VRMC_vrm).")
    if not args.check_only:
        dest = args.target_dir / f"{args.variant}{args.input.suffix.lower()}"
        args.target_dir.mkdir(parents=True, exist_ok=True)
        cut = args.variant == "bust" and info["vrm_version"] != "none"
        if args.ours or cut:
            left = rewrite(args.input, dest, json.loads((HERE / "lingxi.json").read_text(encoding="utf-8"))["defaultMeta"] if args.ours else None, cut)
            info = inspect_glb_vrm(dest) | ({"triangles_left": left} if cut else {})
        else:
            shutil.copy2(args.input, dest)
        info["installed_to"] = str(dest)
    print(json.dumps(info, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
