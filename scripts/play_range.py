"""The AI shoots at the heads of the practice range on the real screen: it sees only the picture and uses only the mouse.

    .venv\\Scripts\\python.exe scripts\\play_range.py [--speeds slow medium fast] [--count 30] [--move]

REAL mouse movements and clicks, only while the window that this script opens (practice/range3d) is in front. Ask the owner first;
moving the mouse, pressing a key or Ctrl+Alt+Shift+S stops it. The range keeps its own record; it is the judge, read after the game.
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
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from executor import ExecutorConfig, ExecutorController, SafetyState, win32  # noqa: E402
from games.aim_player import AimPlayer  # noqa: E402
from screen.text import TextReader  # noqa: E402

SIZE = (1280, 720)                       # inside of the window
HEAD, EDGE, PANEL = (249, 115, 22), (255, 237, 213), (30, 41, 59)
BAR = 54                                 # the line of text at the top


def ended(picture: np.ndarray) -> bool:
    """A panel covers the middle: start, pause or the end."""
    return all(np.abs(picture[y:y + 8, x:x + 8].astype(int) - PANEL).max() <= 4 for x, y in ((380, 200), (890, 200), (380, 500), (890, 500)))


def put_back_by_the_game(safety, pos: tuple[int, int], centre: tuple[int, int]) -> bool:
    """The range puts the cursor back into the middle of its window after every movement, as games with a free view do. Only this one
    place is told to the safety check as known; the owner has agreed to that for this script (2026-12-29). Any other place is
    still taken for the user's hand, and the hooks that watch the real mouse and keyboard are not touched."""
    if safety.state is not SafetyState.RUNNING or max(abs(pos[0] - centre[0]), abs(pos[1] - centre[1])) > 1:
        return False
    safety.note_cursor(pos)
    return True


def wait_until_put_back(safety, centre: tuple[int, int], where=win32.cursor_pos, at_most_s: float = 0.05) -> bool:
    """The range needs a moment for it after a movement. Whatever else happens to the cursor is left to the safety check."""
    end = time.perf_counter() + at_most_s
    while not put_back_by_the_game(safety, where(), centre):
        if time.perf_counter() > end or safety.state is not SafetyState.RUNNING:
            return False
        time.sleep(0.001)
    return True


def play_one(ctl, read, speed: str, seed: int, a, folder: Path) -> dict:
    log, row = folder / f"{speed}.jsonl", {"speed": speed, "seed": seed, "count": a.count, "move": a.move}
    game = subprocess.Popen([sys.executable, "-m", "practice.range3d", "--count", str(a.count), "--speed", speed, "--sens", str(a.sens), "--seed", str(seed),
                             "--log", str(log), *(["--move"] if a.move else [])], cwd=ROOT, stdout=subprocess.DEVNULL)
    try:
        end, hwnd = time.monotonic() + 10, None
        while hwnd is None and time.monotonic() < end:
            time.sleep(0.05)
            ws = ctl.query({"action": "list_windows", "parameters": {}}).data.get("windows", [])
            hwnd = next((w["hwnd"] for w in ws if w["title"].startswith("LCA Range")), None)
        if hwnd is None:
            return {**row, "outcome": "stopped", "why": "the window did not appear"}
        ctl.safety.allowed_windows = {hwnd}
        ctl.focus_window(hwnd, allow_repeat=True)
        time.sleep(0.6)
        left, top, right, bottom = win32.client_rect_screen(hwnd)
        if (right - left, bottom - top) != SIZE:
            return {**row, "outcome": "stopped", "why": f"unexpected window size {right - left} x {bottom - top}"}
        cx, cy = left + SIZE[0] // 2, top + SIZE[1] // 2

        def look() -> np.ndarray | None:
            if win32.foreground() != hwnd or ctl.safety.state is not SafetyState.RUNNING:
                return None
            shot = ctl.query({"action": "screenshot", "parameters": {"region": [left, top, *SIZE]}})
            if not shot.success:
                return None
            picture = np.array(shot.data["capture"].image.convert("RGB"))
            picture[:BAR] = 0
            return picture

        def turn(dx: int, dy: int) -> bool:
            wait_until_put_back(ctl.safety, (cx, cy))
            return ctl.move_to(cx + dx, cy + dy, allow_repeat=True).success

        def shoot() -> bool:
            wait_until_put_back(ctl.safety, (cx, cy))
            return ctl.click(cx, cy, allow_repeat=True).success
        first = look()
        start = next((t for t in read(Image.fromarray(first)) if t.text.strip() == "开始"), None) if first is not None else None
        if start is None:
            return {**row, "outcome": "stopped", "why": "no start button could be read"}
        r = ctl.click(left + start.x * SIZE[0] // 1000, top + start.y * SIZE[1] // 1000, allow_repeat=True)
        if not r.success:
            return {**row, "outcome": "stopped", "why": f"click refused: {r.error_code}"}
        time.sleep(0.25)
        p = AimPlayer(look, turn, shoot, HEAD, edge=EDGE, over=ended)
        out = p.play(a.count * 4.5 + 20)
        time.sleep(0.4)
        row |= {"outcome": "finished" if out.why == "over" else "stopped", "centre": [cx, cy], "why": f"{out.why} {ctl.safety.state.value} {ctl.safety.reason or ''}".strip(), "seconds": out.seconds,
                "looks_per_s": round(out.looks / max(out.seconds, 0.1), 1), "turns": out.turns, "shots": out.shots,
                "aim_ms": round(statistics.median(out.aim_ms)) if out.aim_ms else None, "mouse_steps_per_point": round(p.gain.per_px, 3)}
    finally:
        ctl.release_all()
        ctl.safety.allowed_windows = set()
        game.terminate()
        game.wait(5)
    for line in reversed(log.read_text(encoding="utf-8").splitlines() if log.exists() else []):
        try:
            s = json.loads(line)
        except ValueError:
            continue
        if s.get("event") == "summary":
            return row | {"judge": {k: v for k, v in s.items() if k not in ("event", "time_s")}}
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--speeds", nargs="+", choices=("slow", "medium", "fast"), default=["medium"])
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--sens", type=float, default=0.05)
    ap.add_argument("--move", action="store_true")
    ap.add_argument("--first-seed", type=int, default=1000)
    a = ap.parse_args()
    ctl, read = ExecutorController(ExecutorConfig.load(), dry_run=True), TextReader()
    front, rows = win32.foreground(), []
    try:
        if ctl.start_hotkeys().errors:
            print("the emergency stop hotkey is not available; nothing was done")
            return 1
        ctl.enable_live()
        with tempfile.TemporaryDirectory(prefix="lca_range_") as tmp:
            for i, speed in enumerate(a.speeds):
                rows.append(play_one(ctl, read, speed, a.first_seed + i, a, Path(tmp)))
                print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
                if rows[-1]["outcome"] != "finished" or ctl.safety.state is not SafetyState.RUNNING:
                    break
    finally:
        if ctl.safety.state is SafetyState.RUNNING and not ctl.dry_run:
            ctl.safety.allowed_windows = None
            ctl.focus_window(front, allow_repeat=True)
        ctl.close()
        read.close()
    path = ROOT / "reports" / "runs" / f"g5_range_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("->", path.name)
    return 0 if len(rows) == len(a.speeds) and all(r["outcome"] == "finished" for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
