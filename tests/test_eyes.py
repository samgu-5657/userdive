"""The eyes of the general game player, and reading texts in pictures. Drawn pictures and scripted readers only."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from games.anygame import AnyGame, Notebook, place
from games.eyes import Eyes, new_things, roughly
from screen.text import Text, TextReader, alike, news, together

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts" / "bench"))
from dark_table import DarkTable  # noqa: E402

T = lambda text, x=500, y=500: Text(text, x, y)  # noqa: E731


# ------------------------------------------------------------------ texts
def test_words_become_buttons_not_whole_lines():
    words = [[0, "开", 100, 10, 20, 20], [0, "始", 121, 10, 20, 20], [0, "NEW", 400, 10, 50, 20], [0, "GAME", 460, 10, 60, 20], [1, "·", 5, 90, 5, 5]]
    assert together(words, 1000, 100) == [Text("开始", 120, 200), Text("NEW GAME", 460, 200)]


def test_the_same_text_misread_is_the_same_text_but_another_number_is_not():
    assert alike("选项", "选顶") and alike("BUCKSHOT", "BICKSHOT") and alike("New Game", "newgame")
    assert not alike("Score 12", "Score 13") and not alike("庄家", "开始") and not alike("你", "我")
    assert news([T("选项"), T("退出")], [T("选顶"), T("你")]) == ([T("你")], [T("退出")])


def test_without_a_recogniser_there_is_simply_no_text():
    r = TextReader([sys.executable, "-c", "print('none')"])
    assert r(Image.new("RGB", (50, 50))) == [] and r(Image.new("RGB", (50, 50))) == []
    r.close()


def test_the_reader_talks_to_its_helper_and_ends_it():
    helper = "import sys\nprint('ready', flush=True)\nfor line in sys.stdin: print('[[0,\"OK\",40,20,20,10]]', flush=True)"
    r = TextReader([sys.executable, "-c", helper])
    assert r(Image.new("RGB", (100, 100))) == [Text("OK", 500, 250)] == r(Image.new("RGB", (100, 100)))
    p = r._process
    r.close()
    assert p.poll() is not None


def test_a_click_on_a_text_goes_to_its_middle():
    texts = [T("开始", 498, 670), T("多人游戏", 500, 716)]
    assert place(["click", "开始"], texts) == ["click", 498, 670] and place(["click", "多人模戏"], texts) == ["click", 500, 716]
    assert place(["click", "Enter"], [T("ENTER NAME:")]) == ["click"] and place(["click", "New Game"], [T("> New Game <", 7, 8)]) == ["click", 7, 8]
    assert place(["click", "设置"], texts) == ["click"] and place(["click", "庄家", 497, 208], texts) == ["click", 497, 208] and place(["key", "up"], texts) == ["key", "up"]


# ------------------------------------------------------------------ a scene that never stands still
@pytest.fixture
def scene():
    t = [0.0]
    g = DarkTable(1, clock=lambda: t[0])
    g.shells = [True, False, False]

    def at(place_, s):
        g.place, t[0] = place_, s
        return g.look()
    return at


def test_sway_and_grain_are_no_change_but_a_choice_is(scene):
    table = scene("table", 0)
    assert max(roughly(table, scene("table", s / 2))[0] for s in range(12)) < 0.01 < roughly(table, scene("shells", 2.2))[0]
    found = new_things(table, scene("choice", 2.2))
    assert len(found) == 2 and all(abs(x - 495) < 20 for x, _ in found) and sorted(round(y, -2) for _, y in found) == [200, 800], found


def test_a_restless_scene_counts_as_settled(scene):
    n = iter(range(1000))
    eyes = Eyes(lambda: scene("table", next(n) * 0.12), sleep=lambda s: None)
    eyes.settled(60)
    assert eyes.restless and next(n) < 20
    assert eyes.happened(scene("table", 0), scene("table", 1.5)).startswith("nothing changed but")


def eyes_reading(*readings):
    """Every look is another picture; the texts come from the list, the last one stays."""
    left = list(readings)
    e = Eyes(lambda: Image.new("RGB", (64, 36), (len(left), 0, 0)), lambda p: left.pop(0) if len(left) > 1 else left[0], sleep=lambda s: None)
    e.restless = True
    return e


def test_a_text_that_is_not_read_every_time_is_no_news():
    e = eyes_reading([T("BUCKSHOT", 500, 200), T("开始", 500, 600)], [T("BICKSH0T", 500, 200)], [T("开始", 500, 600)], [T("RUCKSCHO", 505, 203), T("开始", 500, 600)])
    picture = e.look()
    e.begin(picture)
    for _ in range(3):
        e._read_at = 0.0
        e.notice(e.look())
    assert e.outdated(picture) is None


def test_a_text_that_comes_up_while_it_thinks_makes_the_thought_out_of_date():
    e = eyes_reading([T("等待", 500, 200)], [T("等待", 500, 200)], [T("等待", 500, 200), T("轮到你了", 500, 700)])
    picture = e.look()
    e.begin(picture)
    for _ in range(4):
        e._read_at = 0.0
        e.notice(e.look())
    assert e.outdated(picture) is not None and e.passing == ["轮到你了"]


# ------------------------------------------------------------------ the eyes stay open while the model thinks
class Slow:
    """A model that thinks until it is told to stop."""

    def __init__(self): self.cancelled = threading.Event()

    def stream_chat(self, messages, **kw):
        def result():
            self.cancelled.wait(5)
            return SimpleNamespace(content="", error=None, cancelled=True)
        return SimpleNamespace(result=result, cancel=self.cancelled.set)


def test_a_thought_ends_at_once_when_the_user_wants_the_mouse_back():
    m, stop, t0 = Slow(), [], time.monotonic()
    p = AnyGame(m, SimpleNamespace(look=lambda: Image.new("RGB", (64, 36))), Notebook("G", "win", recalled=True), stop=lambda: len(stop) > 0 or stop.append(1) is not None)
    stop.clear()
    threading.Timer(0.3, lambda: stop.append(1)).start()
    p.stop = lambda: len(stop) > 0
    assert p.move() == "stopped" and time.monotonic() - t0 < 3 and m.cancelled.is_set()


def test_a_window_that_is_gone_ends_the_thought_with_its_reason():
    m, looks = Slow(), []

    def look():
        looks.append(1)
        if len(looks) > 4:
            raise RuntimeError("the window is gone")
        return Image.new("RGB", (64, 36))
    p = AnyGame(m, SimpleNamespace(look=look), Notebook("G", "win", recalled=True))
    with pytest.raises(RuntimeError, match="the window is gone"):
        p.move()


def test_what_is_new_is_shown_enlarged():
    a = Image.new("RGB", (1000, 1000), "black")
    b = a.copy()
    ImageDraw.Draw(b).rectangle((400, 400, 499, 599), fill="white")
    close = Eyes.close_up(a, b)
    assert 120 <= close.width <= 200 and 240 <= close.height <= 320 and close.getpixel((close.width // 2, close.height // 2)) == (255, 255, 255)
    assert Eyes.close_up(a, a) is None and Eyes.close_up(a, Image.new("RGB", (1000, 1000), "white")) is None


def test_a_latch_that_opens_is_seen_where_the_click_went():
    a = Image.new("RGB", (2560, 1440), "black")
    ImageDraw.Draw(a).rectangle((860, 1100, 900, 1140), fill="gray")
    b = a.copy()
    ImageDraw.Draw(b).rectangle((860, 1090, 900, 1115), fill="white")
    eyes = Eyes(lambda: a)
    assert eyes.happened(a, b).startswith("nothing")                    # half a thousandth of the picture
    assert eyes.happened(a, b, (344, 777)).startswith("something small changed right where you clicked") and eyes.happened(a, b, (700, 300)).startswith("nothing")


def test_flashing_lights_are_not_the_result_of_a_click():
    def lit(level, door=False):
        img = Image.new("RGB", (640, 360), "black")
        d = ImageDraw.Draw(img)
        d.rectangle((400, 0, 639, 359), fill=(0, 0, level))
        if door:
            d.rectangle((0, 0, 380, 359), fill="white")
        return img
    eyes = Eyes(lambda: lit(0))
    base = lit(0)
    eyes.begin(base)
    for level in (90, 0, 120):
        eyes._read_at = 0.0
        eyes.notice(lit(level), untouched=True)
    assert eyes.happened(base, lit(100)).startswith("nothing changed") and eyes.happened(base, lit(100), (800, 500)).startswith("nothing changed")
    assert not eyes.happened(base, lit(100, door=True)).startswith("nothing")


def test_what_a_click_sets_in_motion_is_not_taken_for_the_scenes_own():
    before, after = Image.new("RGB", (640, 360), "black"), Image.new("RGB", (640, 360), "black")
    ImageDraw.Draw(after).rectangle((100, 100, 500, 300), fill="white")
    frames = [before, *[Image.new("RGB", (640, 360), (40 * i,) * 3) for i in range(1, 5)], after]
    eyes = Eyes(lambda: frames.pop(0) if len(frames) > 1 else frames[0], sleep=lambda s: None)
    eyes.begin(before)
    real = eyes.notice
    eyes.notice = lambda p, untouched=False: (setattr(eyes, "_read_at", 0.0), real(p, untouched))
    assert not eyes.happened(before, eyes.settled()).startswith("nothing")
