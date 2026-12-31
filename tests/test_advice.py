"""Which big model is recommended for a graphics card."""
from pathlib import Path

import pytest

from app import advice
from app.models import ALL_LAYERS, ModelFile, layers_that_fit

GB = 1024 ** 3


@pytest.mark.parametrize("memory, title", [(24, "Qwen4-35B Q3_K"), (19.98, "Qwen4-35B Q3_K"), (16, "Qwen4-35B IQ2_S"), (15.9, "Qwen4-35B IQ2_S"),
                                           (12, "Qwen3.5-9B"), (10, "Qwen3.5-9B"), (8, "Qwen3.5-4B"), (7.99, "Qwen3.5-4B"), (6, "Open-Skydive-Reflex-4B"), (0, "Open-Skydive-Reflex-4B")])
def test_the_recommendation_follows_the_memory_of_the_card(memory, title):
    line = advice.says(int(memory * GB))
    assert title in line and "GB" in line and ("比较慢" in line) == (memory < advice.SMALLEST)


@pytest.mark.parametrize("memory, share", [(19.98, 1.0), (15.9, 0.95), (12, 1.0), (10, 0.95), (7.99, 1.0)])
def test_what_is_recommended_lies_on_the_card(memory, share):
    """By the same reckoning with which the program starts it."""
    p = advice.pick(int(memory * GB))
    kind = "qwen4exp" if p.on_disk else "other"
    model = ModelFile(Path(p.files[0].name), p.title, kind, p.size, 41, 1, table=p.on_disk)
    eyes = ModelFile(Path(p.eyes.name), "", "clip", p.eyes.size, 0, 1, vision=True)
    layers = layers_that_fit(model, eyes, int(memory * GB))
    assert (42 if layers == ALL_LAYERS else layers) / 42 >= share


def test_who_has_the_right_one_is_told_so():
    best = advice.PICKS[0]
    assert "不用换" in advice.says(20 * GB, best.files[0].name) and "推荐" in advice.says(20 * GB, "another.gguf")


def test_a_part_with_another_name_on_the_site_gets_the_name_of_the_second_part():
    for p in advice.PICKS:
        for f in p.files[1:]:
            assert f.save_as == p.files[0].name.replace("00001-of", "00002-of")
        assert all(f.link.startswith("https://huggingface.co/") and f"/{f.name}?" in f.link for f in (*p.files, p.eyes))
