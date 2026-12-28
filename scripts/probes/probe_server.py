"""One-off probe of the local llama.cpp server (stdlib only). Writes results to probe_server.out.txt."""
import json
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
OUT = []


def log(*a):
    OUT.append(" ".join(str(x) for x in a))


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return r.status, r.read().decode("utf-8")


def post(path, body, stream=False):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    return urllib.request.urlopen(req, timeout=120)


try:
    for p in ("/health", "/v1/models"):
        s, b = get(p)
        log(f"GET {p} -> {s}: {b[:800]}")
    s, b = get("/props")
    props = json.loads(b)
    log("GET /props modalities:", props.get("modalities"), "n_ctx:",
        props.get("default_generation_settings", {}).get("n_ctx"))

    body = {"messages": [{"role": "user", "content": "用一句话回答：1+1等于几？"}],
            "max_tokens": 64, "temperature": 0}
    t0 = time.perf_counter()
    with post("/v1/chat/completions", body) as r:
        j = json.loads(r.read().decode("utf-8"))
    log(f"non-stream {time.perf_counter()-t0:.2f}s:", j["choices"][0]["message"]["content"][:300])
    log("usage/timings:", j.get("usage"), j.get("timings"))

    body["stream"] = True
    t0 = time.perf_counter()
    first = None
    chunks = []
    with post("/v1/chat/completions", body) as r:
        for raw in r:
            line = raw.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            delta = json.loads(data)["choices"][0].get("delta", {}).get("content") or ""
            if delta and first is None:
                first = time.perf_counter() - t0
            chunks.append(delta)
    log(f"stream: {len(chunks)} chunks, first token {first:.3f}s, total {time.perf_counter()-t0:.2f}s:",
        "".join(chunks)[:300])
except Exception as e:  # noqa: BLE001
    log("ERROR:", type(e).__name__, e)

with open(__file__.replace(".py", ".out.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(OUT) + "\n")
