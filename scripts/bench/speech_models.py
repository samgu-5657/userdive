"""Compare local speech models on wav files with known text. CPU only; no microphone, no sound is played.

    .venv\\Scripts\\python.exe scripts\\bench\\speech_models.py --models DIR --wavs DIR --engine rumble|xasr|stop

--wavs needs items.json: [{"id", "text", "stop": optional}, ...] and one 16 kHz mono 16-bit <id>.wav each. Ids starting with "stop-"
or marked "stop" should trigger the stop words, all others should not. Synthetic voices are clean: treat results as an upper bound.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import wave
from pathlib import Path

import numpy as np
import sherpa_onnx

ROOT = Path(__file__).resolve().parents[2]
RATE = 16000
# initial, final with tone (the model's own units) @ what is reported. "停" alone would also fire on "停车".
STOP_WORDS = """t íng zh ǐ @停止
t íng x ià @停下
t íng t íng @停停
t íng y ī x ià @停一下
t íng y í x ià @停一下
z àn t íng @暂停
b ié d òng @别动
zh ù sh ǒu @住手
"""


def load(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (RATE, 1, 2), path.name
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def plain(text: str) -> str:
    return re.sub(r"[^\w]+", "", text).lower()


def distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def folder(models: Path, part: str) -> Path:
    return next(p for p in models.iterdir() if p.is_dir() and part in p.name)


def rumble(models: Path, threads: int, hotwords: str):
    d = folder(models, "rumble")
    r = sherpa_onnx.OfflineRecognizer.from_qwen3_asr(
        str(d / "conv_frontend.onnx"), str(d / "encoder.int8.onnx"), str(d / "decoder.int8.onnx"), str(d / "tokenizer"),
        num_threads=threads, hotwords=hotwords)

    def run(audio):
        s = r.create_stream()
        s.set_option("language", "Chinese")                           # otherwise short clips may become Vietnamese
        s.accept_waveform(RATE, audio)
        r.decode_stream(s)
        return s.result.text
    return run


def xasr(models: Path, threads: int, hotwords: str):
    d = folder(models, "x-asr")
    r = sherpa_onnx.OnlineRecognizer.from_transducer(
        str(d / "tokens.txt"), str(d / "encoder.int8.onnx"), str(d / "decoder.onnx"), str(d / "joiner.int8.onnx"),
        num_threads=threads)

    def run(audio):
        s = r.create_stream()
        s.accept_waveform(RATE, np.concatenate([audio, np.zeros(RATE, np.float32)]))
        s.input_finished()
        while r.is_ready(s):
            r.decode_stream(s)
        return r.get_result(s)
    return run


def commands(a, items) -> dict:
    t = time.perf_counter()
    run = {"rumble": rumble, "xasr": xasr}[a.engine](a.models, a.threads, a.hotwords)
    load_s = time.perf_counter() - t
    run(np.zeros(RATE, np.float32))                                   # warm up
    rows = []
    for it in items:
        audio = load(a.wavs / f"{it['id']}.wav")
        t = time.perf_counter()
        text = run(audio)
        s = time.perf_counter() - t
        want, got = plain(it["text"]), plain(text)
        rows.append({"id": it["id"], "want": it["text"], "got": text, "errors": distance(want, got), "chars": len(want),
                     "seconds": round(s, 3), "audio_s": round(len(audio) / RATE, 2)})
        if want != got:
            print(f"{it['id']}: {it['text']}  ->  {text}", flush=True)
    return {"exact": sum(r["errors"] == 0 for r in rows), "n": len(rows), "load_s": round(load_s, 1),
            "cer": round(sum(r["errors"] for r in rows) / sum(r["chars"] for r in rows), 4),
            "median_s": round(statistics.median(r["seconds"] for r in rows), 3), "max_s": max(r["seconds"] for r in rows),
            "real_time_factor": round(sum(r["seconds"] for r in rows) / sum(r["audio_s"] for r in rows), 3), "rows": rows}


def stop_words(a, items) -> dict:
    d = folder(a.models, "kws")
    words = a.wavs / "stop_words.txt"
    words.write_text(STOP_WORDS, encoding="utf-8")
    n = f"epoch-13-avg-2-chunk-{a.chunk}-left-64"
    k = sherpa_onnx.KeywordSpotter(str(d / "tokens.txt"), str(d / f"encoder-{n}.int8.onnx"), str(d / f"decoder-{n}.onnx"),
                                   str(d / f"joiner-{n}.int8.onnx"), str(words), num_threads=1,
                                   keywords_score=a.score, keywords_threshold=a.threshold)
    rows, busy, total, step = [], 0.0, 0.0, RATE // 20
    for it in items:
        audio = load(a.wavs / f"{it['id']}.wav")
        loud = np.flatnonzero(np.abs(audio) > 0.01)
        end = loud[-1] / RATE if len(loud) else 0.0           # when the speaker is done
        audio = np.concatenate([np.zeros(RATE // 2, np.float32), audio, np.zeros(RATE, np.float32)])
        s, hit = k.create_stream(), None
        for i in range(0, len(audio), step):                         # 50 ms at a time, as a microphone would
            t = time.perf_counter()
            s.accept_waveform(RATE, audio[i:i + step])
            while k.is_ready(s):
                k.decode_stream(s)
                word = k.get_result(s)
                if word and hit is None:
                    hit = (word, float((i + step) / RATE - 0.5 - end))
                if word:
                    k.reset_stream(s)
            busy += time.perf_counter() - t
        total += len(audio) / RATE
        should = it["id"].startswith("stop-") or it.get("stop", False)
        rows.append({"id": it["id"], "text": it["text"], "should": should, "heard": hit and hit[0],
                     "after_speech_s": hit and round(hit[1], 2)})
        if should != bool(hit):
            print("MISSED" if should else "FALSE ALARM", it["id"], it["text"], hit or "", flush=True)
    right = [r["after_speech_s"] for r in rows if r["should"] and r["heard"]]
    return {"stops_heard": len(right), "stops": sum(r["should"] for r in rows),
            "false_alarms": sum(bool(r["heard"]) and not r["should"] for r in rows), "others": sum(not r["should"] for r in rows),
            "after_speech_median_s": statistics.median(right) if right else None, "after_speech_max_s": max(right, default=None),
            "real_time_factor": round(busy / total, 4), "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--wavs", type=Path, required=True)
    ap.add_argument("--engine", choices=("rumble", "xasr", "stop"), required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--hotwords", default="")
    ap.add_argument("--chunk", type=int, choices=(8, 16), default=8)
    ap.add_argument("--score", type=float, default=1.0)
    ap.add_argument("--threshold", type=float, default=0.25)
    ap.add_argument("--no-report", action="store_true")
    a = ap.parse_args()
    items = json.loads((a.wavs / "items.json").read_text(encoding="utf-8"))
    if a.engine != "stop":
        items = [i for i in items if i["id"].startswith("cmd-")]
    out = (stop_words if a.engine == "stop" else commands)(a, items)
    options = {k: v for k, v in vars(a).items() if k not in ("models", "wavs", "no_report")}
    print({k: v for k, v in out.items() if k != "rows"})
    if not a.no_report:
        path = ROOT / "reports" / "runs" / f"m4_speech_{a.engine}_{time.strftime('%Y%m%d_%H%M%S')}.json"
        path.write_text(json.dumps({"voice": "synthetic (Microsoft Huihui)", "options": options, **out}, ensure_ascii=False,
                                   indent=1), encoding="utf-8")
        print(path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
