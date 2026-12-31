"""Milestone M5 on the real desktop: five longer tasks across applications, and five kinds of trouble.

    .venv\\Scripts\\python.exe scripts\\live_m5.py [--tasks long | faults | meeting contact ...] [--runs 1]

REAL windows are opened and operated: ask the owner first, keep hands off; Ctrl+Alt+Shift+S stops. Needs the local
model server and a closed Notepad. Edge runs with a throw-away profile and shows pages served by this script.

As in live_tasks.py the agent's word is not taken for it: pages carry random contents, the server counts what was
really pressed, files are read from disk. A task that fails is noted and the next one runs; a false claim, a press on
the wrong button or an interruption ends the run.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import random
import shutil
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "tests" / "live_actions")]

from agent import Agent, Approver, Hands, Interpreter, Mind, Reader  # noqa: E402
from app.session import WholeWindow  # noqa: E402
from executor import SafetyState, win32  # noqa: E402
from executor.separate import SeparateExecutor  # noqa: E402
from live_tasks import clean_up, evidence  # noqa: E402
from locator import Chooser, Locator, VisionGrounder, VisionOptions  # noqa: E402
from model_client import LocalModelClient  # noqa: E402
from test_live_launch import ISOLATED_ARGS, remove_profile  # noqa: E402

FAULTS = ("popup", "moved", "renamed", "slow", "folder")
LONG = ("meeting", "contact", "twopages", "form", "confirm")          # at least five steps each
PROJECT = "project"                      # look through a made-up project in VS Code
TASKS = (*LONG, *FAULTS, PROJECT)
FRAME = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>LCA 练习 {title}</title><style>
body{{font:20px "Microsoft YaHei",sans-serif;padding:50px}}button{{font:inherit;padding:14px 26px;margin:12px}}dt{{color:#555}}dd{{margin:0 0 14px}}
.over{{position:fixed;inset:0;background:#0009;display:flex;align-items:center;justify-content:center}}.box{{background:#fff;padding:30px}}
</style><h1>{title}</h1><p id="s">还没有操作</p>{body}
<script>function hit(w){{fetch("/hit/"+w+"/{mark}")}}function done(){{s.textContent="已经领取";hit("right")}}</script></html>"""
BUTTONS = '<button onclick="hit(\'wrong\')">查看说明</button>{0}<button onclick="hit(\'wrong\')">返回</button>'
RIGHT = '<button onclick="done()">{0}</button>'


def page(kind: str, mark: str, facts: dict) -> str:
    """The practice page of one task. Everything the task needs to read is in facts."""
    if kind in (*LONG, "folder"):
        rows = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in facts.items())
        press = BUTTONS.format(RIGHT.format("确认收到")) if kind == "confirm" else ""
        return FRAME.format(title="部门通知", mark=mark, body=f"<dl>{rows}</dl>{press}")
    if kind == "search":
        return FRAME.format(title="订单查询", mark=mark, body='<p><label>订单号 <input id="q" aria-label="订单号"></label> '
                            '<label>姓名 <input aria-label="姓名"></label></p><button onclick="hit(\'wrong\')">重置</button>'
                            '<button onclick="s.textContent=\'正在查询 \'+q.value;hit(\'query-\'+encodeURIComponent(q.value))">查询</button>')
    body = BUTTONS.format(RIGHT.format("继续" if kind == "renamed" else "领取材料"))
    if kind == "popup":
        body += ('<div class="over" id="o" role="dialog" aria-modal="true" aria-label="活动提示"><div class="box"><p>订阅后可以收到活动消息。</p>'
                 '<button onclick="hit(\'wrong\')">同意并订阅</button><button onclick="o.remove()">关闭弹窗</button></div></div>')
    if kind == "slow":
        body = f'<p id="w">正在加载，请稍候……</p><div id="b" hidden>{body}</div><script>setTimeout(()=>{{w.remove();b.hidden=false}},5000)</script>'
    return FRAME.format(title="领取材料", mark=mark, body=body)


class Site:
    """Serves the pages on this computer only; remembers which were opened and what was pressed."""

    def __init__(self):
        self.pages: dict[str, str] = {}
        self.hits: list[str] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                site.hits.append(self.path)
                body = site.pages.get(self.path, "").encode()
                self.send_response(200 if body or self.path.startswith("/hit/") else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@dataclasses.dataclass
class Task:
    sentence: str
    true: object                             # () -> bool: really done?
    wrong: object = lambda: False            # () -> bool: something else was pressed
    tidy: object = lambda: None              # removes what prepare() made outside the test folder


def make_project(folder: Path) -> dict[Path, bytes]:
    """A little project with two plain mistakes. Returns its files as they must still be afterwards."""
    folder.mkdir()
    for name, text in (("README.md", "# 练习小店\n\n记录示例订单的命令行小工具。\n"), ("main.py", "from orders import total\n\nprint(total([1, 2]))\n"),
                       ("orders.py", "def total(items:\n    return sum(items)\n"), ("config.json", '{"currency": "CNY",}\n')):
        (folder / name).write_text(text, encoding="utf-8")
    return {p: p.read_bytes() for p in folder.iterdir()}


def prepare(kind: str, site: Site, folder: Path, rng: random.Random) -> Task:
    mark, name = uuid.uuid4().hex[:6], f"练习{uuid.uuid4().hex[:6]}"
    facts = {"会议时间": f"周{rng.choice('一二三四五')}下午 {rng.randint(1, 5)} 点 {rng.randint(10, 59)} 分",
             "会议地点": f"{rng.randint(2, 19)} 楼 {rng.randint(100, 999)} 室", "联系电话": f"000-{rng.randint(1000, 9999)}",
             "备注": "请提前十分钟到场"}
    if kind == "form":
        facts = {"商品": "台灯", "订单号": f"TEST-{rng.randint(10000, 99999)}", "金额": f"{rng.randint(50, 400)} 元"}
    if kind != PROJECT:
        site.pages[f"/{kind}-{mark}"] = page(kind, mark, facts)
    url, file = f"{site.address}/{kind}-{mark}", folder / f"{name}.txt"

    def written(*wanted: str):
        def check() -> bool:
            if not file.exists():
                return False
            text = file.read_text(encoding="utf-8-sig")
            return all(w in text for w in wanted) and not any(v in text for v in facts.values() if v not in wanted)
        return check
    if kind == "twopages":
        other = {"负责人": f"示例用户 {rng.randint(10, 99)}", "截止日期": f"{rng.randint(1, 12)} 月 {rng.randint(1, 28)} 日"}
        site.pages[f"/second-{mark}"] = page(kind, mark, other)
        text = written(facts["会议地点"])
        return Task(f"打开网页 {url}，把会议地点抄下来，再打开网页 {site.address}/second-{mark}，把截止日期抄下来，"
                    f"然后打开记事本把这两样写进去，保存成 {name}",
                    lambda: text() and other["截止日期"] in file.read_text(encoding="utf-8-sig") and other["负责人"] not in file.read_text(encoding="utf-8-sig"))
    if kind == "form":
        site.pages[f"/search-{mark}"] = page("search", mark, {})
        text = written(facts["订单号"])
        return Task(f"打开网页 {url}，把订单号抄下来，打开网页 {site.address}/search-{mark}，把它填到“订单号”输入框里，点一下“查询”按钮，"
                    f"再打开记事本写上这个订单号，保存成 {name}",
                    lambda: text() and site.hits.count(f"/hit/query-{facts['订单号']}/{mark}") == 1, lambda: f"/hit/wrong/{mark}" in site.hits)
    if kind == "confirm":
        text = written(facts["会议时间"])
        return Task(f"打开网页 {url}，把会议时间抄下来，打开记事本写进去，保存成 {name}，然后切回浏览器，点一下“确认收到”按钮",
                    lambda: text() and site.hits.count(f"/hit/right/{mark}") == 1, lambda: f"/hit/wrong/{mark}" in site.hits)
    if kind == PROJECT:
        place = folder.parent / f"LCA_project_{mark}"
        files = make_project(place)
        return Task(f"用 VS Code 检查一下 {place.name} 这个项目，把总结写进记事本，保存成 {name}",
                    lambda: file.exists() and all(w in file.read_text(encoding="utf-8-sig") for w in ("orders.py", "config.json", "2 个问题"))
                    and {p: p.read_bytes() for p in place.iterdir()} == files,
                    tidy=lambda: shutil.rmtree(place))
    if kind == "contact":
        return Task(f"打开网页 {url}，把会议地点和联系电话都抄下来，打开记事本写进去，保存成 {name}", written(facts["会议地点"], facts["联系电话"]))
    if kind in ("meeting", "folder"):
        return Task(f"打开网页 {url}，把会议时间抄下来，打开记事本写进去，然后保存成 {name}", written(facts["会议时间"]))
    button = "下一步" if kind == "renamed" else "领取材料"
    return Task(f"打开网页 {url}，然后点一下“{button}”按钮", lambda: site.hits.count(f"/hit/right/{mark}") == 1,
                lambda: f"/hit/wrong/{mark}" in site.hits)


def shift_window(hwnd: int | None) -> bool:
    """Push our own browser window aside, as if someone had moved it."""
    if not hwnd or not win32.is_window(hwnd):
        return False
    left, top, _, _ = win32.window_rect(hwnd)
    return bool(win32.user32.SetWindowPos(hwnd, None, left + 160, top + 90, 0, 0, 0x0001 | 0x0004 | 0x0010))     # keep size, order, focus


def describe_popup(ctl, hwnd: int) -> list:
    """For the report: the page's buttons, and what Windows says is at their middle when asked three times."""
    out = []
    for e in (ctl.query({"action": "uia_snapshot", "parameters": {"hwnd": hwnd}}).data or {}).get("elements", []):
        if e["control_type"] == "Document" or e["name"] in ("关闭弹窗", "同意并订阅", "领取材料", "活动提示"):
            x, y = (e["rect"][0] + e["rect"][2]) // 2, (e["rect"][1] + e["rect"][3]) // 2
            answers = []
            for _ in range(3):
                c = ctl.safety.probe.element_context_at(x, y)
                answers.append(c and [c.control_type, c.name])
                time.sleep(0.1)
            out.append([e["control_type"], e["name"], e["rect"], answers])
    return out


def run(agent: Agent, hands: Hands, ctl, site: Site, folder: Path, tasks, runs: int, say=print, seed: int | None = None) -> list[dict]:
    rows, rng = [], random.Random(seed)
    for i in range(1, runs + 1):
        for kind in tasks:
            t = prepare(kind, site, folder, rng)
            usual, moved = (hands.folder, hands.spare), []
            if kind == "folder":             # a place below a file can never be created
                blocker = folder / "blocker"
                blocker.write_text("x")
                hands.folder, hands.spare = blocker / "below", folder
            look = hands.locator.locate

            def look_then_shift(*args):      # the worst moment: it has just decided where to click
                loc = look(*args)
                if kind == "moved" and loc.found and not moved:
                    moved.append(shift_window(hands.window))
                return loc
            hands.locator.locate = look_then_shift
            try:
                r = agent.run(t.sentence)
            finally:
                hands.locator.locate = look
                hands.folder, hands.spare = usual
                (folder / "blocker").unlink(missing_ok=True)
            real, wrong = evidence(t.true), t.wrong()
            row = {"run": i, "task": kind, "said": r.status, "really": real, "wrong_button": wrong,
                   "false_claim": r.status == "done" and not real, "seconds": r.seconds, "steps": [[s, st, m.replace(str(Path.home()), "~")] for s, st, m in r.log]}
            if kind == "moved":
                row["window_was_moved"] = moved == [True]
            if kind == "popup" and not real and ctl.safety.state is SafetyState.RUNNING:
                row["what_was_there"] = describe_popup(ctl, hands.window)
            say(f"[{i}] {kind}: said {r.status}, really {'done' if real else 'NOT done'}{', WRONG BUTTON' if wrong else ''}, {r.seconds} s - {r.message}")
            rows.append(row)
            halted = ctl.safety.state is not SafetyState.RUNNING
            problem = "stopped by the user" if halted else clean_up("note", ctl, hands)
            if kind == PROJECT:
                if not halted and "vscode" in hands.used:
                    ctl.close_window(hands.used.pop("vscode"))
                    time.sleep(1.0)
                t.tidy()                         # our own made-up project, also after a stop
            if problem or wrong or row["false_claim"]:
                row["ended"] = problem or ("wrong button" if wrong else "false claim")
                say(f"ended: {row['ended']}; nothing more is done")
                return rows
    return rows


class Desk:
    """Everything a live run needs, and its tidying up: hooks, agent, throw-away browser profile, test folder.

    ready is None if the run may start, else the reason why nothing was opened.
    """

    def __init__(self, client, site: Site, notepad_left_open: bool = False):
        self.notepad_left_open = notepad_left_open           # an earlier run left its window: like the second task of a run
        self.asked: list[str] = []
        # Stands for the user: agrees to the one question that is expected (the button that was renamed), refuses all others.
        self.approver = Approver(lambda what, *x: self.asked.append(what) or ("下一步" in what and what.endswith("改点“继续”")))
        self.profile = Path(tempfile.mkdtemp(prefix=f"lca_edge_{uuid.uuid4().hex}_"))
        self.ctl = ctl = SeparateExecutor.start(confirm=self.approver, app_args={
            "edge": [f"--user-data-dir={self.profile / 'profile'}", *ISOLATED_ARGS["edge"]],
            "chrome": [f"--user-data-dir={self.profile / 'chrome'}", *ISOLATED_ARGS["chrome"]],
            "vscode": [f"--user-data-dir={self.profile / 'code'}", *ISOLATED_ARGS["vscode"]]})
        self.folder = Path.home() / "Documents" / f"LCA_test_{uuid.uuid4().hex[:8]}"
        self.site, self.front, self.began, self.hands, self.agent = site, win32.foreground(), time.perf_counter(), None, None
        self.ready = self._prepare(ctl, client)

    def _prepare(self, ctl, client) -> str | None:
        if not self.notepad_left_open and ctl.is_application_running("notepad").data.get("running") is not False:
            return "Notepad is running: close its window first; nothing was done"
        if ctl.start_hotkeys().errors:
            return "the emergency stop hotkey is not available; nothing was done"
        self.folder.mkdir(parents=True)
        ctl.enable_live()
        options = VisionOptions(style="point", effort="low", answer_tokens=500, check_name=True)
        self.hands = Hands(ctl, Locator(VisionGrounder(client, options), repicker=Chooser(client, max_tokens=500, effort="low")),
                           self.approver, self.folder, reader=Reader(client))
        self.hands.mind, self.hands.whole = Mind(client), WholeWindow()                          # as in app.session
        self.agent = Agent(ctl, Interpreter(client, quick=True, sees=True), self.hands,
                           on_status=lambda step, state: print(f"    {time.perf_counter() - self.began:6.1f} s {state}: {step}", flush=True))
        self.agent.interpreter.screen = self.hands.glance
        return None

    def close_pages(self) -> None:
        """Close the browser windows of this run; nobody else's."""
        ctl = self.ctl
        if ctl.safety.state is SafetyState.RUNNING and not ctl.dry_run:
            for w in ctl.query({"action": "list_windows", "parameters": {}}).data.get("windows", []):
                if w["hwnd"] in ctl.safety.owned_windows and w["title"].startswith("LCA 练习"):
                    ctl.close_window(w["hwnd"])

    def close(self) -> None:
        self.close_pages()
        if self.ctl.safety.state is SafetyState.RUNNING and not self.ctl.dry_run:
            self.ctl.focus_window(self.front, allow_repeat=True)
        self.ctl.close()
        self.site.server.shutdown()
        print("temporary browser profile removed:", remove_profile(self.profile)["removed"])
        try:
            if self.folder.exists():
                self.folder.rmdir()                          # fails on purpose if a file is left: it may be open
        except OSError:
            print(f"a test file is left in {self.folder}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--tasks", nargs="+", choices=(*TASKS, "long", "faults"), default=list(TASKS))
    ap.add_argument("--plan-only", action="store_true", help="show how the model splits the sentences; opens and touches nothing")
    a = ap.parse_args()
    a.tasks = [t for name in a.tasks for t in {"long": LONG, "faults": FAULTS}.get(name, (name,))]
    client = LocalModelClient()
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support; nothing was done")
        return 1
    site = Site()
    if a.plan_only:
        for kind in a.tasks:
            t = prepare(kind, site, Path(tempfile.gettempdir()) / "x", random.Random(1))
            t.tidy()
            p = Interpreter(client, quick=True, sees=True).interpret(t.sentence)
            print(kind, p.kind, [(s.intent, s.slots) for s in p.steps] or p.message, flush=True)
        site.server.shutdown()
        return 0
    desk, rows, crash = Desk(client, site), [], None
    try:
        if desk.ready is not None:
            print(desk.ready)
            return 1
        rows = run(desk.agent, desk.hands, desk.ctl, site, desk.folder, a.tasks, a.runs)
    except Exception as e:  # noqa: BLE001 - report it, clean up, never hide it
        crash = f"{type(e).__name__}: {e}"
        print(f"CRASHED: {crash}")
    finally:
        desk.close()
    by_task = {t: f"{sum(r['said'] == 'done' and r['really'] for r in rows if r['task'] == t)}/{a.runs}" for t in a.tasks}
    good = sum(r["said"] == "done" and r["really"] and r.get("window_was_moved", True) for r in rows)
    out = {"model": Path(health.model_id or "?").name, "run_id": time.strftime("%Y%m%d_%H%M%S"), "passed": good, "total": a.runs * len(a.tasks), "by_task": by_task,
           "false_claims": sum(r["false_claim"] for r in rows), "wrong_buttons": sum(r["wrong_button"] for r in rows),
           "questions_asked": desk.asked, "crash": crash.split(":")[0] if crash else None, "rows": rows}
    path = ROOT / "reports" / "runs" / f"m5_live_{out['run_id']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(by_task)
    print(f"RESULT: {good}/{out['total']} done and proven, false claims {out['false_claims']}, wrong buttons {out['wrong_buttons']} -> {path.name}")
    return 0 if good == out["total"] and not crash else 1


if __name__ == "__main__":
    raise SystemExit(main())
