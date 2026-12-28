"""The real microphone as an AudioSource (see recorder.py). Opened by start(), closed by stop(), nothing in between."""
from __future__ import annotations


class Microphone:
    def __init__(self, device: int | None = None, block_s: float = 0.05):
        import sounddevice                # imported only when a microphone is really wanted
        self._sd, self.device, self.block_s = sounddevice, device, block_s
        info = sounddevice.query_devices(device, "input")
        self.name, self.sample_rate = info["name"], int(info["default_samplerate"])
        self._stream = None

    def start(self, callback) -> None:
        if self._stream is not None:
            return
        stream = self._sd.InputStream(samplerate=self.sample_rate, device=self.device, channels=1, dtype="float32",
                                      blocksize=int(self.sample_rate * self.block_s),
                                      callback=lambda data, frames, time, status: callback(data.copy()))
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self._stream = stream

    def stop(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.stop()
            stream.close()
