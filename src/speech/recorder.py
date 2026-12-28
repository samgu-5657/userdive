"""Push-to-talk audio buffering and streaming resampling logic (no real microphone).

Audio samples stay in memory only: nothing is written to disk or logs, and sample
values never appear in ``repr()``. This module never imports ``sounddevice``.
"""
from __future__ import annotations

from collections import deque
from fractions import Fraction
import math
import threading
from typing import Callable, Protocol

import numpy as np

AudioCallback = Callable[[np.ndarray], None]

DEFAULT_SAMPLE_RATE_OUT = 16000
DEFAULT_PRE_ROLL_S = 0.3
DEFAULT_MIN_DURATION_S = 0.3
DEFAULT_MAX_DURATION_S = 30.0
DEFAULT_LEVEL_WINDOW_S = 0.1


class AudioSource(Protocol):
    """Replaceable audio input source (real microphone adapter or test fake)."""

    def start(self, callback: AudioCallback) -> None:
        """Start delivering float32 chunks of shape (frames,) or (frames, channels)."""

    def stop(self) -> None:
        """Stop delivering audio chunks."""


def _design_lowpass_fir(sample_rate_in: int, sample_rate_out: int) -> np.ndarray:
    """Design a normalized windowed-sinc low-pass FIR filter for anti-aliasing."""
    nyquist_out = sample_rate_out * 0.5
    cutoff_hz = min(sample_rate_in * 0.45, nyquist_out * 0.90)
    # Odd tap count gives symmetric linear-phase response.
    transition_hz = max(400.0, nyquist_out - cutoff_hz)
    estimated = int(math.ceil(5.5 * sample_rate_in / transition_hz))
    taps = max(63, min(255, estimated))
    if taps % 2 == 0:
        taps += 1

    half = (taps - 1) / 2.0
    n = np.arange(taps, dtype=np.float64) - half
    fc_norm = cutoff_hz / sample_rate_in  # cycles per input sample (0..0.5)
    # np.sinc(x) computes sin(pi*x)/(pi*x)
    h = 2.0 * fc_norm * np.sinc(2.0 * fc_norm * n)
    window = np.blackman(taps)
    kernel = h * window
    total = float(np.sum(kernel))
    if total != 0.0:
        kernel /= total
    return kernel.astype(np.float64)


class StreamingResampler:
    """Causal numpy low-pass + linear-interpolation resampler with exact phase tracking.

    Processing audio in arbitrary chunks (including single-sample chunks) produces
    the same output as processing the full signal at once, up to float32 rounding.
    """

    def __init__(self, sample_rate_in: int, sample_rate_out: int = DEFAULT_SAMPLE_RATE_OUT) -> None:
        if sample_rate_in <= 0 or sample_rate_out <= 0:
            raise ValueError("sample rates must be positive integers")
        self.sample_rate_in = int(sample_rate_in)
        self.sample_rate_out = int(sample_rate_out)
        self._passthrough = self.sample_rate_in == self.sample_rate_out
        if self._passthrough:
            self._kernel = np.empty(0, dtype=np.float64)
            self._history = np.empty(0, dtype=np.float64)
            self._step_num = 1
            self._step_den = 1
            self._phase_num = 0
            self._filtered_tail = np.empty(0, dtype=np.float64)
        else:
            ratio = Fraction(self.sample_rate_in, self.sample_rate_out)
            self._step_num = ratio.numerator
            self._step_den = ratio.denominator
            self._kernel = _design_lowpass_fir(self.sample_rate_in, self.sample_rate_out)
            self._history = np.zeros(len(self._kernel) - 1, dtype=np.float64)
            self._phase_num = 0
            self._filtered_tail = np.empty(0, dtype=np.float64)

    def reset(self) -> None:
        """Clear filter history and fractional phase state."""
        if not self._passthrough:
            self._history.fill(0.0)
            self._phase_num = 0
            self._filtered_tail = np.empty(0, dtype=np.float64)

    def process(self, mono_samples: np.ndarray) -> np.ndarray:
        """Resample a 1D mono array and return float32 samples at ``sample_rate_out``."""
        x = np.asarray(mono_samples, dtype=np.float64)
        if x.size == 0:
            return np.empty(0, dtype=np.float32)
        if self._passthrough:
            return x.astype(np.float32, copy=True)

        # Causal FIR filtering with saved input history matches full-signal filtering.
        ext = np.concatenate((self._history, x))
        filtered = np.convolve(ext, self._kernel, mode="valid")
        tail_len = len(self._kernel) - 1
        self._history = ext[-tail_len:].copy()

        if self._filtered_tail.size > 0:
            buf = np.concatenate((self._filtered_tail, filtered))
        else:
            buf = filtered

        n_buf = buf.size
        step_num = self._step_num
        step_den = self._step_den
        phase_num = self._phase_num

        # Compute how many output samples can be emitted without reading past n_buf - 1.
        # Need i0 < n_buf when frac == 0, else i0 + 1 < n_buf.
        if n_buf == 0:
            return np.empty(0, dtype=np.float32)

        # Upper bound on phase_num: at most (n_buf - 1) * step_den.
        max_phase = (n_buf - 1) * step_den
        if phase_num > max_phase:
            # Wait for more input samples.
            self._filtered_tail = buf.copy()
            return np.empty(0, dtype=np.float32)

        count = (max_phase - phase_num) // step_num + 1
        phases = phase_num + np.arange(count, dtype=np.int64) * step_num
        i0 = phases // step_den
        rem = phases - i0 * step_den
        frac = rem / float(step_den)

        # Exact integer positions need no right neighbor; linear interpolation handles the rest.
        i1 = np.minimum(i0 + 1, n_buf - 1)
        out = buf[i0] * (1.0 - frac) + buf[i1] * frac

        next_phase = phase_num + count * step_num
        drop = int(next_phase // step_den)
        if drop >= n_buf:
            self._filtered_tail = np.empty(0, dtype=np.float64)
            self._phase_num = int(next_phase - n_buf * step_den)
        else:
            self._filtered_tail = buf[drop:].copy()
            self._phase_num = int(next_phase - drop * step_den)

        return out.astype(np.float32)


def resample_mono(
    samples: np.ndarray,
    sample_rate_in: int,
    sample_rate_out: int = DEFAULT_SAMPLE_RATE_OUT,
) -> np.ndarray:
    """Convenience helper to resample a complete 1D mono array."""
    resampler = StreamingResampler(sample_rate_in, sample_rate_out)
    return resampler.process(samples)


def _to_mono_float32(chunk: np.ndarray) -> np.ndarray:
    """Convert a (frames,) or (frames, channels) chunk to 1D float32 mono."""
    arr = np.asarray(chunk, dtype=np.float32)
    if arr.ndim == 1:
        return arr
    if arr.ndim == 2:
        if arr.shape[1] == 0:
            return np.empty(0, dtype=np.float32)
        if arr.shape[1] == 1:
            return arr[:, 0]
        return np.mean(arr, axis=1, dtype=np.float32)
    raise ValueError(f"Audio chunk must be 1D or 2D, got shape {arr.shape}")


class _RingBuffer:
    """Fixed-capacity 1D float32 ring buffer."""

    def __init__(self, capacity: int) -> None:
        self.capacity = max(0, int(capacity))
        self._chunks: deque[np.ndarray] = deque()
        self._size = 0

    def clear(self) -> None:
        self._chunks.clear()
        self._size = 0

    def append(self, samples: np.ndarray) -> None:
        if self.capacity == 0 or samples.size == 0:
            return
        if samples.size >= self.capacity:
            self._chunks.clear()
            self._chunks.append(samples[-self.capacity :].copy())
            self._size = self.capacity
            return
        self._chunks.append(samples.copy())
        self._size += samples.size
        while self._size > self.capacity:
            excess = self._size - self.capacity
            head = self._chunks[0]
            if head.size <= excess:
                self._chunks.popleft()
                self._size -= head.size
            else:
                self._chunks[0] = head[excess:].copy()
                self._size -= excess

    def snapshot(self) -> np.ndarray:
        if self._size == 0:
            return np.empty(0, dtype=np.float32)
        if len(self._chunks) == 1:
            return self._chunks[0].copy()
        return np.concatenate(list(self._chunks))


class Recorder:
    """Thread-safe push-to-talk utterance recorder backed by a replaceable source.

    When ``armed`` is ``False``, the underlying ``source`` is kept stopped and the
    pre-roll buffer does not run. When ``armed`` is ``True``, the last ``pre_roll_s``
    seconds of audio (default 300 ms) are continuously retained and prepended on
    ``begin()``.
    """

    def __init__(
        self,
        source: AudioSource,
        sample_rate_in: int,
        *,
        sample_rate_out: int = DEFAULT_SAMPLE_RATE_OUT,
        pre_roll_s: float = DEFAULT_PRE_ROLL_S,
        min_duration_s: float = DEFAULT_MIN_DURATION_S,
        max_duration_s: float = DEFAULT_MAX_DURATION_S,
        level_window_s: float = DEFAULT_LEVEL_WINDOW_S,
        armed: bool = False,
    ) -> None:
        if sample_rate_in <= 0 or sample_rate_out <= 0:
            raise ValueError("sample rates must be positive")
        if pre_roll_s < 0:
            raise ValueError("pre_roll_s must be non-negative")
        if min_duration_s < 0:
            raise ValueError("min_duration_s must be non-negative")
        if max_duration_s <= 0 or max_duration_s < min_duration_s:
            raise ValueError("max_duration_s must be positive and >= min_duration_s")
        if level_window_s <= 0:
            raise ValueError("level_window_s must be positive")

        self._source = source
        self.sample_rate_in = int(sample_rate_in)
        self.sample_rate_out = int(sample_rate_out)
        self.pre_roll_s = float(pre_roll_s)
        self.min_duration_s = float(min_duration_s)
        self.max_duration_s = float(max_duration_s)
        self.level_window_s = float(level_window_s)

        self._pre_roll_frames = int(round(self.pre_roll_s * self.sample_rate_out))
        self._min_frames = int(round(self.min_duration_s * self.sample_rate_out))
        self._max_frames = int(round(self.max_duration_s * self.sample_rate_out))
        self._level_frames = max(1, int(round(self.level_window_s * self.sample_rate_out)))

        self._lock = threading.RLock()
        self._resampler = StreamingResampler(self.sample_rate_in, self.sample_rate_out)
        self._pre_roll = _RingBuffer(self._pre_roll_frames)
        self._level_buf = _RingBuffer(self._level_frames)

        self._armed = False
        self._recording = False
        self._truncated = False
        self._capture_chunks: list[np.ndarray] = []
        self._capture_frames = 0
        self._pending_audio: np.ndarray | None = None

        if armed:
            self.arm()

    def __repr__(self) -> str:
        with self._lock:
            return (
                f"Recorder(sample_rate_in={self.sample_rate_in}, "
                f"sample_rate_out={self.sample_rate_out}, "
                f"armed={self._armed}, recording={self._recording}, "
                f"truncated={self._truncated})"
            )

    @property
    def armed(self) -> bool:
        with self._lock:
            return self._armed

    @armed.setter
    def armed(self, value: bool) -> None:
        if value:
            self.arm()
        else:
            self.disarm()

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def truncated(self) -> bool:
        with self._lock:
            return self._truncated

    def arm(self) -> None:
        """Enable pre-roll buffering and start the audio source."""
        with self._lock:
            if self._armed:
                return
            self._resampler.reset()
            self._pre_roll.clear()
            self._level_buf.clear()
            self._armed = True
        try:
            self._source.start(self._on_audio)
        except Exception:
            with self._lock:
                self._armed = False
                self._pre_roll.clear()
                self._level_buf.clear()
            raise

    def disarm(self) -> None:
        """Disable pre-roll buffering, discard active capture, and stop the source."""
        with self._lock:
            was_armed = self._armed
            self._armed = False
            self._recording = False
            self._truncated = False
            self._capture_chunks.clear()
            self._capture_frames = 0
            self._pending_audio = None
            self._pre_roll.clear()
            self._level_buf.clear()
            self._resampler.reset()
        if was_armed:
            self._source.stop()

    def _on_audio(self, chunk: np.ndarray) -> None:
        """Audio source callback; safe to invoke from another thread."""
        mono = _to_mono_float32(chunk)
        if mono.size == 0:
            return
        with self._lock:
            if not self._armed:
                return
            resampled = self._resampler.process(mono)
            if resampled.size == 0:
                return
            self._level_buf.append(resampled)
            self._pre_roll.append(resampled)
            if self._recording:
                remaining = self._max_frames - self._capture_frames
                if resampled.size >= remaining:
                    if remaining > 0:
                        self._capture_chunks.append(resampled[:remaining].copy())
                        self._capture_frames += remaining
                    self._pending_audio = self._assemble_capture()
                    self._recording = False
                    self._truncated = True
                else:
                    self._capture_chunks.append(resampled.copy())
                    self._capture_frames += resampled.size

    def _assemble_capture(self) -> np.ndarray:
        if not self._capture_chunks:
            return np.empty(0, dtype=np.float32)
        if len(self._capture_chunks) == 1:
            audio = self._capture_chunks[0].copy()
        else:
            audio = np.concatenate(self._capture_chunks).astype(np.float32, copy=False)
        self._capture_chunks.clear()
        self._capture_frames = 0
        return audio

    def begin(self) -> None:
        """Start recording an utterance, prepending up to ``pre_roll_s`` of buffered audio."""
        with self._lock:
            if not self._armed:
                raise RuntimeError("Recorder must be armed before calling begin()")
            if self._recording:
                return
            self._truncated = False
            self._pending_audio = None
            self._capture_chunks.clear()
            self._capture_frames = 0
            pre = self._pre_roll.snapshot()
            if pre.size > 0:
                if pre.size >= self._max_frames:
                    self._capture_chunks.append(pre[-self._max_frames :].copy())
                    self._capture_frames = self._max_frames
                    self._pending_audio = self._assemble_capture()
                    self._recording = False
                    self._truncated = True
                    return
                self._capture_chunks.append(pre)
                self._capture_frames = int(pre.size)
            self._recording = True

    def end(self) -> np.ndarray | None:
        """Finish recording and return 16 kHz mono float32 audio, or None if too short."""
        with self._lock:
            if self._pending_audio is not None:
                audio = self._pending_audio
                self._pending_audio = None
            elif self._recording:
                audio = self._assemble_capture()
                self._recording = False
            else:
                return None

            if audio.size < self._min_frames:
                return None
            return audio

    def cancel(self) -> None:
        """Discard the current or pending truncated utterance without disarming."""
        with self._lock:
            self._recording = False
            self._truncated = False
            self._pending_audio = None
            self._capture_chunks.clear()
            self._capture_frames = 0

    def level(self) -> float:
        """Return RMS loudness of the most recent ``level_window_s`` audio in [0.0, 1.0]."""
        with self._lock:
            if not self._armed:
                return 0.0
            buf = self._level_buf.snapshot()
            if buf.size == 0:
                return 0.0
            rms = float(np.sqrt(np.mean(np.square(buf, dtype=np.float64))))
            if not math.isfinite(rms):
                return 0.0
            return max(0.0, min(1.0, rms))
