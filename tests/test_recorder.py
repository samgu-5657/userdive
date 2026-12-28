"""Unit tests for src/speech/recorder.py using fake audio sources and sine waves."""
from __future__ import annotations

import sys
import threading
import time
import numpy as np
import pytest

from speech.recorder import AudioCallback, Recorder, StreamingResampler, resample_mono


class FakeSource:
    """In-memory replaceable audio source for tests."""

    def __init__(self) -> None:
        self.started = False
        self.start_count = 0
        self.stop_count = 0
        self._callback: AudioCallback | None = None

    def start(self, callback: AudioCallback) -> None:
        self.started = True
        self.start_count += 1
        self._callback = callback

    def stop(self) -> None:
        self.started = False
        self.stop_count += 1
        self._callback = None

    def push(self, chunk: np.ndarray) -> None:
        if self._callback is not None:
            self._callback(chunk)


def _sine(freq_hz: float, sample_rate: int, duration_s: float, amplitude: float = 0.5) -> np.ndarray:
    n = int(round(sample_rate * duration_s))
    t = np.arange(n, dtype=np.float64) / float(sample_rate)
    return (amplitude * np.sin(2.0 * np.pi * freq_hz * t)).astype(np.float32)


def _dominant_freq(samples: np.ndarray, sample_rate: int) -> float:
    spectrum = np.abs(np.fft.rfft(samples.astype(np.float64)))
    freqs = np.fft.rfftfreq(samples.size, d=1.0 / sample_rate)
    return float(freqs[int(np.argmax(spectrum))])


def test_no_sounddevice_import() -> None:
    assert "sounddevice" not in sys.modules


def test_armed_controls_source_lifecycle() -> None:
    src = FakeSource()
    rec = Recorder(src, 48000)
    assert not rec.armed
    assert not src.started
    assert rec.level() == 0.0

    with pytest.raises(RuntimeError):
        rec.begin()

    rec.armed = True
    assert rec.armed
    assert src.started
    assert src.start_count == 1

    rec.armed = False
    assert not rec.armed
    assert not src.started
    assert src.stop_count == 1
    assert rec.level() == 0.0

    # Extra callbacks after disarm must be ignored.
    rec.arm()
    saved_cb = src._callback
    rec.disarm()
    assert saved_cb is not None
    saved_cb(_sine(440.0, 48000, 0.2, 0.8))
    assert rec.level() == 0.0


@pytest.mark.parametrize("rate_in", [16000, 44100, 48000])
def test_resampling_preserves_frequency_and_matches_chunked(rate_in: int) -> None:
    sig = _sine(1000.0, rate_in, 1.0, amplitude=0.5)
    whole = resample_mono(sig, rate_in, 16000)

    resampler = StreamingResampler(rate_in, 16000)
    pieces = []
    # Mix awkward chunk sizes including 1-sample and prime sizes.
    idx = 0
    sizes = [1, 7, 13, 64, 513, 1024, 3]
    si = 0
    while idx < sig.size:
        step = sizes[si % len(sizes)]
        si += 1
        pieces.append(resampler.process(sig[idx : idx + step]))
        idx += step
    chunked = np.concatenate(pieces)

    assert whole.dtype == np.float32
    assert chunked.dtype == np.float32
    assert whole.shape == chunked.shape
    max_err = float(np.max(np.abs(whole - chunked)))
    assert max_err < 1e-5
    assert abs(whole.size - 16000) <= 5
    # Skip brief startup transient before checking frequency.
    freq = _dominant_freq(whole[200:], 16000)
    assert abs(freq - 1000.0) <= 5.0


@pytest.mark.parametrize("rate_in", [44100, 48000])
def test_resampling_lowpass_attenuates_high_frequency_alias(rate_in: int) -> None:
    high_sig = _sine(12000.0, rate_in, 0.5, amplitude=0.8)
    out = resample_mono(high_sig, rate_in, 16000)
    # Ignore startup transient.
    rms_out = float(np.sqrt(np.mean(np.square(out[400:], dtype=np.float64))))
    rms_in = 0.8 / np.sqrt(2.0)
    assert rms_out < rms_in * 0.05


def test_stereo_input_mixed_to_mono() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, armed=True)
    left = _sine(440.0, 16000, 0.5, amplitude=0.4)
    right = _sine(440.0, 16000, 0.5, amplitude=0.8)
    stereo = np.stack([left, right], axis=1)

    rec.begin()
    src.push(stereo)
    audio = rec.end()
    assert audio is not None
    assert audio.ndim == 1
    assert audio.dtype == np.float32
    assert np.allclose(audio, 0.5 * (left + right), atol=1e-6)


def test_pre_roll_prepended_and_capped_at_300ms() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, pre_roll_s=0.3, armed=True)
    # Push 1.0 s of 200 Hz before begin(); only last 0.3 s should be kept.
    pre = _sine(200.0, 16000, 1.0, amplitude=0.5)
    src.push(pre)
    rec.begin()
    body = _sine(800.0, 16000, 0.5, amplitude=0.5)
    src.push(body)

    audio = rec.end()
    assert audio is not None
    assert audio.size == int(0.3 * 16000) + body.size
    assert abs(_dominant_freq(audio[:4800], 16000) - 200.0) <= 5.0
    assert abs(_dominant_freq(audio[4800:], 16000) - 800.0) <= 5.0


def test_short_utterance_returns_none() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, pre_roll_s=0.3, min_duration_s=0.3, armed=True)
    rec.begin()
    src.push(_sine(440.0, 16000, 0.2))
    assert rec.end() is None
    assert not rec.truncated


def test_max_duration_truncates_and_marks_flag() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, max_duration_s=30.0, armed=True)
    rec.begin()
    # Push 35 seconds in 1-second chunks.
    one_sec = _sine(500.0, 16000, 1.0, amplitude=0.2)
    for _ in range(35):
        src.push(one_sec)
    assert not rec.recording
    assert rec.truncated

    audio = rec.end()
    assert audio is not None
    assert audio.size == 30 * 16000
    assert rec.truncated

    # Next utterance clears truncated flag.
    rec.begin()
    assert not rec.truncated
    rec.cancel()


def test_cancel_discards_utterance() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, armed=True)
    rec.begin()
    src.push(_sine(440.0, 16000, 1.0))
    rec.cancel()
    assert not rec.recording
    assert not rec.truncated
    assert rec.end() is None
    # Still armed after cancel.
    assert rec.armed


def test_level_reflects_recent_100ms_and_bounds() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, armed=True)
    assert rec.level() == 0.0

    src.push(np.full(1600, 2.0, dtype=np.float32))
    assert rec.level() == 1.0

    src.push(np.zeros(1600, dtype=np.float32))
    assert rec.level() == 0.0

    src.push(_sine(440.0, 16000, 0.1, amplitude=0.5))
    lvl = rec.level()
    assert 0.3 < lvl < 0.4


def test_tiny_incomplete_chunks_and_empty_chunks() -> None:
    src = FakeSource()
    rec = Recorder(src, 44100, armed=True)
    rec.begin()
    src.push(np.empty(0, dtype=np.float32))
    sig = _sine(600.0, 44100, 0.5, amplitude=0.4)
    # Push very small slices including 1-frame slices.
    for i in range(0, sig.size, 3):
        src.push(sig[i : i + 3])
    audio = rec.end()
    assert audio is not None
    assert audio.dtype == np.float32
    assert abs(audio.size - 8000) <= 5
    assert abs(_dominant_freq(audio[200:], 16000) - 600.0) <= 10.0


def test_thread_safety_with_background_producer() -> None:
    src = FakeSource()
    rec = Recorder(src, 48000, armed=True)
    stop_event = threading.Event()
    errors: list[Exception] = []

    def producer() -> None:
        chunk = _sine(440.0, 48000, 0.01, amplitude=0.3)
        try:
            while not stop_event.is_set():
                src.push(chunk)
                time.sleep(0.001)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    thread = threading.Thread(target=producer)
    thread.start()
    try:
        for _ in range(5):
            rec.begin()
            time.sleep(0.05)
            _ = rec.level()
            if _ % 2 == 0:
                rec.cancel()
            else:
                _ = rec.end()
    finally:
        stop_event.set()
        thread.join(timeout=2.0)
        rec.disarm()

    assert not errors


def test_repr_hides_audio_samples() -> None:
    src = FakeSource()
    rec = Recorder(src, 16000, armed=True)
    rec.begin()
    src.push(np.full(1000, 0.1234567, dtype=np.float32))
    rep = repr(rec)
    assert "0.123" not in rep
    assert "array" not in rep.lower()
    assert "Recorder(" in rep
