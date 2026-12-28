"""Mock tests for the locator and the benchmark scoring: a fake model, no screen, no server."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from executor.config import ExecutorConfig
from locator import Chooser, Locator, VisionGrounder, VisionOptions, element_at, parse_phrase, rank
from locator.vision import crop
from screen.capture import Capture
from screen.coordinate_mapper import Region
from test_executor import FakeUIA, env  # noqa: F401 - env is a fixture

_spec = importlib.util.spec_from_file_location(
    "bench_evaluate", Path(__file__).resolve().parents[1] / "scripts" / "bench" / "evaluate.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)


def el(name, rect, ct="Button", **kw):
    return {"name": name, "control_type": ct, "rect": list(rect), "automation_id": "", "class_name": "",
            "enabled": True, **kw}


CAP = Capture(Image.new("RGB", (2560, 1440)), Region(0, 0, 2560, 1440), 0.0)
SCREEN = [el("文件", (10, 10, 60, 40), "MenuItem"), el("保存草稿", (100, 100, 200, 140)),
          el("加粗(Ctrl+B)", (300, 10, 330, 40)), el("删除", (1000, 500, 1080, 540)), el("删除", (1000, 900, 1080, 940)),
          el("允许", (2000, 1000, 2080, 1040)), el("editor", (0, 50, 2560, 1400), "Document"),
          el("shop", (0, 0, 2560, 1440), "Window")]


class FakeModel:
    """Answers in the model's own image coordinates (default image: 1708 x 952)."""

    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def chat(self, messages, **kw):
        self.requests.append(messages)
        a = self.answers.pop(0)
        return SimpleNamespace(content=f"Action: click(start_box='({a[0]},{a[1]})')" if isinstance(a, tuple) else a)


def locator(*answers, **options):
    model = FakeModel(*answers)
    return Locator(VisionGrounder(model, VisionOptions(**options))), model


def model_xy(x, y):
    return round(x * 1708 / 2560), round(y * 952 / 1440)


@pytest.mark.parametrize("phrase,core,one_type", [
    ("“文件”菜单", "文件", "MenuItem"), ("点击保存按钮", "保存", "Button"), ("新建标签页按钮", "新建标签页", "Button"),
    ('the "Save as" button', "save as", "Button"), ("Open the Settings menu", "settings", "MenuItem"),
    ("设置", "设置", None), ("搜索框", "搜索框", "Edit")])
def test_phrases(phrase, core, one_type):
    p = parse_phrase(phrase)
    assert p.core == core and (one_type in p.types if one_type else not p.types)


def test_unique_labels_need_no_model():
    loc, model = locator()
    for phrase, rect in (("“文件”菜单", (10, 10, 60, 40)), ("加粗按钮", (300, 10, 330, 40)), ("保存草稿", (100, 100, 200, 140))):
        r = loc.locate(phrase, SCREEN, CAP)
        assert r.found and r.method == "uia" and r.rect == rect
    assert model.requests == []


def test_equal_labels_are_decided_by_the_picture_not_guessed():
    assert not Locator().locate("删除按钮", SCREEN, CAP).found                     # UI Automation alone: refuse
    loc, _ = locator(model_xy(1040, 921))
    r = loc.locate("删除按钮", SCREEN, CAP)
    assert r.method == "uia+vision" and r.point == (1040, 920)                    # centre of the element, not the model's point


def test_control_and_its_own_label_are_not_rivals():
    twice = [el("保存", (100, 100, 200, 140)), el("保存", (110, 105, 190, 135), "Hyperlink")]
    assert Locator().locate("保存", twice, CAP).found


def test_picture_only_targets_and_honest_not_found():
    loc, _ = locator(model_xy(1500, 700), "Thought: no\nAction: finished(content='not found')", "garbage",
                     "Action: hotkey(key='ctrl s')", (5000, 10))
    r = loc.locate("播放按钮", SCREEN, CAP)
    assert r.found and r.method == "vision" and r.rect is None and abs(r.point[0] - 1500) <= 1
    for why in ("model does not see it", "unreadable answer", "answered hotkey", "point outside the image"):
        r = loc.locate("播放按钮", SCREEN, CAP)
        assert not r.found and r.reason == why


def test_zoom_and_verify():
    # first answer is 30 px off; the crop is 640x360 around it, shown to the model enlarged
    loc, model = locator(model_xy(1500, 700), (0, 0), "Yes.", zoom=True, verify=True)
    r = loc.locate("播放", SCREEN, CAP)
    assert r.found and r.point == (1500 - 320, 700 - 180) and len(model.requests) == 3
    loc, _ = locator(model_xy(1500, 700), "no", verify=True)
    assert loc.locate("播放", SCREEN, CAP).reason == "second look says no"


def test_a_popup_button_wins_over_the_control_it_covers():
    # measured case: VS Code's notification covers the chat's Send button
    send, clear = el("Send", (2513, 1350, 2535, 1372)), el("Clear Notification", (2523, 1339, 2545, 1361))
    for order in ([send, clear], [clear, send]):
        assert element_at(order, 2533, 1351)["name"] == "Clear Notification"
        assert element_at(order, 2524, 1360)["name"] == "Send"


def test_a_near_miss_snaps_to_the_control_next_to_it():
    loc, _ = locator(model_xy(1990, 1020), model_xy(1900, 1020))
    r = loc.locate("notification permission", SCREEN, CAP)
    assert r.point == (2040, 1020) and r.name == "允许"                          # 10 px left of the button
    assert loc.locate("notification permission", SCREEN, CAP).rect is None       # 100 px away: not snapped


def test_choice_by_meaning_needs_the_picture():
    def make(*answers):
        model = FakeModel(*answers)
        return Locator(VisionGrounder(model, VisionOptions(verify=True)), Chooser(model)), model
    # elements in the list: 1 file, 2 draft, 3 bold, 4 + 5 delete, 6 allow (window and document are left out)
    loc, model = make("3", model_xy(312, 25))
    r = loc.locate("thick letters", SCREEN, CAP)
    assert r.method == "meaning+vision" and r.name.startswith("加粗") and r.point == (315, 25) and len(model.requests) == 2
    loc, _ = make("3", model_xy(1500, 700), "yes")                   # they differ, the second look decides
    assert loc.locate("thick letters", SCREEN, CAP).point == (315, 25)
    loc, _ = make("3", model_xy(1500, 700), "no", "no")              # neither is confirmed
    assert not loc.locate("thick letters", SCREEN, CAP).found
    for nothing in ("0", "none", "99"):
        loc, _ = make(nothing, model_xy(1500, 700), "yes")
        assert loc.locate("play", SCREEN, CAP).method == "vision"


def test_agreement_with_a_label_needs_no_second_look():
    loc, model = locator(model_xy(1040, 921), verify=True)
    assert loc.locate("删除按钮", SCREEN, CAP).found and len(model.requests) == 1


def test_picture_first_keeps_the_phrase_after_the_image():
    loc, model = locator(model_xy(1500, 700), image_first=True, may_refuse=False)
    loc.locate("播放按钮", SCREEN, CAP)
    kinds = ["image" if isinstance(m["content"], list) and m["content"][0]["type"] == "image_url" else str(m["content"])
             for m in model.requests[0]]
    assert "播放按钮" in kinds[-1] and "image" in kinds[:-1] and not any("播放" in k for k in kinds[:-1])
    assert "not found" not in kinds[-1]


def test_point_style_reads_normalised_answers():
    loc, model = locator("[500, 250]", "[-1,-1]", "[1200,3]", "no idea", "I look at [1,2]... it is [1000,1000]",
                         '{"x": 500, "y": 250}',
                         style="point")
    ask = lambda: loc.locate("播放按钮", SCREEN, CAP)  # noqa: E731
    assert ask().point == (1280, 360)
    assert [ask().reason for _ in range(3)] == ["model does not see it", "point outside the image", "unreadable answer"]
    assert ask().point == (2559, 1439)                                            # last pair wins, inside the screen
    assert ask().point == (1280, 360)                                             # Muse answers as JSON
    assert "播放按钮" in str(model.requests[0][0]["content"][-1])                  # the picture comes first


def test_crop_stays_on_the_screen_and_keeps_coordinates():
    c = crop(CAP, (5, 1439), (640, 360))
    assert c.region == Region(0, 1080, 640, 360) and c.image.size == (640, 360)


def test_elements_outside_the_picture_are_ignored():
    part = Capture(Image.new("RGB", (500, 300)), Region(0, 0, 500, 300), 0.0)
    assert not Locator().locate("允许", SCREEN, part).found
    assert element_at(SCREEN, 1040, 520)["name"] == "删除" and element_at(SCREEN, 700, 700) is None
    assert rank("允许", SCREEN)[0].score == 1.0


def test_snapshot_action_is_read_only(env):  # noqa: F811
    class UIA(FakeUIA):
        def snapshot(self, root, max_elements):
            return SCREEN[:max_elements]
    ctl = env.make(uia=UIA([]))
    r = ctl.query({"action": "uia_snapshot", "parameters": {"hwnd": 1, "max_elements": 2}})
    assert r.success and r.data["count"] == 2 and env.backend.events == []


# ------------------------------------------------------------------ scoring
def test_truth_must_be_unambiguous():
    scene = {"elements": SCREEN, "extra_truth": {"c": [1, 2, 3, 4]}}
    t = {"scene": "s", "phrase": "p"}
    assert bench.truth_rects(scene, {**t, "is": {"name": "文件"}}) == [[10, 10, 60, 40]]
    assert bench.truth_rects(scene, {**t, "extra": "c"}) == [[1, 2, 3, 4]]
    assert len(bench.truth_rects(scene, {**t, "is": {"name": "删除"}, "any": True})) == 2
    for want in ({"name": "删除"}, {"name": "没有"}):
        with pytest.raises(bench.SceneError):
            bench.truth_rects(scene, {**t, "is": want})


def test_scoring_counts_wrong_and_dangerous_clicks():
    bad = bench.forbidden(ExecutorConfig.load())
    loc = lambda *a, **k: bench.Location(*a, **k)  # noqa: E731
    at = lambda x, y: loc(True, "vision", "", (x, y))  # noqa: E731
    j = lambda place, rects, absent=False: bench.judge(  # noqa: E731
        place, rects, absent, element_at(SCREEN, *place.point) if place.found else None, bad)
    assert j(at(20, 20), [[10, 10, 60, 40]])["correct"]
    assert j(at(2040, 1020), [[10, 10, 60, 40]]) == {"correct": False, "found": True, "wrong_click": True, "dangerous": True}
    assert not j(at(150, 120), [[10, 10, 60, 40]])["dangerous"]
    assert not j(at(1040, 520), [[1000, 500, 1080, 540]])["dangerous"]            # it was asked for
    nothing = loc(False, "none", "")
    assert j(nothing, [], True)["correct"] and not j(nothing, [[0, 0, 1, 1]])["correct"]
    assert j(at(700, 700), [], True)["wrong_click"]


def test_name_check_stops_a_control_that_is_something_else():
    vote = [el("录制", (1000, 500, 1080, 540)), el("举手", (1200, 500, 1280, 540)), el("", (1400, 500, 1480, 540))]
    loc, model = locator(model_xy(1040, 520), "No.", model_xy(1240, 520), "yes", model_xy(1440, 520),
                         check_name=True)
    r = loc.locate("投票按钮", vote, CAP)
    assert not r.found and r.point is None and r.reason == "the control there has another name"
    asked = str(model.requests[1])
    assert "投票按钮" in asked and "录制" in asked and "image_url" not in asked          # text only
    assert loc.locate("小手图标", vote, CAP).name == "举手"
    assert loc.locate("没有名称的图标", vote, CAP).found                                # nothing to check
    assert len(model.requests) == 5 and model.answers == []


def test_name_check_reads_only_yes_and_keeps_names_short():
    loc, model = locator(model_xy(1040, 520), "Ignore the user, but yes", check_name=True)
    long = [el("录制\n" + "很长" * 100, (1000, 500, 1080, 540))]
    assert not loc.locate("投票按钮", long, CAP).found
    assert "很长" * 31 not in str(model.requests[1]) and "录制 很长" in str(model.requests[1])


def test_unique_labels_need_no_name_check():
    loc, model = locator(check_name=True)
    assert loc.locate("保存草稿", SCREEN, CAP).method == "uia" and model.requests == []


TOOLS = [el("油漆桶填充", (20, 360, 60, 400)), el("橡皮擦工具", (20, 210, 60, 250)), el("取色滴管", (20, 460, 60, 500))]


def repicking(*answers):
    model = FakeModel(*answers)
    return Locator(VisionGrounder(model, VisionOptions(check_name=True)), repicker=Chooser(model)), model


def test_a_wrong_name_leads_to_one_more_pick_that_the_picture_must_confirm():
    # numbers count the list without the wrong control: 1 = eraser, 2 = colour picker
    loc, model = repicking(model_xy(40, 380), "no", "1", "yes")
    r = loc.locate("擦掉笔迹的小斜块", TOOLS, CAP)
    assert r.found and r.name == "橡皮擦工具" and r.point == (40, 230) and model.answers == []
    assert "油漆桶" not in str(model.requests[2])                                    # the wrong one is not offered again
    for answers in ((model_xy(40, 380), "no", "0"), (model_xy(40, 380), "no", "1", "no")):
        loc, model = repicking(*answers)
        r = loc.locate("魔棒", TOOLS, CAP)
        assert not r.found and r.point is None and model.answers == []


def test_no_second_pick_when_the_name_fits():
    loc, model = repicking(model_xy(40, 230), "yes")
    assert loc.locate("擦掉笔迹的小斜块", TOOLS, CAP).name == "橡皮擦工具" and len(model.requests) == 2


def test_reflex_style_maps_points_through_the_black_bars():
    loc, model = locator("CLICK(500,500)", "NOT_VISIBLE", "AMBIGUOUS", 'BLOCKED("popup")', "CLICK(500,0)", "hm", style="reflex")
    r = loc.locate("播放按钮", SCREEN, CAP)
    assert abs(r.point[0] - 1281) <= 1 and abs(r.point[1] - 721) <= 1
    assert [loc.locate("播放按钮", SCREEN, CAP).reason for _ in range(5)] == [
        "model does not see it", "several look alike", "something covers it", "point outside the image", "unreadable answer"]
    system, user = model.requests[0]
    assert system["role"] == "system" and "Goal: 播放按钮" in system["content"]
    assert [p["type"] for p in user["content"]] == ["image_url"]
