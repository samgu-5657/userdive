"""澪汐's own voice: a small speech model on the processor of this computer (qwentts.cpp), heard through sounddevice.

The engine and the model (1.3 GB) come with the Windows package; a model in the user's speech folder goes first. While reading aloud is
switched on the engine keeps the model in memory (3.4 GB), so that the first sound comes after a quarter of a second. Without engine or
model, and until it is ready, Windows' own voice reads. Nothing leaves this computer: the engine listens on 127.0.0.1 only.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable

from speech.models import BUILT_IN

from .server import _Job
from .settings import VOICES
from .speaker import NoVoice, SapiVoice

HERE, ROOT = Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]
OWN, PLAIN = VOICES
TALKER, CODEC = "qwen-talker-0.6b-base-Q8_0.gguf", "qwen-tokenizer-12hz-Q8_0.gguf"
SIZES = {TALKER: 900_000_000, CODEC: 200_000_000}       # less than this is a broken download
FOLDER = "lingxi-voice"                      # in the speech folder
REF = "你好呀，我是灵汐。今天想让我做什么呢？好呀，记事本已经打开啦，内容也帮你写好了。哼，这点小事而已，才不用谢我呢。"
SOUNDS_LIKE = {"澪汐": "灵汐", "澪": "灵"}      # the model does not know the rare character
RATE_HZ, BYTES = 24000, 2
PACE = {-2: 0.88, 1: 1.0, 4: 1.2}
START_S, PATIENCE_S, ALONE_S = 60.0, 8.0, 180.0
SOUND_S = 4.0                                # no sound after this: the processor is too busy, Windows' voice reads
AHEAD_S, AGAIN_S = 0.4, 1.0                  # sound in hand before she begins (measured: 0.3 is enough), and before she goes on after a gap


def engine_file() -> Path:
    return ROOT / "voice" / "tts-server.exe"


def model_files(speech_folder: str | Path) -> tuple[Path, Path] | None:
    """Both files, in their own folder or loose in the speech folder, else those of the package. None if one is missing or was not downloaded to the end."""
    for folder in (Path(speech_folder) / FOLDER, Path(speech_folder), BUILT_IN / FOLDER):
        files = (folder / TALKER, folder / CODEC)
        try:
            if all(f.is_file() and f.stat().st_size >= SIZES[f.name] for f in files):
                return files
        except OSError:
            pass
    return None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Engine:
    """state: off | starting | ready | failed. It ends with this program, however that ends."""

    def __init__(self, find: Callable[[], tuple[Path, Path] | None], log: Path, *, exe: Path | None = None, popen=subprocess.Popen, open_url=None):
        self._find, self._log, self._exe, self._popen = find, log, exe or engine_file(), popen
        self._open = open_url or urllib.request.urlopen
        self._lock, self._job, self._process, self._timer = threading.RLock(), None, None, None
        self.wanted, self.state, self.port = False, "off", 0

    @property
    def there(self) -> bool:
        return self._exe.is_file() and self._find() is not None

    def want(self, on: bool) -> None:
        """Reading aloud was switched on or off. Returns at once."""
        self.wanted = on
        self.start() if on else self.stop()

    def start(self) -> bool:
        """Returns at once; False if there is nothing to start."""
        with self._lock:
            self._alone()
            if self.state in ("starting", "ready") and self._process is not None and self._process.poll() is None:
                return True
            files = self._find() if self._exe.is_file() else None
            if files is None:
                self.state = "off"
                return False
            self.state, self.port = "starting", _free_port()
            try:
                self._log.parent.mkdir(parents=True, exist_ok=True)
                with open(self._log, "wb") as out:
                    p = self._process = self._popen(
                        [str(self._exe), "--model", str(files[0]), "--codec", str(files[1]), "--device", "CPU", "--host", "127.0.0.1",
                         "--port", str(self.port), "--lang", "Chinese"], cwd=str(self._exe.parent), stdin=subprocess.DEVNULL, stdout=out,
                        stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                self._process, self.state = None, "failed"
                return False
            if sys.platform == "win32" and isinstance(p, subprocess.Popen):
                self._job = self._job or _Job()
                self._job.add(p)
        threading.Thread(target=self._warm, args=(p,), daemon=True, name="voice-start").start()
        return True

    def _alone(self) -> None:
        """Started only to read one thing again: it does not keep the memory for long."""
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if not self.wanted:
            self._timer = threading.Timer(ALONE_S, lambda: self.wanted or self.stop())
            self._timer.daemon = True
            self._timer.start()

    def post(self, path: str, data: dict, timeout: float = 60):
        return self._open(urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(data).encode(),
                                                 {"Content-Type": "application/json"}), timeout=timeout)

    def _warm(self, p) -> None:
        """Wait until it answers, teach it the voice, and let it say one word that nobody hears: the first one is slow."""
        end, good = time.monotonic() + START_S, False
        while time.monotonic() < end and self._process is p and p.poll() is None:
            try:
                self._open(f"http://127.0.0.1:{self.port}/health", timeout=1).close()
                good = True
                break
            except OSError:
                time.sleep(0.2)
        try:
            if good:
                b64 = lambda n: base64.b64encode((HERE / "voice" / n).read_bytes()).decode()  # noqa: E731
                self.post("/v1/audio/voices", {"name": "lingxi", "ref_text": REF, "spk_b64": b64("lingxi.spk"), "rvq_b64": b64("lingxi.rvq")}).close()
                with self.speech("好呀。") as r:
                    good = bool(r.read())
        except (OSError, ValueError):
            good = False
        with self._lock:
            if self._process is p:
                self.state = "ready" if good else "failed"
                if not good:
                    self._end()

    def speech(self, text: str):
        return self.post("/v1/audio/speech", {"input": text, "voice": "lingxi", "language": "Chinese", "response_format": "pcm", "seed": 42, "temperature": 0.8})

    def _end(self) -> None:
        p, self._process = self._process, None
        if p is not None and p.poll() is None:
            p.terminate()

    def stop(self) -> None:
        """Lets go of the memory. Only ever ends what was started here."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None
            self._end()
            self.state = "off"


class Stretch:
    """Slower or faster at the same pitch (WSOLA), piece by piece while the sound arrives."""

    SIZE, STEP, SEEK = 1200, 600, 240

    def __init__(self, pace: float):
        import numpy as np
        self.np, self.pace = np, pace
        self._in, self._at, self._tail = np.zeros(0, np.float32), 0.0, None
        self._window = np.hanning(self.SIZE + 1)[:-1].astype(np.float32)

    def feed(self, pcm: bytes, last: bool = False) -> bytes:
        np, n, h, seek = self.np, self.SIZE, self.STEP, self.SEEK
        if self.pace == 1:
            return pcm
        self._in = np.concatenate([self._in, np.frombuffer(pcm, "<i2").astype(np.float32)])
        if last:
            self._in = np.concatenate([self._in, np.zeros(n + 2 * seek, np.float32)])
        out = []
        while int(self._at) + n + 2 * seek <= len(self._in):
            a = int(self._at)
            if self._tail is None:
                piece = self._in[a:a + n]
                out.append(piece[:h])
            else:                                        # where it goes on most like what was there before
                near = self._in[a:a + 2 * seek + h]
                a += int(np.argmax(np.correlate(near, self._want, "valid")))
                piece = self._in[a:a + n]
                out.append(self._tail + piece[:h] * self._window[:h])
            self._tail, self._want = piece[h:] * self._window[h:], self._in[a + h:a + 2 * h].copy()
            self._at += h * self.pace
        cut = max(0, int(self._at))
        self._in, self._at = self._in[cut:], self._at - cut
        return np.clip(np.concatenate(out), -32768, 32767).astype("<i2").tobytes() if out else b""


class OwnVoice:
    """Same three words as SapiVoice: say, hush, done. The sound comes while it is still being made."""

    def __init__(self, engine: Engine, make_out: Callable | None = None):
        self._engine, self._make_out = engine, make_out or self._loudspeaker
        self._run = 0                                    # a newer sentence makes the older ones stop
        self._busy = False
        self.heard, self.failed = False, False

    @staticmethod
    def _loudspeaker():
        import sounddevice
        out = sounddevice.RawOutputStream(samplerate=RATE_HZ, channels=1, dtype="int16", latency=0.1)
        out.start()
        return out

    def say(self, text: str, rate: int) -> None:
        self._run += 1
        self._busy, self.heard, self.failed = True, False, False
        for rare, usual in SOUNDS_LIKE.items():
            text = text.replace(rare, usual)
        threading.Thread(target=self._speak, args=(self._run, text, PACE.get(rate, 1.0)), daemon=True, name="own-voice").start()

    def _speak(self, run: int, text: str, pace: float) -> None:
        """Takes the sound from the engine; another thread hands it to the loudspeaker."""
        news, made, over = threading.Condition(), bytearray(), False
        player = None

        def play() -> None:
            out, piece, enough = None, RATE_HZ * BYTES // 20, AHEAD_S           # 50 ms at a time: so quickly it can fall silent
            try:
                while run == self._run:
                    with news:
                        if out and not news.wait_for(lambda: len(made) >= piece or over or run != self._run, 0.1):
                            enough = AGAIN_S             # it has run dry: one longer pause, not many small ones
                        while run == self._run and not over and len(made) < enough * RATE_HZ * BYTES:
                            news.wait(0.05)
                        now = bytes(made[:piece])
                        del made[:piece]
                        ended = over
                        enough = piece / RATE_HZ / BYTES
                    if run != self._run or (ended and not now):
                        break
                    out = out or self._make_out()
                    out.write(now)
                    self.heard = True
                if out and run == self._run:
                    out.stop()                           # waits until the last sound is out
            except Exception:  # noqa: BLE001 - there is no sound device
                pass
            finally:
                if out:
                    try:
                        if run != self._run:
                            out.abort()
                        out.close()
                    except Exception:  # noqa: BLE001
                        pass
        try:
            stretch = Stretch(pace)
            with self._engine.speech(text) as r:
                player = threading.Thread(target=play, daemon=True, name="own-voice-sound")
                player.start()
                while run == self._run:
                    got = r.read1(8192)
                    got += r.read(1) if len(got) % 2 else b""
                    with news:
                        made += stretch.feed(got, last=not got)
                        news.notify()
                    if not got:
                        break
        except Exception:  # noqa: BLE001 - the engine ended
            pass
        finally:
            with news:
                over = True
                news.notify()
            if player:
                player.join()
            if run == self._run:
                self.failed, self._busy = not self.heard, False

    def hush(self) -> None:
        self._run += 1
        self._busy = False

    def done(self) -> bool:
        return not self._busy


class Voices:
    """Reads with her own voice when it is chosen and ready, else with the one of Windows. Made and used in the speaker's thread."""

    def __init__(self, engine: Engine, chosen: Callable[[], str], *, own: OwnVoice | None = None, plain: Callable = SapiVoice, clock=time.monotonic):
        self._engine, self._chosen, self._own, self._make_plain, self._clock = engine, chosen, own or OwnVoice(engine), plain, clock
        self._plain = self._now = None
        self._order, self._until, self._late = ("", 1), 0.0, 0.0

    def say(self, text: str, rate: int) -> None:
        self.hush()
        self._order, self._until = (text, rate), self._clock() + PATIENCE_S
        if self._chosen() == OWN and self._engine.start():
            self._go()
        else:
            self._read_plain()

    def _go(self) -> None:
        if self._engine.state == "ready":
            self._now, self._late = self._own, self._clock() + SOUND_S
            self._own.say(*self._order)
        elif self._engine.state != "starting" or self._clock() > self._until:
            self._read_plain()

    def _read_plain(self) -> None:
        if self._plain is None:
            try:
                self._plain = self._make_plain()
            except Exception as e:  # noqa: BLE001 - no Chinese voice, no sound device
                raise NoVoice from e
        self._now = self._plain
        self._plain.say(*self._order)

    def hush(self) -> None:
        now, self._now = self._now, None
        if now:
            now.hush()

    def done(self) -> bool:
        if self._now is None:                            # still waiting for the engine
            self._go()
            return False
        if self._now is self._own and not self._own.heard and (self._own.done() and self._own.failed or self._clock() > self._late):
            self._own.hush()
            self._read_plain()
            return False
        return self._now.done()
