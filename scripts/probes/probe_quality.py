"""Quick output-quality check for the running server. Usage: probe_quality.py <label>. Appends to probe_quality.out.txt."""
import base64
import sys
import time

import httpx

label = sys.argv[1] if len(sys.argv) > 1 else "?"
c = httpx.Client(timeout=180)
B = "http://127.0.0.1:8080/v1/chat/completions"
out = [f"===== {label} ====="]


def chat(messages, **kw):
    t0 = time.perf_counter()
    r = c.post(B, json={"messages": messages, "temperature": 0, "max_tokens": kw.pop("max_tokens", 80), **kw})
    j = r.json()
    return time.perf_counter() - t0, j["choices"][0]["message"]["content"]


for q in ["用一句话回答：1+1等于几？", "What is the capital of France? Answer in one word.",
          "把这句话翻译成英文：打开记事本"]:
    dt, a = chat([{"role": "user", "content": q}])
    out.append(f"[{dt:.2f}s] {q} -> {a!r}")

png = open(__file__.replace("probe_quality.py", "probe_vision.png"), "rb").read()
img = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}
for t in ["Output only the coordinate of one point in your response. What element matches the following task: the Windows Start button",
          "用一句话描述这张截图。"]:
    dt, a = chat([{"role": "user", "content": [img, {"type": "text", "text": t}]}])
    out.append(f"[{dt:.2f}s] VISION {t[-40:]} -> {a!r}")

schema = {"type": "object", "properties": {"thought": {"type": "string"}, "actions": {"type": "array", "items": {
    "type": "object", "properties": {"action": {"type": "string", "enum": ["launch_app", "type_text", "done"]},
                                    "app": {"type": "string"}, "text": {"type": "string"}}, "required": ["action"]}}},
          "required": ["thought", "actions"]}
dt, a = chat([{"role": "system", "content": "You control a Windows PC. Reply in JSON."},
              {"role": "user", "content": "任务：打开记事本并输入 你好。可用应用：notepad, msedge, code。"}],
             max_tokens=200, response_format={"type": "json_object", "schema": schema})
out.append(f"[{dt:.2f}s] JSON -> {a!r}")
with open(__file__.replace(".py", ".out.txt"), "a", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
