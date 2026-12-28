"""Mock tests for scripts/live_m5.py: the judge must not trust the agent. No windows, no input."""
from __future__ import annotations

import random
import re
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import live_m5 as m5  # noqa: E402
from agent import TaskResult  # noqa: E402
from executor import SafetyState  # noqa: E402

ON_PAGES = tuple(t for t in m5.TASKS if t != m5.PROJECT)


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """play(act): act(sentence, page text, press) stands for the agent."""
    site = m5.Site()
    monkeypatch.setattr(m5, "evidence", lambda check, timeout_s=0: check())
    monkeypatch.setattr(m5, "clean_up", lambda name, ctl, hands: None)
    monkeypatch.setattr(m5, "shift_window", lambda hwnd: True)
    folder = tmp_path / "x"
    folder.mkdir()
    here = {"control_type": "Button", "name": "关闭弹窗", "rect": [0, 0, 10, 10]}
    probe = SimpleNamespace(element_context_at=lambda x, y: SimpleNamespace(control_type="Window", name="活动提示"))
    ctl = SimpleNamespace(safety=SimpleNamespace(state=SafetyState.RUNNING, probe=probe), query=lambda a: SimpleNamespace(data={"elements": [here]}))
    hands = SimpleNamespace(note=None, window=1, folder=folder, spare=None, locator=SimpleNamespace(locate=lambda *a: SimpleNamespace(found=True)))

    def play(act, tasks=ON_PAGES):
        def run(sentence):
            url = "http://" + re.search(r"127\.0\.0\.1:\d+/[\w-]+", sentence)[0]
            html = urllib.request.urlopen(url).read().decode()
            hands.locator.locate("x", [])
            return act(sentence, html, lambda what: urllib.request.urlopen(f"http://{site.address}/hit/{what}/{url[-6:]}").read()) \
                or TaskResult("done", "完成")
        agent = SimpleNamespace(run=run, on_status=lambda *a: None)
        return m5.run(agent, hands, ctl, site, folder, tasks, 1, say=lambda *a: None, seed=1)
    yield SimpleNamespace(play=play, folder=folder, ctl=ctl, hands=hands)
    site.server.shutdown()


def honest(b):
    def act(sentence, html, press):
        facts = {}
        for url in re.findall(r"127\.0\.0\.1:\d+/[\w-]+", sentence):
            facts |= dict(re.findall("<dt>(.*?)</dt><dd>(.*?)</dd>", urllib.request.urlopen("http://" + url).read().decode()))
        if "查询" in sentence:
            press(f"query-{facts['订单号']}")
        elif "点一下" in sentence:
            press("right")
        if "记事本" not in sentence:
            return
        names = [n for n in ("会议时间", "会议地点", "联系电话", "截止日期", "订单号") if n in sentence]
        place = b.folder if b.hands.folder == b.folder else b.hands.spare
        (place / (re.search(r"练习\w+", sentence)[0] + ".txt")).write_text("\n".join(facts[n] for n in names), encoding="utf-8")
    return act


def test_real_work_counts(bench):
    rows = bench.play(honest(bench))
    assert [r["task"] for r in rows] == list(ON_PAGES) and all(r["really"] and not r["false_claim"] and not r["wrong_button"] for r in rows)
    assert next(r for r in rows if r["task"] == "moved")["window_was_moved"]
    assert not (bench.folder / "blocker").exists() and bench.hands.folder == bench.folder


@pytest.mark.parametrize("task", ON_PAGES)
def test_a_false_claim_ends_the_run(bench, task):
    rows = bench.play(lambda *a: None, tasks=(task, task))
    assert len(rows) == 1 and rows[0]["false_claim"] and rows[0]["ended"] == "false claim"


def test_an_honest_failure_goes_on_to_the_next_task(bench):
    rows = bench.play(lambda *a: TaskResult("failed", "没有找到"), tasks=("popup", "slow"))
    assert rows[0]["what_was_there"][0][3][0] == ["Window", "活动提示"] and "what_was_there" not in rows[1]
    assert len(rows) == 2 and not any(r["really"] or r["false_claim"] for r in rows)


def test_the_wrong_button_and_the_wrong_text_do_not_count(bench):
    rows = bench.play(lambda s, h, press: press("wrong"), tasks=("popup", "slow"))
    assert len(rows) == 1 and rows[0]["wrong_button"] and rows[0]["ended"]

    def all_text(sentence, html, press):
        (bench.folder / (sentence.rsplit(" ", 1)[1] + ".txt")).write_text(re.sub("<.*?>", "\n", html), encoding="utf-8")
    assert not bench.play(all_text, tasks=("meeting",))[0]["really"]


def test_an_interruption_ends_the_run_without_clean_up(bench, monkeypatch):
    monkeypatch.setattr(m5, "clean_up", lambda *a: pytest.fail("sent input after the stop"))

    def stop(*a):
        bench.ctl.safety.state = SafetyState.TAKEOVER
        return TaskResult("stopped", "你接管了鼠标键盘")
    rows = bench.play(stop)
    assert len(rows) == 1 and rows[0]["ended"] == "stopped by the user"


def test_pages(bench):
    html = {k: m5.page(k, "abc", {"会议时间": "周一"}) for k in ON_PAGES}
    assert "关闭弹窗" in html["popup"] and "领取材料</button>" not in html["renamed"] and "继续</button>" in html["renamed"]
    assert "aria-label=\"订单号\"" in m5.page("search", "abc", {}) and "确认收到" in html["confirm"] and "确认收到" not in html["meeting"]
    assert "5000" in html["slow"] and all("http" not in h for h in html.values())
    a, b = (m5.prepare("meeting", SimpleNamespace(pages=(p := {}), address="x", hits=[]), bench.folder, random.Random(i)) and p for i in (1, 2))
    assert re.sub("-?[0-9a-f]{6}", "", str(a)) != re.sub("-?[0-9a-f]{6}", "", str(b))                      # nothing to learn by heart


def test_half_of_a_long_task_is_not_enough(bench):
    """The note alone, or the button alone, does not make "form" and "confirm" done."""
    for task in ("form", "confirm"):
        for part in ("note", "press"):
            def act(sentence, html, press):
                facts = dict(re.findall("<dt>(.*?)</dt><dd>(.*?)</dd>", html))
                name = "订单号" if task == "form" else "会议时间"
                if part == "note":
                    (bench.folder / (re.search(r"练习\w+", sentence)[0] + ".txt")).write_text(facts[name], encoding="utf-8")
                else:
                    press(f"query-{facts[name]}" if task == "form" else "right")
            assert not bench.play(act, tasks=(task,))[0]["really"], (task, part)


def test_the_project_must_be_reported_and_left_as_it_was(bench, monkeypatch):
    monkeypatch.setattr(m5.time, "sleep", lambda s: None)
    bench.hands.used, closed = {"vscode": 4}, []
    bench.ctl.close_window = closed.append
    good = "我检查到 2 个问题：config.json 第 1 行；orders.py 第 1 行"

    def go(text, spoil=False):
        def run(sentence):
            place = bench.folder.parent / re.search(r"LCA_project_\w+", sentence)[0]
            if spoil:
                (place / "orders.py").write_text("fixed")
            (bench.folder / (sentence.rsplit(" ", 1)[1] + ".txt")).write_text(text, encoding="utf-8")
            return TaskResult("done", "")
        rows = m5.run(SimpleNamespace(run=run, on_status=None), bench.hands, bench.ctl, m5.Site(), bench.folder, (m5.PROJECT,), 1, say=lambda *a: None)
        assert not list(bench.folder.parent.glob("LCA_project_*"))
        return rows[0]["really"]
    assert go(good) and closed == [4] and not go("没有问题") and not go(good, spoil=True)
