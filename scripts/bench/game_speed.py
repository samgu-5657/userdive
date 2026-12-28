"""Speed and basic aiming skill of a GameScaling model, in a simulation. Touches no window, mouse or keyboard.

    .venv\\Scripts\\python.exe scripts\\bench\\game_speed.py --rounds 6

A tiny first-person view is drawn in memory: a fixed crosshair and one red target. The model answers with the
next 200 ms of input; its mouse movement turns the view. Needs a GameScaling GGUF on the local model server.
Real-time play needs a median latency well below 200 ms per decision.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw  # noqa: E402

from model_client import LocalModelClient, encode_image  # noqa: E402

HISTORY = 5
NOOP = "<|action_start|>0 0 0 ; ; ; ; ; ; <|action_end|>"
SYSTEM = """You are a gaming expert, and you are currently playing Aim Trainer. Each answer controls the next 200 ms \
as six steps of 33 ms.

**Game Rules**
A red target is somewhere in view. Turn the camera until the white crosshair in the screen centre is on the red \
target, then shoot it.

**Common Keys in Aim Trainer**
- LB -> shoot
- Mouse X Y -> aim / rotate the camera (X>0 right, Y>0 down)

**Output Format**
<think></think><|action_start|>X Y Z ; k1 k2 k3 ; k4 k5 ; k6 ; k7 ; k8 ; k9 k10<|action_end|>"""


def frame(tx: float, ty: float, size) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, (92, 128, 160))
    d = ImageDraw.Draw(img)
    d.rectangle((0, h * 0.6, w, h), fill=(80, 95, 70))
    r = h * 0.05
    d.ellipse((tx - r, ty - r, tx + r, ty + r), fill=(215, 30, 30), outline=(255, 255, 255), width=2)
    for a, b in (((w / 2 - 10, h / 2), (w / 2 + 10, h / 2)), ((w / 2, h / 2 - 10), (w / 2, h / 2 + 10))):
        d.line((a, b), fill=(255, 255, 255), width=2)
    return img


def parse(text: str):
    body = text.split("</think>")[-1].replace("<|action_start|>", "").split("<|action_end|>")[0]
    m = re.match(r"\s*(-?\d+)\s+(-?\d+)\s+(-?\d+)\s*;(.*)", body, re.S)
    if not m:
        return None
    x, y = (max(-1000, min(1000, int(v))) for v in m.group(1, 2))
    return x, y, [g.split() for g in m.group(4).split(";")][:6]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--steps", type=int, default=12)
    ap.add_argument("--width", type=int, default=854)
    ap.add_argument("--history", type=int, default=HISTORY)
    ap.add_argument("--temperature", type=float, default=1.0, help="1.0 is what the authors use")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    size = (a.width, round(a.width * 9 / 16))
    rng, client = random.Random(a.seed), LocalModelClient()
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support")
        return 1
    ms, tokens, bad, on_target, first, shots, hits, prompt = [], [], 0, 0, [], 0, 0, []
    for n in range(a.rounds):
        tx, ty = rng.uniform(0.1, 0.9) * size[0], rng.uniform(0.15, 0.85) * size[1]
        past, reached = [], False
        for step in range(a.steps):
            img = encode_image(frame(tx, ty, size), fmt="jpeg", resize=False)
            turn = {"role": "user", "content": [{"type": "text", "text": "current game screen"}, img.content_part()]}
            msgs = [{"role": "system", "content": SYSTEM}]
            for u, act in past[-a.history:] if a.history else []:
                msgs += [u, {"role": "assistant", "content": act}]
            msgs += [turn, {"role": "assistant", "content": "<think>\n\n</think>"}]
            t0 = time.perf_counter()
            r = client.chat(msgs, temperature=a.temperature, seed=a.seed, max_tokens=80, stop="<|action_end|>")
            ms.append((time.perf_counter() - t0) * 1000)
            tokens.append(r.completion_tokens or 0)
            prompt.append(r.usage.prompt_tokens if r.usage else 0)
            act = parse(r.content)
            if n == 0 and step == 0:
                print("first answer:", repr(r.content[:160]))
            past.append((turn, r.content.split("</think>")[-1].strip() + "<|action_end|>" if act else NOOP))
            if act is None:
                bad += 1
                continue
            dx, dy = tx - size[0] / 2, ty - size[1] / 2
            if step == 0:                                   # does the first movement go towards the target?
                first.append(act[0] * dx + act[1] * dy > 0)
            tx -= act[0] / 1000 * size[0]
            ty -= act[1] / 1000 * size[1]
            near = abs(tx - size[0] / 2) < size[1] * 0.05 and abs(ty - size[1] / 2) < size[1] * 0.05
            if any("LB" in g for g in act[2]):
                shots += 1
                hits += near
            reached = reached or near
        on_target += reached
    warm = sorted(ms[3:])
    out = {"run_id": time.strftime("%Y%m%d_%H%M%S"), "model": Path(health.model_id or "?").name, "frame": list(size), "history": a.history,
           "temperature": a.temperature,
           "decisions": len(ms), "median_ms": round(statistics.median(warm)), "p95_ms": round(warm[int(.95 * (len(warm) - 1))]),
           "decisions_per_s": round(1000 / statistics.median(warm), 1), "answer_tokens": statistics.median(tokens),
           "prompt_tokens": statistics.median(prompt), "unreadable": bad,
           "first_move_towards_target": f"{sum(first)}/{len(first)}", "target_reached": f"{on_target}/{a.rounds}",
           "shots": shots, "shots_on_target": hits}
    with (ROOT / "reports" / "runs" / f"g_game_speed_{out['run_id']}.json").open("x", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
