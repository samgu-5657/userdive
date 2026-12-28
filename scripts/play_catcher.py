"""The AI plays the falling-coins game on the real screen: it sees only the picture and uses only the arrow keys.

    .venv\\Scripts\\python.exe scripts\\play_catcher.py [--levels easy normal hard] [--duration 30]

REAL key presses, only into the game window that this script opens (practice/catcher). Ask the owner first; moving the
mouse, pressing a key or Ctrl+Alt+Shift+S stops it. The game writes a record of every step that only the judge reads,
after the game, to count what the player saw wrongly and how long a key took to act.
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from executor import ExecutorConfig, ExecutorController, SafetyState, win32  # noqa: E402
from games.catcher_player import BAR, Player, Scene, see  # noqa: E402

SIZE = (960, 640)                        # inside of the game window
NAMES = {-1: "left", 1: "right"}


class Keys:
    """Holds one arrow key at a time. A refused key press is a problem that ends the game."""

    def __init__(self, ctl):
        self.ctl, self.way, self.changes = ctl, 0, []

    def hold(self, way: int) -> str | None:
        if way == self.way:
            return None
        if self.way:
            self.ctl.key_up(NAMES[self.way])
        self.way = 0
        if way:
            r = self.ctl.key_down(NAMES[way], allow_repeat=True)
            if not r.success:
                return f"key refused: {r.error_code}"
        self.way = way
        self.changes.append((time.perf_counter(), way))
        return None


def judge(seen: list[tuple[float, Scene]], changes: list[tuple[float, int]], steps: list[dict]) -> dict:
    """Compares what was seen with the game's own record (coordinates inside the window). Both run forward in time."""
    at, right, wrong, missed, shown = 0, 0, 0, 0, []
    for t, scene in seen:
        best = None
        for n in range(at, min(at + 40, len(steps))):
            s = steps[n]
            true = [i for i in s["items"]]
            pairs = [min((abs(i["x"] - q.x) + abs(i["y"] - q.y) for i in true if i["kind"] == q.kind), default=999) for q in scene.things]
            basket = abs(s["basket_x"] - scene.basket) if scene.basket is not None else 999
            score = basket + sum(min(p, 60) for p in pairs)
            if best is None or score < best[0]:
                best = (score, n, pairs, true)
        if best is None:
            break
        _, at, pairs, true = best
        shown.append((t, at))
        right += sum(p <= 14 for p in pairs)
        wrong += sum(p > 14 for p in pairs)
        # fully in view and not touching another thing or the basket
        for i in true:
            if BAR + 24 < i["y"] < SIZE[1] - 80 and not any(q.kind == i["kind"] and abs(q.x - i["x"]) + abs(q.y - i["y"]) <= 14 for q in scene.things) \
                    and not any(o is not i and abs(o["x"] - i["x"]) < 40 and abs(o["y"] - i["y"]) < 40 for o in true):
                missed += 1
    lags = []
    for t, way in changes:                # from the key press until a picture could show it
        before = [n for when, n in shown if when <= t]
        if not way or not before:
            continue
        name = NAMES[way]
        effect = next((n for n in range(before[-1], min(before[-1] + 30, len(steps))) if steps[n]["keys"] == [name]), None)
        if effect is not None:
            since = t - max(when for when, n in shown if when <= t)
            lags.append(((effect - before[-1]) / 60 - since) * 1000)
    return {"seen_right": right, "seen_wrong": wrong, "missed": missed, "key_lag_ms": round(statistics.median(lags), 1) if lags else None}


def play_one(ctl, level: str, seed: int, a, folder: Path) -> dict:
    log, summary = folder / f"{level}.jsonl", folder / f"{level}.json"
    game = subprocess.Popen([sys.executable, "-m", "practice.catcher", "--difficulty", level, "--seed", str(seed),
                             "--duration", str(a.duration), "--log", str(log), "--summary", str(summary)],
                            cwd=ROOT, stdout=subprocess.DEVNULL)
    row, keys, seen = {"level": level, "seed": seed}, Keys(ctl), []
    try:
        def window():
            ws = ctl.query({"action": "list_windows", "parameters": {}}).data.get("windows", [])
            return next((w["hwnd"] for w in ws if w["title"].startswith("LCA Catcher")), None)
        end, hwnd = time.monotonic() + 10, None
        while hwnd is None and time.monotonic() < end:
            hwnd = window()
            time.sleep(0.05)
        if hwnd is None:
            return {**row, "outcome": "stopped", "why": "the game window did not appear"}
        ctl.safety.allowed_windows = {hwnd}                  # keys go to the game or nowhere
        ctl.focus_window(hwnd, allow_repeat=True)
        time.sleep(0.5)                                      # the window's opening animation
        left, top, right, bottom = win32.client_rect_screen(hwnd)
        if (right - left, bottom - top) != SIZE:
            return {**row, "outcome": "stopped", "why": f"unexpected window size {right - left} x {bottom - top}"}
        inside = [left, top, *SIZE]

        def look() -> np.ndarray | None:
            if win32.foreground() != hwnd or ctl.safety.state is not SafetyState.RUNNING:
                return None
            shot = ctl.query({"action": "screenshot", "parameters": {"region": inside}})
            return np.asarray(shot.data["capture"].image.convert("RGB")) if shot.success else None

        def look_and_note():
            t, picture = time.perf_counter(), look()
            if picture is not None and len(seen) < 6000:
                seen.append((t, picture[::4, ::4].copy()))   # looked at again after the game
            return picture
        first = look()
        if first is None or (see(first).basket is None) or abs(see(first).basket - SIZE[0] / 2) > 6:
            return {**row, "outcome": "stopped", "why": "the basket is not where it should be; no key was pressed"}
        r = ctl.press("space", allow_repeat=True)
        if not r.success:
            return {**row, "outcome": "stopped", "why": f"key refused: {r.error_code}"}
        p = Player(look_and_note, keys.hold, limit_s=a.duration + 15).play()
        time.sleep(0.3)
        true = json.loads(summary.read_text(encoding="utf-8")) if summary.exists() else {}
        row |= {"outcome": p.outcome, "why": p.why, "seconds": p.seconds, "looks_per_s": round(p.looks / max(p.seconds, 0.1), 1),
                "worst_gap_ms": round(max(p.gaps_ms, default=0), 1), "think_ms": round(statistics.median(p.act_ms), 1) if p.act_ms else None,
                "key_changes": p.key_changes,
                **{k: true.get(k) for k in ("score", "coins_caught", "coins_missed", "catch_rate", "stones_hit", "lives_remaining", "end_reason")}}
    finally:
        keys.hold(0)
        ctl.release_all()
        ctl.safety.allowed_windows = set()
        game.terminate()
        game.wait(5)
    steps = []
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            s = json.loads(line)
        except ValueError:
            continue                                         # the last line of a game that was cut off
        if s.get("type") == "step":
            s["basket_x"] -= inside[0]
            s["items"] = [{**i, "x": i["x"] - inside[0], "y": i["y"] - inside[1]} for i in s["items"]]
            steps.append(s)
    scenes = [(t, see(np.repeat(np.repeat(small, 4, 0), 4, 1))) for t, small in seen[::2]]
    return row | judge([(t, s) for t, s in scenes if not s.finished], keys.changes, steps)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", nargs="+", choices=("easy", "normal", "hard"), default=["easy", "normal", "hard"])
    ap.add_argument("--duration", type=float, default=30.0)
    ap.add_argument("--first-seed", type=int, default=1000)
    a = ap.parse_args()
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=True)
    front, rows = win32.foreground(), []
    try:
        if ctl.start_hotkeys().errors:
            print("the emergency stop hotkey is not available; nothing was done")
            return 1
        ctl.enable_live()
        with tempfile.TemporaryDirectory(prefix="lca_catcher_") as tmp:
            for i, level in enumerate(a.levels):
                r = play_one(ctl, level, a.first_seed + i, a, Path(tmp))
                rows.append(r)
                print(json.dumps(r, ensure_ascii=False), flush=True)
                if r["outcome"] != "finished" or ctl.safety.state is not SafetyState.RUNNING:
                    break
    finally:
        if ctl.safety.state is SafetyState.RUNNING and not ctl.dry_run:
            ctl.safety.allowed_windows = None
            ctl.focus_window(front, allow_repeat=True)
        ctl.close()
    out = {"run_id": time.strftime("%Y%m%d_%H%M%S"), "duration_s": a.duration, "rows": rows}
    path = ROOT / "reports" / "runs" / f"g4_catcher_{out['run_id']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("->", path.name)
    return 0 if len(rows) == len(a.levels) and all(r["outcome"] == "finished" for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
