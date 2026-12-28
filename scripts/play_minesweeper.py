"""The AI plays Minesweeper on the real screen: it sees only the picture and uses only the mouse.

    .venv\\Scripts\\python.exe scripts\\play_minesweeper.py --games 3 [--difficulty intermediate] [--theme dark]

REAL mouse clicks, only inside the game window that this script opens (practice/minesweeper). Ask the owner first;
moving the mouse or Ctrl+Alt+Shift+S stops it. The game writes its true state to a file that only the judge reads,
to count every cell the player saw wrongly.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from executor import ExecutorConfig, ExecutorController, SafetyState, win32  # noqa: E402
from games.minesweeper_player import Player  # noqa: E402

THEMES, SIZES = ("classic", "dark", "color"), ("small", "medium", "large")


class Judge:
    """Compares what the player read before each click with the game's own record."""

    def __init__(self, path: Path):
        self.path, self.cells, self.wrong = path, 0, 0

    def truth(self) -> dict | None:
        for _ in range(20):                                  # the game replaces the file while we may be reading it
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                time.sleep(0.01)
        return None

    def compare(self, board) -> None:
        t = self.truth()
        if t and board:
            pairs = [(a, b) for x, y in zip(board, t["board"]) for a, b in zip(x, y)]
            self.cells += len(pairs)
            self.wrong += sum(a != b for a, b in pairs)


def play_one(ctl, seed: int, a, theme: str, size: str, folder: Path) -> dict:
    record = folder / f"truth_{seed}.json"
    game = subprocess.Popen([sys.executable, "-m", "practice.minesweeper", "--seed", str(seed), "--theme", theme, "--size", size,
                             "--difficulty", a.difficulty, "--truth", str(record)], cwd=ROOT)
    row = {"seed": seed, "theme": theme, "size": size}
    try:
        def window():
            ws = ctl.query({"action": "list_windows", "parameters": {}}).data.get("windows", [])
            return next((w["hwnd"] for w in ws if w["title"].startswith("LCA Minesweeper")), None)
        end, hwnd = time.monotonic() + 10, None
        while hwnd is None and time.monotonic() < end:
            hwnd = window()
            time.sleep(0.05)
        if hwnd is None:
            return {**row, "outcome": "stopped", "why": "the game window did not appear"}
        ctl.safety.allowed_windows = {hwnd}                  # every click outside the game is refused
        ctl.focus_window(hwnd, allow_repeat=True)
        judge, corner = Judge(record), [0, 0]

        def look():
            if win32.foreground() != hwnd:
                return None
            r = ctl.query({"action": "screenshot", "parameters": {"hwnd": hwnd}})
            if not r.success:
                return None
            cap = r.data["capture"]
            corner[:] = cap.region.left, cap.region.top
            return cap.image

        def click(x: int, y: int) -> str | None:
            r = ctl.click(x + corner[0], y + corner[1], allow_repeat=True)
            return None if r.success else f"click refused: {r.error_code}"
        r = Player(look, click, on_board=judge.compare).play()
        true = judge.truth() or {}
        return {**row, "outcome": r.outcome, "true_status": true.get("status"), "why": r.why, "clicks": r.clicks,
                "guesses": r.guesses, "lost_on_guess": r.lost_on_guess, "risk_taken": r.risk_taken, "seconds": r.seconds,
                "cells_read": judge.cells, "cells_wrong": judge.wrong}
    finally:
        ctl.safety.allowed_windows = set()
        game.terminate()
        game.wait(5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=3)
    ap.add_argument("--first-seed", type=int, default=1000)
    ap.add_argument("--difficulty", choices=("beginner", "intermediate"), default="beginner")
    ap.add_argument("--theme", choices=THEMES, help="default: a different one each game")
    a = ap.parse_args()
    ctl = ExecutorController(ExecutorConfig.load(), dry_run=True)
    front, rows = win32.foreground(), []
    try:
        if ctl.start_hotkeys().errors:
            print("the emergency stop hotkey is not available; nothing was done")
            return 1
        ctl.enable_live()
        with tempfile.TemporaryDirectory(prefix="lca_mines_") as tmp:
            for i in range(a.games):
                r = play_one(ctl, a.first_seed + i, a, a.theme or THEMES[i % 3], SIZES[(i + 1) % 3], Path(tmp))
                rows.append(r)
                print(f"[{i + 1}] {r['theme']}/{r['size']}: {r['outcome']} {r.get('why', '')} - {r.get('clicks')} clicks, "
                      f"{r.get('guesses')} guesses, {r.get('seconds')} s, cells wrong {r.get('cells_wrong')}/{r.get('cells_read')}",
                      flush=True)
                if r["outcome"] == "stopped" or ctl.safety.state is not SafetyState.RUNNING:
                    break
    finally:
        if ctl.safety.state is SafetyState.RUNNING and not ctl.dry_run:
            ctl.safety.allowed_windows = None
            ctl.focus_window(front, allow_repeat=True)
        ctl.close()
    out = {"run_id": time.strftime("%Y%m%d_%H%M%S"), "difficulty": a.difficulty, "games": a.games,
           "won": sum(r["outcome"] == "won" and r["true_status"] == "won" for r in rows),
           "lost_without_guess": sum(r["outcome"] == "lost" and not r["lost_on_guess"] for r in rows),
           "cells_read": sum(r.get("cells_read", 0) for r in rows), "cells_wrong": sum(r.get("cells_wrong", 0) for r in rows), "rows": rows}
    path = ROOT / "reports" / "runs" / f"g3_minesweeper_{out['run_id']}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in out.items() if k != "rows"}, "->", path.name)
    return 0 if len(rows) == a.games and out["cells_wrong"] == 0 and out["lost_without_guess"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
