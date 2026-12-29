"""Generate MIT-licensed procedural high-poly VRM 1.0 and GLB models for Userdive (Lingxi).

Produces two separate model variants sharing the same coordinate frame and material roles:
  - assets/avatar/full.vrm & full.glb  (head-to-toe)
  - assets/avatar/bust.vrm & bust.glb  (waist-up only; no lower-body geometry)

Uses only the Python 3.12 standard library so assets can be reproduced anywhere without Blender.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path
from typing import Callable


Vec3 = tuple[float, float, float]
Vec2 = tuple[float, float]


def _normalize(v: Vec3) -> Vec3:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length < 1e-8:
        return (0.0, 1.0, 0.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def make_uv_ellipsoid(
    center: Vec3,
    radii: Vec3,
    rings: int = 28,
    segments: int = 36,
    deform: Callable[[float, float, float, float, float], Vec3] | None = None,
) -> tuple[list[Vec3], list[Vec3], list[Vec2], list[int]]:
    cx, cy, cz = center
    rx, ry, rz = radii
    positions: list[Vec3] = []
    normals: list[Vec3] = []
    uvs: list[Vec2] = []
    indices: list[int] = []

    for r in range(rings + 1):
        v = r / rings
        phi = v * math.pi
        sin_phi = math.sin(phi)
        cos_phi = math.cos(phi)
        for s in range(segments + 1):
            u = s / segments
            theta = u * math.tau
            dx = sin_phi * math.cos(theta)
            dy = cos_phi
            dz = sin_phi * math.sin(theta)
            px = cx + dx * rx
            py = cy + dy * ry
            pz = cz + dz * rz
            if deform is not None:
                px, py, pz = deform(px, py, pz, u, v)
            positions.append((px, py, pz))
            normals.append(_normalize((dx / max(rx, 1e-4), dy / max(ry, 1e-4), dz / max(rz, 1e-4))))
            uvs.append((u, v))

    stride = segments + 1
    for r in range(rings):
        for s in range(segments):
            a = r * stride + s
            b = a + 1
            c = a + stride
            d = c + 1
            indices.extend([a, c, b, b, c, d])
    return positions, normals, uvs, indices


def make_lathe(
    profile: list[tuple[float, float, float]],
    segments: int = 40,
    ripple: Callable[[float, float, float], float] | None = None,
    center_x: float = 0.0,
    center_z: float = 0.0,
) -> tuple[list[Vec3], list[Vec3], list[Vec2], list[int]]:
    """Sweep a (radius_x, y, radius_z) profile around the Y axis with outward CCW winding."""
    if len(profile) >= 2 and profile[0][1] > profile[-1][1]:
        profile = list(reversed(profile))
    positions: list[Vec3] = []
    normals: list[Vec3] = []
    uvs: list[Vec2] = []
    indices: list[int] = []
    rows = len(profile)

    for r, (rx, y, rz) in enumerate(profile):
        v = r / max(1, rows - 1)
        prev_r = profile[max(0, r - 1)]
        next_r = profile[min(rows - 1, r + 1)]
        dy = next_r[1] - prev_r[1]
        dr = (next_r[0] - prev_r[0] + next_r[2] - prev_r[2]) * 0.5
        for s in range(segments + 1):
            u = s / segments
            theta = u * math.tau
            scale = 1.0 + (ripple(theta, y, v) if ripple is not None else 0.0)
            cx = math.cos(theta)
            sz = math.sin(theta)
            positions.append((center_x + cx * rx * scale, y, center_z + sz * rz * scale))
            normals.append(_normalize((cx * abs(dy + 1e-4), -dr, sz * abs(dy + 1e-4))))
            uvs.append((u, v))

    stride = segments + 1
    for r in range(rows - 1):
        for s in range(segments):
            a = r * stride + s
            b = a + 1
            c = a + stride
            d = c + 1
            # Outward CCW winding when profile ascends along +Y and theta sweeps x=cos, z=sin
            indices.extend([a, b, c, b, d, c])
    return positions, normals, uvs, indices


def merge_meshes(parts: list[tuple[list[Vec3], list[Vec3], list[Vec2], list[int]]]):
    positions: list[Vec3] = []
    normals: list[Vec3] = []
    uvs: list[Vec2] = []
    indices: list[int] = []
    for p, n, uv, idx in parts:
        base = len(positions)
        positions.extend(p)
        normals.extend(n)
        uvs.extend(uv)
        indices.extend(i + base for i in idx)
    return positions, normals, uvs, indices


def build_lingxi_parts(variant: str) -> list[dict]:
    """Construct stylized anime-proportion primitives for Lingxi (full or bust)."""
    meshes: list[dict] = []

    def add(name: str, material: str, color: tuple[float, float, float, float], geom):
        p, n, uv, idx = geom
        meshes.append(
            {
                "name": name,
                "material": material,
                "color": color,
                "positions": p,
                "normals": n,
                "uvs": uv,
                "indices": idx,
            }
        )

    skin_color = (1.0, 0.949, 0.925, 1.0)
    hair_color = (0.482, 0.471, 0.847, 1.0)
    accent_color = (0.357, 0.294, 1.0, 1.0)
    outfit_color = (0.915, 0.925, 0.985, 1.0)
    eye_color = (0.361, 0.408, 0.886, 1.0)
    mouth_color = (0.86, 0.48, 0.56, 1.0)

    # Head & face (skin)
    def head_shape(x: float, y: float, z: float, u: float, v: float) -> Vec3:
        # Soft tapered chin for an anime silhouette
        chin = max(0.0, (1.42 - y) / 0.16)
        return (x * (1.0 - 0.18 * chin * chin), y, z * (1.0 - 0.08 * chin))

    head = make_uv_ellipsoid((0.0, 1.46, 0.0), (0.125, 0.138, 0.120), 32, 40, head_shape)
    neck = make_lathe([(0.046, 1.24, 0.046), (0.040, 1.30, 0.040), (0.042, 1.35, 0.042)], 24)
    hands = [
        make_uv_ellipsoid((-0.24, 0.92, 0.04), (0.030, 0.040, 0.025), 14, 18),
        make_uv_ellipsoid((0.24, 0.92, 0.04), (0.030, 0.040, 0.025), 14, 18),
    ]
    add("HeadSkin", "skin_mat", skin_color, merge_meshes([head, neck, *hands]))

    # Eyes (paired almond irises slightly forward of face)
    eye_l = make_uv_ellipsoid((-0.044, 1.452, 0.109), (0.023, 0.028, 0.010), 18, 22)
    eye_r = make_uv_ellipsoid((0.044, 1.452, 0.109), (0.023, 0.028, 0.010), 18, 22)
    add("Eyes", "eye_mat", eye_color, merge_meshes([eye_l, eye_r]))

    # Mouth (gentle smile plane/capsule)
    mouth = make_uv_ellipsoid((0.0, 1.392, 0.111), (0.018, 0.006, 0.007), 12, 18)
    add("Mouth", "mouth_mat", mouth_color, mouth)

    # Hair crown, layered wavy back hair, side locks, bangs, and signature ahoge
    def crown_deform(x: float, y: float, z: float, u: float, v: float) -> Vec3:
        if z > 0.02 and y < 1.50:
            # Open front face region smoothly
            z -= 0.06 * max(0.0, (1.50 - y) / 0.14)
        return (x, y, z)

    hair_crown = make_uv_ellipsoid((0.0, 1.495, -0.014), (0.146, 0.156, 0.142), 30, 38, crown_deform)

    def hair_wave(theta: float, y: float, v: float) -> float:
        return 0.07 * math.sin(theta * 5.0 + y * 9.0) * v

    if variant == "full":
        back_profile = [
            (0.118, 1.50, 0.085),
            (0.155, 1.35, 0.095),
            (0.195, 1.15, 0.105),
            (0.235, 0.90, 0.115),
            (0.260, 0.68, 0.110),
        ]
    else:
        # Bust variant trims long hair near waist so no unused lower-body geometry is loaded
        back_profile = [
            (0.118, 1.50, 0.085),
            (0.155, 1.35, 0.095),
            (0.192, 1.16, 0.102),
            (0.215, 0.96, 0.106),
        ]
    back_hair = make_lathe(
        back_profile,
        36,
        ripple=hair_wave,
        center_z=-0.105,
    )
    side_l = make_uv_ellipsoid((-0.112, 1.31, 0.060), (0.042, 0.155, 0.052), 20, 24)
    side_r = make_uv_ellipsoid((0.112, 1.31, 0.060), (0.042, 0.155, 0.052), 20, 24)
    bangs_c = make_uv_ellipsoid((0.0, 1.545, 0.095), (0.088, 0.048, 0.045), 16, 22)
    ahoge = make_uv_ellipsoid(
        (0.015, 1.675, 0.01),
        (0.018, 0.062, 0.016),
        14,
        16,
        lambda x, y, z, u, v: (x + 0.045 * ((y - 1.62) / 0.12) ** 2, y, z),
    )
    add("Hair", "hair_mat", hair_color, merge_meshes([hair_crown, back_hair, side_l, side_r, bangs_c, ahoge]))

    # Shell & pearl hairpin + sailor ribbon accent
    pin_pearl = make_uv_ellipsoid((-0.110, 1.565, 0.092), (0.022, 0.022, 0.016), 14, 18)
    pin_shell = make_uv_ellipsoid((-0.128, 1.548, 0.084), (0.028, 0.018, 0.012), 14, 18)
    ribbon = make_uv_ellipsoid((0.0, 1.198, 0.105), (0.058, 0.032, 0.018), 16, 22)
    add("AccentShellRibbon", "accent_mat", accent_color, merge_meshes([pin_pearl, pin_shell, ribbon]))

    # Upper torso, sailor-collar capelet, and sleeves (present in BOTH full and bust)
    torso = make_lathe(
        [
            (0.090, 0.88, 0.072),
            (0.082, 1.00, 0.066),
            (0.116, 1.13, 0.084),
            (0.124, 1.21, 0.082),
            (0.058, 1.26, 0.054),
        ],
        36,
    )
    capelet = make_lathe(
        [
            (0.195, 1.11, 0.145),
            (0.165, 1.20, 0.118),
            (0.092, 1.255, 0.078),
        ],
        36,
        ripple=lambda theta, y, v: 0.03 * math.sin(theta * 8.0) * (1.0 - v),
    )
    sleeve_l = make_lathe(
        [(0.052, 0.94, 0.052), (0.048, 1.07, 0.048), (0.050, 1.19, 0.050), (0.025, 1.225, 0.025)],
        24,
        center_x=-0.185,
        center_z=0.010,
    )
    sleeve_r = make_lathe(
        [(0.052, 0.94, 0.052), (0.048, 1.07, 0.048), (0.050, 1.19, 0.050), (0.025, 1.225, 0.025)],
        24,
        center_x=0.185,
        center_z=0.010,
    )
    # Also add shoulder caps to smooth upper silhouette
    shoulder_l = make_uv_ellipsoid((-0.175, 1.195, 0.010), (0.058, 0.045, 0.055), 14, 18)
    shoulder_r = make_uv_ellipsoid((0.175, 1.195, 0.010), (0.058, 0.045, 0.055), 14, 18)
    add("OutfitUpper", "outfit_mat", outfit_color, merge_meshes([torso, capelet, sleeve_l, sleeve_r, shoulder_l, shoulder_r]))

    # Lower body (skirt, legs, boots) ONLY in the full-body variant!
    if variant == "full":
        skirt = make_lathe(
            [
                (0.305, 0.42, 0.255),
                (0.240, 0.58, 0.200),
                (0.160, 0.74, 0.132),
                (0.096, 0.89, 0.078),
            ],
            44,
            ripple=lambda theta, y, v: 0.065 * math.sin(theta * 12.0) * (1.0 - v),
        )
        add("OutfitSkirt", "outfit_skirt_mat", (0.78, 0.80, 0.98, 1.0), skirt)

        leg_l = make_lathe(
            [(0.036, 0.08, 0.036), (0.044, 0.28, 0.044), (0.056, 0.48, 0.056)],
            24,
            center_x=-0.068,
        )
        leg_r = make_lathe(
            [(0.036, 0.08, 0.036), (0.044, 0.28, 0.044), (0.056, 0.48, 0.056)],
            24,
            center_x=0.068,
        )
        boot_l = make_uv_ellipsoid((-0.068, 0.045, 0.025), (0.044, 0.045, 0.072), 16, 20)
        boot_r = make_uv_ellipsoid((0.068, 0.045, 0.025), (0.044, 0.045, 0.072), 16, 20)
        add("Legs", "skin_mat", skin_color, merge_meshes([leg_l, leg_r]))
        add("AccentBoots", "accent_mat", accent_color, merge_meshes([boot_l, boot_r]))

    return meshes


def _pad4(data: bytes, fill: bytes = b"\x00") -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + fill * (4 - rem)


def encode_glb(meshes: list[dict], variant: str, include_vrm: bool) -> bytes:
    bin_buf = bytearray()
    buffer_views: list[dict] = []
    accessors: list[dict] = []
    materials: list[dict] = []
    gltf_meshes: list[dict] = []
    nodes: list[dict] = []

    def append_bytes(raw: bytes, target: int) -> int:
        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)
        offset = len(bin_buf)
        bin_buf.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw), "target": target})
        return bv_idx

    for mesh in meshes:
        pos: list[Vec3] = mesh["positions"]
        norm: list[Vec3] = mesh["normals"]
        uv: list[Vec2] = mesh["uvs"]
        idx: list[int] = mesh["indices"]

        pos_bytes = b"".join(struct.pack("<fff", *p) for p in pos)
        norm_bytes = b"".join(struct.pack("<fff", *n) for n in norm)
        uv_bytes = b"".join(struct.pack("<ff", *t) for t in uv)
        idx_bytes = b"".join(struct.pack("<I", i) for i in idx)

        bv_pos = append_bytes(pos_bytes, 34962)
        bv_norm = append_bytes(norm_bytes, 34962)
        bv_uv = append_bytes(uv_bytes, 34962)
        bv_idx = append_bytes(idx_bytes, 34963)

        pmin = [min(p[c] for p in pos) for c in range(3)]
        pmax = [max(p[c] for p in pos) for c in range(3)]

        acc_pos = len(accessors)
        accessors.append({"bufferView": bv_pos, "componentType": 5126, "count": len(pos), "type": "VEC3", "min": pmin, "max": pmax})
        acc_norm = len(accessors)
        accessors.append({"bufferView": bv_norm, "componentType": 5126, "count": len(norm), "type": "VEC3"})
        acc_uv = len(accessors)
        accessors.append({"bufferView": bv_uv, "componentType": 5126, "count": len(uv), "type": "VEC2"})
        acc_idx = len(accessors)
        accessors.append({"bufferView": bv_idx, "componentType": 5125, "count": len(idx), "type": "SCALAR"})

        mat_idx = len(materials)
        materials.append(
            {
                "name": mesh["material"],
                "pbrMetallicRoughness": {
                    "baseColorFactor": list(mesh["color"]),
                    "metallicFactor": 0.05,
                    "roughnessFactor": 0.72,
                },
            }
        )

        mesh_idx = len(gltf_meshes)
        gltf_meshes.append(
            {
                "name": mesh["name"],
                "primitives": [
                    {
                        "attributes": {"POSITION": acc_pos, "NORMAL": acc_norm, "TEXCOORD_0": acc_uv},
                        "indices": acc_idx,
                        "material": mat_idx,
                    }
                ],
            }
        )
        nodes.append({"name": mesh["name"], "mesh": mesh_idx})

    doc: dict = {
        "asset": {
            "version": "2.0",
            "generator": "Userdive tools/avatar_gen/generate_vrm.py (MIT)",
            "copyright": "MIT License - Userdive Contributors",
        },
        "scene": 0,
        "scenes": [{"name": f"Lingxi-{variant}", "nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "materials": materials,
        "meshes": gltf_meshes,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_buf)}],
    }

    if include_vrm:
        doc["extensionsUsed"] = ["VRMC_vrm"]
        doc["extensions"] = {
            "VRMC_vrm": {
                "specVersion": "1.0",
                "meta": {
                    "name": f"Lingxi ({variant})",
                    "version": "0.1.0",
                    "authors": ["Userdive Contributors"],
                    "copyrightInformation": "Copyright (c) 2026 Userdive Contributors (MIT License)",
                    "licenseUrl": "https://opensource.org/licenses/MIT",
                    "avatarPermission": "everyone",
                    "allowExcessivelyViolentUsage": False,
                    "allowExcessivelySexualUsage": False,
                    "commercialUsage": "personalProfit",
                    "allowPoliticalOrReligiousUsage": False,
                    "allowAntisocialOrHateUsage": False,
                    "creditNotation": "unnecessary",
                    "allowRedistribution": True,
                    "modification": "allowModificationRedistribution",
                },
            }
        }

    json_bytes = _pad4(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), b" ")
    padded_bin = _pad4(bytes(bin_buf), b"\x00")
    total_len = 12 + 8 + len(json_bytes) + 8 + len(padded_bin)

    out = bytearray()
    out.extend(struct.pack("<III", 0x46546C67, 2, total_len))
    out.extend(struct.pack("<II", len(json_bytes), 0x4E4F534A))
    out.extend(json_bytes)
    out.extend(struct.pack("<II", len(padded_bin), 0x004E4942))
    out.extend(padded_bin)
    return bytes(out)


def generate_all(output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary: dict = {"license": "MIT", "variants": {}}
    for variant in ("full", "bust"):
        meshes = build_lingxi_parts(variant)
        verts = sum(len(m["positions"]) for m in meshes)
        tris = sum(len(m["indices"]) // 3 for m in meshes)
        vrm_path = output_dir / f"{variant}.vrm"
        glb_path = output_dir / f"{variant}.glb"
        vrm_path.write_bytes(encode_glb(meshes, variant, include_vrm=True))
        glb_path.write_bytes(encode_glb(meshes, variant, include_vrm=False))
        summary["variants"][variant] = {
            "vrm": vrm_path.name,
            "glb": glb_path.name,
            "vertices": verts,
            "triangles": tris,
            "parts": [m["name"] for m in meshes],
            "vrm_bytes": vrm_path.stat().st_size,
            "glb_bytes": glb_path.stat().st_size,
        }

    shared_cfg = {
        "outfit_id": "tide",
        "hair_color": "#7B78D8",
        "accent_color": "#5B4BFF",
        "skin_color": "#FFF2EC",
        "eye_color": "#5C68E2",
        "full_model": "assets/avatar/full.vrm",
        "bust_model": "assets/avatar/bust.vrm",
        "parts": {"hair": "long_wave_01", "accessory": "shell_pearl_pin"},
    }
    (output_dir / "avatar_config.json").write_text(json.dumps(shared_cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output_dir / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate procedural VRM 1.0 and GLB avatar variants.")
    parser.add_argument("--output-dir", type=Path, default=Path("assets/avatar"))
    args = parser.parse_args()
    summary = generate_all(args.output_dir)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
