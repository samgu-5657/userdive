"""Validate and import CharacterStudio-exported .vrm/.glb assets into assets/avatar/."""
from __future__ import annotations

import argparse
import json
import shutil
import struct
from pathlib import Path


GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A


def inspect_glb_vrm(path: Path) -> dict:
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
    vrm_version = "none"
    license_info = ""
    if "VRMC_vrm" in ext:
        vrm_version = "1.0"
        license_info = ext["VRMC_vrm"].get("meta", {}).get("licenseUrl", "")
    elif "VRM" in ext:
        vrm_version = "0.x"
        license_info = ext["VRM"].get("meta", {}).get("licenseName", "")

    return {
        "path": str(path),
        "bytes": len(raw),
        "meshes": len(doc.get("meshes", [])),
        "materials": len(doc.get("materials", [])),
        "vrm_version": vrm_version,
        "license": license_info,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and install CharacterStudio VRM/GLB exports.")
    parser.add_argument("--input", type=Path, required=True, help="Exported .vrm or .glb file.")
    parser.add_argument("--variant", choices=("full", "bust"), required=True)
    parser.add_argument("--target-dir", type=Path, default=Path("assets/avatar"))
    parser.add_argument("--require-vrm-meta", action="store_true")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    info = inspect_glb_vrm(args.input)
    if args.require_vrm_meta and info["vrm_version"] == "none":
        raise SystemExit(f"Error: {args.input} is missing VRM metadata (extensions.VRM or VRMC_vrm).")

    if not args.check_only:
        args.target_dir.mkdir(parents=True, exist_ok=True)
        dest = args.target_dir / f"{args.variant}{args.input.suffix.lower()}"
        shutil.copy2(args.input, dest)
        info["installed_to"] = str(dest)

    print(json.dumps(info, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
