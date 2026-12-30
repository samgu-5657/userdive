"""The assistant plays a real single-player game on the real desktop, put together exactly as the home window does it.

    .venv\\Scripts\\python.exe scripts\\live_game.py --say "打开恶魔轮盘，自己玩，直到赢为止" --title "Buckshot Roulette" [--hours 3] [--notes logs\\games]
    .venv\\Scripts\\python.exe scripts\\live_game.py --practice liars [--seed 1]          # one of the games in practice/, judged by its own record

The REAL mouse is used: ask the owner first; moving the mouse or Ctrl+Alt+Shift+S stops it. Needs the local model server. It says yes
only to playing a window with this title. Every picture it thought about is kept in logs/ (not in git), to see afterwards what
it saw. The screen is kept on while it runs.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]
PRACTICE = {"roulette": "LCA Roulette", "liars": "LCA Liars", "lanes": "LCA Lanes", "range3d": "LCA Range"}
AWAKE, NORMAL = 0x80000000 | 0x1 | 0x2, 0x80000000             # ES_CONTINUOUS, with system and display required


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--practice", choices=PRACTICE, help="open this game of practice/ first and close it afterwards")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--say", nargs="+", default=["你来玩这个游戏"], help="sentences, one after the other, as the user would type them")
    ap.add_argument("--title", help="part of the title of the only window that may be played")
    ap.add_argument("--notes", type=Path, default=ROOT / "logs" / "games", help="folder with the notebooks")
    ap.add_argument("--hours", type=float, default=1.0)
    ap.add_argument("--moves", type=int, default=3000)
    a = ap.parse_args()
    a.title = a.title or PRACTICE.get(a.practice)
    if not a.title:
        ap.error("--title or --practice is needed")
    record, game = Path(tempfile.gettempdir()) / f"lca_practice_{time.time_ns()}.jsonl", None
    if a.practice:
        game = subprocess.Popen([sys.executable, "-m", f"practice.{a.practice}", "--seed", str(a.seed), "--log", str(record)], cwd=ROOT)
        time.sleep(3)
    from app.models import looking
    from app.session import CannotStart, Session
    from app.settings import Settings
    from games.anygame import AnyGame, save
    pictures = ROOT / "logs" / f"game_{time.strftime('%Y%m%d_%H%M%S')}"
    pictures.mkdir(parents=True)
    begin, played = time.monotonic(), []
    note = open(pictures / "moves.txt", "w", encoding="utf-8")

    def tell(text: str) -> None:
        line = f"{time.monotonic() - begin:7.1f} {text}"
        print(line, flush=True)
        note.write(line + "\n"), note.flush()

    class Watched(AnyGame):
        """Keeps what it saw, and ends in time."""

        def _think(self, picture):
            data = super()._think(picture)
            n = f"{self.count:04d}_{int(time.monotonic() - begin)}"
            picture.convert("RGB").resize((1280, 1280 * picture.height // picture.width)).save(pictures / f"{n}.jpg", quality=80)
            for i, p in enumerate(self.eyes.moments):
                p.convert("RGB").resize((960, 960 * p.height // p.width)).save(pictures / f"{n}_before{i}.jpg", quality=75)
            tell(f"[{n}] texts {self._listed(self.eyes.texts(picture))[:500]}")
            tell(f"[{n}] {json.dumps(data, ensure_ascii=False)}")
            return data

        def play(self, **how):
            played.append(self)
            return super().play(**{**how, "moves": a.moves, "seconds": max(1.0, a.hours * 3600 - (time.monotonic() - begin))})

        def move(self):
            how = super().move()
            save(a.notes, self.title, self.book)                 # a run that is ended from outside has learned something too
            if self.past:
                tell(f"    -> {how}: {self.past[-1][1:]}")
            return how

    def confirm(what: str, window: str, why: str) -> bool:
        yes = what == "自己玩这个游戏" and a.title.lower() in window.lower()
        tell(f"question: {what} | {window[:60]} -> {'yes' if yes else 'no'}")
        return yes
    ctypes.windll.kernel32.SetThreadExecutionState(AWAKE)
    try:
        with tempfile.TemporaryDirectory(prefix="lca_game_") as tmp:
            settings = Settings(notes_folder=str(Path(tmp) / "notes"), speech_folder=str(Path(tmp) / "no speech"), speak=False)
            try:                             # no speech models: the microphone stays closed, sentences are typed
                session = Session(settings, live=True, looking=looking(None), confirm=confirm, show=lambda kind, text: tell(text) if kind == "doing" else None)
            except CannotStart as e:
                tell(f"not started: {e}")
                return 1
            try:
                hands = session.talk.agent.hands
                hands.games = a.notes
                hands.gamer = lambda window, book, **more: Watched(session.client, window, book, read=session.texts, **more)
                for sentence in a.say:
                    r = session.talk.agent.run(sentence, typed=True)
                    tell(f"RESULT {sentence}: {r.status}: {r.message}")
            finally:
                session.close()
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(NORMAL)
        note.close()
    results = [x for g in played for x in g.results]
    if game is not None:                     # its own record is the judge, not what the player says
        game.terminate()
        game.wait(10)
        lines = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines() if line.strip()] if record.exists() else []
        record.unlink(missing_ok=True)
        print("the game itself says:", json.dumps(next((x for x in reversed(lines) if x.get("event") == "summary"), {"event": "no end", "last": lines[-1] if lines else None}), ensure_ascii=False)[:900])
    print({"rounds": results, "moves": sum(g.count for g in played), "seconds": round(time.monotonic() - begin), "pictures": pictures.name})
    return 0 if "won" in results else 1


if __name__ == "__main__":
    raise SystemExit(main())
