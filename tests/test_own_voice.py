"""Her own voice for reading aloud. The engine, the loudspeaker and Windows' voice are stand-ins: nothing starts, nothing sounds."""
from __future__ import annotations

import io
import json
import threading
import time
import urllib.error

import numpy as np
import pytest

from app import own_voice as ov
from app.speaker import NoVoice, Speaker


def until(check):
    end = time.monotonic() + 3
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


class Process:
    def __init__(self, command, **how):
        self.command, self.how, self.ended = command, how, None

    def poll(self): return self.ended
    def terminate(self): self.ended = 1


class Reply(io.BytesIO):
    def read1(self, n=-1): return super().read(n)


class Net:
    """The engine's answers. asked: the texts it was given."""

    def __init__(self, sound=b"\1\0" * 24000, up=True):
        self.sound, self.up, self.asked, self.taught = sound, up, [], []

    def __call__(self, request, timeout=0):
        if isinstance(request, str):
            if not self.up:
                raise urllib.error.URLError("not yet")
            return Reply(b"ok")
        assert request.full_url.startswith("http://127.0.0.1:")
        data = json.loads(request.data)
        if request.full_url.endswith("/voices"):
            self.taught.append(data)
            return Reply(b"{}")
        self.asked.append(data["input"])
        return Reply(self.sound)


class Loud:
    def __init__(self): self.pcm, self.stopped, self.aborted, self.closed, self.gate = b"", 0, 0, 0, None

    def write(self, piece):
        if self.gate:
            self.gate.wait(2)
        self.pcm += piece

    def stop(self): self.stopped += 1
    def abort(self): self.aborted += 1
    def close(self): self.closed += 1


class Plain:
    def __init__(self): self.said, self.hushed = [], 0
    def say(self, text, rate): self.said.append(text)
    def hush(self): self.hushed += 1
    def done(self): return True


@pytest.fixture
def engine(tmp_path):
    exe = tmp_path / "tts-server.exe"
    exe.write_bytes(b"")
    made = []

    def popen(command, **how):
        made.append(Process(command, **how))
        return made[-1]
    e = ov.Engine(lambda: (tmp_path / "a", tmp_path / "b"), tmp_path / "logs" / "voice.log", exe=exe, popen=popen, open_url=Net())
    e.made, e.net = made, e._open
    yield e
    e.stop()


def test_the_model_counts_only_when_both_files_are_whole(tmp_path, monkeypatch):
    monkeypatch.setattr(ov, "SIZES", {ov.TALKER: 10, ov.CODEC: 5})
    folder = tmp_path / ov.FOLDER
    folder.mkdir()
    (folder / ov.TALKER).write_bytes(b"x" * 10)
    assert ov.model_files(tmp_path) is None and ov.model_files(tmp_path / "nowhere") is None
    (folder / ov.CODEC).write_bytes(b"x" * 4)                      # half a download
    assert ov.model_files(tmp_path) is None
    (folder / ov.CODEC).write_bytes(b"x" * 5)
    assert ov.model_files(tmp_path) == (folder / ov.TALKER, folder / ov.CODEC)


def test_the_engine_stays_on_this_computer_learns_the_voice_and_warms_up(engine):
    engine.want(True)
    until(lambda: engine.state == "ready")
    command = engine.made[0].command
    assert command[command.index("--host") + 1] == "127.0.0.1" and command[command.index("--device") + 1] == "CPU"
    assert engine.net.taught[0]["name"] == "lingxi" and engine.net.taught[0]["ref_text"] == ov.REF and engine.net.asked == ["好呀。"]
    engine.want(True)
    assert len(engine.made) == 1                                   # one is enough
    engine.want(False)
    assert engine.made[0].ended and engine.state == "off"


def test_nothing_starts_without_the_model_or_the_engine(engine, tmp_path):
    engine._find = lambda: None
    assert not engine.there and not engine.start() and engine.state == "off" and not engine.made
    engine._find, engine._exe = lambda: (tmp_path, tmp_path), tmp_path / "missing.exe"
    assert not engine.start() and not engine.made


def test_an_engine_that_ends_by_itself_is_no_longer_ready(engine):
    engine._open.up = False
    engine.want(True)
    engine.made[0].ended = 3
    until(lambda: engine.state == "failed")
    engine._open.up = True
    assert engine.start()                                          # the next sentence tries again
    until(lambda: engine.state == "ready")
    assert len(engine.made) == 2


def test_read_only_once_it_lets_go_of_the_memory_again(engine, monkeypatch):
    monkeypatch.setattr(ov, "ALONE_S", 0.05)
    assert engine.start()
    until(lambda: engine.state == "off")
    assert engine.made[0].ended


def test_she_speaks_with_her_own_voice_and_says_her_name(engine):
    engine.want(True)
    until(lambda: engine.state == "ready")
    out, plain = Loud(), Plain()
    v = ov.Voices(engine, lambda: ov.OWN, own=ov.OwnVoice(engine, lambda: out), plain=lambda: plain)
    v.say("我是澪汐", 1)
    until(v.done)
    assert engine.net.asked[-1] == "我是灵汐" and out.pcm == engine.net.sound and out.stopped == out.closed == 1 and not plain.said


def test_hush_ends_the_sound_at_once(engine):
    engine.want(True)
    until(lambda: engine.state == "ready")
    out = Loud()
    out.gate = threading.Event()
    v = ov.Voices(engine, lambda: ov.OWN, own=ov.OwnVoice(engine, lambda: out), plain=Plain)
    v.say("很长的一句话", 1)
    time.sleep(0.03)
    v.hush()
    out.gate.set()
    until(lambda: out.closed)
    assert out.aborted == 1 and len(out.pcm) <= 2400               # not more than what was on its way, 50 ms


def test_windows_voice_reads_when_hers_is_not_chosen_not_there_or_not_ready_in_time(engine):
    plain, now = Plain(), [0.0]
    engine._open.up = False
    v = ov.Voices(engine, lambda: ov.PLAIN, plain=lambda: plain, clock=lambda: now[0])
    v.say("一", 1)
    assert plain.said == ["一"] and not engine.made
    v._chosen = lambda: ov.OWN
    v.say("二", 1)
    assert not v.done() and plain.said == ["一"]                    # she is given a moment
    now[0] = ov.PATIENCE_S + 1
    v.done()
    assert plain.said == ["一", "二"]
    engine._find = lambda: None
    engine.stop()
    v.say("三", 1)
    assert plain.said[-1] == "三"


def test_an_engine_that_fails_in_the_sentence_leaves_it_to_windows(engine):
    engine.want(True)
    until(lambda: engine.state == "ready")
    engine.net.sound, plain = b"", Plain()
    v = ov.Voices(engine, lambda: ov.OWN, own=ov.OwnVoice(engine, Loud), plain=lambda: plain)
    v.say("你好", 1)
    until(lambda: v.done() and plain.said)
    assert plain.said == ["你好"]


def test_when_the_processor_is_too_busy_windows_reads_instead(engine):
    engine.want(True)
    until(lambda: engine.state == "ready")
    gate, plain, now = threading.Event(), Plain(), [0.0]

    class Slow(Reply):
        def read1(self, n=-1):
            gate.wait(2)
            return super().read1(n)
    engine.speech = lambda text: Slow(b"\1\0" * 24000)
    out = Loud()
    v = ov.Voices(engine, lambda: ov.OWN, own=ov.OwnVoice(engine, lambda: out), plain=lambda: plain, clock=lambda: now[0])
    v.say("你好", 1)
    assert not v.done() and not plain.said
    now[0] = ov.SOUND_S + 1
    v.done()
    assert plain.said == ["你好"]
    gate.set()
    time.sleep(0.05)
    assert out.pcm == b""                                          # never both at once


def test_after_a_gap_she_waits_for_a_longer_piece(engine, monkeypatch):
    monkeypatch.setattr(ov, "AGAIN_S", 0.5)
    engine.want(True)
    until(lambda: engine.state == "ready")
    out, more = Loud(), threading.Semaphore(0)

    class Slow(Reply):
        def read1(self, n=-1):
            more.acquire(timeout=2)
            return super().read1(9600)                             # 0.2 s
    engine.speech = lambda text: Slow(b"\1\0" * 24000)
    own = ov.OwnVoice(engine, lambda: out)
    own.say("你好", 1)
    more.release()
    time.sleep(0.15)
    assert out.pcm == b""                                          # 0.2 s in hand: too little to begin with
    more.release()
    until(lambda: len(out.pcm) == 19200)
    time.sleep(0.2)                                                # run dry
    more.release()
    time.sleep(0.15)
    assert len(out.pcm) == 19200                                   # 0.2 s in hand: not enough to go on
    for _ in range(5):
        more.release()
    until(own.done)
    assert len(out.pcm) == 48000 and not own.failed


def test_with_no_voice_at_all_the_user_is_told_where_to_get_one(engine):
    engine._find = lambda: None
    s = Speaker(lambda: ov.Voices(engine, lambda: ov.OWN, plain=lambda: 1 / 0))
    s.say("你好")
    until(lambda: s.problem and not s.speaking)
    assert "时间和语言" in s.problem
    s.close()
    with pytest.raises(NoVoice):
        ov.Voices(engine, lambda: ov.OWN, plain=lambda: 1 / 0).say("你好", 1)


@pytest.mark.parametrize("pace", [0.88, 1.2])
def test_the_pace_changes_and_the_pitch_does_not(pace):
    t = np.arange(48000) / 24000
    pcm = (np.sin(2 * np.pi * 300 * t) * 9000).astype("<i2").tobytes()
    s, out = ov.Stretch(pace), b""
    for i in range(0, len(pcm), 3002):                             # as it comes from the engine: in pieces of any size
        out += s.feed(pcm[i:i + 3002])
    out += s.feed(b"", last=True)
    y = np.frombuffer(out, "<i2").astype(float)
    assert len(y) / 48000 == pytest.approx(1 / pace, abs=0.05)
    middle = y[6000:30000]
    assert np.argmax(np.abs(np.fft.rfft(middle))) * 24000 / len(middle) == pytest.approx(300, abs=3)
    assert np.sqrt(np.mean(middle ** 2)) == pytest.approx(9000 / np.sqrt(2), rel=0.06)       # no holes, no lumps
    assert ov.Stretch(1.0).feed(pcm) is pcm
