"""How she hears: how soon a sentence is closed, and whether somebody who speaks while she reads aloud is heard, without her taking
her own voice for a command. Real speech models, sound from wav files that is never played, no microphone, nothing carried out.

    .venv\\Scripts\\python.exe scripts\\bench\\hearing.py DIR [--quiet]

DIR holds say.json ([{"id", "text"}]) and say/ID_rp0.wav, made by make_speech.ps1; ids "cmd-…" are the user, "her-…" is she.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
import wave
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from agent import TaskResult  # noqa: E402
from executor.safety import SafetyState  # noqa: E402
from speech import conversation  # noqa: E402
from speech.ears import RATE, Ears  # noqa: E402

CHUNK = 800


def sound(path: Path, level: float) -> np.ndarray:
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
    loud = np.nonzero(np.abs(x) > 0.01)[0]
    x = x[loud[0]:loud[-1] + 1]
    return (x * level / np.sqrt(np.mean(x ** 2))).astype(np.float32)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--level", type=float, default=0.01)
    ap.add_argument("--noise", type=float, default=0.0005)
    ap.add_argument("--echo", type=float, default=0.5, help="loudness of her voice in the microphone, of the user's")
    ap.add_argument("--part", choices=("close", "echo"), default="close")
    ap.add_argument("--models", type=Path, default=Path.home() / "Desktop" / "rocm" / "speech")
    a = ap.parse_args()
    texts = {c["id"]: c["text"] for c in json.loads((a.folder / "say.json").read_text(encoding="utf-8"))}
    mine, hers = [i for i in texts if i.startswith("cmd")], [i for i in texts if i.startswith("her")]
    clock, now, got, hushed = [0.0], [""], [], []
    conversation.time = SimpleNamespace(monotonic=lambda: clock[0], sleep=time.sleep)         # the time of the sound, not of the computer
    safety = SimpleNamespace(state=SafetyState.RUNNING, reason=None, reset=lambda: None, resume=lambda: None)
    ctl = SimpleNamespace(safety=safety, emergency_stop=lambda r: None)
    source = SimpleNamespace(start=lambda f: setattr(source, "take", f), stop=lambda: None)
    c = conversation.Conversation(SimpleNamespace(run=lambda t: TaskResult("done", "")), ctl,
                                  Ears(a.models, Path(tempfile.mkdtemp()) / "words.txt"), source, RATE, saying=lambda at: now[0],
                                  hush=lambda: (hushed.append(clock[0]), now.__setitem__(0, "")),
                                  show=lambda k, t: got.append((k, t, clock[0])) if k in ("said", "waiting", "passed") else None)
    c.toggle()
    rng = np.random.default_rng(1)

    def hear(x: np.ndarray, reading: str = "", until: int = 0) -> None:
        now[0] = reading
        for k in range(0, len(x), CHUNK):
            if reading and k >= until:
                now[0], reading = "", ""
            clock[0] += CHUNK / RATE
            source.take((x[k:k + CHUNK] + rng.normal(0, a.noise, len(x[k:k + CHUNK]))).astype(np.float32).reshape(-1, 1))
            while not c._sound.empty():
                time.sleep(0.0005)
            time.sleep(0.001)
    alike = lambda x, y: SequenceMatcher(None, re.sub(r"\W", "", x), re.sub(r"\W", "", y)).ratio() > 0.85  # noqa: E731
    tail = np.zeros(int(3.2 * RATE), np.float32)
    good, waits = 0, []
    if a.part == "close":
        for i in mine:
            got.clear()
            x = sound(a.folder / "say" / f"{i}_rp0.wav", a.level)
            hear(np.concatenate([np.zeros(RATE // 2, np.float32), x]))
            end = clock[0]
            hear(tail)
            right = len(got) == 1 and alike(got[0][1], texts[i]) or any(texts[i] in t for _, t, _ in got)
            good += right
            waits += [got[0][2] - end] if got else []
            if not right:
                print("  ", texts[i], "->", got)
        print(f"level {a.level} noise {a.noise}: {good}/{len(mine)} right, closed after {np.median(waits):.2f} s, longest {max(waits):.2f} s")
        return 0
    false = 0
    for h in hers:                                                   # she reads, nobody speaks
        got.clear()
        x = sound(a.folder / "say" / f"{h}_rp0.wav", a.level * a.echo)
        hear(np.concatenate([x, tail]), texts[h], len(x))
        false += len([g for g in got if g[0] == "said"])
    print(f"echo {a.echo}: her own voice taken for the user {false} times in {len(hers)}, silenced herself {len(hushed)} times")
    hushed.clear()
    for n, i in enumerate(mine[:12]):                                # the user speaks into it; she falls silent when hushed
        got.clear()
        h = hers[n % len(hers)]
        her, x = sound(a.folder / "say" / f"{h}_rp0.wav", a.level * a.echo), sound(a.folder / "say" / f"{i}_rp0.wav", a.level)
        begin = int(1.5 * RATE)
        whole = np.zeros(max(len(her), begin + len(x)), np.float32)
        whole[:min(len(her), begin + RATE)] += her[:begin + RATE]    # about a second until she has understood and is silent
        whole[begin:begin + len(x)] += x
        hear(np.concatenate([whole, tail]), texts[h], min(len(her), begin + RATE))
        right = any(k == "said" and alike(t, texts[i]) for k, t, _ in got)
        good += right
        if not right:
            print("  ", texts[i], "->", [g[:2] for g in got])
    print(f"echo {a.echo}: spoken into her reading, {good}/{min(12, len(mine))} understood")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
