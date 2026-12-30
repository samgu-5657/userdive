"""Reads results aloud with the Chinese voice that comes with Windows. On this computer only; nothing is stored."""
from __future__ import annotations

import queue
import re
import threading
import time
from typing import Callable

RATES = {"慢": -2, "正常": 1, "快": 4}
AFTER_S = 0.4                                # the room and the microphone still ring for a moment
LONGEST = 300
_ASYNC, _PURGE, _PLAIN = 1, 2, 16
NO_VOICE = "这台电脑没有可用的中文朗读语音，可以在 Windows 设置的“时间和语言 → 语音”里添加"


class NoVoice(RuntimeError):
    """There is nothing on this computer that could read Chinese."""


def for_the_ear(text: str) -> str:
    """Addresses and paths are for the eye. Everything else stays word for word."""
    text = re.sub(r"https?://([^/\s，。；）]+)[^\s，。；）]*", lambda m: "网页" if re.match(r"127\.|localhost", m[1]) else m[1], text)
    text = re.sub(r"[A-Za-z]:\\(?:[^\\\s，。；（）]+\\)*([^\\\s，。；（）]+)", r"\1", text)
    text = re.sub(r"（\d+ 个字）|\.txt\b", "", text)
    text = re.sub(r"[“”\"]", "", text).replace("；", "。").strip()
    return text if len(text) <= LONGEST else text[:LONGEST] + "。后面还有，请看屏幕"


class SapiVoice:
    """Windows' own speech (SAPI). Must be made and used in one thread."""

    def __init__(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        self._voice = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
        chinese = self._voice.GetVoices("Language=804")
        if not chinese.Count:
            raise RuntimeError("no Chinese voice")
        self._voice.Voice = chinese.Item(0)

    def say(self, text: str, rate: int) -> None:
        self._voice.Rate = rate
        self._voice.Speak(text, _ASYNC | _PURGE | _PLAIN)

    def hush(self) -> None:
        self._voice.Speak("", _ASYNC | _PURGE | _PLAIN)

    def done(self) -> bool:
        return bool(self._voice.WaitUntilDone(0))


class Speaker:
    def __init__(self, make_voice: Callable = SapiVoice):
        self._make, self._orders = make_voice, queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._speaking, self._words = False, ""
        self._quiet_since = 0.0              # when the last sound ended
        self._hush = threading.Event()
        self.problem = ""

    @property
    def speaking(self) -> bool:
        return self._speaking

    def saying(self, at: float) -> str:
        """What was being read aloud when this sound arrived at the microphone (time.monotonic); "" if nothing."""
        return self._words if self._speaking or at < self._quiet_since + AFTER_S else ""

    def say(self, text: str, rate: str = "正常") -> None:
        text = for_the_ear(text)
        if not text or self.problem:
            return
        self._speaking, self._words = True, text                 # from now on, before the first sound
        self._hush.clear()
        self._orders.put((text, RATES.get(rate, 1)))
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, daemon=True, name="speaker")
            self._thread.start()

    def hush(self) -> None:
        self._hush.set()

    def close(self) -> None:
        self.hush()
        if self._thread:
            self._orders.put(None)
            self._thread.join(2)

    def _quiet(self) -> None:
        if self._speaking:
            self._quiet_since, self._speaking = time.monotonic(), False

    def _work(self) -> None:
        try:
            voice = self._make()
        except Exception:  # noqa: BLE001 - no voice, no sound device
            self.problem = NO_VOICE
            self._quiet()
            return
        while True:
            order = self._orders.get()
            while not self._orders.empty():
                order = self._orders.get()   # only the latest
            if order is None:
                return
            try:
                if not self._hush.is_set():
                    voice.say(*order)
                    while not voice.done() and self._orders.empty():
                        if self._hush.wait(0.05):
                            voice.hush()
                            break
            except NoVoice:
                self.problem = NO_VOICE
            except Exception:  # noqa: BLE001
                self.problem = "朗读出错了，已经关掉"
            if self._orders.empty():
                self._quiet()
