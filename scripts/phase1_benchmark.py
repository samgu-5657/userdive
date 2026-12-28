"""Phase 1 benchmark: latency / throughput / VRAM of the running local server via model_client.

Read-only for the desktop (uses the existing reports/calibration_screenshot.png). Small number of
requests. Writes reports/phase1_model_client.json.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import statistics
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from model_client import LocalModelClient, ModelClientConfig, encode_image, user_message  # noqa: E402

SHOT = ROOT / "reports" / "calibration_screenshot.png"
OUT = ROOT / "reports" / "phase1_model_client.json"


# ---------------------------------------------------------------- VRAM via PDH (English counter names)
class _FMT(ctypes.Structure):
    _fields_ = [("CStatus", wt.DWORD), ("largeValue", ctypes.c_longlong)]


class _ITEM(ctypes.Structure):
    _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", _FMT)]


def _pdh_array(path: str) -> dict[str, int]:
    pdh = ctypes.windll.pdh
    q, c = ctypes.c_void_p(), ctypes.c_void_p()
    if pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) != 0:
        return {}
    try:
        if pdh.PdhAddEnglishCounterW(q, ctypes.c_wchar_p(path), 0, ctypes.byref(c)) != 0:
            return {}
        pdh.PdhCollectQueryData(q)
        size, count = wt.DWORD(0), wt.DWORD(0)
        pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(size), ctypes.byref(count), None)
        if size.value == 0:
            return {}
        buf = (ctypes.c_byte * size.value)()
        if pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(size), ctypes.byref(count), buf) != 0:
            return {}
        items = ctypes.cast(buf, ctypes.POINTER(_ITEM))
        return {items[i].szName: items[i].FmtValue.largeValue for i in range(count.value)}
    finally:
        pdh.PdhCloseQuery(q)


def llama_pids() -> list[int]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, errors="replace").stdout
    pids = []
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[1].isdigit():
            pids.append(int(parts[1]))
    return pids


def vram_snapshot() -> dict:
    pids = llama_pids()
    proc = _pdh_array(r"\GPU Process Memory(*)\Dedicated Usage")
    adapter = _pdh_array(r"\GPU Adapter Memory(*)\Dedicated Usage")
    per_pid = {p: sum(v for k, v in proc.items() if k.startswith(f"pid_{p}_")) for p in pids}
    return {"llama_server_pids": pids,
            "llama_server_dedicated_MiB": {str(p): round(v / 2**20, 1) for p, v in per_pid.items()},
            "adapter_dedicated_MiB": {k: round(v / 2**20, 1) for k, v in adapter.items() if v > 0},
            "source": "PDH \\GPU Process Memory(*)\\Dedicated Usage (WDDM, vendor-neutral)"}


# ---------------------------------------------------------------- helpers
def summary(r) -> dict:
    return {"latency_s": round(r.latency_s, 3), "first_token_s": r.first_token_s and round(r.first_token_s, 3),
            "headers_s": r.headers_s and round(r.headers_s, 3), "tokens_per_second": r.tokens_per_second,
            "completion_tokens": r.completion_tokens, "finish_reason": r.finish_reason,
            "usage": asdict(r.usage) if r.usage else None, "timings": asdict(r.timings) if r.timings else None,
            "images": r.images, "content": r.content[:300]}


def main() -> None:
    cl = LocalModelClient(ModelClientConfig.load())
    report: dict = {"generated": time.strftime("%Y-%m-%d %H:%M:%S")}
    h = cl.ensure_online()
    report["server"] = {"model_id": h.model_id, "model_path": h.model_path, "vision": h.vision, "n_ctx": h.n_ctx,
                        "build": h.build_info, "endpoint_latency_ms": {k: v.latency_ms for k, v in h.checks.items()}}
    report["vram_before"] = vram_snapshot()

    text_q = [user_message("用三句话介绍一下长城。")]
    report["text_nonstream"] = [summary(cl.chat(text_q, max_tokens=160)) for _ in range(3)]
    report["text_stream"] = [summary(cl.stream_chat(text_q, max_tokens=160).result()) for _ in range(2)]
    report["vram_after_text"] = vram_snapshot()

    q1 = "Describe this screenshot in one sentence."
    q2 = "What is written on the purple button at the bottom of this screenshot? Answer briefly."
    png = encode_image(SHOT)                                  # 1708x952, ~2074 image tokens
    jpg_small = encode_image(SHOT, fmt="jpeg", max_tokens=1100)
    report["images"] = {"png": png.describe(), "jpeg_small": jpg_small.describe()}
    report["vision"] = {
        "png_first": summary(cl.chat([user_message(q1, [png])], max_tokens=80)),
        "png_same_image_new_question": summary(cl.chat([user_message(q2, [png])], max_tokens=40)),
        "png_stream_same_image": summary(cl.stream_chat([user_message(q1, [png])], max_tokens=80).result()),
        "jpeg_small_first": summary(cl.chat([user_message(q1, [jpg_small])], max_tokens=80)),
        "jpeg_small_stream_new_question": summary(cl.stream_chat([user_message(q2, [jpg_small])], max_tokens=40).result()),
    }
    report["vram_after_vision"] = vram_snapshot()

    tn = report["text_nonstream"]
    ts = report["text_stream"]
    report["summary"] = {
        "text_tokens_per_second_median": statistics.median(x["tokens_per_second"] for x in tn + ts if x["tokens_per_second"]),
        "text_nonstream_latency_s": [x["latency_s"] for x in tn],
        "text_stream_first_token_s": [x["first_token_s"] for x in ts],
        "text_stream_headers_s": [x["headers_s"] for x in ts],
        "vision_latency_s": {k: v["latency_s"] for k, v in report["vision"].items()},
        "vision_prompt_eval": {k: (v["timings"] or {}).get("prompt_n") for k, v in report["vision"].items()},
        "vision_cache_n": {k: (v["timings"] or {}).get("cache_n") for k, v in report["vision"].items()},
        "vision_stream_first_token_s": {k: v["first_token_s"] for k, v in report["vision"].items() if v["first_token_s"]},
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    cl.close()


if __name__ == "__main__":
    main()
