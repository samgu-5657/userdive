"""Makes a part for CharacterStudio out of any mesh: a hat, glasses, a brooch from a .glb without bones.

    python tools/character_studio/attach_mesh.py --mesh star.glb --bone head --at 0.07 0.20 0.06 --size 0.05 --out star.vrm

`--at` is measured in metres from the joint: to her left, up, forward. `--size` makes the largest side that long. The result has her
bones and can be uploaded under any trait. Meshes with bones of their own stay as they are: they need a program like Blender.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "avatar"))
import glb  # noqa: E402


def placed(doc: dict) -> list[tuple[int, np.ndarray]]:
    """Every mesh with the place its nodes give it (row vectors)."""
    out: list[tuple[int, np.ndarray]] = []

    def local(n):
        if "matrix" in n:
            return np.array(n["matrix"], float).reshape(4, 4)
        x, y, z, w = n.get("rotation", [0, 0, 0, 1])
        r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)], [2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)], [2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]])
        m = np.eye(4)
        m[:3, :3] = np.diag(n.get("scale", [1, 1, 1])) @ r
        m[3, :3] = n.get("translation", [0, 0, 0])
        return m

    def walk(i, above):
        n = doc["nodes"][i]
        m = local(n) @ above
        if "mesh" in n:
            out.append((n["mesh"], m))
        for c in n.get("children", []):
            walk(c, m)
    for i in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        walk(i, np.eye(4))
    return out


def attach(mesh: Path, bone: str, at, size: float | None, model: Path, out: Path, title: str) -> dict:
    doc, blob = glb.read(mesh)
    body, bones = glb.read(model)
    if doc.get("skins"):
        raise SystemExit("this mesh has bones of its own")
    human = body["extensions"]["VRMC_vrm"]["humanoid"]["humanBones"]
    if bone not in human:
        raise SystemExit(f"no bone {bone}; there are: {', '.join(human)}")
    skin = body["skins"][0]
    joint = skin["joints"].index(human[bone]["node"])
    origin = -glb.numbers(body, bones, skin["inverseBindMatrices"]).reshape(-1, 4, 4)[joint][3, :3]
    pieces = []
    for i, m in placed(doc):
        for p in doc["meshes"][i]["primitives"]:
            a = p["attributes"]
            v = np.c_[glb.numbers(doc, blob, a["POSITION"]).astype(float), np.ones(doc["accessors"][a["POSITION"]]["count"])] @ m
            f = glb.numbers(doc, blob, p["indices"]).reshape(-1, 3).astype(int) if "indices" in p else np.arange(len(v)).reshape(-1, 3)
            if np.linalg.det(m[:3, :3]) < 0:
                f = f[:, ::-1]
            n = np.zeros((len(v), 3))
            k = np.cross(v[f[:, 1], :3] - v[f[:, 0], :3], v[f[:, 2], :3] - v[f[:, 0], :3])
            for c in range(3):
                np.add.at(n, f[:, c], k)
            uv = glb.numbers(doc, blob, a["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in a else np.zeros((len(v), 2))
            pieces.append([v[:, :3], n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9), uv, f, p.get("material")])
    if not pieces:
        raise SystemExit("no mesh in this file")
    every = np.concatenate([p[0] for p in pieces])
    middle, side = (every.min(0) + every.max(0)) / 2, (every.max(0) - every.min(0)).max()
    grow = size / side if size else 1.0
    w = glb.Writer()
    pictures: dict[int, int] = {}
    textures, materials = [], []

    def texture(i):
        s = doc["textures"][i]["source"]
        if s not in pictures:
            im = doc["images"][s]
            textures.append(dict(sampler=0, source=w.picture(glb.view(doc, blob, im["bufferView"]), im.get("name", f"picture{s}"), im["mimeType"])))
            pictures[s] = len(textures) - 1
        return pictures[s]
    prims = []
    for v, n, uv, f, material in pieces:
        old = doc["materials"][material] if material is not None else {}
        pbr = old.get("pbrMetallicRoughness", {})
        base = dict(baseColorFactor=pbr.get("baseColorFactor", [1, 1, 1, 1]), metallicFactor=0, roughnessFactor=1)
        more = {}
        if "baseColorTexture" in pbr:
            base["baseColorTexture"] = dict(index=texture(pbr["baseColorTexture"]["index"]))
            more = dict(shadeMultiplyTexture=dict(index=base["baseColorTexture"]["index"]))
        c = base["baseColorFactor"]
        materials.append(dict(name=old.get("name", "Part"), pbrMetallicRoughness=base, alphaMode=old.get("alphaMode", "OPAQUE"), doubleSided=old.get("doubleSided", False), extensions={
            "KHR_materials_unlit": {}, "VRMC_materials_mtoon": dict(specVersion="1.0", shadeColorFactor=[c[0] * .8, c[1] * .8, min(c[2] * .92, 1)], shadingShiftFactor=0, shadingToonyFactor=.88, outlineWidthMode="worldCoordinates", outlineWidthFactor=.0009, outlineColorFactor=[.29, .28, .52], **more)}))
        p = (v - middle) * grow + origin + np.asarray(at, float)
        j = np.zeros((len(p), 4), int)
        j[:, 0] = joint
        prims.append(dict(attributes=dict(POSITION=w.put(p, "VEC3", ends=True), NORMAL=w.put(n, "VEC3"), TEXCOORD_0=w.put(uv, "VEC2"), JOINTS_0=w.put(j, "VEC4", 5123), WEIGHTS_0=w.put(np.tile([1.0, 0, 0, 0], (len(p), 1)), "VEC4")),
                          indices=w.put(f.ravel(), "SCALAR", 5125, 34963), material=len(materials) - 1, mode=4))
    bare = [dict(n) for n in body["nodes"] if "mesh" not in n]                    # in our files the bones come first
    x = json.loads(json.dumps(body["extensions"]["VRMC_vrm"]))
    x["meta"] = dict(x["meta"], name=title or mesh.stem)
    x["expressions"] = dict(preset={})
    bare.append(dict(name=title or mesh.stem, mesh=0, skin=0))
    ibm = w.put(glb.numbers(body, bones, skin["inverseBindMatrices"]), "MAT4", target=None)
    roots = [n for n in body["scenes"][0]["nodes"] if "mesh" not in body["nodes"][n]] + [len(bare) - 1]
    # nothing swings here, but CharacterStudio cannot load a part that says nothing about it
    w.write(out, dict(asset=dict(version="2.0", generator="userdive tools/character_studio/attach_mesh.py"), scene=0, scenes=[dict(nodes=roots)], nodes=bare, meshes=[dict(name=title or mesh.stem, primitives=prims)],
                      skins=[dict(skin, inverseBindMatrices=ibm)], materials=materials, textures=textures, samplers=[dict(magFilter=9729, minFilter=9987)], extensionsUsed=["KHR_materials_unlit", "VRMC_materials_mtoon", "VRMC_vrm", "VRMC_springBone"],
                      extensions={"VRMC_vrm": x, "VRMC_springBone": dict(specVersion="1.0", colliders=[], colliderGroups=[], springs=[])}))
    return dict(file=str(out), triangles=sum(len(p[3]) for p in pieces), bytes=out.stat().st_size)


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--mesh", type=Path, required=True)
    a.add_argument("--bone", default="head")
    a.add_argument("--at", type=float, nargs=3, default=(0, 0, 0))
    a.add_argument("--size", type=float)
    a.add_argument("--model", type=Path, default=ROOT / "assets" / "avatar" / "full.vrm")
    a.add_argument("--title", default="")
    a.add_argument("--out", type=Path, required=True)
    a = a.parse_args()
    print(json.dumps(attach(a.mesh, a.bone, a.at, a.size, a.model, a.out, a.title), ensure_ascii=False))


if __name__ == "__main__":
    main()
