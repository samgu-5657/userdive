# Rules for coding agents working in this repository

This project controls a real Windows desktop. A careless command moves the owner's mouse and types into their windows.

## Never

- Never run anything that operates the desktop: `scripts/run_live_actions.ps1`, `scripts/manual_takeover_check.py`,
  `scripts/bench/collect.py`, `scripts/phase2_demo.py --live`, `scripts/agent.py --live`, `scripts/voice.py`, `scripts/home.py`, `scripts/live_tasks.py`, `scripts/live_m5.py`, `scripts/live_daily.py`, `scripts/soak.py`, `scripts/live_game.py`, `scripts/play_minesweeper.py`, `scripts/play_catcher.py`, `scripts/play_range.py`, `scripts/duel/our_half.py` and `scripts/duel/real_ours.py` without `--plan-only`, `Userdive.Desktop` without `--check`, `python -m bridge` without `--try-out`, `start.cmd`, `scripts/start.ps1`, or pytest with `-m live_actions` / `-m live`.
- Never record from the microphone and never play sound. Speech code is tested with made-up arrays or files.
- Never set `LCA_LIVE_ACTIONS`, `LCA_LIVE_APPS` or `LCA_LIVE_NOTEPAD`.
- Never change these without being asked for exactly that: `src/executor/`, `src/guard/`, `config/executor.toml`,
  `tests/live_actions/`. They hold the safety rules (emergency stop, user takeover, confirmations).
- Never weaken, skip or delete a test to make it pass. Report the failure instead.
- Never add cloud services, telemetry or network calls to the program. It must work fully offline.
- Never commit screenshots, logs, model weights, personal data or keys. Never push to `main`.

## Always

- Change only the files your task names. Ask before touching others.
- Work on your own branch, one task per branch: `task/a-1-aim-practice`.
- Run the unit tests before you finish: `.venv\Scripts\python.exe -m pytest`. They use fakes and are safe.
- Python 3.12, standard library first; ask before adding a dependency. Put logic apart from the user interface.
- New `.py` files start with a short docstring. Comments and docstrings in English, user-facing text in Chinese.
- Say plainly what you did not test. Do not write "works" for something that only passed with fakes.

Front end and what it expects of the back end: `docs/FRONTEND.md`. Releases: `docs/RELEASING.md`. Task descriptions: `docs/TASKS.md`. Plan: `docs/MILESTONES.md`. State of the project: `docs/ROADMAP.md`.
