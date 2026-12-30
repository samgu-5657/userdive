"""The general game player with a scripted model, and the small games themselves. In memory only."""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from games.anygame import AnyGame, Notebook, allowed, load, parse, place, save
from games.eyes import Eyes, difference
from screen.text import Text

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts" / "bench"))
from arena import GAMES  # noqa: E402


class Model:
    def __init__(self, *answers): self.answers, self.asked = list(answers), []

    def chat(self, messages, **kw):
        said = [m["content"] for m in messages if m["role"] == "user"]
        self.asked.append("\n".join(s if isinstance(s, str) else "".join(p.get("text", "") for p in s) for s in said))
        a = self.answers.pop(0)
        return SimpleNamespace(content=a if isinstance(a, str) else json.dumps(a, ensure_ascii=False))


class Counter:
    """A world with one number that keys change."""

    def __init__(self): self.n, self.did = 0, []

    def look(self):
        img = Image.new("RGB", (200, 200), "black")
        ImageDraw.Draw(img).rectangle((0, 0, 20 + 30 * self.n, 100), fill="white")
        return img

    def do(self, move):
        self.did.append(move)
        self.n += move == ["key", "up"]


def turn(do, **more): return {"see": "s", "think": "t", "do": do, "memo": "m", "learned": "", "over": False, **more}


def player(*answers, book=None, **kw):
    w, m = Counter(), Model(*answers)
    return AnyGame(m, w, book or Notebook("G", "win", recalled=True), sleep=lambda s: None, **kw), w, m


@pytest.mark.parametrize("move,ok", [
    (["key", "Up"], ["key", "up"]), (["key", "ArrowLeft"], ["key", "left"]), (["key", "win"], None), (["key", "alt+f4"], None), (["key"], None),
    (["click", 500, 2000], ["click", 500, 1000]), (["click", "a", 1], None), (["click", True, 1], None), (["drag", 1, 2, 3], None), (["drag", 1, 2, 3, 4], ["drag", 1, 2, 3, 4]),
    (["wait", 99], ["wait", 5.0]), (["type", "x"], None), ("up", None), ([], None)])
def test_only_a_few_kinds_of_moves_get_through(move, ok):
    assert allowed(move) == ok


def test_what_a_move_did_is_seen_in_the_picture():
    happened = Eyes(lambda: None).happened
    a, b = Image.new("RGB", (100, 100), "black"), Image.new("RGB", (100, 100), "black")
    assert happened(a, b) == "nothing changed" and difference(a, a) == (0.0, None)
    ImageDraw.Draw(b).rectangle((50, 0, 59, 9), fill="white")
    assert happened(a, b) == "the picture changed between x 500-600, y 0-100"
    assert happened(a, Image.new("RGB", (100, 100), "white")) == "the whole picture changed"


def test_the_first_look_fills_the_notebook_once():
    p, _, m = player({"name": "Snake", "goal": "eat", "kind": "live", "controls": ["arrows"], "rules": ["walls kill"]}, book=Notebook())
    b = p.learn("别撞墙")
    assert (b.name, b.goal, b.kind, b.controls) == ("Snake", "eat", "turns", ["arrows"])        # nothing moves here, whatever the model says
    assert b.rules == ["walls kill"] and p.told == ["别撞墙"]          # what the user says is about this round and not kept
    assert "别撞墙" in m.asked[0] and p.learn() is b and len(m.asked) == 1


def test_results_are_told_and_useless_moves_not_repeated():
    p, w, m = player(turn(["key", "up"], learned="too early to know"), turn(["key", "down"], learned="up makes it bigger"), turn(["key", "down"]), turn(["key", "up"]))
    assert p.move() == "moved" and p.book.rules == []                 # nothing had happened yet from which to learn
    assert p.move() == "nothing" and p.book.rules == ["up makes it bigger"]
    assert '- saw: s | did ["key", "up"] | the picture changed' in m.asked[1] and "Your memo from the last move: m" in m.asked[1]
    assert p.move() == "nothing" and w.did == [["key", "up"], ["key", "down"]]                                    # not pressed again
    assert 'do not choose them again: ["key", "down"]' in m.asked[2]
    assert p.move() == "moved" and not p.dead


def test_a_lost_round_leaves_a_lesson_and_starts_anew():
    p, w, m = player(turn(["key", "up"]), turn(["key", "enter"], over=True), {"result": "lost", "lesson": "keep the corner free"})
    p.move()
    assert p.move() == "over" and p.book.lessons == ["keep the corner free"] and p.book.rounds == 1 and p.results == ["lost"] and p.again == ["key", "enter"] and len(w.did) == 1
    assert not p.past and p.memo == "" and "keep the corner free" in p.book.text()


def test_it_stops_when_told_or_when_it_gets_nowhere():
    stop = [False]
    p, w, _ = player(turn(["key", "up"]), stop=lambda: stop[0])
    stop[0] = True
    assert p.move() == "stopped" and w.did == []
    p, w, _ = player(*[turn(["key", "down"])] * 9)
    assert p.play() == "nowhere" and [d for d in w.did if d[0] == "key"] == [["key", "down"]] and any(d[0] == "click" for d in w.did)      # it felt around as well
    p, w, _ = player("no", "still no")
    assert p.move() == "stuck"
    seen = []
    p, w, _ = player(turn(["key", "up"]), stop=lambda: len(seen) > 0)
    p._ask = lambda *a: seen.append(1) or turn(["key", "up"])          # told to stop while it was thinking
    assert p.move() == "stopped" and w.did == []


def test_the_notebook_is_kept_and_does_not_grow_for_ever(tmp_path):
    b = Notebook("恶魔 轮盘/1", "win")
    for i in range(40):
        b.add("rules", f"rule number {i} says {i * 7}")
    b.add("rules", "rule number 39 says 273")
    assert len(b.rules) == 12 and b.rules[-1] == "rule number 39 says 273"
    save(tmp_path, b.name, b)
    assert load(tmp_path, b.name) == b and load(tmp_path, "other") == Notebook("other")
    next(tmp_path.glob("*.json")).write_text('{"name": 5, "rules": ["a"], "evil": 1}', encoding="utf-8")
    assert load(tmp_path, b.name).rules == ["a"]


def test_json_is_found_in_talk():
    assert parse('well {"a":1} ok') == {"a": 1} and parse("nothing") is None


# ------------------------------------------------------------------ the games are fair
@pytest.mark.parametrize("name", GAMES)
def test_games_are_repeatable_and_can_be_played(name):
    a, b, r, q = GAMES[name](3), GAMES[name](3), random.Random(1), random.Random(1)
    for _ in range(12):
        assert a.look().tobytes() == b.look().tobytes()
        a.do(a.any_move(r)), b.do(b.any_move(q))
    assert 0 <= a.good() <= 1


def test_games_can_be_won():
    g = GAMES["lights"](1)
    for n in range(512):                                              # some set of lamps solves it
        g = GAMES["lights"](1)
        for i in range(9):
            if n >> i & 1:
                g.do(["click", (170 + i % 3 * 105 + 46) * 1000 // 640, (100 + i // 3 * 105 + 46) * 1000 // 480])
        if g.over:
            break
    assert g.good() == 1
    g = GAMES["smallest"](1)
    for _ in range(5):
        g.do(["click", (95 + g.n.index(min(g.n)) * 112) * 1000 // 640, 510])
    assert g.good() == 1 and g.points == 5
    g = GAMES["pairs"](1)
    for c in "ABCDEF":
        for i in [i for i, v in enumerate(g.cards) if v == c]:
            g.do(["click", (70 + i % 4 * 128 + 58) * 1000 // 640, (80 + i // 4 * 128 + 58) * 1000 // 480])
    assert g.good() == 1


def test_when_nothing_gets_better_it_studies_the_whole_record():
    ups = [turn(["key", "up"], see=f"score {i}", last="worse", learned=f"guess {i} about something else") for i in range(6)]
    p, _, m = player(*ups[:5], {"rules": ["up is bad"], "wrong": ["up is good"], "plan": "try down"}, ups[5])
    p.told.append("小心")
    for _ in range(6):
        p.move()
    study = m.asked[5]
    assert "Think like a scientist" in study and "- saw: score 0 | did [" in study and "then: score 1 | worse" in study
    assert "- 小心" in study and p.book.rules[:2] == ["up is bad", "WRONG: up is good"] and "try down" in m.asked[6] and len(p.studied_s) == 1


def test_a_move_that_helps_puts_the_study_off():
    p, _, m = player(*[turn(["key", "up"], last="better" if i % 3 == 0 else "same") for i in range(12)])
    for _ in range(12):
        p.move()
    assert p.studied_s == []


def test_a_board_is_copied_by_the_model_and_calculated_by_the_program():
    g = GAMES["key"](2)

    class Copyist(Model):
        def chat(self, messages, **kw):
            self.asked.append(messages[0]["content"][-1]["text"])
            b = [["@" if (x, y) == g.me else "door" if (x, y) == g.door else "key" if (x, y) == g.item and not g.has else "#" if (x, y) in g.lava else " " for x in range(7)] for y in range(6)]
            return SimpleNamespace(content=json.dumps({"cols": 7, "rows": 6, "first": [0, 0], "last": [1, 1], "over": False, "board": b, "next": "door" if g.has else "key"})[8:])
    m = Copyist()
    p = AnyGame(m, g, Notebook("Key", "key, then door", family="walk"), sleep=lambda s: None)
    while not g.over:
        assert p.move() == "moved"
    assert g.good() == 1 and "The goal: key, then door" in m.asked[0] and len(m.asked) < g.made


def test_lamps_are_pressed_where_they_are_and_doubts_end_the_calculating():
    g = GAMES["lights"](1)
    board = [[str(int(v)) for v in g.on[i * 3:i * 3 + 3]] for i in range(3)]
    copied = {"cols": 3, "rows": 3, "first": [337, 304], "last": [666, 742], "over": False, "board": board}
    p = AnyGame(Model(json.dumps(copied)), g, Notebook("L", "off", family="lamps"), sleep=lambda s: None)
    assert p.move() == "moved" and g.over
    w = Counter()                                                      # here nothing answers to clicks
    p = AnyGame(Model(*[json.dumps(copied)] * 3, turn(["key", "up"])), w, Notebook("L", "off", family="lamps"), sleep=lambda s: None)
    assert [p.move() for _ in range(4)] == ["nothing"] * 3 + ["moved"] and w.n == 1


def test_a_board_that_is_over_or_unreadable_is_left_to_the_model():
    for bad in ({"over": True, "board": [["0"]]}, {"board": [["1", "0"], ["1"]]}, {"board": "x"}):
        p, w, _ = player(json.dumps(bad), turn(["key", "up"]), book=Notebook("L", "off", family="lamps"))
        assert p.move() == "moved" and w.did == [["key", "up"]]


def test_a_conclusion_is_demanded_when_studying_takes_too_long():
    p, _, m = player("I am still thinking about it", 'smallest wins"],"wrong":[],"plan":"take the smallest"}')
    p.record.extend(["a", "b"])
    p.study()
    assert p.book.rules == ["smallest wins"] and p.memo == "take the smallest"


def test_what_the_figure_or_a_box_stands_on_is_remembered():
    p, _, _ = player()
    assert p._where_to([["@", "", "key"], ["", "door", "#"]], "Key") == [["@", " ", "."], [" ", " ", "#"]]
    assert p._where_to([["", "", "key"], ["", "@", "#"]], "door") == [[" ", " ", " "], [" ", "+", "#"]]          # it stands in the door
    assert p._where_to([["", "", "@"], ["", "door", "#"]], "door")[1] == [" ", ".", "#"]
    assert p._where_to([["", "@", ""], ["", "door", "#"]], "key") == [[" ", "@", " "], [" ", " ", "#"]]          # taken: nowhere to go
    assert p._where_to([["mark", "", ""], ["$", "@", ""]], "mark") == [[".", " ", " "], ["$", "@", " "]]
    assert p._where_to([["$", "", ""], ["@", "", ""]], "mark")[0][0] == "*"


def test_what_the_user_says_about_this_round_always_arrives():
    known = Notebook("恶魔轮盘", "活到最后", recalled=True, rules=["a guess that led nowhere"])
    p, _, m = player(turn(["key", "up"]), book=known)
    p.learn("现在一发实弹，两发空包弹")
    assert m.asked == [] and p.book.rules == []                       # nothing is asked again, and old guesses without a finished round are gone
    p.move()
    assert "现在一发实弹，两发空包弹" in m.asked[0]


def test_it_recalls_a_game_by_its_title_once_and_only_if_it_knows_it():
    known = {"known": True, "goal": "活到最后", "rules": ["choose whom to shoot", "a blank on yourself gives another turn"]}
    p, _, m = player(known, turn(["key", "up"]), book=Notebook(), title="Buckshot Roulette")
    p.learn()
    assert "Buckshot Roulette" in m.asked[0] and p.book.turn == ["choose whom to shoot", "a blank on yourself gives another turn"] and p.learn() is p.book and len(m.asked) == 1
    p.move()
    assert "a blank on yourself" in m.asked[1]
    p, _, m = player({"known": False}, {"name": "x", "goal": "y"}, book=Notebook(), title="Zorblax")
    assert p.learn().goal == "y" and p.book.turn == [] and p.book.recalled


def test_an_answer_for_a_picture_that_is_gone_is_not_carried_out_but_its_notes_are_kept():
    p, w, m = player(turn(["key", "down"], see="3 shells: 1 red 2 blue", memo="1 live 2 blank"), turn(["key", "up"]))
    real = p.eyes.outdated
    left = [w.look()]
    p.eyes.outdated = lambda picture, again=False: left.pop() if left else real(picture, again)
    assert p.move() == "moved" and w.did == [["key", "up"]] and "1 live 2 blank" in m.asked[1] and "1 red 2 blue" in m.asked[1]


def test_a_thing_without_readable_text_is_pointed_at():
    p, w, m = player(turn(["click", "庄家"]), {"x": 497, "y": 205}, turn(["click", "the moon"]), {"x": -1, "y": -1})
    p.move()
    assert w.did == [["click", 497, 205]] and 'Where in this picture is "庄家"' in m.asked[1] and '["click", "庄家"]' in p.past[-1][1]
    assert p.move() == "nothing" and len(w.did) == 1 and p.past[-1][2] == "not possible"


def test_a_late_effect_still_counts_and_clicks_beside_a_dead_one_do_not():
    p, w, _ = player(turn(["click", 500, 500]), turn(["click", 510, 495]), turn(["click", 700, 495]))
    assert p.move() == "nothing" and p.move() == "nothing" and w.did == [["click", 500, 500]]
    p.move()
    assert w.did[-1] == ["click", 700, 495]
    p, w, _ = player(turn(["key", "down"]))
    p.sleep = lambda s: setattr(w, "n", 1)                             # it only begins after a moment
    assert p.move() == "moved"


def test_it_plays_on_until_it_wins():
    p, _, _ = player()
    ends, p.again = iter(["lost", "lost", "won", "lost"]), ["key", "enter"]
    p.move = lambda: p.results.append(next(ends)) or "over"
    assert p.play(rounds=50, until_won=True) == "over" and p.results == ["lost", "lost", "won"]


def test_what_the_game_said_is_remembered_after_it_is_gone():
    p, w, m = player(*[turn(["key", "up"])] * 4)
    said = iter([[Text("2 件物品/人。", 500, 850), Text("OK", 1, 1)]])
    p.eyes.texts = lambda picture, _=[]: _ or _.extend(next(said, [])) or list(_)
    p.move()
    p.eyes.texts = lambda picture: []
    p.move()
    p.move()
    assert "said lately" not in m.asked[0] and '"2 件物品/人。" (1 moves ago)' in m.asked[1] and '"2 件物品/人。" (2 moves ago)' in m.asked[2] and '"OK" (' not in m.asked[1]


def test_told_to_win_it_does_not_give_up_at_once():
    p, _, _ = player()
    studied, p.move = [], lambda: "nothing"
    p.study = lambda: studied.append(1)
    assert p.play(until_won=True) == "nowhere" and len(studied) == 5 and p.play() == "nowhere" and len(studied) == 5


def test_a_scene_is_known_again_and_what_worked_there_too(tmp_path):
    p, w, _ = player(turn(["key", "up"], see="an open box"), turn(["key", "up"], see="a glass in the hand"))
    p.move(), p.move()
    save(tmp_path, "G", p.book)
    book = load(tmp_path, "G")                                         # the next evening
    p, w, m = player(turn(["key", "up"]), book=book)
    p.learn()
    p.move()
    assert "You have been in a scene like this before" in m.asked[0] and '- saw: an open box | did ["key", "up"] | the picture changed' in m.asked[0]
    assert "then saw: a glass in the hand" in m.asked[0]
    p, w, m = player(turn(["key", "up"]), book=book)
    p.eyes._look = lambda: Image.new("RGB", (200, 200), "red")
    p.move()
    assert "a scene like this" not in m.asked[0]


class Hidden(Counter):
    """Only one place reacts: to the mouse resting there (shy: only to a click)."""

    def __init__(self, shy=False): super().__init__(); self.shy, self.lit = shy, False

    def look(self):
        img = super().look()
        if self.lit:
            ImageDraw.Draw(img).rectangle((150, 120, 199, 159), fill="red")
        return img

    def do(self, move):
        self.did.append(move)
        there = move[0] in ("hover", "click") and move[1] == 740 and move[2] == 700
        self.lit = there and move[0] == "hover" and not self.shy
        self.n += there and move[0] == "click"


def test_when_nothing_answers_it_feels_for_what_reacts():
    w, m = Hidden(), Model(turn(["wait", 1]))
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None)
    p.idle = 3
    p.move()
    assert "reacts when the mouse rests at: 740,700" in m.asked[0] and not any(d[0] == "click" for d in w.did)
    w, m = Hidden(shy=True), Model()
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None)
    p.idle = 3
    assert p.move() == "moved" and w.did[-1] == ["click", 740, 700] and p.book.ways[-1]["did"] == '["click", 740, 700]' and m.asked == []


def test_it_does_not_feel_around_in_a_menu_or_near_a_way_out():
    w, m = Hidden(), Model(turn(["wait", 1]), turn(["wait", 1]))
    menu = [Text("开始", 500, 500), Text("多人游戏", 500, 600), Text("选项", 500, 700), Text("退出", 500, 800)]
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None, read=lambda picture: menu)
    p.idle = 3
    p.move()
    assert all(d[0] == "wait" for d in w.did)
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None, read=lambda picture: [Text("Quit", 740, 700)])
    p.idle = 3
    p.move()
    assert ["hover", 500, 500] in w.did and ["hover", 740, 700] not in w.did


class Case(Counter):
    """A click on the case takes a thing out, it stands large in front; the next click on a free field puts it down there."""

    def __init__(self): super().__init__(); self.hand, self.down = False, []

    def look(self):
        img = Image.new("RGB", (640, 360), "black")
        d = ImageDraw.Draw(img)
        d.rectangle((270, 150, 370, 250), outline="white")
        for x, y in self.down:
            d.rectangle((x - 15, y - 15, x + 15, y + 15), fill="red")
        if self.hand:
            d.rectangle((300, 160, 350, 240), fill="red")
        return img

    def do(self, move):
        self.did.append(move)
        if move[0] == "click":
            x, y = move[1] * 640 // 1000, move[2] * 360 // 1000
            if self.hand and not 270 <= x <= 370:
                self.hand = self.down.append((x, y)) is not None
            elif 270 <= x <= 370:
                self.hand = True


def test_it_is_told_that_it_held_a_thing_and_put_it_down():
    w, m = Case(), Model(turn(["click", 500, 500]), turn(["click", 150, 400]), turn(["click", 500, 500]))
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None)
    p.move()
    assert "HELD" not in p.past[-1][2]
    p.move()
    assert "is now at 151,40" in p.past[-1][2] and "YOU HELD IT AND PUT IT DOWN THERE" in p.past[-1][2] and "PUT IT DOWN" in p.book.ways[-1]["then"], p.past[-1]
    p.move()
    assert "HELD" not in p.past[-1][2]


def test_the_end_of_a_round_it_has_not_played_is_not_its_result():
    p, w, m = player(turn(["key", "up"], see="Congratulations!", over=True), turn(["key", "up"]), turn(["key", "up"], over=True), {"result": "won", "lesson": "x"},
                     turn(["key", "up"], see="the same end screen", over=True), turn(["key", "up"], over=True), {"result": "lost", "lesson": "y"})
    assert p.move() == "moved" and p.results == [] and w.did == [["key", "up"]]
    assert p.play(rounds=1) == "over" and p.results == ["won"]
    assert p.play(rounds=2) == "over" and p.results[0] == "won" and len(p.results) == 2


def test_the_same_move_again_and_again_is_only_allowed_while_it_helps():
    p, w, _ = player(*[turn(["key", "up"], last="same")] * 7)
    p.study = lambda: None
    assert [p.move() for _ in range(6)] == ["moved"] * 5 + ["nothing"] and w.n == 5
    p, w, _ = player(*[turn(["key", "up"], last="better")] * 6)
    assert [p.move() for _ in range(6)] == ["moved"] * 6


def test_it_is_told_where_it_has_put_things_down_before():
    w, m = Case(), Model(turn(["click", 500, 500]), turn(["click", 150, 400]), turn(["click", 500, 500]), turn(["click", 850, 400]))
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None)
    for _ in range(4):
        p.move()
    assert "If you hold a thing now" not in m.asked[1] and "one of them that is still empty will do: 150,400" in m.asked[3]


def test_questions_never_get_longer_than_the_server_can_hold():
    from agent.persona import CONTEXT, size
    cost = lambda t: 1.2 * size(t)  # noqa: E731
    long = "a long sentence about dealers and shells with 12 numbers, " * 5
    p, _, m = player(turn(["key", "up"]), {"rules": ["x"], "wrong": [], "plan": "y"})
    for i in range(12):
        p.book.rules.append(f"{i} {long}"[:200]), p.book.turn.append(f"{i} {long}"[:200])
        p.past.append((long[:140], '["click", "x"]', long[:200]))
        p.messages[f"{i} {long}"[:80]] = 0
    p.record.extend([f"- move{i} {long}{long}" for i in range(30)])
    p.eyes.moments = [Image.new("RGB", (64, 36), "red")] * 2
    p.move()
    assert cost(m.asked[0]) + 850 + 330 < CONTEXT
    p.study()
    assert cost(m.asked[1]) + 850 + 350 + 300 < CONTEXT and "- move29 " in m.asked[1] and "- move0 " not in m.asked[1]


def test_one_failed_answer_does_not_end_the_game_but_a_dead_server_does():
    from model_client import ModelClientError

    class Shaky(Model):
        def chat(self, messages, **kw):
            if self.answers[0] == "FAIL":
                self.answers.pop(0)
                raise ModelClientError("no")
            return super().chat(messages, **kw)
    p = AnyGame(Shaky("FAIL", turn(["key", "up"])), Counter(), Notebook("G", "win", recalled=True), sleep=lambda s: None)
    assert p.move() == "moved" and p.failed == 0
    p = AnyGame(Shaky(*["FAIL"] * 5), Counter(), Notebook("G", "win", recalled=True), sleep=lambda s: None)
    with pytest.raises(ModelClientError):
        for _ in range(3):
            p.move()


def test_it_reads_once_what_the_things_of_a_scene_are_for():
    said = {"glass": [Text("放大镜", 500, 780), Text("看清下一发子弹。", 500, 830)], None: []}

    class Table(Counter):
        on = None
        other = False

        def look(self):
            img = Image.new("RGB", (640, 360), "navy" if self.other else "black")
            ImageDraw.Draw(img).rectangle((160, 90, 180, 110), fill="white" if self.on else "gray")
            return img

        def do(self, move):
            self.did.append(move)
            self.on = "glass" if move[:3] == ["hover", 260, 300] else None
    w, m = Table(), Model(*[turn(["wait", 1])] * 9)
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None, read=lambda picture: said[w.on])
    p.move(), p.move()
    assert not any(d[0] == "hover" for d in w.did)                     # it may be a film that never comes back
    w.other = True
    p.move()
    w.other = False
    p.move()
    assert p.book.things == ["放大镜: 看清下一发子弹。"] and "放大镜: 看清下一发子弹。" in m.asked[3] and not any(d[0] == "click" for d in w.did)
    w.did.clear()
    w.other = True
    p.move()
    w.other = False
    p.move()
    assert len(p.book.surveyed) == 2 and sum(d[0] == "hover" for d in w.did) == 56      # the other scene has come back as well, the first is not looked through again


def test_only_a_name_with_its_description_is_remembered():
    p, _, _ = player()
    p.remember_thing([Text("庄家", 500, 200), Text("你", 500, 800)])
    p.remember_thing([Text("得分", 100, 100), Text("一共一百二十分", 900, 100)])
    assert p.book.things == []
    p.remember_thing([Text("手铐", 480, 780), Text("庄家下一回合", 485, 830)])
    p.remember_thing([Text("手铐", 480, 780), Text("庄家下一回合无法行动", 485, 830)])
    assert p.book.things == ["手铐: 庄家下一回合无法行动"]


def test_a_lesson_that_leads_nowhere_is_dropped():
    p, w, m = player(turn(["key", "down"]), *[turn(["key", "down"])] * 5, book=Notebook("G", "win", recalled=True, lessons=["corner first", "never shoot"]))
    p.move()
    assert "they may be wrong:\n- corner first\n- never shoot" in m.asked[0]
    p.move(), p.move(), p.move()
    assert p.book.lessons == ["corner first"]


def test_what_it_has_listed_but_never_tried_is_held_out_to_it():
    can = "click shotgun, beer can, 庄家, 你"
    p, w, m = player(*[x for _ in range(4) for x in (turn(["click", "the shotgun"], can=can, last="same"), {"x": 500, "y": 500})], turn(["key", "up"], can=can))
    p.probe = lambda before: False
    for _ in range(5):
        p.move()
    first, last = m.asked[0], m.asked[-1]
    assert "you have not tried here" not in first and "you have not tried here: beer can, 庄家, 你." in last


def test_each_time_it_feels_in_the_gaps_of_the_times_before():
    w, m = Hidden(shy=True), Model()
    p = AnyGame(m, w, Notebook("G", "win", recalled=True), sleep=lambda s: None)
    real = w.do
    w.do = lambda move: real([move[0], 740, 700] if move[1:] == [770, 340] else [move[0], 1, 1])          # only this narrow place reacts
    before = w.look()
    assert not p.probe(before) and not p.probe(before) and p.probe(before) and p.past[-1][1] == '["click", 770, 340]' and p.in_vain == 0
