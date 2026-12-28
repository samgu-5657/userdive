"""Unit tests for scripts/bench/game_scenes.py across all 6 scene kinds and 20 seeds each."""
from __future__ import annotations

import re
import numpy as np
import pytest

from scripts.bench.game_scenes import HEIGHT, KINDS, QUESTION_TYPES, WIDTH, scene, scene_with_data


def _inside_canvas(box: tuple[int, int, int, int]) -> bool:
    x0, y0, x1, y1 = box
    return 0 <= x0 < x1 <= WIDTH and 0 <= y0 < y1 <= HEIGHT


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0


def _important_object_pairs(kind: str, objects: dict[str, tuple[int, int, int, int]]) -> list[tuple[str, str]]:
    """Return pairs of foreground objects that must not overlap each other."""
    skip = {"platform", "road", "inventory_panel", "shop_panel"}
    keys = [k for k in objects if k not in skip]
    pairs = []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            pairs.append((keys[i], keys[j]))
    return pairs


@pytest.mark.parametrize("kind", KINDS)
def test_20_seeds_per_kind(kind: str) -> None:
    seen_hashes: set[bytes] = set()
    for seed in range(20):
        img, questions, meta = scene_with_data(kind, seed)
        assert img.size == (WIDTH, HEIGHT)
        assert img.mode == "RGB"
        assert len(questions) >= 8

        reasoning_count = sum(1 for q in questions if q.get("reasoning"))
        absent_count = sum(1 for q in questions if q["type"] == "不存在")
        assert reasoning_count >= 2, f"{kind} seed={seed} needs >= 2 reasoning questions"
        assert absent_count >= 1, f"{kind} seed={seed} needs >= 1 absent question"

        for q in questions:
            assert q["type"] in QUESTION_TYPES
            assert q["question"].strip()
            assert re.search(q["pattern"], q["answer"]) is not None, (
                f"Pattern {q['pattern']!r} failed to match answer {q['answer']!r} for {kind} seed={seed}"
            )
            if q["type"] == "不存在":
                assert q["answer"] == "没有"

        # Every object and text box must stay inside 1280x720.
        for name, box in meta["objects"].items():
            assert _inside_canvas(box), f"{kind} seed={seed} object {name} out of bounds: {box}"
        for tb in meta["text_boxes"]:
            assert _inside_canvas(tb), f"{kind} seed={seed} text out of bounds: {tb}"

        # Important foreground objects must not overlap.
        for a_name, b_name in _important_object_pairs(kind, meta["objects"]):
            assert not _overlaps(meta["objects"][a_name], meta["objects"][b_name]), (
                f"{kind} seed={seed} overlap between {a_name} {meta['objects'][a_name]} "
                f"and {b_name} {meta['objects'][b_name]}"
            )

        seen_hashes.add(np.asarray(img).tobytes()[:4096] + str(questions).encode("utf-8"))

    # Random seeds must produce varied scenes.
    assert len(seen_hashes) > 1


@pytest.mark.parametrize("kind", KINDS)
def test_deterministic_by_seed(kind: str) -> None:
    img1, q1 = scene(kind, 99)
    img2, q2 = scene(kind, 99)
    assert np.array_equal(np.asarray(img1), np.asarray(img2))
    assert q1 == q2


def test_unknown_kind_raises() -> None:
    with pytest.raises(ValueError):
        scene("not_a_real_kind", 1)
