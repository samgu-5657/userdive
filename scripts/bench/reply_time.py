"""From the last spoken sound to a finished plan: how long does the user wait? Recorded test speech, nothing is carried out.

    .venv\\Scripts\\python.exe scripts\\bench\\reply_time.py DIR_WITH_WAV [--old] [--count 6]

Needs the local model server and the speech models. The sound is fed at the speed of real speech; no microphone, no
loudspeaker. --old: thinks aloud and starts only after the sentence has ended.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from agent import Agent, Interpreter, TaskResult  # noqa: E402
from executor.safety import SafetyState  # noqa: E402
from model_client import LocalModelClient  # noqa: E402
from speech import conversation  # noqa: E402
from speech.conversation import Conversation  # noqa: E402
from speech.ears import Ears  # noqa: E402

RATE, CHUNK = 16000, 1600


def sound(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if w.getnchannels() > 1:
            x = x.reshape(-1, w.getnchannels()).mean(axis=1)
        if w.getframerate() != RATE:
            x = np.interp(np.arange(0, len(x), w.getframerate() / RATE), np.arange(len(x)), x).astype(np.float32)
    loud = np.nonzero(np.abs(x) > 0.01)[0]
    return x[loud[0]:loud[-1] + 1]            # so that its end is the end of speaking


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--old", action="store_true")
    ap.add_argument("--no-ahead", action="store_true", help="answer quickly, but start only after the sentence has ended")
    ap.add_argument("--ahead-s", type=float, help="silence before understanding starts; default: as built in")
    ap.add_argument("--count", type=int, default=6)
    ap.add_argument("--models", type=Path, default=Path.home() / "Desktop" / "rocm" / "speech")
    a = ap.parse_args()
    if a.ahead_s:
        conversation.AHEAD_S = a.ahead_s
    client = LocalModelClient()
    brain = Agent(None, Interpreter(client, spoken=True, quick=not a.old), SimpleNamespace())
    ready, got = threading.Event(), {}

    def run(text):
        p = brain.understand(text)
        got.update(at=time.perf_counter(), text=text, plan=p.message or [s.describe() for s in getattr(p, "steps", ())])
        ready.set()
        return TaskResult("done", "")
    guesses = []

    def think_ahead(text):
        guesses.append(text)
        brain.think_ahead(text)
    agent = SimpleNamespace(run=run, think_ahead=lambda text: None if a.old or a.no_ahead else think_ahead(text))
    safety = SimpleNamespace(state=SafetyState.RUNNING, reason=None)
    source = SimpleNamespace(start=lambda f: setattr(source, "take", f), stop=lambda: None, take=None)
    waits = []
    with tempfile.TemporaryDirectory() as tmp:
        c = Conversation(agent, SimpleNamespace(safety=safety), Ears(a.models, Path(tmp) / "words.txt"), source, RATE)
        c.toggle()
        files = sorted(a.folder.glob("cmd-*.wav"))
        for f in files[::max(1, len(files) // a.count)][:a.count]:
            ready.clear()
            x = sound(f)
            silence = np.zeros(6 * RATE, np.float32)
            t0, end = time.perf_counter(), None
            for i in range(0, len(x) + len(silence), CHUNK):
                source.take(np.concatenate((x, silence))[i:i + CHUNK].reshape(-1, 1))
                if i >= len(x) and end is None:
                    end = t0 + len(x) / RATE
                if end and ready.is_set():
                    break
                time.sleep(max(0.0, t0 + (i + CHUNK) / RATE - time.perf_counter()))
            if ready.wait(8):
                waits.append(got["at"] - end)
                print(f"{waits[-1]:.2f} s  {got['text']} -> {got['plan']}", flush=True)
            else:
                print("no plan for", f.name, flush=True)
        c.close()
    if waits:
        print(f"{'old' if a.old else 'no ahead' if a.no_ahead else 'new'}: median {statistics.median(waits):.2f} s, worst {max(waits):.2f} s, {len(waits)} sentences, {len(guesses)} early starts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
