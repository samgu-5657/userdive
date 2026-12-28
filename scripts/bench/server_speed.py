"""Time how long the local model needs for a NEW picture under different server settings. Uses stored scenes only.

    .venv\\Scripts\\python.exe scripts\\bench\\server_speed.py --server DIR --model M.gguf --mmproj P.gguf \\
        --config "" --config "-lm none" --config "-c 4096"

Starts one llama-server per --config, one after the other, and stops exactly the one it started.
"""
from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw  # noqa: E402

from model_client import LocalModelClient, encode_image, user_message  # noqa: E402

GPU = ("$d=(Get-Counter '\\GPU Adapter Memory(*)\\Dedicated Usage').CounterSamples|Measure-Object CookedValue -Maximum;"
       "$s=(Get-Counter '\\GPU Adapter Memory(*)\\Shared Usage').CounterSamples|Measure-Object CookedValue -Maximum;"
       "'{0:N1} {1:N1}' -f ($d.Maximum/1GB),($s.Maximum/1GB)")


def gpu() -> list[float]:
    out = subprocess.run(["powershell", "-NoProfile", "-Command", GPU], capture_output=True, text=True).stdout
    return [float(v) for v in out.split()]


def healthy() -> bool:
    try:
        return urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=2).status == 200
    except OSError:
        return False


def measure(a, config: str) -> dict:
    exe = str(Path(a.server) / "llama-server.exe")
    base = ["-m", a.model, "--mmproj", a.mmproj, "-ngl", "999", "-fa", "on", "-c", "8192", "-np", "1", "--port", "8080",
            "--reasoning", "off", "--image-max-tokens", "4096", "--fit", "off"]
    before = gpu()
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as log:
        t0 = time.monotonic()
        p = subprocess.Popen([exe, *base, *shlex.split(config)], cwd=a.server, stdout=log, stderr=subprocess.STDOUT)
        try:
            while not healthy():
                if p.poll() is not None or time.monotonic() - t0 > 150:
                    log.seek(0)
                    return {"config": config, "error": log.read()[-400:]}
                time.sleep(0.5)
            load = time.monotonic() - t0
            client, times, prompts = LocalModelClient(), [], []
            for i in range(a.pictures):
                im = Image.open(ROOT / "logs" / "bench" / "explorer.png").convert("RGB")
                ImageDraw.Draw(im).rectangle((5, 5, 60, 60), fill=(40 * i + 20, 200 - 30 * i, 90))      # never seen before
                t = time.monotonic()
                client.chat([user_message("What is this?", [encode_image(im, max_tokens=a.max_tokens)])], max_tokens=1)
                times.append(round(time.monotonic() - t, 1))
            client.chat([user_message("Count from 1 to 60 in words.")], max_tokens=120)
            after = gpu()
            log.seek(0)
            text = log.read()
            prompts = [float(m) / 1000 for m in re.findall(r"prompt eval time = +([\d.]+) ms / +\d{3,} tokens", text)]
            speed = re.findall(r" eval time = .*?([\d.]+) tokens per second", text)
        finally:
            p.terminate()
            p.wait(30)
    return {"config": config, "load_s": round(load, 1), "new_picture_s": times, "server_s": [round(v, 1) for v in prompts], "answer_tokens_per_s": float(speed[-1]) if speed else None,
            "vram_gb_before": before[0], "vram_gb": after[0], "spilled_gb": round(after[1] - before[1], 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("server", "model", "mmproj"):
        ap.add_argument(f"--{n}", required=True)
    ap.add_argument("--config", action="append", required=True)
    ap.add_argument("--pictures", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=2116)
    a = ap.parse_args()
    if healthy():
        print("a model server is already running on port 8080: stop it first")
        return 1
    rows = []
    for c in a.config:
        rows.append(measure(a, c))
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
        time.sleep(3)
    path = ROOT / "reports" / "runs" / f"m2_server_speed_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"model": Path(a.model).name, "max_tokens": a.max_tokens, "rows": rows}, indent=1), encoding="utf-8")
    print(path.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
