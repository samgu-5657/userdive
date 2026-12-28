"""Grounding accuracy probe vs UIA ground truth. Writes probe_ground.out.txt."""
import base64
import ctypes
import io
import math
import re
import time

import comtypes.client as cc
import httpx
import mss
from PIL import Image

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
out = []
UIA = cc.GetModule("UIAutomationCore.dll")
uia = cc.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
hwnd = ctypes.windll.user32.GetForegroundWindow()
root = uia.ElementFromHandle(hwnd)
truth = {}
cr = uia.CreateCacheRequest()
for pid in (30005, 30003, 30001):
    cr.AddProperty(pid)
arr = root.FindAllBuildCache(4, uia.CreatePropertyCondition(30003, 50000), cr)
for i in range(arr.Length):
    e = arr.GetElement(i)
    if e.CachedName in ("Minimize", "Close"):
        r = e.CachedBoundingRectangle
        truth[e.CachedName] = (r.left, r.top, r.right, r.bottom)
out.append(f"fg={root.CurrentName!r} truth={truth}")

with mss.MSS() as s:
    shot = s.grab(s.monitors[1])
img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
W, H = img.size
c = httpx.Client(timeout=180)


def to_b64(im):
    b = io.BytesIO()
    im.save(b, format="PNG")
    return base64.b64encode(b.getvalue()).decode()


for max_tokens in (1600, 2100):
    f = 28
    sc = math.sqrt(max_tokens * f * f / (W * H))
    nw, nh = int(W * sc // f) * f, int(H * sc // f) * f
    b64 = to_b64(img.resize((nw, nh), Image.LANCZOS))
    for name, desc in (("Minimize", "the Minimize button in the top-right corner of the window"),
                       ("Close", "the Close (X) button in the top-right corner of the window"),
                       ("File", "the 'File' menu at the top-left")):
        msgs = [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
            {"type": "text", "text": "Output only the coordinate of one point in your response. "
                                     f"What element matches the following task: {desc}"}]}]
        t0 = time.perf_counter()
        a = c.post("http://127.0.0.1:8080/v1/chat/completions",
                   json={"messages": msgs, "temperature": 0, "max_tokens": 40}).json()["choices"][0]["message"]["content"]
        dt = time.perf_counter() - t0
        m = re.findall(r"-?\d+(?:\.\d+)?", a)
        res = f"[{max_tokens}tok {nw}x{nh} {dt:.2f}s] {name}: {a!r}"
        if len(m) >= 2:
            x, y = float(m[0]), float(m[1])
            px = (x * W / nw, y * H / nh)
            rel = (x * W / 1000, y * H / 1000)
            res += f" as-image-px->screen=({px[0]:.0f},{px[1]:.0f}) as-1000->screen=({rel[0]:.0f},{rel[1]:.0f})"
            if name in truth:
                l, t, r, b = truth[name]
                res += f" truth-center=({(l+r)//2},{(t+b)//2})"
        out.append(res)
open(__file__.replace(".py", ".out.txt"), "w", encoding="utf-8").write("\n".join(out) + "\n")
