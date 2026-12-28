import math

import pytest

from screen.coordinate_mapper import (
    CoordinateError, CoordSpace, Region, crop_to_screen, image_tokens, logical_to_physical,
    model_input_size, model_to_screen, normalize_to_screen, pixels_to_screen, smart_resize,
    validate_coordinates,
)

SCREEN = Region(0, 0, 2560, 1440)


def test_smart_resize_matches_official_examples():
    # official UI-TARS defaults: 2560x1440 is below max_pixels, only rounded to multiples of 28
    assert smart_resize(1440, 2560) == (1428, 2548)
    assert smart_resize(1080, 1920) == (1092, 1932)
    h, w = smart_resize(1440, 2560, max_pixels=2116 * 784)
    assert h % 28 == 0 and w % 28 == 0 and h * w <= 2116 * 784


def test_model_input_size_within_llama_cpp_token_limits():
    w, h = model_input_size(2560, 1440)
    assert (w % 28, h % 28) == (0, 0)
    assert 1024 <= image_tokens(w, h) <= 2116
    assert abs(w / h - 2560 / 1440) < 0.03


def test_normalize_to_screen():
    assert normalize_to_screen(0, 0, SCREEN) == (0, 0)
    assert normalize_to_screen(1000, 1000, SCREEN) == (2560, 1440)
    assert normalize_to_screen(500, 500, SCREEN) == (1280, 720)


def test_pixels_to_screen_resized_image():
    # image of 1484x840 showing the full 2560x1440 screen
    x, y = pixels_to_screen(742, 420, (1484, 840), SCREEN)
    assert (x, y) == (1280, 720)
    x, y = pixels_to_screen(1484, 840, (1484, 840), SCREEN)
    assert (x, y) == (2560, 1440)


def test_pixels_to_screen_secondary_monitor_negative_origin():
    left_monitor = Region(-1920, 0, 1920, 1080)
    assert pixels_to_screen(0, 0, (1932, 1092), left_monitor) == (-1920, 0)
    x, y = pixels_to_screen(966, 546, (1932, 1092), left_monitor)
    assert math.isclose(x, -960) and math.isclose(y, 540)


def test_pixels_to_screen_anisotropic():
    x, y = pixels_to_screen(100, 100, (1000, 500), Region(0, 0, 2000, 2000))
    assert (x, y) == (200, 400)


def test_crop_to_screen_without_resize():
    # crop (2000,0)-(2560,400) of a full-screen capture; point (514,17) inside the crop
    assert crop_to_screen(514, 17, (2000, 0, 2560, 400), SCREEN) == (2514, 17)


def test_crop_to_screen_with_model_resize_and_offset_monitor():
    mon = Region(2560, 0, 1920, 1080)  # second monitor to the right
    # crop 400x200 at (100,50) in capture pixels, sent to model upscaled to 800x400
    x, y = crop_to_screen(400, 200, (100, 50, 500, 250), mon, model_size=(800, 400))
    assert (x, y) == (2560 + 100 + 200, 50 + 100)


def test_crop_to_screen_capture_size_differs_from_region():
    # capture taken at half resolution (e.g. logical pixels at 200% scaling)
    x, y = crop_to_screen(10, 10, (0, 0, 100, 100), Region(0, 0, 2560, 1440), capture_size=(1280, 720))
    assert (x, y) == (20, 20)


def test_model_to_screen_dispatch():
    assert model_to_screen(742, 420, CoordSpace.MODEL_PIXELS, SCREEN, (1484, 840)) == (1280, 720)
    assert model_to_screen(500, 500, CoordSpace.RELATIVE_1000, SCREEN, (1484, 840)) == (1280, 720)
    assert model_to_screen(1280, 720, CoordSpace.CAPTURE_PIXELS, SCREEN, (1484, 840)) == (1280, 720)


def test_logical_to_physical():
    assert logical_to_physical(100, 200, 1.5) == (150, 300)
    with pytest.raises(CoordinateError):
        logical_to_physical(1, 1, 0)


def test_validate_coordinates():
    assert validate_coordinates(2559.4, 1439.4, SCREEN) == (2559, 1439)
    assert validate_coordinates(0, 0, SCREEN) == (0, 0)
    for bad in [(2560, 10), (-1, 10), (10, 1440), (float("nan"), 1), (float("inf"), 1)]:
        with pytest.raises(CoordinateError):
            validate_coordinates(*bad, SCREEN)


def test_region_helpers():
    r = Region.from_ltrb(2514, 0, 2560, 34)
    assert (r.width, r.height) == (46, 34)
    assert r.contains(2537, 17) and not r.contains(2560, 17)
    assert r.center() == (2537, 17)
    with pytest.raises(ValueError):
        Region(0, 0, 0, 10)
