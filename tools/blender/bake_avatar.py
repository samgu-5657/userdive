"""Offline Blender (bpy) baking script for Userdive 3D avatar assets.

Automatically selects the best available ray-tracing / GPU backend:
  1. AMD ROCm HIP with HIP RT (ray tracing, e.g. RX 7900 XT gfx1100)
  2. AMD ROCm HIP without it
  3. the processor
Each has to prove itself with a small trial first.

Run with Blender:
  blender --background --python tools/blender/bake_avatar.py -- --input full.glb --variant full --output-dir baked
and lay the result over the colours with  tools/avatar/build_lingxi.py --bake baked
Or probe backends only:
  blender --background --python tools/blender/bake_avatar.py -- --probe-only
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

try:
    import bpy  # type: ignore
except ImportError:
    bpy = None


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="Bake ambient occlusion with Blender Cycles.")
    parser.add_argument("--input", type=Path, default=Path("assets/avatar/full.glb"))
    parser.add_argument("--output-dir", type=Path, default=Path("assets/avatar/baked"))
    parser.add_argument("--variant", choices=("full", "bust"), default="full")
    parser.add_argument("--samples", type=int, default=128)
    parser.add_argument("--texture-size", type=int, default=2048)
    parser.add_argument("--distance", type=float, default=0.16, help="metres; how far away something may be and still throw shade")
    parser.add_argument("--cpu", action="store_true", help="leave the graphics card to others")
    parser.add_argument("--probe-only", action="store_true")
    return parser.parse_args(argv)


def it_works() -> bool:
    """Bakes a small plane far above everything, which must come out white. Cycles calls a bake finished even when the card could not run it at all,
    for instance when the ready-made kernels (scripts/addons_core/cycles/lib) are missing; the picture is black then."""
    scene = bpy.context.scene
    samples, scene.cycles.samples = scene.cycles.samples, 4
    mesh = bpy.data.meshes.new("trial")
    mesh.from_pydata([(0, 0, 99), (1, 0, 99), (1, 1, 99), (0, 1, 99)], [], [(0, 1, 2, 3)])
    mesh.uv_layers.new().data.foreach_set("uv", [0, 0, 1, 0, 1, 1, 0, 1])
    obj, img, mat = bpy.data.objects.new("trial", mesh), bpy.data.images.new("trial", 16, 16), bpy.data.materials.new("trial")
    scene.collection.objects.link(obj)
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image, mat.node_tree.nodes.active = img, node
    mesh.materials.append(mat)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    try:
        bpy.ops.object.bake(type="AO", margin=0)
        good = min(img.pixels[0::4]) > 0.9
    except RuntimeError:
        good = False
    bpy.data.objects.remove(obj)
    for kind, thing in ((bpy.data.meshes, mesh), (bpy.data.images, img), (bpy.data.materials, mat)):
        kind.remove(thing)
    scene.cycles.samples = samples
    return good


def configure_cycles_backend(only_cpu: bool = False) -> dict:
    """HIP with ray tracing, plain HIP, then the processor: the first that is seen to work. (Cycles does not compute on Vulkan.)"""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    report = {"selected": "CPU", "devices": [], "hip_rt": False, "failed": []}
    try:
        prefs.compute_device_type = "HIP"
        prefs.get_devices()
        cards = [] if only_cpu else [d for d in prefs.devices if d.type == "HIP"]
    except (TypeError, RuntimeError):                  # this Blender knows no HIP
        cards = []
    for ray_tracing in (True, False) if cards else ():
        for d in prefs.devices:
            d.use = d.type == "HIP"
        prefs.use_hiprt = ray_tracing
        scene.cycles.device = "GPU"
        if it_works():
            report.update(selected="ROCm_HIP", hip_rt=ray_tracing, devices=[d.name for d in cards])
            return report
        report["failed"].append("HIP RT" if ray_tracing else "HIP")
    scene.cycles.device = "CPU"
    if not it_works():
        raise SystemExit("Cycles cannot bake here at all.")
    return report


# The large pictures that many pieces share, by material; build_lingxi.py --bake looks for <variant>_<name>.png
ATLASES = {"Cloth": "cloth", "Hair": "hair", "FaceSkin": "face", "BodySkin": "body"}


def choices(obj) -> tuple[str, str]:
    """Which exchangeable part a mesh is ("accessory", "shell"); empty for what is always there."""
    extra = obj.data.get("userdive") or obj.get("userdive")
    return (str(extra["slot"]), str(extra["part"])) if extra else ("", "")


def bake_atlas(objects, everything, material: str, size: int, output_path: Path) -> None:
    """How much of the sky reaches every point (ray traced), for all pieces of one material in one picture.

    Parts that exclude each other do not darken each other: each is baked with only itself in its place.
    """
    img = bpy.data.images.new(material, width=size, height=size, alpha=False, float_buffer=False)
    img.generated_color = (1, 1, 1, 1)
    mat = bpy.data.materials[material]
    mat.use_nodes = True
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = img
    first = {}
    for o in everything:
        slot, part = choices(o)
        first.setdefault(slot, part)
    todo = sorted({choices(o) for o in objects}, key=lambda c: c != ("", ""))
    for n, (slot, part) in enumerate(todo):
        for o in everything:
            s, p = choices(o)
            o.hide_render = bool(s) and p != (part if s == slot else first[s])
        mine = [o for o in objects if choices(o) == (slot, part)]
        bpy.ops.object.select_all(action="DESELECT")
        for o in mine:
            for m in o.material_slots:                       # every material of a baked object needs a picture to be selected
                if m.material and m.material.use_nodes:
                    other = m.material.node_tree.nodes.get("bake nothing") or m.material.node_tree.nodes.new("ShaderNodeTexImage")
                    other.name = "bake nothing"
                    if other.image is None:
                        other.image = bpy.data.images.new("nothing", 8, 8)
                    m.material.node_tree.nodes.active = other
            o.select_set(True)
        mat.node_tree.nodes.active = node
        bpy.context.view_layer.objects.active = mine[0]
        bpy.ops.object.bake(type="AO", margin=6, use_clear=n == 0)
    img.filepath_raw = str(output_path)
    img.file_format = "PNG"
    img.save()


def main() -> None:
    if bpy is None:
        print(
            "Blender bpy module is not installed in this Python interpreter. "
            "Run via: blender --background --python tools/blender/bake_avatar.py -- --probe-only",
            file=sys.stderr,
        )
        sys.exit(2)

    args = parse_args()
    backend = configure_cycles_backend(args.cpu)
    if args.probe_only:
        print(json.dumps(backend, indent=2, ensure_ascii=False))
        return

    if not args.input.exists():
        raise FileNotFoundError(f"Input model not found: {args.input}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    backend = configure_cycles_backend(args.cpu)
    scene = bpy.context.scene
    scene.cycles.samples = args.samples
    scene.world = bpy.data.worlds.new("sky")
    scene.world.light_settings.distance = args.distance      # only what is near darkens: folds, the neck under the hair
    bpy.ops.import_scene.gltf(filepath=str(args.input))

    meshes = [o for o in scene.objects if o.type == "MESH" and o.data.materials]
    began, took = time.time(), {}
    for material, name in ATLASES.items():
        mine = [o for o in meshes if any(m and m.name == material for m in o.data.materials)]
        if not mine:
            continue
        bake_atlas(mine, meshes, material, args.texture_size, args.output_dir / f"{args.variant}_{name}.png")
        took[name] = round(time.time() - began, 1)
    report = {"backend": backend, "variant": args.variant, "samples": args.samples, "texture_size": args.texture_size, "seconds": took}
    (args.output_dir / f"{args.variant}_bake_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
