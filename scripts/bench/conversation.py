"""A whole conversation through the real speech models at real speed, from wav files: no microphone, no sound, no
desktop. The agent is a stand-in whose tasks take --task-s seconds unless they are stopped.

    .venv\\Scripts\\python.exe scripts\\bench\\conversation.py --models DIR --wavs DIR [--noise-db 15]
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts" / "bench")]

from agent import TaskResult  # noqa: E402
from executor.safety import SafetyState  # noqa: E402
from speech.conversation import Conversation  # noqa: E402
from speech.ears import RATE, Ears  # noqa: E402
from speech_models import load  # noqa: E402

# file, seconds of silence before it. The "stop" files fall into the middle of the task before them.
SCRIPT = [("cmd-001", 1.0), ("cmd-029", 6.0), ("stop-00-r0", 2.0), ("cmd-045", 2.0), ("stop-02-r0", 2.2), ("cmd-053", 2.0),
          ("stop-05-r3", 2.0), ("cmd-037", 2.0)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--wavs", type=Path, required=True)
    ap.add_argument("--noise-db", type=float, help="add white noise this many dB below the voice")
    ap.add_argument("--task-s", type=float, default=4.0)
    a = ap.parse_args()
    parts, marks, at = [], [], 0.0
    for name, silence in SCRIPT:
        voice = load(a.wavs / f"{name}.wav")
        loud = np.flatnonzero(np.abs(voice) > 0.01)
        parts += [np.zeros(int(silence * RATE), np.float32), voice]
        marks.append((name, at + silence + loud[-1] / RATE))
        at += silence + len(voice) / RATE
    sound = np.concatenate([*parts, np.zeros(int((a.task_s + 2.5) * RATE), np.float32)])
    if a.noise_db is not None:
        level = np.sqrt(np.mean(np.concatenate(parts[1::2]) ** 2)) * 10 ** (-a.noise_db / 20)
        sound = sound + np.random.default_rng(1).normal(0, level, len(sound)).astype(np.float32)

    safety = SimpleNamespace(state=SafetyState.RUNNING, reason=None)

    def halt(state):
        def f(reason=None):
            safety.state, safety.reason = state, reason
        return f
    safety.pause, safety.resume, safety.reset = halt(SafetyState.PAUSED), halt(SafetyState.RUNNING), halt(SafetyState.RUNNING)
    ctl = SimpleNamespace(safety=safety, emergency_stop=halt(SafetyState.STOPPED))

    def run(text):
        end = time.monotonic() + a.task_s
        while time.monotonic() < end and safety.state is SafetyState.RUNNING:
            time.sleep(0.005)
        return TaskResult("done", "完成") if safety.state is SafetyState.RUNNING else TaskResult("stopped", "已停下")
    start = [0.0]

    def show(kind, text):
        if kind != "hearing":
            print(f"{time.monotonic() - start[0]:6.2f} s  {kind:8} {text}", flush=True)
    source = SimpleNamespace(start=lambda take: setattr(source, "take", take), stop=lambda: setattr(source, "take", None))
    c = Conversation(SimpleNamespace(run=run), ctl, Ears(a.models, Path(tempfile.mkdtemp()) / "words.txt"), source, RATE, show=show)
    c.toggle()
    start[0] = time.monotonic()
    step = RATE // 20
    for i in range(0, len(sound), step):
        while time.monotonic() - start[0] < i / RATE:
            time.sleep(0.002)
        source.take(sound[i:i + step])
    c.toggle()
    c.close()
    print("spoken until:", ", ".join(f"{n} {t:.2f}" for n, t in marks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
