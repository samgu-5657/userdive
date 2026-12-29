"""What presses on the ball mean, and reading aloud. No window, no sound."""
from __future__ import annotations

import time

import pytest

from app.speaker import Speaker, for_the_ear
from ui import paint
from ui.ball import Presses


def test_every_button_is_where_it_is_drawn():
    for size in (52, 66, 84):
        for left in (False, True):
            w, h = paint.ball_window(size)
            spots = paint.places(size, left)
            for what, (x, y, r) in spots.items():
                assert paint.hit(size, left, x, y) == what and r <= x <= w - r and r <= y <= h - r
            assert paint.hit(size, left, 0, 0) == ""
            assert (spots["task"][0] < spots["mic"][0]) is left
    img = paint.ball(66, "listening", True, True, False, False)
    assert img.size == paint.ball_window(66) and img.getpixel((0, 0))[3] == 0 and img.getpixel((41, 41))[3] == 255


def test_the_task_button_pauses_and_goes_on():
    now = [0.0]
    p = Presses(lambda: now[0])
    p.now("thinking")
    assert p.meaning("task") == "pause" and p.meaning("mic") == "mic" and p.meaning("home") == "home" and p.meaning("") == ""
    p.now("paused")
    now[0] = 5
    assert p.meaning("task") == "go_on"


def test_reaching_for_pause_already_pauses_so_that_click_does_not_go_on():
    now = [0.0]
    p = Presses(lambda: now[0])
    p.now("acting")
    now[0] = 10
    p.now("paused")                                        # the mouse moved towards the ball
    now[0] = 10.5
    assert p.meaning("task") == "paused"
    now[0] = 11.5
    p.now("paused")
    assert p.meaning("task") == "go_on"


# ------------------------------------------------------------------ reading aloud
@pytest.mark.parametrize("text,read", [
    ("完成：已打开 http://127.0.0.1:5/x；已抄下“时间”（13 个字）", "完成：已打开 网页。已抄下时间"),
    (r"已保存到 C:\Users\me\Documents\LCA\会议.txt", "已保存到 会议"), ("已打开 https://example.com/a?b=1", "已打开 example.com")])
def test_addresses_and_paths_are_shortened(text, read):
    assert for_the_ear(text) == read


def test_very_long_results_are_cut():
    assert len(for_the_ear("字" * 1000)) < 330


class Voice:
    def __init__(self):
        self.said, self.hushed, self.ready = [], 0, False

    def say(self, text, rate): self.said.append((text, rate))
    def hush(self): self.hushed += 1
    def done(self): return self.ready


def until(check):
    end = time.monotonic() + 3
    while not check():
        assert time.monotonic() < end
        time.sleep(0.005)


def test_what_the_microphone_hears_while_reading_is_known():
    v = Voice()
    s = Speaker(lambda: v)
    before = time.monotonic()
    assert not s.heard_itself(before)
    s.say("你好", "快")
    assert s.speaking and s.heard_itself(time.monotonic())
    until(lambda: v.said == [("你好", 4)])
    v.ready = True
    until(lambda: not s.speaking)
    assert s.heard_itself(time.monotonic()) and not s.heard_itself(time.monotonic() + 1)       # the last sound still rings
    s.close()


def test_reading_can_be_ended_and_only_the_latest_counts():
    v = Voice()
    s = Speaker(lambda: v)
    s.say("第一")
    until(lambda: v.said)
    s.say("第二")
    until(lambda: len(v.said) == 2)
    s.hush()
    until(lambda: not s.speaking)
    assert v.hushed == 1 and v.said[1][0] == "第二"
    s.close()


def test_without_a_voice_it_stays_silent_and_says_so():
    s = Speaker(lambda: 1 / 0)
    s.say("你好")
    until(lambda: s.problem and not s.speaking)
    s.say("再来")
    assert not s.speaking
