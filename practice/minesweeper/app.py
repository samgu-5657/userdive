"""Tkinter UI and CLI entry point for the LCA Minesweeper practice game."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tkinter as tk
from typing import Sequence

from .core import (
    CELL_SIZE_PX,
    DIFFICULTY_SPECS,
    STATUS_LABELS_ZH,
    THEMES,
    CellSize,
    Difficulty,
    GameStatus,
    MinesweeperGame,
    ThemeName,
    write_truth_json,
)


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows so screen coordinates are physical pixels."""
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
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="practice.minesweeper",
        description="LCA 扫雷练习程序（支持标准答案导出，不含未翻开格子的雷信息）。",
    )
    parser.add_argument(
        "--difficulty",
        choices=[d.value for d in Difficulty],
        default=Difficulty.BEGINNER.value,
        help="难度：beginner（9x9 / 10 雷）、intermediate（16x16 / 40 雷），默认 beginner。",
    )
    parser.add_argument(
        "--theme",
        choices=[t.value for t in ThemeName],
        default=ThemeName.CLASSIC.value,
        help="外观主题：classic（经典）、dark（深色）、color（彩色数字），默认 classic。",
    )
    parser.add_argument(
        "--size",
        choices=[s.value for s in CellSize],
        default=CellSize.MEDIUM.value,
        help="格子大小：small（24 px）、medium（32 px）、large（44 px），默认 medium。",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="随机种子；指定后每次开局雷区布局可复现。",
    )
    parser.add_argument(
        "--truth",
        type=str,
        default=None,
        help="可选：每次变化后将可见盘面、格子左上角屏幕坐标与格子大小写入指定 JSON 文件。",
    )
    return parser


def parse_args(
    argv: Sequence[str] | None = None,
) -> tuple[Difficulty, ThemeName, CellSize, int | None, Path | None]:
    """Parse CLI arguments."""
    args = build_parser().parse_args(argv)
    return (
        Difficulty(args.difficulty),
        ThemeName(args.theme),
        CellSize(args.size),
        args.seed,
        Path(args.truth) if args.truth else None,
    )


class MinesweeperApp:
    """Tkinter GUI wrapper around :class:`MinesweeperGame`."""

    def __init__(
        self,
        difficulty: Difficulty,
        theme: ThemeName,
        size: CellSize,
        seed: int | None = None,
        truth_path: Path | None = None,
    ) -> None:
        self.difficulty = difficulty
        self.theme_name = theme
        self.palette = THEMES[theme]
        self.cell_size = CELL_SIZE_PX[size]
        self.seed = seed
        self.truth_path = truth_path
        self._last_origin: tuple[int, int] | None = None

        rows, cols, _, diff_zh = DIFFICULTY_SPECS[difficulty]
        self.game = MinesweeperGame.from_difficulty(difficulty, seed=seed)

        self.root = tk.Tk()
        self.root.title(f"LCA Minesweeper - {diff_zh} ({self.palette.label_zh})")
        self.root.resizable(False, False)
        self.root.configure(bg=self.palette.bg)

        header = tk.Frame(self.root, bg=self.palette.panel_bg, padx=10, pady=8)
        header.pack(fill=tk.X)

        self.mines_var = tk.StringVar()
        self.status_var = tk.StringVar()
        tk.Label(
            header,
            textvariable=self.mines_var,
            bg=self.palette.panel_bg,
            fg=self.palette.text,
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side=tk.LEFT)

        self.restart_btn = tk.Button(
            header,
            text="重新开始",
            command=self._restart,
            font=("Microsoft YaHei UI", 9),
            padx=10,
        )
        self.restart_btn.pack(side=tk.RIGHT)

        tk.Label(
            header,
            textvariable=self.status_var,
            bg=self.palette.panel_bg,
            fg=self.palette.text,
            font=("Microsoft YaHei UI", 10),
        ).pack(side=tk.TOP)

        seed_text = f"种子：{seed}" if seed is not None else "种子：随机"
        tk.Label(
            self.root,
            text=f"{diff_zh} {rows}x{cols} | 外观：{self.palette.label_zh} | {seed_text} | 左键翻开 右键插旗",
            bg=self.palette.bg,
            fg=self.palette.text,
            font=("Microsoft YaHei UI", 8),
            pady=3,
        ).pack(fill=tk.X)

        board_wrap = tk.Frame(self.root, bg=self.palette.bg, padx=8, pady=8)
        board_wrap.pack()

        self.canvas = tk.Canvas(
            board_wrap,
            width=cols * self.cell_size,
            height=rows * self.cell_size,
            bg=self.palette.revealed_bg,
            highlightthickness=0,
        )
        self.canvas.pack()

        self.canvas.bind("<Button-1>", self._on_left_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Button-2>", self._on_right_click)
        self.root.bind("<Configure>", self._on_configure)

        self.root.update_idletasks()
        self._render()
        self._write_truth()

    def _cell_from_event(self, event: tk.Event[tk.Canvas]) -> tuple[int, int] | None:
        col = event.x // self.cell_size
        row = event.y // self.cell_size
        if 0 <= row < self.game.rows and 0 <= col < self.game.cols:
            return (int(row), int(col))
        return None

    def _on_left_click(self, event: tk.Event[tk.Canvas]) -> None:
        pos = self._cell_from_event(event)
        if pos is None:
            return
        if self.game.reveal(*pos):
            self._render()
            self._write_truth()

    def _on_right_click(self, event: tk.Event[tk.Canvas]) -> None:
        pos = self._cell_from_event(event)
        if pos is None:
            return
        if self.game.toggle_flag(*pos):
            self._render()
            self._write_truth()

    def _on_configure(self, _: tk.Event[tk.Misc]) -> None:
        if self.truth_path is None:
            return
        origin = (self.canvas.winfo_rootx(), self.canvas.winfo_rooty())
        if origin != self._last_origin:
            self._write_truth()

    def _restart(self) -> None:
        self.game = MinesweeperGame.from_difficulty(self.difficulty, seed=self.seed)
        self._render()
        self._write_truth()

    def _write_truth(self) -> None:
        if self.truth_path is None:
            return
        self.root.update_idletasks()
        origin_x = self.canvas.winfo_rootx()
        origin_y = self.canvas.winfo_rooty()
        self._last_origin = (origin_x, origin_y)
        payload = self.game.export_truth(origin_x, origin_y, self.cell_size)
        write_truth_json(self.truth_path, payload)

    def _draw_hidden_cell(self, x0: int, y0: int, x1: int, y1: int) -> None:
        p = self.palette
        self.canvas.create_rectangle(x0, y0, x1, y1, fill=p.hidden_bg, outline="")
        # Bevel highlight (top & left) and shadow (bottom & right).
        b = 2
        self.canvas.create_polygon(x0, y0, x1, y0, x1 - b, y0 + b, x0 + b, y0 + b, fill=p.hidden_hi, outline="")
        self.canvas.create_polygon(x0, y0, x0 + b, y0 + b, x0 + b, y1 - b, x0, y1, fill=p.hidden_hi, outline="")
        self.canvas.create_polygon(x0, y1, x1, y1, x1 - b, y1 - b, x0 + b, y1 - b, fill=p.hidden_lo, outline="")
        self.canvas.create_polygon(x1, y0, x1, y1, x1 - b, y1 - b, x1 - b, y0 + b, fill=p.hidden_lo, outline="")

    def _draw_flag(self, x0: int, y0: int, s: int) -> None:
        p = self.palette
        cx = x0 + s * 0.5
        self.canvas.create_line(cx, y0 + s * 0.22, cx, y0 + s * 0.78, fill=p.flag_pole, width=max(1, s // 14))
        self.canvas.create_polygon(
            cx,
            y0 + s * 0.2,
            cx - s * 0.28,
            y0 + s * 0.36,
            cx,
            y0 + s * 0.52,
            fill=p.flag_color,
            outline="",
        )
        self.canvas.create_line(
            cx - s * 0.22, y0 + s * 0.78, cx + s * 0.22, y0 + s * 0.78, fill=p.flag_pole, width=max(2, s // 12)
        )

    def _draw_mine(self, x0: int, y0: int, s: int, exploded: bool) -> None:
        p = self.palette
        bg = p.exploded_bg if exploded else p.mine_bg
        self.canvas.create_rectangle(x0, y0, x0 + s, y0 + s, fill=bg, outline=p.grid_line)
        cx, cy = x0 + s / 2, y0 + s / 2
        r = s * 0.24
        self.canvas.create_line(cx - r * 1.4, cy, cx + r * 1.4, cy, fill=p.mine_color, width=max(1, s // 14))
        self.canvas.create_line(cx, cy - r * 1.4, cx, cy + r * 1.4, fill=p.mine_color, width=max(1, s // 14))
        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=p.mine_color, outline="")

    def _render(self) -> None:
        p = self.palette
        s = self.cell_size
        self.mines_var.set(f"剩余雷数：{self.game.mines_remaining}")
        status_text = STATUS_LABELS_ZH[self.game.status]
        if self.game.status == GameStatus.WON:
            status_text = "恭喜胜利！"
        elif self.game.status == GameStatus.LOST:
            status_text = "踩雷了，游戏结束"
        self.status_var.set(status_text)

        self.canvas.delete("all")
        board = self.game.visible_board()
        font_size = max(10, int(s * 0.5))

        for r in range(self.game.rows):
            for c in range(self.game.cols):
                x0 = c * s
                y0 = r * s
                x1 = x0 + s
                y1 = y0 + s
                val = board[r][c]
                if val == "hidden":
                    self._draw_hidden_cell(x0, y0, x1, y1)
                elif val == "flag":
                    self._draw_hidden_cell(x0, y0, x1, y1)
                    self._draw_flag(x0, y0, s)
                elif val == "mine":
                    exploded = self.game.exploded_cell == (r, c)
                    self._draw_mine(x0, y0, s, exploded=exploded)
                else:
                    self.canvas.create_rectangle(
                        x0, y0, x1, y1, fill=p.revealed_bg, outline=p.grid_line
                    )
                    if isinstance(val, int) and val > 0:
                        self.canvas.create_text(
                            x0 + s / 2,
                            y0 + s / 2,
                            text=str(val),
                            fill=p.number_colors[val],
                            font=("Microsoft YaHei UI", font_size, "bold"),
                        )

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    difficulty, theme, size, seed, truth_path = parse_args(argv)
    app = MinesweeperApp(
        difficulty=difficulty,
        theme=theme,
        size=size,
        seed=seed,
        truth_path=truth_path,
    )
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
