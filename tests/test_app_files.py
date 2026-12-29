"""Settings, model files and the model server. Small made-up files, a pretended server process, nothing is started."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import pytest

from app import models, server
from app.gguf import NotGguf, read_header
from app.settings import Settings, clean_key, load, save

GB = models.GB


def gguf(path: Path, **values) -> Path:
    """A model file with a header and no weights."""
    def text(s): return struct.pack("<Q", len(s.encode())) + s.encode()
    body = b""
    for key, v in values.items():
        key = key.replace("__", ".")
        if isinstance(v, str):
            body += text(key) + struct.pack("<I", 8) + text(v)
        elif isinstance(v, list):
            body += text(key) + struct.pack("<IIQ", 9, 8, len(v)) + b"".join(text(x) for x in v)
        else:
            body += text(key) + struct.pack("<II", 4, v)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, len(values)) + body)
    return path


def model(path, name="Big One", width=64, blocks=10):
    return gguf(path, general__architecture="llm", tokenizer__words=["a", "bc"], general__name=name, llm__block_count=blocks, llm__embedding_length=width)


def eyes(path, width=64):
    return gguf(path, general__architecture="clip", general__type="mmproj", clip__vision__projection_dim=width)


# ------------------------------------------------------------------ settings
def test_settings_come_back_and_bad_ones_fall_back(tmp_path):
    f = tmp_path / "config" / "local.json"
    s = Settings(model="x.gguf", talk_key="ctrl+shift+f9", ball="大", ball_at=[5, 7], layers={"x.gguf": 12}, speak=True)
    save(s, f)
    assert load(f) == s and not f.with_suffix(".tmp").exists()
    f.write_text(json.dumps({"talk_key": "ctrl+alt+shift+s", "ball": "huge", "strip": "yes", "ball_at": [1], "layers": {"a": "b"}, "new": 1}), encoding="utf-8")
    assert load(f) == Settings()
    f.write_text("{broken", encoding="utf-8")
    assert load(f) == Settings() and load(tmp_path / "none.json") == Settings()


@pytest.mark.parametrize("text,key", [("Shift + Ctrl+v", "ctrl+shift+v"), ("alt＋F5", "alt+f5"), ("v", None), ("ctrl+", None), ("ctrl+a+b", None),
                                      ("ctrl+中", None), ("ctrl+f13", None)])
def test_key_combinations(text, key):
    assert clean_key(text) == key


def test_the_stop_key_cannot_be_the_talk_key():
    assert "急停" in Settings(talk_key="shift+alt+ctrl+S").problems()["talk_key"] and not Settings().problems()


# ------------------------------------------------------------------ model files
def test_header_is_read_and_damage_is_noticed(tmp_path):
    h = read_header(model(tmp_path / "a.gguf"))
    assert h["general.name"] == "Big One" and h["llm.block_count"] == 10 and "tokenizer.words" not in h
    whole = (tmp_path / "a.gguf").read_bytes()
    for bad in (b"", b"PK..", whole[:40], b"GGUF" + struct.pack("<IQQ", 9, 0, 1)):
        (tmp_path / "b.gguf").write_bytes(bad)
        with pytest.raises(NotGguf):
            read_header(tmp_path / "b.gguf")
        assert "没有下载完整" in models.look_at(tmp_path / "b.gguf").problem


def test_models_are_found_once_and_paired_with_their_vision_file(tmp_path):
    new, main = tmp_path / "rocm" / "models", tmp_path / "rocm"
    a = model(new / "sub" / "alpha-7b.gguf")
    model(main / "beta.gguf", width=32)
    eyes(main / "mmproj-other.gguf"), eyes(new / "mmproj-alpha-7b.gguf")
    files = models.find_models([new, main, main, tmp_path / "missing"])
    assert sorted(f.path.name for f in files) == ["alpha-7b.gguf", "beta.gguf", "mmproj-alpha-7b.gguf", "mmproj-other.gguf"]
    by = {f.path.name: f for f in files}
    assert models.vision_for(by["alpha-7b.gguf"], files).path.name == "mmproj-alpha-7b.gguf"
    assert models.vision_for(by["beta.gguf"], files) is None                   # another width: they do not fit
    assert models.vision_for(by["alpha-7b.gguf"], files, str(main / "mmproj-other.gguf")).path.name == "mmproj-other.gguf"
    assert by["alpha-7b.gguf"].path == a and by["alpha-7b.gguf"].usable and not by["mmproj-other.gguf"].usable


def test_a_model_in_parts_is_one_model_and_missing_parts_are_named(tmp_path):
    for i in (1, 2):
        model(tmp_path / f"big-{i:05d}-of-00003.gguf")
    found, = models.find_models([tmp_path])
    assert found.path.name.endswith("00001-of-00003.gguf") and "还缺 1 个" in found.problem and not found.usable


def test_layers_for_the_graphics_card():
    muse = models.ModelFile(Path("m.gguf"), "Muse", "muse-glimmer", 16358746144, 52, 6656)
    see = models.ModelFile(Path("v.gguf"), "v", "clip", 1664293760, 50, 6656, True)
    assert models.layers_that_fit(muse, see, 21458059264) == 50               # as measured on the real card
    assert models.layers_that_fit(muse, see, 24 * GB) == models.ALL_LAYERS and models.layers_that_fit(muse, see, 0) == models.ALL_LAYERS
    assert models.layers_that_fit(muse, see, 4 * GB) == 0


@pytest.mark.parametrize("name,style", [("UI TARS 1.5 7B", "uitars"), ("Open Skydive Reflex 4B", "reflex"), ("Muse", "point"), ("whatever", "point")])
def test_every_model_is_asked_in_its_own_way(name, style):
    assert models.looking(models.ModelFile(Path("x.gguf"), name, "", 1, 1, 1)).style == style


# ------------------------------------------------------------------ server
class Process:
    def __init__(self, dies=False):
        self.dies, self.ended = dies, False

    def poll(self): return 1 if self.dies or self.ended else None
    def terminate(self): self.ended = True
    def wait(self, t): return 0


@pytest.fixture
def make(tmp_path):
    exe = tmp_path / "llama-server.exe"
    exe.write_bytes(b"")

    def go(*, dies=False, log="", others=False):
        started = []

        def popen(args, **kw):
            kw["stdout"].write(log.encode())
            started.append((args, Process(dies)))
            return started[-1][1]

        def ask(path):
            up = others or bool(started and started[-1][1].poll() is None)
            return ({"status": "ok"} if path == "/health" else {"data": [{"id": "C:\\x\\theirs.gguf"}]}) if up else None
        s = server.ModelServer(tmp_path / "logs" / "s.log", popen=popen, ask=ask)
        return s, started, exe, models.ModelFile(tmp_path / "m.gguf", "M", "llm", 1, 1, 1)
    return go


def test_a_model_is_started_exchanged_and_ended(make):
    s, started, exe, m = make()
    assert s.look() == "off" and s.start(exe, m, None, 7) and s.state == "ready" and s.look() == "ready"
    args = started[0][0]
    assert args[args.index("-ngl") + 1] == "7" and args[args.index("--host") + 1] == "127.0.0.1" and "--mmproj" not in args
    see = models.ModelFile(m.path.with_name("v.gguf"), "V", "clip", 1, 1, 1, True)
    assert s.start(exe, m, see, 99) and started[0][1].ended and "--mmproj" in started[1][0]
    s.stop()
    assert started[1][1].ended and s.look() == "off"


@pytest.mark.parametrize("log,says", [("ggml: failed to allocate buffer", "显存不够"), ("unknown model architecture: 'x'", "还不认识"),
                                      ("ROCm error: unspecified launch failure", "计算错误"), ("??", "model_server.log")])
def test_a_failed_start_says_why(make, log, says):
    s, _, exe, m = make(dies=True, log=log)
    assert not s.start(exe, m, None, 1) and s.state == "failed" and says in s.message


def test_somebody_elses_server_is_used_but_never_ended(make):
    s, started, exe, m = make(others=True)
    assert s.look() == "foreign" and s.message == "theirs.gguf"
    assert not s.start(exe, m, None, 1) and not started
    s.stop()
    assert s.state == "foreign"


def test_a_model_that_ends_by_itself_is_noticed(make):
    s, started, exe, m = make()
    s.start(exe, m, None, 1)
    started[0][1].dies = True
    assert s.look() == "failed" and "自己退出" in s.message
    assert not s.start(exe.with_name("none.exe"), m, None, 1) and "没有找到" in s.message


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_memory_of_the_graphics_card_is_a_number():
    assert models.card_memory() >= 0
