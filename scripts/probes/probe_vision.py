"""Probe: screenshot -> UI-TARS grounding; and JSON-schema constrained output. Writes probe_vision.out.txt."""
import base64
import ctypes
import io
import json
import math
import time

import httpx
import mss
from PIL import Image

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
BASE = "http://127.0.0.1:8080/v1"
OUT = []


def log(*a):
    OUT.append(" ".join(str(x) for x in a))


def smart_size(w, h, factor=28, max_tokens=1600, min_tokens=1024):
    scale = math.sqrt(max_tokens * factor * factor / (w * h))
    nw = max(factor, int(w * scale // factor) * factor)
    nh = max(factor, int(h * scale // factor) * factor)
    return nw, nh


with mss.mss() as sct:
    mon = sct.monitors[1]
    log("monitors:", sct.monitors)
    t0 = time.perf_counter()
    shot = sct.grab(mon)
    log(f"grab {time.perf_counter()-t0:.3f}s size={shot.size}")
img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
nw, nh = smart_size(*img.size)
small = img.resize((nw, nh), Image.BILINEAR)
buf = io.BytesIO()
small.save(buf, format="PNG")
b64 = base64.b64encode(buf.getvalue()).decode()
small.save(__file__.replace(".py", ".png"))
log("resized to", nw, nh, "tokens", (nw // 28) * (nh // 28))

client = httpx.Client(timeout=120)
for target in ["the Windows Start button", "任务栏上的搜索框或搜索按钮"]:
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        {"type": "text", "text": "Output only the coordinate of one point in your response. "
                                 f"What element matches the following task: {target}"}]}]
    t0 = time.perf_counter()
    r = client.post(BASE + "/chat/completions", json={"messages": msgs, "max_tokens": 64, "temperature": 0})
    j = r.json()
    log(f"ground '{target}' {time.perf_counter()-t0:.2f}s ->", repr(j["choices"][0]["message"]["content"]), j.get("timings"))

schema = {"type": "object", "properties": {
    "thought": {"type": "string"},
    "actions": {"type": "array", "items": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["launch_app", "type_text", "done"]},
        "app": {"type": "string"}, "text": {"type": "string"}}, "required": ["action"]}}},
    "required": ["thought", "actions"]}
for rf in [{"type": "json_schema", "json_schema": {"name": "decision", "schema": schema}},
           {"type": "json_object", "schema": schema}]:
    t0 = time.perf_counter()
    r = client.post(BASE + "/chat/completions", json={
        "messages": [{"role": "system", "content": "You control a Windows PC. Reply in JSON."},
                     {"role": "user", "content": "任务：打开记事本并输入 你好。可用应用：notepad, msedge, code。"}],
        "max_tokens": 256, "temperature": 0, "response_format": rf})
    log(f"json {rf['type']} {r.status_code} {time.perf_counter()-t0:.2f}s ->", r.text[:600])

with open(__file__.replace(".py", ".out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(OUT) + "\n")
