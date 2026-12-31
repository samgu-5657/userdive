"""Which model program for which graphics card. Cards and programs are made up; nothing is started."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import engines, server
from app.engines import Card, Engine
from app.models import ModelFile

GB = 1024 ** 3
RTX = Card("NVIDIA GeForce RTX 4090", "nvidia", 24 * GB)
OLD = Card("NVIDIA GeForce GTX 1080 Ti", "nvidia", 11 * GB)
RX = Card("AMD Radeon RX 7900 XT", "amd", 20 * GB)
ARC = Card("Intel(R) Arc(TM) B580 Graphics", "intel", 12 * GB)
INSIDE = Card("Intel(R) Graphics", "intel", GB // 8)


def program(folder: Path, kind: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "llama-server.exe").write_bytes(b"x")
    (folder / "ggml-base.dll").write_bytes(b"x")
    if kind in engines.LIBRARIES:
        (folder / engines.LIBRARIES[kind]).write_bytes(b"x")
    return folder / "llama-server.exe"


def world(card: Card | None, *, cuda=True, rocm=True):
    """What the programs would answer in a computer with this card."""
    def ask(exe: Path):
        kind = engines.kind_of(exe)
        if kind == "cuda":
            return [("CUDA0", card.name, 24000)] if cuda and card and card.maker == "nvidia" else []
        if kind == "rocm":
            return [("ROCm0", card.name, 20464)] if rocm and card and card.maker == "amd" else []
        return [("Vulkan0", INSIDE.name, 32000), ("Vulkan1", card.name, 20000)] if card else []
    return ask


@pytest.fixture
def every(tmp_path):
    return {"rocm": program(tmp_path, "rocm"), "cuda": program(tmp_path / "cuda", "cuda"), "vulkan": program(tmp_path / "llama-b1-vulkan", "vulkan")}


@pytest.mark.parametrize("card,kind", [(RTX, "cuda"), (RX, "rocm"), (ARC, "vulkan")])
def test_each_card_gets_its_program(tmp_path, every, card, kind):
    e = engines.choose(tmp_path, card, world(card))
    assert (e.exe, e.kind, e.sees) == (every[kind], kind, True)


def test_a_card_the_first_program_cannot_use_goes_to_vulkan(tmp_path, every):
    for card in (OLD, RX):
        e = engines.choose(tmp_path, card, world(card, cuda=False, rocm=False))
        assert e.kind == "vulkan" and e.sees and e.device == "Vulkan1"                # not the built-in graphics, although it claims more memory


def test_one_device_needs_no_choice(tmp_path, every):
    assert engines.choose(tmp_path, RTX, world(RTX)).device == ""


def test_the_wrong_program_alone_says_what_to_get(tmp_path):
    exe = program(tmp_path, "rocm")
    e = engines.choose(tmp_path, RTX, world(RTX))
    assert e == Engine(exe, "rocm", sees=False)
    words = engines.why_not(e, RTX)
    assert "RTX 4090" in words and all(f in words for f in engines.FILES["cuda"]) and "驱动" in words
    assert engines.why_not(engines.choose(tmp_path, RX, world(RX)), RX) == ""


def test_a_program_that_does_not_answer_is_still_used(tmp_path):
    exe = program(tmp_path, "rocm")
    assert engines.choose(tmp_path, RX, lambda exe: None) == Engine(exe, "rocm")
    program(tmp_path / "vulkan", "vulkan")
    assert engines.choose(tmp_path, RX, lambda exe: None if "vulkan" not in str(exe) else [("Vulkan0", RX.name, 20000)]).kind == "vulkan"


def test_without_any_program_the_usual_place_is_named(tmp_path):
    e = engines.choose(tmp_path / "nothing", RX, world(RX))
    assert e.exe == tmp_path / "nothing" / "llama-server.exe" and not e.sees and engines.why_not(e, RX) == ""


def test_an_unknown_card_or_none(tmp_path, every):
    assert engines.choose(tmp_path, None, world(RTX)).kind == "cuda"
    e = engines.choose(tmp_path, None, world(None))
    assert e.kind == "vulkan" and not e.sees


@pytest.mark.parametrize("name,kind", [("NVIDIA GeForce RTX 5070", "cuda"), ("NVIDIA GeForce GTX 1660 SUPER", "cuda"), ("NVIDIA TITAN RTX", "cuda"),
                                       ("NVIDIA GeForce GTX 1080 Ti", "vulkan"), ("NVIDIA GeForce GTX 970", "vulkan"), ("NVIDIA GeForce MX350", "vulkan"),
                                       ("NVIDIA GeForce MX450", "cuda"), ("Quadro P2000", "vulkan"), ("NVIDIA TITAN Xp", "vulkan")])
def test_nvidia_cards_that_cuda_13_has_given_up(name, kind):
    assert engines.wanted(Card(name, "nvidia", 8 * GB)) == kind


def test_what_the_programs_answer_is_read(tmp_path):
    said = b"0.00.1 E something\r\nAvailable devices:\r\n  Vulkan0: AMD Radeon RX 7900 XT (20464 MiB, 19653 MiB free)\r\n  Vulkan1: Intel(R) Graphics (18372 MiB, 17604 MiB free)\r\n"
    run = lambda *a, **k: SimpleNamespace(stdout=said)  # noqa: E731
    assert engines.devices(tmp_path / "x.exe", run) == [("Vulkan0", "AMD Radeon RX 7900 XT", 20464), ("Vulkan1", "Intel(R) Graphics", 18372)]
    assert engines.devices(tmp_path / "x.exe", lambda *a, **k: SimpleNamespace(stdout=b"Available devices:\n  (none)\n")) == []
    assert engines.devices(tmp_path / "x.exe", lambda *a, **k: SimpleNamespace(stdout=b"error: invalid argument")) is None

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("x", 1)
    assert engines.devices(tmp_path / "x.exe", slow) is None and engines.devices(tmp_path / "missing.exe") is None


def test_the_chosen_card_is_told_to_the_server():
    m = ModelFile(Path("m.gguf"), "M", "llm", 1, 1, 1)
    line = server.command(Path("s.exe"), m, None, 5, device="Vulkan1")
    assert line[line.index("--device") + 1] == "Vulkan1" and "--device" not in server.command(Path("s.exe"), m, None, 5)


def test_memory_that_is_only_borrowed_does_not_count(monkeypatch):
    from app import models
    for card, memory in ((INSIDE, 0), (None, 0), (RX, 20 * GB), (ARC, 12 * GB)):
        monkeypatch.setattr(models, "best_card", lambda c=card: c)
        assert models.card_memory() == memory


def test_the_guide_names_the_files_for_this_card(tmp_path, monkeypatch):
    from app.settings import Settings
    from bridge import ready
    program(tmp_path, "rocm")
    monkeypatch.setattr(engines, "best_card", lambda: RTX)
    s = Settings(server_folder=str(tmp_path), speech_folder=str(tmp_path / "speech"))
    chosen = engines.choose(tmp_path, RTX, world(RTX))
    step = next(x for x in ready.steps(s, [], None, windows=True, engine=chosen) if x["id"] == "server")
    assert not step["done"] and "RTX 4090" in step["words"] and step["where"] == str(tmp_path / "cuda") and step["link"] == engines.RELEASE
    program(tmp_path / "cuda", "cuda")
    chosen = engines.choose(tmp_path, RTX, world(RTX))
    assert next(x for x in ready.steps(s, [], None, windows=True, engine=chosen) if x["id"] == "server")["done"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_can_be_asked():
    now = engines.cards()
    assert all(c.name and c.memory >= 0 for c in now) and [c.memory for c in now] == sorted((c.memory for c in now), reverse=True)
