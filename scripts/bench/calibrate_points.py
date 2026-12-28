"""Measure where a model's points land: one picture with numbered dots at known places, no screen, no windows.

    .venv\\Scripts\\python.exe scripts\\bench\\calibrate_points.py [--size 2560x1440] [--max-tokens 2116]

Independent of the benchmark targets, so a correction derived from it can be tested on them honestly.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from locator import VisionGrounder, VisionOptions  # noqa: E402
from model_client import LocalModelClient  # noqa: E402
from screen.capture import Capture  # noqa: E402
from screen.coordinate_mapper import Region  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="2560x1440")
    ap.add_argument("--max-tokens", type=int, default=2116)
    ap.add_argument("--rows", type=int, default=24)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    w, h = map(int, a.size.split("x"))
    client = LocalModelClient()
    g = VisionGrounder(client, VisionOptions(max_tokens=a.max_tokens, style="point", effort="low", answer_tokens=500))
    # One picture for all questions: a new picture is slow, a repeated one is reused by the server.
    # Random places: from an even grid the model works out the answer instead of looking.
    rnd = random.Random(a.seed)
    dots = [(rnd.randint(40, w - 40), rnd.randint(i * h // a.rows + 19, (i + 1) * h // a.rows + 18)) for i in range(a.rows)]
    dots = [(x, min(y, h - 20)) for x, y in dots]
    numbers = rnd.sample(range(10, 100), a.rows)
    im = Image.new("RGB", (w, h), (238, 240, 243))
    font = ImageFont.load_default(20)
    for i, (x, y) in zip(numbers, dots):
        ImageDraw.Draw(im).ellipse((x - 18, y - 18, x + 18, y + 18), fill=(190, 30, 30))
        ImageDraw.Draw(im).text((x, y), str(i), fill="white", font=font, anchor="mm")
    cap = Capture(im, Region(0, 0, w, h), 0.0)
    rows = []
    for i, (x, y) in zip(numbers, dots):
        r = g.ground(cap, f"里面写着数字 {i} 的红色圆点")
        if r.point:
            rows.append({"x": x, "y": y, "px": r.point[0], "py": r.point[1]})
            print(f"y {y:5d}  dy {y - r.point[1]:4d}    x {x:5d}  dx {x - r.point[0]:4d}", flush=True)
        else:
            print(f"y {y:5d}  {r.reason}", flush=True)
    out = {"model": Path(client.health().model_id or "?").name, "size": [w, h], "max_tokens": a.max_tokens, "rows": rows}
    path = ROOT / "reports" / "runs" / f"m2_point_calibration_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
