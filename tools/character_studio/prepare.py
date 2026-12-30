"""Takes 澪汐 apart for CharacterStudio: one VRM for each exchangeable part, all with the same bones, and the manifest it reads.

    python tools/character_studio/prepare.py --studio .local/CharacterStudio

Then `npm run dev` there and open  /?manifest=./lingxi/manifest.json  or choose "澪汐 Lingxi". What is exported comes back with
export_to_userdive.py. Needs numpy.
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

HAIR = ("HairCap", "HairSide", "HairFront", "HairFringe", "HairAhoge")
CLOTHES = ("OutfitUpper", "Collar", "Ribbon", "Pearl", "SleeveL", "SleeveR", "Sash", "OutfitSkirt", "Frill", "SkirtPale", "SkirtNavy")
# trait, its name, and the parts one can choose from: file, name, meshes
TRAITS = (("BODY", "身体", (("body", "澪汐", ("HeadSkin", "BodySkin", "Legs", "Shoes")),)),
          ("CLOTHING", "衣装", (("tide", "初汐", CLOTHES),)),
          ("HAIR", "发型", (("hair_long", "长发", (*HAIR, "HairBack")), ("hair_short", "短发", (*HAIR, "HairShort")))),
          ("ACCESSORY", "发饰", (("shell", "贝壳珍珠", ("Shell", "ShellPearl")), ("ribbon", "蝴蝶结", ("HairRibbon", "HairRibbonPearl")))))


def subset(doc: dict, blob: bytes, names, out: Path, title: str = "") -> dict:
    """A file with only some meshes, and only the pictures and numbers these need. The bones stay all, so that parts fit together."""
    doc = json.loads(json.dumps(doc))
    w = glb.Writer()
    keep = [i for i, m in enumerate(doc["meshes"]) if m["name"] in names]
    if len({doc["meshes"][i]["name"] for i in keep}) != len(set(names)):
        raise SystemExit(f"missing in the model: {set(names) - {doc['meshes'][i]['name'] for i in keep}}")
    moved: dict[int, int] = {}

    def numbers(i):
        if i not in moved:
            a = dict(doc["accessors"][i])
            v = doc["bufferViews"][a["bufferView"]]
            a["bufferView"] = w.data(glb.view(doc, blob, a["bufferView"]), v.get("target"))
            w.accessors.append(a)
            moved[i] = len(w.accessors) - 1
        return moved[i]
    pictures: dict[int, int] = {}
    textures: dict[int, int] = {}
    new_textures: list[dict] = []

    def texture(i):
        if i not in textures:
            t = dict(doc["textures"][i])
            if t["source"] not in pictures:
                im = doc["images"][t["source"]]
                pictures[t["source"]] = w.picture(glb.view(doc, blob, im["bufferView"]), im["name"], im["mimeType"])
            t["source"] = pictures[t["source"]]
            new_textures.append(t)
            textures[i] = len(new_textures) - 1
        return textures[i]

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k.endswith("Texture") and isinstance(v, dict) and "index" in v:
                    v["index"] = texture(v["index"])
                elif k == "mask":
                    x[k] = texture(v)
                else:
                    walk(v)
    # Only the shapes that expressions use: CharacterStudio drops the others when it merges, but goes on counting with the old places
    presets = doc["extensions"]["VRMC_vrm"]["expressions"]["preset"].values()
    shapes = sorted({b["index"] for e in presets for b in e["morphTargetBinds"]})
    for e in presets:
        for b in e["morphTargetBinds"]:
            b["index"] = shapes.index(b["index"])
    materials: dict[int, int] = {}
    new_materials: list[dict] = []
    meshes = []
    for i in keep:
        m = doc["meshes"][i]
        for p in m["primitives"]:
            p["attributes"] = {k: numbers(v) for k, v in p["attributes"].items()}
            p["indices"] = numbers(p["indices"])
            p["targets"] = [{k: numbers(v) for k, v in p["targets"][i].items()} for i in shapes] if "targets" in p else None
            if p["targets"] is None:
                p.pop("targets")
            if p["material"] not in materials:
                walk(doc["materials"][p["material"]])
                new_materials.append(doc["materials"][p["material"]])
                materials[p["material"]] = len(new_materials) - 1
            p["material"] = materials[p["material"]]
        m.get("extras", {}).pop("userdive", None)              # chosen already
        if "targetNames" in m.get("extras", {}):
            m["extras"]["targetNames"] = [m["extras"]["targetNames"][i] for i in shapes]
        meshes.append(m)
    # nodes: the meshes come last in our files; those that go are taken out and the rest counted again
    gone = {i for i, n in enumerate(doc["nodes"]) if "mesh" in n and n["mesh"] not in keep}
    place = {old: new for new, old in enumerate(i for i in range(len(doc["nodes"])) if i not in gone)}
    nodes = []
    for i, n in enumerate(doc["nodes"]):
        if i in gone:
            continue
        if "mesh" in n:
            n["mesh"] = keep.index(n["mesh"])
        if "children" in n:
            n["children"] = [place[c] for c in n["children"] if c in place]
        nodes.append(n)
    used = set()
    skin = doc["skins"][0]
    for m in meshes:
        for p in m["primitives"]:
            for j, k in zip(glb.numbers(dict(accessors=w.accessors, bufferViews=w.views), bytes(w.blob), p["attributes"]["JOINTS_0"]), glb.numbers(dict(accessors=w.accessors, bufferViews=w.views), bytes(w.blob), p["attributes"]["WEIGHTS_0"])):
                used.update(int(a) for a, b in zip(j, k) if b > 0)
    held = {place[skin["joints"][j]] for j in used}
    skin = dict(skin, joints=[place[j] for j in skin["joints"]], inverseBindMatrices=numbers(skin["inverseBindMatrices"]))
    x = doc["extensions"]
    for b in x["VRMC_vrm"]["humanoid"]["humanBones"].values():
        b["node"] = place[b["node"]]
    if title:
        x["VRMC_vrm"]["meta"]["name"] = title
    for e in x["VRMC_vrm"]["expressions"]["preset"].values():
        e["morphTargetBinds"] = [dict(b, node=place[b["node"]]) for b in e["morphTargetBinds"] if b["node"] in place]
    s = x["VRMC_springBone"]
    # CharacterStudio writes VRM 0, which knows balls only: a capsule becomes a row of them
    balls, rows = [], []
    for c in s["colliders"]:
        rows.append([])
        rod = c["shape"].get("capsule")
        a, b, r = (np.array(rod["offset"], float), np.array(rod["tail"], float), rod["radius"]) if rod else (np.array(c["shape"]["sphere"]["offset"], float),) * 2 + (c["shape"]["sphere"]["radius"],)
        for t in np.linspace(0, 1, int(np.ceil(np.linalg.norm(b - a) / r)) + 1 if rod else 1):
            rows[-1].append(len(balls))
            balls.append(dict(node=place[c["node"]], shape=dict(sphere=dict(offset=(a + (b - a) * t).round(5).tolist(), radius=r))))
    s["colliders"] = balls
    for g in s["colliderGroups"]:
        g["colliders"] = [k for i in g["colliders"] for k in rows[i]]
    for g in s["springs"]:
        for j in g["joints"]:
            j["node"] = place[j["node"]]
    s["springs"] = [g for g in s["springs"] if any(j["node"] in held for j in g["joints"])]
    new = dict(asset=doc["asset"], extensionsUsed=doc["extensionsUsed"], extensions=x, scene=0, scenes=[dict(nodes=[place[n] for n in doc["scenes"][0]["nodes"] if n in place])],
               nodes=nodes, meshes=meshes, skins=[skin], materials=new_materials, textures=new_textures, samplers=doc["samplers"])
    w.write(out, new)
    return dict(file=out.name, meshes=[m["name"] for m in meshes], bytes=out.stat().st_size)


def manifest(meta: dict) -> dict:
    """The words CharacterStudio expects (src/library/CharacterManifestData.js)."""
    return dict(
        assetsLocation="./lingxi/", traitsDirectory="", thumbnailsDirectory="", exportScale=1, displayScale=1, animationPath=[], format="vrm",
        requiredTraits=["BODY", "CLOTHING", "HAIR"], randomTraits=[], initialTraits=["BODY", "CLOTHING", "HAIR"], colliderTraits=["BODY"], lipSyncTraits=["BODY"], blinkerTraits=["BODY"],
        defaultCullingLayer=-1, defaultCullingDistance=[0.1, 0.01], offset=[0, 0, 0], vrmMeta=meta,
        downloadOptions=dict(vrmMeta=meta, mToonAtlasSize=4096, mToonAtlasSizeTransp=2048, exportMtoonAtlas=True, exportStdAtlas=False, screenshotFaceDistance=1, screenshotResolution=[512, 512]),
        traits=[dict(trait=t, name=name, iconSvg="", cullingLayer=-1, cameraTarget=dict(distance=1.2 if t in ("HAIR", "ACCESSORY") else 3, height=1.45 if t in ("HAIR", "ACCESSORY") else 0.9),
                     collection=[dict(id=i, name=n, directory=f"{i}.vrm", thumbnail="") for i, n, _ in options]) for t, name, options in TRAITS])


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--model", type=Path, default=ROOT / "assets" / "avatar" / "full.vrm")
    a.add_argument("--studio", type=Path, help="the folder of CharacterStudio; the parts go to public/lingxi there")
    a.add_argument("--out", type=Path, help="or any other folder")
    a = a.parse_args()
    out = a.out or (a.studio / "public" / "lingxi" if a.studio else None)
    if out is None:
        raise SystemExit("say where: --studio or --out")
    doc, blob = glb.read(a.model)
    done = [subset(doc, blob, meshes, out / f"{i}.vrm", f"澪汐 {name}") for _, _, options in TRAITS for i, name, meshes in options]
    meta = json.loads((Path(__file__).parent / "lingxi.json").read_text(encoding="utf-8"))["defaultMeta"]
    (out / "manifest.json").write_text(json.dumps(manifest(meta), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if a.studio:                                      # one more character to choose on its first page
        file = a.studio / "public" / "manifest.json"
        all_ = json.loads(file.read_text(encoding="utf-8"))
        all_["characters"] = [dict(name="澪汐 Lingxi", description="Userdive", portrait="", manifest="./lingxi/manifest.json", format="vrm")] + [c for c in all_["characters"] if "lingxi" not in c["manifest"]]
        file.write_text(json.dumps(all_, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(done, ensure_ascii=False))


if __name__ == "__main__":
    main()
