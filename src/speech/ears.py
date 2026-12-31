"""Microphone sound in, sentences and stop words out. Everything runs on the CPU of this computer; sound is only
kept as long as it takes to recognise it and is never written anywhere.

Two listeners share the work: a tiny keyword model reacts about 0.3 s after "停止", the recogniser writes down
whole sentences and also catches what the keyword model misses.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

RATE = 16000
PAUSE_S = 0.8                            # so long a silence ends a sentence for the recogniser. It counts late: 1.7 s after the last
                                         # word (measured), so Conversation closes a sentence itself, with finish()
TAIL_S = 0.7                             # silence the recogniser needs behind the last word before it writes it down
# Units of the keyword model: initial, final with tone @ what is reported. "停" alone would also fire on "停车".
STOP_WORDS = """t íng zh ǐ @停止
t íng x ià @停下
t íng t íng @停停
t íng y ī x ià @停一下
t íng y í x ià @停一下
z àn t íng @暂停
b ié d òng @别动
zh ù sh ǒu @住手
"""


@dataclass(frozen=True)
class Heard:
    kind: str                            # keyword | partial | sentence
    text: str


class Ears:
    def __init__(self, models: Path, keywords_file: Path, *, threads: int = 2, chosen: str = ""):
        """chosen: the folder of the recogniser the user prefers. Raises StopIteration if a model is missing."""
        import sherpa_onnx                # only needed for real listening

        from .models import find, in_use, load
        asr = in_use(find(models), chosen)
        if asr is None:
            raise StopIteration
        kws = next(p for p in models.iterdir() if p.is_dir() and "kws" in p.name)
        self._asr = load(
            asr.path, threads=threads, enable_endpoint_detection=True, rule1_min_trailing_silence=2.4,
            rule2_min_trailing_silence=PAUSE_S, rule3_min_utterance_length=20.0)
        keywords_file.write_text(STOP_WORDS, encoding="utf-8")
        n = "epoch-13-avg-2-chunk-8-left-64"
        self._kws = sherpa_onnx.KeywordSpotter(
            str(kws / "tokens.txt"), str(kws / f"encoder-{n}.int8.onnx"), str(kws / f"decoder-{n}.onnx"),
            str(kws / f"joiner-{n}.int8.onnx"), str(keywords_file), num_threads=1)
        self.reset()

    @staticmethod
    def there(models: Path, chosen: str = "") -> bool:
        """Both models are in the folder. Quick: nothing is loaded."""
        from .models import find, in_use
        return in_use(find(models), chosen) is not None and any(p.is_dir() and "kws" in p.name for p in models.iterdir())

    def reset(self) -> None:
        """Forget everything heard so far."""
        self._a, self._k, self._last = self._asr.create_stream(), self._kws.create_stream(), ""

    def finish(self) -> list[Heard]:
        """The sentence is over, whatever the recogniser thinks: write down the last word and begin a new one."""
        self._a.accept_waveform(RATE, np.zeros(int(TAIL_S * RATE), np.float32))
        while self._asr.is_ready(self._a):
            self._asr.decode_stream(self._a)
        text = self._asr.get_result(self._a).strip()
        self._a, self._last = self._asr.create_stream(), ""
        return [Heard("sentence", text)] if text else []

    def feed(self, samples: np.ndarray) -> list[Heard]:
        """16 kHz mono float32, any length."""
        out = []
        self._k.accept_waveform(RATE, samples)
        while self._kws.is_ready(self._k):
            self._kws.decode_stream(self._k)
            word = self._kws.get_result(self._k)
            if word:
                out.append(Heard("keyword", word))
                self._kws.reset_stream(self._k)
        self._a.accept_waveform(RATE, samples)
        while self._asr.is_ready(self._a):
            self._asr.decode_stream(self._a)
        text = self._asr.get_result(self._a).strip()
        if self._asr.is_endpoint(self._a):
            if text:
                out.append(Heard("sentence", text))
            self._asr.reset(self._a)
            self._last = ""
        elif text and text != self._last:
            self._last = text
            out.append(Heard("partial", text))
        return out


class EarsOnDemand:
    """The models are in memory only while the microphone is on: about 260 MB, loaded in about two seconds.

    wake() and rest() come from any thread and return at once; loading happens in the thread that hears. What is said
    meanwhile waits there and is not lost."""

    def __init__(self, make: Callable[[], Ears]):
        self._make, self._ears, self._wanted, self._lock = make, None, False, threading.Lock()
        self.problem = ""                    # why loading failed; it is tried again when the microphone is switched on again

    @property
    def loaded(self) -> bool:
        return self._ears is not None

    def wake(self) -> None:
        with self._lock:
            self._wanted, self.problem = True, ""

    def rest(self) -> None:
        with self._lock:
            self._wanted, self._ears = False, None

    def _here(self) -> Ears | None:
        with self._lock:
            if self._ears is not None or not self._wanted or self.problem:
                return self._ears
        try:
            ears, problem = self._make(), ""
        except Exception as e:  # noqa: BLE001 - a model that is gone or broken: typing still works
            ears, problem = None, type(e).__name__
        with self._lock:
            if self._wanted:                 # else it was switched off while it was being loaded
                self._ears, self.problem = ears, problem
            return self._ears

    def reset(self) -> None:
        ears = self._here()
        if ears is not None:
            ears.reset()

    def feed(self, samples: np.ndarray) -> list[Heard]:
        ears = self._here()
        return ears.feed(samples) if ears is not None else []

    def finish(self) -> list[Heard]:
        ears = self._ears
        return ears.finish() if ears is not None else []
