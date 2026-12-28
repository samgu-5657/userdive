"""Tkinter UI and CLI entry point for the LCA Aim Practice program.

This program never moves or clicks the mouse; it only observes cursor position and user clicks.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import tkinter as tk
from typing import Sequence

from .core import MODE_LABELS_ZH, AimConfig, AimSession, JsonlLogger, Mode


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows so coordinates are physical pixels."""
    if sys.platform != "win32":
        return
    import ctypes

    user32 = ctypes.windll.user32
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore = ctypes.windll.shcore
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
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
        prog="practice.aim",
        description="LCA 鼠标瞄准练习程序（只读观测光标与点击，不会移动鼠标）。",
    )
    parser.add_argument(
        "--mode",
        choices=[m.value for m in Mode],
        default=Mode.STATIC.value,
        help="目标运动模式：static（静止）、linear（匀速移动）、random（随机变向），默认 static。",
    )
    parser.add_argument(
        "--radius",
        type=float,
        default=28.0,
        help="目标圆半径（像素），必须大于 0，默认 28。",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=180.0,
        help="目标移动速度（像素/秒），static 模式下无效，默认 180。",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=10,
        help="需要击中的目标数量，必须 >= 1，默认 10。",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="随机种子；相同种子与参数下目标序列和轨迹可复现，默认 42。",
    )
    parser.add_argument(
        "--log",
        type=str,
        default=None,
        help="JSONL 日志输出路径，记录每次点击及每 16 ms 的目标/光标物理像素坐标和时间戳。",
    )
    parser.add_argument(
        "--summary",
        type=str,
        default=None,
        help="可选：将结束时的 JSON 汇总额外保存到指定文件。",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=1280,
        help="窗口宽度（像素），默认 1280。",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=720,
        help="窗口高度（像素），默认 720。",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> tuple[AimConfig, Path | None, Path | None]:
    """Parse CLI arguments into an AimConfig and optional log/summary paths."""
    args = build_parser().parse_args(argv)
    config = AimConfig(
        mode=Mode(args.mode),
        radius=args.radius,
        speed=args.speed,
        count=args.count,
        seed=args.seed,
        width=args.width,
        height=args.height,
        tick_ms=16,
    )
    log_path = Path(args.log) if args.log else None
    summary_path = Path(args.summary) if args.summary else None
    return config, log_path, summary_path


class AimPracticeApp:
    """Tkinter GUI wrapper around :class:`AimSession`."""

    BG_COLOR = "#111827"
    HUD_BG = "#1f2937"
    TEXT_COLOR = "#f9fafb"
    MUTED_COLOR = "#9ca3af"
    TARGET_OUTER = "#ef4444"
    TARGET_MID = "#f8fafc"
    TARGET_CORE = "#dc2626"
    HIT_FLASH = "#22c55e"
    MISS_FLASH = "#f59e0b"

    def __init__(
        self,
        config: AimConfig,
        log_path: Path | None = None,
        summary_path: Path | None = None,
    ) -> None:
        self.config = config
        self.log_path = log_path
        self.summary_path = summary_path
        self.logger = JsonlLogger(log_path) if log_path is not None else None
        self._summary_emitted = False
        self._closed = False
        self._after_id: str | None = None
        self._flash_color: str | None = None
        self._flash_until = 0.0

        self.root = tk.Tk()
        mode_zh = MODE_LABELS_ZH[config.mode]
        self.root.title(f"LCA Aim Practice - {mode_zh}")
        self.root.geometry(f"{config.width}x{config.height}")
        self.root.resizable(False, False)
        self.root.configure(bg=self.BG_COLOR)

        self.canvas = tk.Canvas(
            self.root,
            width=config.width,
            height=config.height,
            bg=self.BG_COLOR,
            highlightthickness=0,
            cursor="crosshair",
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        now = time.time()
        self._last_mono = time.monotonic()
        self.session = AimSession(config, start_time=now)

        if self.logger is not None:
            self.logger.write(
                {
                    "type": "session_start",
                    "timestamp": round(now, 6),
                    "mode": config.mode.value,
                    "seed": config.seed,
                    "radius": config.radius,
                    "speed": config.speed,
                    "target_count": config.count,
                    "width": config.width,
                    "height": config.height,
                    "tick_ms": config.tick_ms,
                },
                flush=True,
            )

        self.canvas.bind("<Button-1>", self._on_click)
        self.root.bind("<Escape>", self._on_escape)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.update_idletasks()
        self._draw()
        self._schedule_tick()

    def _canvas_origin(self) -> tuple[int, int]:
        return (self.canvas.winfo_rootx(), self.canvas.winfo_rooty())

    def _schedule_tick(self) -> None:
        if not self._closed:
            self._after_id = self.root.after(self.config.tick_ms, self._on_tick)

    def _on_tick(self) -> None:
        self._after_id = None
        if self._closed:
            return
        if self.session.finished:
            self._finish_session()
            return

        now_mono = time.monotonic()
        dt = min(max(now_mono - self._last_mono, 0.0), 0.1)
        self._last_mono = now_mono
        self.session.step(dt)

        origin_x, origin_y = self._canvas_origin()
        cursor_x, cursor_y = self.root.winfo_pointerxy()
        sample = self.session.record_sample(
            timestamp=time.time(),
            cursor_x=cursor_x,
            cursor_y=cursor_y,
            origin_x=origin_x,
            origin_y=origin_y,
        )
        if sample is not None and self.logger is not None:
            self.logger.write(sample.to_event())

        self._draw()
        self._schedule_tick()

    def _on_click(self, event: tk.Event[tk.Canvas]) -> None:
        if self._closed or self.session.finished:
            return
        origin_x, origin_y = self._canvas_origin()
        record = self.session.register_click(
            timestamp=time.time(),
            cursor_x=event.x_root,
            cursor_y=event.y_root,
            origin_x=origin_x,
            origin_y=origin_y,
        )
        if record is None:
            return
        if self.logger is not None:
            self.logger.write(record.to_event(), flush=True)

        self._flash_color = self.HIT_FLASH if record.hit else self.MISS_FLASH
        self._flash_until = time.monotonic() + 0.12

        if self.session.finished:
            self._draw()
            self._finish_session()
        else:
            self._draw()

    def _draw_hud(self) -> None:
        self.canvas.create_rectangle(
            0,
            0,
            self.config.width,
            40,
            fill=self.HUD_BG,
            outline="",
        )
        mode_zh = MODE_LABELS_ZH[self.config.mode]
        total_clicks = len(self.session.clicks)
        hit_rate = (self.session.hits / total_clicks * 100.0) if total_clicks > 0 else 0.0
        hud_text = (
            f"模式：{mode_zh}    进度：{self.session.hits}/{self.config.count}"
            f"    命中率：{hit_rate:.1f}%    种子：{self.config.seed}    按 Esc 结束"
        )
        self.canvas.create_text(
            16,
            20,
            anchor="w",
            text=hud_text,
            fill=self.TEXT_COLOR,
            font=("Microsoft YaHei UI", 11),
        )

    def _draw(self) -> None:
        self.canvas.delete("all")
        self._draw_hud()

        if self._flash_color and time.monotonic() < self._flash_until:
            self.canvas.create_rectangle(
                2,
                42,
                self.config.width - 2,
                self.config.height - 2,
                outline=self._flash_color,
                width=4,
            )

        target = self.session.current_target
        if target is not None:
            x, y, r = target.x, target.y, target.radius
            self.canvas.create_oval(
                x - r, y - r, x + r, y + r, fill=self.TARGET_OUTER, outline="#ffffff", width=2
            )
            r_mid = r * 0.62
            self.canvas.create_oval(
                x - r_mid,
                y - r_mid,
                x + r_mid,
                y + r_mid,
                fill=self.TARGET_MID,
                outline="",
            )
            r_core = max(3.0, r * 0.25)
            self.canvas.create_oval(
                x - r_core,
                y - r_core,
                x + r_core,
                y + r_core,
                fill=self.TARGET_CORE,
                outline="",
            )
        elif self.session.finished:
            summary = self.session.summary()
            cx = self.config.width / 2
            cy = self.config.height / 2
            self.canvas.create_rectangle(
                cx - 260, cy - 125, cx + 260, cy + 125, fill=self.HUD_BG, outline="#374151", width=2
            )
            self.canvas.create_text(
                cx,
                cy - 78,
                text="练习结束",
                fill=self.TEXT_COLOR,
                font=("Microsoft YaHei UI", 20, "bold"),
            )
            lines = (
                f"命中率：{summary['hit_rate'] * 100:.1f}%（{summary['hits']}/{summary['total_clicks']}）\n"
                f"平均误差：{summary['mean_error_px']:.1f} 像素\n"
                f"平均用时：{summary['mean_time_s'] * 1000:.0f} ms\n"
                f"准星在目标内比例：{summary['on_target_ratio'] * 100:.1f}%"
            )
            self.canvas.create_text(
                cx,
                cy + 8,
                text=lines,
                fill=self.TEXT_COLOR,
                font=("Microsoft YaHei UI", 13),
                justify="center",
            )
            self.canvas.create_text(
                cx,
                cy + 92,
                text="按 Esc 或关闭窗口退出",
                fill=self.MUTED_COLOR,
                font=("Microsoft YaHei UI", 11),
            )

    def _finish_session(self) -> None:
        if self._summary_emitted:
            return
        self._summary_emitted = True
        summary = self.session.summary()
        summary_json = json.dumps(summary, ensure_ascii=False, indent=2)
        if self.logger is not None:
            self.logger.write({"type": "summary", "timestamp": round(time.time(), 6), **summary}, flush=True)
            self.logger.close()
            self.logger = None
        if self.summary_path is not None:
            self.summary_path.parent.mkdir(parents=True, exist_ok=True)
            self.summary_path.write_text(summary_json + "\n", encoding="utf-8")
        print(summary_json, flush=True)

    def _on_escape(self, _: tk.Event[tk.Misc]) -> None:
        self._on_close()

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
        self._finish_session()
        if self.logger is not None:
            self.logger.close()
            self.logger = None
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    config, log_path, summary_path = parse_args(argv)
    app = AimPracticeApp(config=config, log_path=log_path, summary_path=summary_path)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
