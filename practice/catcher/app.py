"""Tkinter UI and CLI entry point for LCA Catcher.

This program never presses keys or moves the mouse; it only responds to user keyboard input.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import tkinter as tk
from typing import Sequence

from .core import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    DIFFICULTY_SPECS,
    FIXED_DT,
    HUD_HEIGHT,
    CatcherConfig,
    CatcherGame,
    Difficulty,
    JsonlLogger,
)


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows so logged coordinates are physical pixels."""
    if sys.platform != "win32":
        return
    import ctypes

    user32 = ctypes.windll.user32
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore = ctypes.windll.shcore
        if shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="practice.catcher",
        description="LCA Catcher 实时 2D 小游戏：左右移动篮子接金币、躲石头。",
    )
    parser.add_argument(
        "--difficulty",
        choices=[d.value for d in Difficulty],
        default=Difficulty.NORMAL.value,
        help="难度：easy（简单）、normal（普通）、hard（困难），默认 normal。",
    )
    parser.add_argument("--seed", type=int, default=42, help="随机种子，默认 42。")
    parser.add_argument("--duration", type=float, default=30.0, help="一局持续秒数，默认 30。")
    parser.add_argument("--log", type=str, default=None, help="每步 JSONL 日志输出路径。")
    parser.add_argument("--summary", type=str, default=None, help="结束时 JSON 汇总保存路径。")
    return parser


def parse_args(
    argv: Sequence[str] | None = None,
) -> tuple[CatcherConfig, Path | None, Path | None]:
    args = build_parser().parse_args(argv)
    config = CatcherConfig(
        difficulty=Difficulty(args.difficulty),
        seed=args.seed,
        duration_s=args.duration,
        width=DEFAULT_WIDTH,
        height=DEFAULT_HEIGHT,
    )
    return (
        config,
        Path(args.log) if args.log else None,
        Path(args.summary) if args.summary else None,
    )


class CatcherApp:
    """Tkinter wrapper decoupling fixed-timestep simulation from rendering."""

    BG = "#0f172a"
    HUD_BG = "#1e293b"
    TEXT = "#f8fafc"
    MUTED = "#94a3b8"
    BASKET_COLOR = "#38bdf8"
    COIN_COLOR = "#facc15"
    STONE_COLOR = "#64748b"

    def __init__(
        self,
        config: CatcherConfig,
        log_path: Path | None = None,
        summary_path: Path | None = None,
    ) -> None:
        self.config = config
        self.log_path = log_path
        self.summary_path = summary_path
        self.logger = JsonlLogger(log_path) if log_path else None
        self.game = CatcherGame(config)
        self.spec = DIFFICULTY_SPECS[config.difficulty]
        self._started = False
        self._summary_emitted = False
        self._closed = False
        self._after_id: str | None = None
        self._pressed: set[str] = set()
        self._accum = 0.0
        self._last_mono = time.monotonic()

        self.root = tk.Tk()
        self.root.title(f"LCA Catcher - {self.spec.label_zh}")
        self.root.geometry(f"{config.width}x{config.height}")
        self.root.resizable(False, False)
        self.root.configure(bg=self.BG)

        self.canvas = tk.Canvas(
            self.root,
            width=config.width,
            height=config.height,
            bg=self.BG,
            highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.root.bind("<KeyPress>", self._on_key_press)
        self.root.bind("<KeyRelease>", self._on_key_release)
        self.root.bind("<space>", self._on_space)
        self.root.bind("<Escape>", self._on_escape)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.update_idletasks()
        self._draw()
        self._schedule_tick()

    def _on_key_press(self, event: tk.Event[tk.Misc]) -> None:
        key = event.keysym.lower()
        if key in ("left", "right", "a", "d"):
            self._pressed.add(key)

    def _on_key_release(self, event: tk.Event[tk.Misc]) -> None:
        key = event.keysym.lower()
        self._pressed.discard(key)

    def _on_space(self, _: tk.Event[tk.Misc]) -> None:
        if not self._started:
            self._started = True
            self._last_mono = time.monotonic()
            self._accum = 0.0
            return
        if self.game.finished:
            self.game.reset()
            self._summary_emitted = False
            self._accum = 0.0
            self._last_mono = time.monotonic()
            self._started = True

    def _on_escape(self, _: tk.Event[tk.Misc]) -> None:
        self._on_close()

    def _schedule_tick(self) -> None:
        if not self._closed:
            self._after_id = self.root.after(16, self._on_tick)

    def _canvas_origin(self) -> tuple[int, int]:
        return (self.canvas.winfo_rootx(), self.canvas.winfo_rooty())

    def _on_tick(self) -> None:
        self._after_id = None
        if self._closed:
            return

        now = time.monotonic()
        dt = min(max(now - self._last_mono, 0.0), 0.1)
        self._last_mono = now

        if self._started and not self.game.finished:
            self._accum += dt
            ox, oy = self._canvas_origin()
            while self._accum >= FIXED_DT and not self.game.finished:
                self._accum -= FIXED_DT
                self.game.step(self._pressed)
                if self.logger is not None:
                    self.logger.write(
                        self.game.log_record(self._pressed, origin_x=ox, origin_y=oy)
                    )
            if self.game.finished:
                self._emit_summary()

        self._draw()
        self._schedule_tick()

    def _draw(self) -> None:
        self.canvas.delete("all")
        w, h = self.config.width, self.config.height
        self.canvas.create_rectangle(0, 0, w, HUD_HEIGHT, fill=self.HUD_BG, outline="")
        remain = max(0.0, self.config.duration_s - self.game.elapsed)
        hud = (
            f"难度：{self.spec.label_zh}    分数：{self.game.score}    "
            f"生命：{self.game.lives}    剩余：{remain:.1f}s    种子：{self.config.seed}"
        )
        self.canvas.create_text(18, HUD_HEIGHT / 2, anchor="w", text=hud, fill=self.TEXT, font=("Microsoft YaHei UI", 12))

        for item in self.game.items:
            r = item.radius
            if item.kind == "coin":
                self.canvas.create_oval(
                    item.x - r, item.y - r, item.x + r, item.y + r, fill=self.COIN_COLOR, outline="#fef08a", width=2
                )
            else:
                self.canvas.create_rectangle(
                    item.x - r, item.y - r, item.x + r, item.y + r, fill=self.STONE_COLOR, outline="#cbd5e1", width=2
                )

        bw = self.config.basket_width / 2
        bh = self.config.basket_height / 2
        self.canvas.create_rectangle(
            self.game.basket_x - bw,
            self.game.basket_y - bh,
            self.game.basket_x + bw,
            self.game.basket_y + bh,
            fill=self.BASKET_COLOR,
            outline="#e0f2fe",
            width=2,
        )

        if not self._started:
            self.canvas.create_text(
                w / 2,
                h / 2,
                text="按空格开始游戏\n方向键或 A/D 移动，Esc 退出",
                fill=self.TEXT,
                font=("Microsoft YaHei UI", 20, "bold"),
                justify="center",
            )
        elif self.game.finished:
            s = self.game.summary()
            self.canvas.create_rectangle(w / 2 - 220, h / 2 - 110, w / 2 + 220, h / 2 + 110, fill=self.HUD_BG, outline="#475569", width=2)
            text = (
                f"本局结束\n分数：{s['score']}\n"
                f"接到率：{s['catch_rate'] * 100:.1f}%\n"
                f"撞石头：{s['stones_hit']} 次    存活：{s['survival_time_s']:.1f}s\n"
                "按空格重新开始，Esc 退出"
            )
            self.canvas.create_text(w / 2, h / 2, text=text, fill=self.TEXT, font=("Microsoft YaHei UI", 14), justify="center")

    def _emit_summary(self) -> None:
        if self._summary_emitted:
            return
        self._summary_emitted = True
        summary = self.game.summary()
        payload = json.dumps(summary, ensure_ascii=False, indent=2)
        if self.logger is not None:
            self.logger.write({"type": "summary", **summary}, flush=True)
        if self.summary_path is not None:
            self.summary_path.parent.mkdir(parents=True, exist_ok=True)
            self.summary_path.write_text(payload + "\n", encoding="utf-8")
        print(payload, flush=True)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if self._started:
            self._emit_summary()
        if self.logger is not None:
            self.logger.close()
            self.logger = None
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    config, log_path, summary_path = parse_args(argv)
    app = CatcherApp(config=config, log_path=log_path, summary_path=summary_path)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
