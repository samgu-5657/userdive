"""UI-TARS-1.5 coordinate calibration against UI Automation ground truth.

Read-only with respect to the desktop: takes one screenshot, reads UIA rectangles, asks the
running llama.cpp server (localhost:8080) where to click, and NEVER moves or clicks the mouse.

Outputs (project-relative):
  reports/calibration_screenshot.png         original capture
  reports/calibration_model_input_<w>x<h>.png images exactly as sent to the model
  reports/coordinate_calibration.json        full data + raw model outputs + verdicts
  reports/coordinate_calibration_overlay.png annotated copy of the screenshot
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import io
import json
import math
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # scripts/calibration/ -> project root
sys.path.insert(0, str(ROOT / "src"))

from screen.coordinate_mapper import (  # noqa: E402
    Region, crop_to_screen, enable_per_monitor_dpi_awareness, image_tokens, model_input_size,
    normalize_to_screen, pixels_to_screen, virtual_screen,
)

DPI_OK = enable_per_monitor_dpi_awareness()

import comtypes.client as cc  # noqa: E402
import httpx  # noqa: E402
import mss  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

BASE = "http://127.0.0.1:8080"
REPORTS = ROOT / "reports"
REPORTS.mkdir(exist_ok=True)
LANGUAGE = "Chinese"

# Official UI-TARS-1.5-7B computer-use prompt, as used by OSWorld mm_agents/uitars15_v1.py
# (UITARS_USR_PROMPT_THOUGHT + UITARS_NORMAL_ACTION_SPACE, system "You are a helpful assistant.",
# prompt text first, then the screenshot in a separate user message).
ACTION_SPACE = """
click(start_box='<|box_start|>(x1,y1)<|box_end|>')
left_double(start_box='<|box_start|>(x1,y1)<|box_end|>')
right_single(start_box='<|box_start|>(x1,y1)<|box_end|>')
drag(start_box='<|box_start|>(x1,y1)<|box_end|>', end_box='<|box_start|>(x3,y3)<|box_end|>')
hotkey(key='')
type(content='') #If you want to submit your input, use "\\n" at the end of `content`.
scroll(start_box='<|box_start|>(x1,y1)<|box_end|>', direction='down or up or right or left')
wait() #Sleep for 5s and take a screenshot to check for any changes.
finished(content='xxx') # Use escape characters \\', \\", and \\n in content part to ensure we can parse the content in normal python string format.
"""
PROMPT = """You are a GUI agent. You are given a task and your action history, with screenshots. You need to perform the next action to complete the task. 

## Output Format
```
Thought: ...
Action: ...
```

## Action Space
{action_space}

## Note
- Use {language} in `Thought` part.
- Write a small plan and finally summarize your next action (with its target element) in one sentence in `Thought` part.

## User Instruction
{instruction}
"""

user32 = ctypes.windll.user32
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND

TYPE_WORD = {50000: "button", 50011: "menu", 50019: "tab", 50004: "input box", 50005: "link",
             50040: "button", 50002: "checkbox", 50003: "drop-down box", 50007: "item", 50024: "tree item"}
PREFERRED = {50000, 50011, 50019, 50004, 50005, 50040, 50002, 50003}


# ------------------------------------------------------------------ environment
def environment() -> dict:
    shcore = ctypes.windll.shcore
    vs = virtual_screen()
    with mss.MSS() as s:
        mons = [dict(m) for m in s.monitors]
    mon_info = []
    for m in mons[1:]:
        hmon = user32.MonitorFromPoint(wt.POINT(m["left"] + 1, m["top"] + 1), 2)
        dx, dy = ctypes.c_uint(), ctypes.c_uint()
        shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy))
        mon_info.append({"left": m["left"], "top": m["top"], "width": m["width"], "height": m["height"],
                         "dpi": dx.value, "scale": dx.value / 96.0})
    return {
        "per_monitor_dpi_aware_v2": DPI_OK,
        "system_dpi": user32.GetDpiForSystem(),
        "virtual_screen": vs.__dict__,
        "primary_metrics": [user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)],
        "monitors": mon_info,
        "notes": "All coordinates are physical pixels (process is per-monitor DPI aware v2). "
                 "UIA BoundingRectangle, mss capture and SendInput share this space.",
    }


# ------------------------------------------------------------------ ground truth
def _cloaked(h: int) -> bool:
    v = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h), 14, ctypes.byref(v), ctypes.sizeof(v))  # DWMWA_CLOAKED
    return v.value != 0


def top_level_windows() -> list[tuple[int, str, str, tuple[int, int, int, int]]]:
    """Visible, non-cloaked top-level windows in z-order (topmost first)."""
    res = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, _):
        if user32.IsWindowVisible(h) and not user32.IsIconic(h) and not _cloaked(h):
            t = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(h, t, 256)
            c = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(h, c, 256)
            r = wt.RECT()
            user32.GetWindowRect(h, ctypes.byref(r))
            if r.right - r.left > 1 and r.bottom - r.top > 1:
                res.append((h, t.value, c.value, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(proc(cb), 0)
    return res


def visible_at(windows, idx: int, x: float, y: float) -> bool:
    """True if no window above windows[idx] in z-order covers (x, y)."""
    for _, _, _, (l, t, r, b) in windows[:idx]:
        if l <= x < r and t <= y < b:
            return False
    return True


def collect_candidates(W: int, H: int) -> list[dict]:
    UIA = cc.GetModule("UIAutomationCore.dll")
    uia = cc.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
    cr = uia.CreateCacheRequest()
    for pid in (30005, 30003, 30001, 30022, 30010):  # Name, ControlType, Rect, IsOffscreen, IsEnabled
        cr.AddProperty(pid)
    cands = []
    wins = top_level_windows()
    for widx, (hwnd, title, cls, _wrect) in enumerate(wins[:15]):
        try:
            arr = uia.ElementFromHandle(hwnd).FindAllBuildCache(4, uia.CreateTrueCondition(), cr)
        except Exception:  # noqa: BLE001
            continue
        names: dict[str, int] = {}
        items = []
        for i in range(arr.Length):
            try:
                e = arr.GetElement(i)
                ct, name = e.CachedControlType, (e.CachedName or "").strip()
                if ct not in TYPE_WORD or e.CachedIsOffscreen or not name:
                    continue
                r = e.CachedBoundingRectangle
                names[name] = names.get(name, 0) + 1
                items.append((ct, name, (r.left, r.top, r.right, r.bottom)))
            except Exception:  # noqa: BLE001
                continue
        for ct, name, (l, t, r, b) in items:
            w, h = r - l, b - t
            if names[name] != 1 or len(name) > 40 or not (12 <= w <= 400 and 12 <= h <= 120):
                continue
            if l < 0 or t < 0 or r > W or b > H:
                continue
            cx, cy = (l + r) // 2, (t + b) // 2
            if not visible_at(wins, widx, cx, cy):  # covered by a window above it -> not in screenshot
                continue
            cands.append({"window": title, "window_class": cls, "control_type": ct,
                          "type_word": TYPE_WORD[ct], "name": name, "rect": [l, t, r, b],
                          "center": [(l + r) / 2, (t + b) / 2]})
    return cands


REGIONS = [("top-left", 0, 0), ("top-center", 1, 0), ("top-right", 2, 0),
           ("middle-left", 0, 1), ("center", 1, 1), ("middle-right", 2, 1),
           ("bottom-left", 0, 2), ("bottom-center", 1, 2), ("bottom-right", 2, 2)]


def pick_targets(cands: list[dict], W: int, H: int) -> list[dict]:
    picked = []
    for label, gx, gy in REGIONS:
        ax, ay = (gx + 0.5) * W / 3, (gy + 0.5) * H / 3
        inreg = [c for c in cands if int(c["center"][0] // (W / 3)) == gx and int(c["center"][1] // (H / 3)) == gy]
        if not inreg:
            picked.append({"region": label, "missing": True, "candidates": 0})
            continue

        def score(c):
            d = math.dist(c["center"], (ax, ay))
            return d + (0 if c["control_type"] in PREFERRED else 2000) + 10 * max(0, len(c["name"]) - 20)

        best = dict(min(inreg, key=score))
        best["region"] = label
        best["candidates"] = len(inreg)
        picked.append(best)
    return picked


# ------------------------------------------------------------------ model
def to_b64(img: Image.Image) -> str:
    b = io.BytesIO()
    img.save(b, format="PNG")
    return base64.b64encode(b.getvalue()).decode()


def build_messages(instruction: str, b64: str | None) -> list[dict]:
    msgs = [{"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": PROMPT.format(action_space=ACTION_SPACE, language=LANGUAGE, instruction=instruction)}]
    if b64 is not None:
        msgs.append({"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]})
    return msgs


def call_model(client: httpx.Client, msgs: list[dict], max_tokens: int = 400) -> dict:
    t0 = time.perf_counter()
    r = client.post(BASE + "/v1/chat/completions",
                    json={"messages": msgs, "temperature": 0, "max_tokens": max_tokens})
    r.raise_for_status()
    j = r.json()
    return {"content": j["choices"][0]["message"]["content"], "finish_reason": j["choices"][0].get("finish_reason"),
            "usage": j.get("usage"), "timings": j.get("timings"), "latency_s": round(time.perf_counter() - t0, 3)}


NUM = r"-?\d+(?:\.\d+)?"


def parse_action(text: str) -> dict:
    m = re.search(r"Action:\s*(.+)", text, re.S)
    act = m.group(1).strip() if m else ""
    res = {"action_text": act, "action_type": None, "raw_point": None, "format": None}
    fm = re.match(r"([a-z_]+)\s*\(", act)
    if fm:
        res["action_type"] = fm.group(1)
    pm = re.search(rf"<point>\s*({NUM})\s+({NUM})\s*</point>", act)
    if pm:
        res.update(raw_point=[float(pm.group(1)), float(pm.group(2))], format="<point>x y</point>")
        return res
    bm = re.search(r"(?:start_box|point)\s*=\s*['\"]([^'\"]*)['\"]", act)
    if bm:
        nums = [float(n) for n in re.findall(NUM, bm.group(1))]
        if len(nums) == 2:
            res.update(raw_point=nums, format="start_box (x,y)")
        elif len(nums) == 4:
            res.update(raw_point=[(nums[0] + nums[2]) / 2, (nums[1] + nums[3]) / 2], raw_box=nums,
                       format="start_box (x1,y1,x2,y2) -> center")
        return res
    fb = re.findall(rf"\(({NUM}),\s*({NUM})\)", text)
    if fb:
        res.update(raw_point=[float(fb[-1][0]), float(fb[-1][1])], format="fallback (x,y) in text")
    return res


# ------------------------------------------------------------------ scoring
def score_point(pt, rect, W, H) -> dict:
    l, t, r, b = rect
    cx, cy = (l + r) / 2, (t + b) / 2
    dx, dy = pt[0] - cx, pt[1] - cy
    dist = math.hypot(dx, dy)
    return {"screen": [round(pt[0], 1), round(pt[1], 1)], "dx": round(dx, 1), "dy": round(dy, 1),
            "dist": round(dist, 1), "dist_pct_of_diagonal": round(100 * dist / math.hypot(W, H), 2),
            "dx_pct_of_width": round(100 * dx / W, 2), "dy_pct_of_height": round(100 * dy / H, 2),
            "inside": bool(l <= pt[0] < r and t <= pt[1] < b)}


def verdict(s: dict, rect) -> str:
    if s["inside"]:
        return "PASS"
    size = max(rect[2] - rect[0], rect[3] - rect[1])
    return "NEAR_MISS" if s["dist"] <= max(20, size) else "FAIL"


# ------------------------------------------------------------------ main
def main() -> None:
    env = environment()
    client = httpx.Client(timeout=300)
    props = client.get(BASE + "/props").json()
    server = {"model_path": props.get("model_path"), "modalities": props.get("modalities"),
              "n_ctx": props.get("default_generation_settings", {}).get("n_ctx"),
              "build_info": props.get("build_info")}
    if not (server["modalities"] or {}).get("vision"):
        raise SystemExit("server has no vision modality; aborting")

    vs = virtual_screen()
    with mss.MSS() as s:
        mon = s.monitors[1]
        cands = collect_candidates(mon["width"], mon["height"])  # UIA snapshot ...
        shot = s.grab(mon)                                       # ... immediately followed by capture
    region = Region(mon["left"], mon["top"], mon["width"], mon["height"])
    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    W, H = img.size
    img.save(REPORTS / "calibration_screenshot.png")
    targets = pick_targets(cands, W, H)
    capture = {"monitor_region": region.__dict__, "capture_size": [W, H],
               "capture_equals_region": [W, H] == [region.width, region.height],
               "uia_candidates": len(cands)}

    sizes = [model_input_size(W, H, max_tokens=2116), model_input_size(W, H, max_tokens=1100)]
    runs = []
    for (mw, mh) in sizes:
        small = img.resize((mw, mh), Image.BICUBIC)
        small.save(REPORTS / f"calibration_model_input_{mw}x{mh}.png")
        b64 = to_b64(small)
        run = {"model_input_size": [mw, mh], "expected_image_tokens": image_tokens(mw, mh), "targets": []}
        for tg in targets:
            if tg.get("missing"):
                run["targets"].append({"region": tg["region"], "verdict": "NO_UIA_TARGET"})
                continue
            instr = f"Click the \"{tg['name']}\" {tg['type_word']}."
            out = call_model(client, build_messages(instr, b64))
            p = parse_action(out["content"])
            rec = {**{k: tg[k] for k in ("region", "window", "name", "type_word", "rect", "center", "candidates")},
                   "instruction": instr, "raw_output": out["content"], "finish_reason": out["finish_reason"],
                   "usage": out["usage"], "latency_s": out["latency_s"], "parsed": p}
            if p["raw_point"] is None:
                rec["verdict"] = "PARSE_FAILED"
            else:
                x, y = p["raw_point"]
                rec["hypotheses"] = {
                    "A_relative_1000": score_point(normalize_to_screen(x, y, region), tg["rect"], W, H),
                    "B_capture_pixels": score_point(pixels_to_screen(x, y, (W, H), region), tg["rect"], W, H),
                    "C_model_input_pixels": score_point(pixels_to_screen(x, y, (mw, mh), region), tg["rect"], W, H),
                }
            run["targets"].append(rec)
        # measure the image token count the server actually used (text-only baseline vs with image)
        first = next((t for t in run["targets"] if "usage" in t), None)
        if first:
            base_only = call_model(client, build_messages(first["instruction"], None), max_tokens=1)
            run["measured_prompt_tokens_with_image"] = first["usage"]["prompt_tokens"]
            run["measured_prompt_tokens_text_only"] = base_only["usage"]["prompt_tokens"]
            run["measured_image_tokens_incl_markers"] = (first["usage"]["prompt_tokens"]
                                                         - base_only["usage"]["prompt_tokens"])
        runs.append(run)

    # crop test: top-right 640x360 of the capture, upscaled to >= 1024 tokens as the model input
    crop_box = (W - 640, 0, W, 360)
    crop_targets = [c for c in cands if c["rect"][0] >= crop_box[0] and c["rect"][3] <= crop_box[3]]
    crop_run = {"crop_box_capture_px": list(crop_box), "targets": []}
    if crop_targets:
        # prefer a real control, then the one closest to the crop's centre (not on its edge)
        ccx, ccy = (crop_box[0] + crop_box[2]) / 2, (crop_box[1] + crop_box[3]) / 2
        tg = min(crop_targets, key=lambda c: (c["control_type"] not in PREFERRED, math.dist(c["center"], (ccx, ccy))))
        crop = img.crop(crop_box)
        cw, ch = model_input_size(crop.width, crop.height, max_tokens=2116, min_tokens=1024)
        crop_in = crop.resize((cw, ch), Image.BICUBIC)
        crop_in.save(REPORTS / f"calibration_crop_input_{cw}x{ch}.png")
        instr = f"Click the \"{tg['name']}\" {tg['type_word']}."
        out = call_model(client, build_messages(instr, to_b64(crop_in)))
        p = parse_action(out["content"])
        rec = {"name": tg["name"], "type_word": tg["type_word"], "rect": tg["rect"], "center": tg["center"],
               "model_input_size": [cw, ch], "instruction": instr, "raw_output": out["content"], "parsed": p}
        if p["raw_point"]:
            x, y = p["raw_point"]
            rec["C_model_input_pixels_via_crop_to_screen"] = score_point(
                crop_to_screen(x, y, crop_box, region, (W, H), model_size=(cw, ch)), tg["rect"], W, H)
            rec["A_relative_1000_of_crop"] = score_point(
                crop_to_screen(x / 1000 * crop.width, y / 1000 * crop.height, crop_box, region, (W, H)), tg["rect"], W, H)
            rec["verdict"] = verdict(rec["C_model_input_pixels_via_crop_to_screen"], tg["rect"])
        else:
            rec["verdict"] = "PARSE_FAILED"
        crop_run["targets"].append(rec)

    # ---------------- summary
    summary = {}
    for hyp in ("A_relative_1000", "B_capture_pixels", "C_model_input_pixels"):
        ds, ins, n = [], 0, 0
        for run in runs:
            for t in run["targets"]:
                if "hypotheses" in t:
                    n += 1
                    ds.append(t["hypotheses"][hyp]["dist"])
                    ins += t["hypotheses"][hyp]["inside"]
        summary[hyp] = {"n": n, "inside": ins, "median_dist_px": statistics.median(ds) if ds else None,
                        "max_dist_px": max(ds) if ds else None}
    best = min(summary, key=lambda h: (-summary[h]["inside"], summary[h]["median_dist_px"] or 1e9))
    for run in runs:
        for t in run["targets"]:
            if "hypotheses" in t:
                t["verdict"] = verdict(t["hypotheses"][best], t["rect"])
    # raw-coordinate scaling between the two input sizes: C predicts ratio == size ratio, A/B predict 1.0
    ratios = []
    by_name = {t["name"]: t for t in runs[1]["targets"] if "hypotheses" in t}
    for t in runs[0]["targets"]:
        o = by_name.get(t.get("name"))
        if "hypotheses" in t and o and o["parsed"]["raw_point"][0] > 50:
            ratios.append(t["parsed"]["raw_point"][0] / o["parsed"]["raw_point"][0])
    summary["raw_x_ratio_between_sizes"] = {
        "expected_if_model_pixels": round(sizes[0][0] / sizes[1][0], 3), "expected_if_relative_or_capture": 1.0,
        "observed": [round(r, 3) for r in ratios], "observed_median": round(statistics.median(ratios), 3) if ratios else None}
    summary["best_hypothesis"] = best
    summary["verdict_counts"] = {}
    for run in runs:
        for t in run["targets"]:
            v = t.get("verdict")
            summary["verdict_counts"][v] = summary["verdict_counts"].get(v, 0) + 1

    report = {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "environment": env, "server": server,
              "capture": capture, "official_references": [
                  "https://github.com/bytedance/UI-TARS/blob/main/README_coordinates.md",
                  "https://github.com/bytedance/UI-TARS/blob/main/codes/ui_tars/action_parser.py",
                  "https://github.com/xlang-ai/OSWorld/blob/main/mm_agents/uitars15_v1.py"],
              "prompt_language": LANGUAGE, "runs": runs, "crop_test": crop_run, "summary": summary}
    (REPORTS / "coordinate_calibration.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    draw_overlay(img, runs, crop_run, best)
    (REPORTS / "calibration_done.txt").write_text("ok", encoding="utf-8")


def draw_overlay(img: Image.Image, runs, crop_run, best) -> None:
    ov = img.copy()
    d = ImageDraw.Draw(ov)
    try:
        font = ImageFont.truetype("arial.ttf", 18)
    except OSError:
        font = ImageFont.load_default()

    def cross(x, y, color, size=14, width=3):
        d.line([(x - size, y), (x + size, y)], fill=color, width=width)
        d.line([(x, y - size), (x, y + size)], fill=color, width=width)

    colors = {"A_relative_1000": (40, 120, 255), "B_capture_pixels": (255, 150, 0), "C_model_input_pixels": (255, 0, 0)}
    for i, run in enumerate(runs):
        for t in run["targets"]:
            if "rect" not in t:
                continue
            l, tp, r, b = t["rect"]
            if i == 0:
                d.rectangle([l, tp, r, b], outline=(0, 220, 0), width=3)
                d.ellipse([t["center"][0] - 4, t["center"][1] - 4, t["center"][0] + 4, t["center"][1] + 4], fill=(0, 220, 0))
                d.text((l, b + 4), f"{t['region']}: {t['name'][:24]}", fill=(0, 200, 0), font=font,
                       stroke_width=2, stroke_fill=(0, 0, 0))
            for hyp, col in colors.items():
                if "hypotheses" in t:
                    x, y = t["hypotheses"][hyp]["screen"]
                    if 0 <= x < img.width and 0 <= y < img.height:
                        if i == 0:
                            cross(x, y, col)
                        else:
                            d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=col, width=3)
    for t in crop_run["targets"]:
        if "C_model_input_pixels_via_crop_to_screen" in t:
            x, y = t["C_model_input_pixels_via_crop_to_screen"]["screen"]
            d.rectangle([x - 8, y - 8, x + 8, y + 8], outline=(255, 0, 255), width=3)
    sz = [f"{r['model_input_size'][0]}x{r['model_input_size'][1]}" for r in runs]
    legend = [("green box/dot: UIA ground truth", (0, 220, 0)),
              (f"cross = input {sz[0]}, circle = input {sz[1]}", (255, 255, 255)),
              ("red: model-input-pixel mapping", colors["C_model_input_pixels"]),
              ("blue: 0-1000 relative mapping", colors["A_relative_1000"]),
              ("orange: raw = screen pixel", colors["B_capture_pixels"]),
              ("magenta square: crop test (model-pixel mapping)", (255, 0, 255)),
              (f"best hypothesis: {best}", (255, 255, 255))]
    # legend goes in a strip below the screenshot so it never hides a target
    strip = 30 * ((len(legend) + 1) // 2) + 20
    canvas = Image.new("RGB", (ov.width, ov.height + strip), (0, 0, 0))
    canvas.paste(ov, (0, 0))
    dc = ImageDraw.Draw(canvas)
    for k, (txt, col) in enumerate(legend):
        dc.text((20 + (k % 2) * ov.width // 2, ov.height + 10 + 30 * (k // 2)), txt, fill=col, font=font)
    canvas.save(REPORTS / "coordinate_calibration_overlay.png")


if __name__ == "__main__":
    main()
