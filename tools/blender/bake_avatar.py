"""Offline Blender (bpy) baking script for Userdive 3D avatar assets.

Automatically selects the best available ray-tracing / GPU backend:
  1. AMD ROCm HIP (prefers HIP RT when supported, e.g. RX 7900 XT gfx1100)
  2. Vulkan (when exposed by the installed Blender build)
  3. CPU Cycles fallback

Run with Blender:
  blender --background --python tools/blender/bake_avatar.py -- --input assets/avatar/full.glb --output-dir assets/avatar/baked
Or probe backends only:
  blender --background --python tools/blender/bake_avatar.py -- --probe-only
"""
from __future__ import annotations

import argparse
import json
import sys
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
    parser = argparse.ArgumentParser(description="Bake textures, AO, lighting, and LODs with Blender Cycles.")
    parser.add_argument("--input", type=Path, default=Path("assets/avatar/full.glb"))
    parser.add_argument("--output-dir", type=Path, default=Path("assets/avatar/baked"))
    parser.add_argument("--variant", choices=("full", "bust"), default="full")
    parser.add_argument("--samples", type=int, default=128)
    parser.add_argument("--texture-size", type=int, default=2048)
    parser.add_argument("--lod-ratios", type=float, nargs="*", default=[1.0, 0.5])
    parser.add_argument("--probe-only", action="store_true")
    return parser.parse_args(argv)


def configure_cycles_backend() -> dict:
    """Try ROCm HIP (with HIP RT), then Vulkan compute/viewport, then CPU fallback."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences

    report = {"selected": "CPU", "devices": [], "hip_rt": False, "vulkan": False}

    # 1. Try AMD ROCm HIP
    try:
        prefs.compute_device_type = "HIP"
        prefs.get_devices()
        hip_devices = [d for d in prefs.devices if d.type == "HIP"]
        if hip_devices:
            for d in prefs.devices:
                d.use = d.type == "HIP"
            scene.cycles.device = "GPU"
            if hasattr(prefs, "use_hiprt"):
                prefs.use_hiprt = True
                report["hip_rt"] = bool(prefs.use_hiprt)
            report["selected"] = "ROCm_HIP"
            report["devices"] = [d.name for d in hip_devices]
            return report
    except Exception as exc:
        report["hip_error"] = str(exc)

    # 2. Check Vulkan GPU backend if exposed by Blender 4.x/5.x
    try:
        if hasattr(bpy.context.preferences.system, "gpu_backend"):
            bpy.context.preferences.system.gpu_backend = "VULKAN"
            report["vulkan"] = True
        prefs.compute_device_type = "OPENCL" if "OPENCL" in str(dir(prefs)) else "NONE"
        scene.cycles.device = "CPU"
        report["selected"] = "VULKAN_VIEWPORT_CPU_CYCLES" if report["vulkan"] else "CPU"
    except Exception as exc:
        report["vulkan_error"] = str(exc)
        scene.cycles.device = "CPU"
        report["selected"] = "CPU"

    return report


def bake_pass(obj, image_name: str, bake_type: str, size: int, output_path: Path) -> None:
    img = bpy.data.images.new(image_name, width=size, height=size, alpha=True)
    for mat_slot in obj.material_slots:
        mat = mat_slot.material
        if not mat or not mat.use_nodes:
            continue
        nodes = mat.node_tree.nodes
        tex_node = nodes.new("ShaderNodeTexImage")
        tex_node.image = img
        nodes.active = tex_node

    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type=bake_type, margin=8)
    img.filepath_raw = str(output_path)
    img.file_format = "PNG"
    img.save()


def export_lods(output_dir: Path, variant: str, ratios: list[float]) -> list[str]:
    exported: list[str] = []
    for idx, ratio in enumerate(ratios):
        if ratio < 0.999:
            for obj in bpy.context.scene.objects:
                if obj.type != "MESH":
                    continue
                mod = obj.modifiers.new(name=f"LOD{idx}", type="DECIMATE")
                mod.ratio = ratio
                bpy.context.view_layer.objects.active = obj
                bpy.ops.object.modifier_apply(modifier=mod.name)
        out_file = output_dir / f"{variant}_lod{idx}.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(out_file),
            export_format="GLB",
            export_apply=True,
            export_yup=True,
        )
        exported.append(out_file.name)
    return exported


def main() -> None:
    if bpy is None:
        print(
            "Blender bpy module is not installed in this Python interpreter. "
            "Run via: blender --background --python tools/blender/bake_avatar.py -- --probe-only",
            file=sys.stderr,
        )
        sys.exit(2)

    args = parse_args()
    backend = configure_cycles_backend()
    if args.probe_only:
        print(json.dumps(backend, indent=2, ensure_ascii=False))
        return

    if not args.input.exists():
        raise FileNotFoundError(f"Input model not found: {args.input}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    backend = configure_cycles_backend()
    bpy.context.scene.cycles.samples = args.samples
    bpy.ops.import_scene.gltf(filepath=str(args.input))

    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for obj in mesh_objs:
        if not obj.data.uv_layers:
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.mode_set(mode="EDIT")
            bpy.ops.uv.smart_project(angle_limit=1.15)
            bpy.ops.object.mode_set(mode="OBJECT")
        bake_pass(obj, f"{obj.name}_ao", "AO", args.texture_size, args.output_dir / f"{args.variant}_{obj.name}_ao.png")
        bake_pass(obj, f"{obj.name}_normal", "NORMAL", args.texture_size, args.output_dir / f"{args.variant}_{obj.name}_normal.png")

    lods = export_lods(args.output_dir, args.variant, args.lod_ratios)
    report = {"backend": backend, "variant": args.variant, "samples": args.samples, "texture_size": args.texture_size, "lods": lods}
    (args.output_dir / f"{args.variant}_bake_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
