"""The figures in assets/avatar, and the tools that take them apart, add to them and bring them back. No Blender, no browser, no graphics card."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
AVATAR, STUDIO = ROOT / "assets" / "avatar", ROOT / "tools" / "character_studio"
sys.path[:0] = [str(ROOT / "tools" / "avatar"), str(STUDIO)]
import attach_mesh  # noqa: E402
import export_to_userdive as bring  # noqa: E402
import glb  # noqa: E402
import prepare  # noqa: E402


def test_both_figures_say_what_one_may_do_with_them() -> None:
    manifest = json.loads((AVATAR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["license"] == "MIT" and set(manifest["variants"]) == {"full", "bust"}
    assert "Legs" in manifest["variants"]["full"]["parts"] and not {"Legs", "OutfitSkirt", "Shoes"} & set(manifest["variants"]["bust"]["parts"])
    for variant in ("full", "bust"):
        run = subprocess.run([sys.executable, str(STUDIO / "export_to_userdive.py"), "--input", str(AVATAR / f"{variant}.vrm"), "--variant", variant, "--require-vrm-meta", "--check-only"],
                             check=True, capture_output=True, text=True, encoding="utf-8")
        info = json.loads(run.stdout)
        assert info["vrm_version"] == "1.0" and "MIT" in info["license"] and info["redistribution"] is True and info["bones"] > 50
        meta = glb.read(AVATAR / f"{variant}.vrm")[0]["extensions"]["VRMC_vrm"]["meta"]
        assert meta["licenseUrl"] == "https://vrm.dev/licenses/1.0/" and "CC0" in meta["thirdPartyLicenses"] and meta["authors"]
        assert meta["allowExcessivelySexualUsage"] is False and meta["allowExcessivelyViolentUsage"] is False


@pytest.mark.parametrize("variant", ["full", "bust"])
def test_what_clothes_hide_is_not_in_the_file(variant) -> None:
    doc, blob = glb.read(AVATAR / f"{variant}.vrm")
    skin = [glb.numbers(doc, blob, p["attributes"]["POSITION"]) for m in doc["meshes"] if m["name"] in ("BodySkin", "Legs") for p in m["primitives"]]
    p = np.concatenate(skin)
    assert not ((np.abs(p[:, 0]) < 0.2) & (p[:, 1] > 0.63) & (p[:, 1] < 1.28)).any()


def test_her_bones_faces_and_swinging_parts_are_all_there() -> None:
    doc, _ = glb.read(AVATAR / "full.vrm")
    x = doc["extensions"]
    assert {"happy", "sad", "surprised", "relaxed", "angry", "blink", "aa", "ih", "ou", "ee", "oh"} <= set(x["VRMC_vrm"]["expressions"]["preset"])
    assert {"Hair_0", "SkirtX", "SleeveL"} - {s["name"] for s in x["VRMC_springBone"]["springs"]} == {"SkirtX"}
    assert doc["nodes"][doc["skins"][0]["joints"][0]]["name"] == "Root"              # other programs take the first joint for the root
    assert all("occlusionTexture" in m for m in doc["materials"] if m["name"] in ("Cloth", "Hair", "FaceSkin", "BodySkin"))


def test_she_can_be_taken_apart_for_the_editor(tmp_path) -> None:
    doc, blob = glb.read(AVATAR / "full.vrm")
    prepare.subset(doc, blob, prepare.TRAITS[2][2][1][2], tmp_path / "hair_short.vrm")
    prepare.subset(doc, blob, prepare.TRAITS[0][2][0][2], tmp_path / "body.vrm")
    hair, _ = glb.read(tmp_path / "hair_short.vrm")
    body, numbers = glb.read(tmp_path / "body.vrm")
    assert {m["name"] for m in hair["meshes"]} == set(prepare.TRAITS[2][2][1][2]) and [i["name"] for i in hair["images"]] == ["hair", "hair_depth"]
    assert [n["name"] for n in hair["nodes"] if "mesh" not in n] == [n["name"] for n in body["nodes"] if "mesh" not in n]                      # the same bones: they fit together
    face = next(m for m in body["meshes"] if m["name"] == "HeadSkin")
    blink = body["extensions"]["VRMC_vrm"]["expressions"]["preset"]["blink"]["morphTargetBinds"][0]
    assert face["extras"]["targetNames"][blink["index"]] == "EYE_Close" and len(face["primitives"][0]["targets"]) == len(face["extras"]["targetNames"]) == 13
    assert all("sphere" in c["shape"] for c in body["extensions"]["VRMC_springBone"]["colliders"])
    m = prepare.manifest({})
    assert [t["trait"] for t in m["traits"]] == ["BODY", "CLOTHING", "HAIR", "ACCESSORY"] and all(o["directory"].endswith(".vrm") for t in m["traits"] for o in t["collection"])


def a_mesh(path: Path) -> Path:
    w = glb.Writer()
    p = np.array([[0, 0, 0], [2, 0, 0], [0, 2, 0], [0, 0, 2]], float)
    f = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    w.write(path, dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0, translation=[5, 5, 5])], materials=[dict(name="Gold", pbrMetallicRoughness=dict(baseColorFactor=[1, .8, .3, 1]))],
                       meshes=[dict(name="Thing", primitives=[dict(attributes=dict(POSITION=w.put(p, "VEC3", ends=True)), indices=w.put(f.ravel(), "SCALAR", 5125, 34963), material=0)])]))
    return path


def test_any_mesh_can_be_hung_on_a_bone(tmp_path) -> None:
    made = attach_mesh.attach(a_mesh(tmp_path / "thing.glb"), "head", (0.1, 0.2, 0.1), 0.05, AVATAR / "full.vrm", tmp_path / "thing.vrm", "")
    doc, blob = glb.read(tmp_path / "thing.vrm")
    p = glb.numbers(doc, blob, doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    assert made["triangles"] == 4 and np.isclose((p.max(0) - p.min(0)).max(), 0.05, atol=1e-4) and 1.55 < p[:, 1].mean() < 1.72                     # beside her head, however far away it was drawn
    assert "VRMC_springBone" in doc["extensions"]                                    # the editor cannot load a part without it
    with pytest.raises(SystemExit, match="no bone"):
        attach_mesh.attach(tmp_path / "thing.glb", "tail", (0, 0, 0), None, AVATAR / "full.vrm", tmp_path / "x.vrm", "")


def test_what_comes_back_gets_our_terms_only_if_it_is_ours(tmp_path) -> None:
    """As CharacterStudio writes it: VRM 0, redistribution prohibited, expressions on the first of two meshes, no insides."""
    old = tmp_path / "Anon.vrm"
    w = glb.Writer()
    p = np.array([[0, 2, 0], [1, 2, 0], [0, 3, 0], [0, 0, 0], [1, 0, 0], [0, .5, 0]], float)
    prim = dict(attributes=dict(POSITION=w.put(p, "VEC3", ends=True)), indices=w.put(np.arange(6), "SCALAR", 5125, 34963), material=0, targets=[dict(POSITION=w.put(p * 0, "VEC3", ends=True))])
    w.write(old, dict(asset=dict(version="2.0"), scene=0, scenes=[dict(nodes=[0, 1, 2])], nodes=[dict(name="hips", translation=[0, 1, 0]), dict(mesh=0), dict(mesh=1)], materials=[dict(name="m", alphaMode="MASK")],
                      meshes=[dict(name="a", primitives=[prim]), dict(name="b", primitives=[json.loads(json.dumps(prim))])],
                      extensions=dict(VRM=dict(meta=dict(licenseName="Redistribution_Prohibited", commercialUssageName="Disallow"), humanoid=dict(humanBones=[dict(bone="hips", node=0)]),
                                               blendShapeMaster=dict(blendShapeGroups=[dict(name="blink", presetName="blink", binds=[dict(mesh=0, index=0, weight=100)])])))))
    ours = json.loads((STUDIO / "lingxi.json").read_text(encoding="utf-8"))["defaultMeta"]
    bring.rewrite(old, tmp_path / "ours.vrm", ours, bust=False)
    left = bring.rewrite(old, tmp_path / "theirs.vrm", None, bust=True)
    a, b = glb.read(tmp_path / "ours.vrm")[0], glb.read(tmp_path / "theirs.vrm")[0]
    assert a["extensions"]["VRM"]["meta"]["licenseName"] == "Other" and "MIT" in a["extensions"]["VRM"]["meta"]["otherLicenseUrl"] and a["extensions"]["VRM"]["meta"]["commercialUssageName"] == "Allow"
    assert b["extensions"]["VRM"]["meta"]["licenseName"] == "Redistribution_Prohibited"          # nobody else's work is given away
    assert {x["mesh"] for x in a["extensions"]["VRM"]["blendShapeMaster"]["blendShapeGroups"][0]["binds"]} == {0, 1} and a["materials"][0]["doubleSided"] is True
    assert left == 2                                                                 # of two triangles in each mesh only the upper one


def test_blender_bake_script_reports_missing_bpy_cleanly() -> None:
    proc = subprocess.run([sys.executable, str(ROOT / "tools" / "blender" / "bake_avatar.py"), "--probe-only"], capture_output=True, text=True)
    assert proc.returncode == 2 and "bpy" in proc.stderr
