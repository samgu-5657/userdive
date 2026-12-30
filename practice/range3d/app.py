"""Tkinter UI and CLI entry point for LCA Range (假人靶场).

The only cursor-warping call in this entire repository is ``event_generate("<Motion>", warp=True)``
inside :meth:`TkPointerAdapter.warp_to_center`, strictly gated by :class:`PointerLockController`
so it runs ONLY while the match is playing and the window has focus.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time
import tkinter as tk
from typing import Sequence

from .core import (
    CENTER_X,
    CENTER_Y,
    DEFAULT_SENS_DEG_PER_PX,
    DEFAULT_TARGET_COUNT,
    FIXED_DT,
    FOCAL_PX,
    HEAD_RADIUS,
    SPEED_LABELS_ZH,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    JsonlLogger,
    PointerLockController,
    RangeConfig,
    RangeGame,
    SpeedPreset,
    compute_layout,
    project_point,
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
        prog="practice.range3d",
        description="LCA Range（假人靶场）：第一人称 3D 假人瞄准练习游戏。",
    )
    parser.add_argument("--count", type=int, default=DEFAULT_TARGET_COUNT, help="假人数量，默认 30。")
    parser.add_argument(
        "--speed",
        choices=[s.value for s in SpeedPreset],
        default=SpeedPreset.MEDIUM.value,
        help="出现时间：slow（3s）、medium（1.5s）、fast（0.8s），默认 medium。",
    )
    parser.add_argument("--move", action="store_true", help="打开假人左右平移移动。")
    parser.add_argument("--sens", type=float, default=DEFAULT_SENS_DEG_PER_PX, help="鼠标灵敏度（度/像素），默认 0.05。")
    parser.add_argument("--free-cursor", action="store_true", help="不隐藏、不拉回光标，视角直接跟着光标走（给程序玩时用，灵敏度要够大，至少 0.08）。")
    parser.add_argument("--seed", type=int, default=42, help="随机种子，默认 42。")
    parser.add_argument("--log", type=str, default=None, help="JSONL 日志路径（每步追加并立即 flush）。")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> tuple[RangeConfig, Path | None]:
    args = build_parser().parse_args(argv)
    config = RangeConfig(
        count=args.count,
        speed=SpeedPreset(args.speed),
        move=args.move,
        sens=args.sens,
        seed=args.seed,
    )
    return config, Path(args.log) if args.log else None


class TkPointerAdapter:
    """Thin tkinter adapter used by :class:`PointerLockController`."""

    def __init__(self, root: tk.Tk, canvas: tk.Canvas) -> None:
        self._root = root
        self._canvas = canvas

    def set_cursor_hidden(self, hidden: bool) -> None:
        self._root.config(cursor="none" if hidden else "")
        self._canvas.config(cursor="none" if hidden else "")

    def warp_to_center(self, cx: int, cy: int) -> None:
        self._canvas.event_generate("<Motion>", warp=True, x=cx, y=cy)


class RangeApp:
    """Tkinter wrapper decoupling fixed-timestep 3D range simulation from rendering."""

    SKY = "#0f172a"
    WALL = "#1e293b"
    GRID = "#334155"
    FLOOR_GRID = "#1e3a5f"
    HEAD_COLOR = "#f97316"
    BODY_COLOR = "#38bdf8"
    HIT_COLOR = "#facc15"
    HUD_BG = "#0b1220"
    TEXT = "#f8fafc"
    MUTED = "#94a3b8"
    PANEL = "#1e293b"
    BORDER = "#475569"

    def __init__(self, config: RangeConfig, log_path: Path | None = None, free_cursor: bool = False) -> None:
        self.config = config
        self.game = RangeGame(config)
        self.logger = JsonlLogger(log_path) if log_path else None
        self._start_mono = time.monotonic()
        self._last_mono = self._start_mono
        self._accum = 0.0
        self._pending_fire = False
        self._closed = False
        self._after_id: str | None = None
        self._summary_emitted = False

        self.root = tk.Tk()
        self.root.title("LCA Range - 假人靶场")
        self.root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.root.resizable(False, False)
        self.root.configure(bg=self.SKY)

        self.canvas = tk.Canvas(
            self.root,
            width=WINDOW_WIDTH,
            height=WINDOW_HEIGHT,
            bg=self.SKY,
            highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.pointer = PointerLockController(
            TkPointerAdapter(self.root, self.canvas),
            center_x=CENTER_X,
            center_y=CENTER_Y,
            free=free_cursor,
        )

        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Button-1>", self._on_click)
        self.root.bind("<Escape>", self._on_escape)
        self.root.bind("<FocusIn>", self._on_focus_in)
        self.root.bind("<FocusOut>", self._on_focus_out)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.update_idletasks()
        self._log_state("init")
        self._draw()
        self._schedule_tick()

    def _origin(self) -> tuple[int, int]:
        return (self.canvas.winfo_rootx(), self.canvas.winfo_rooty())

    def _log_state(self, event: str) -> None:
        if self.logger is None:
            return
        ox, oy = self._origin()
        self.logger.write(
            {
                "time_s": round(time.monotonic() - self._start_mono, 6),
                "event": event,
                "visible": self.game.visible_state(origin_x=ox, origin_y=oy),
                "hidden": self.game.hidden_state(),
            }
        )
        if self.game.phase == "ended" and not self._summary_emitted:
            self._summary_emitted = True
            self.logger.write(
                {
                    "time_s": round(time.monotonic() - self._start_mono, 6),
                    "event": "summary",
                    **self.game.summary(),
                }
            )

    def _on_focus_in(self, _: tk.Event[tk.Misc]) -> None:
        self.pointer.on_focus_in()

    def _on_focus_out(self, _: tk.Event[tk.Misc]) -> None:
        self.pointer.on_focus_out()
        if self.game.phase == "playing":
            self.game.pause()
            self._log_state("pause_focus_lost")
            self._draw()

    def _on_escape(self, _: tk.Event[tk.Misc]) -> None:
        if self.game.phase == "playing":
            self.pointer.release()
            self.game.pause()
            self._log_state("pause")
            self._draw()
            return
        self._on_close()

    def _on_motion(self, event: tk.Event[tk.Misc]) -> None:
        if self.game.phase != "playing":
            return
        dx, dy = self.pointer.on_motion(event.x, event.y)
        if dx != 0.0 or dy != 0.0:
            self.game.apply_mouse_delta(dx, dy)

    def _on_click(self, event: tk.Event[tk.Misc]) -> None:
        if self._closed:
            return
        if self.game.phase == "playing":
            self._pending_fire = True
            return
        layout = compute_layout(self.game.phase)
        for key, rect in layout.items():
            if not rect.contains(event.x, event.y):
                continue
            if key == "btn_start":
                self._summary_emitted = False
                self.game.start()
                self._last_mono = time.monotonic()
                self._accum = 0.0
                self.pointer.engage((event.x, event.y))
                self._log_state("start")
                self._draw()
                return
            if key == "btn_replay":
                self._summary_emitted = False
                self.game.restart()
                self._last_mono = time.monotonic()
                self._accum = 0.0
                self.pointer.engage((event.x, event.y))
                self._log_state("restart")
                self._draw()
                return
            if key == "btn_resume":
                self.game.resume()
                self._last_mono = time.monotonic()
                self._accum = 0.0
                self.pointer.engage((event.x, event.y))
                self._log_state("resume")
                self._draw()
                return
            if key == "btn_quit":
                self._on_close()
                return

    def _schedule_tick(self) -> None:
        if not self._closed:
            self._after_id = self.root.after(16, self._on_tick)

    def _on_tick(self) -> None:
        self._after_id = None
        if self._closed:
            return
        now = time.monotonic()
        dt = min(max(now - self._last_mono, 0.0), 0.1)
        self._last_mono = now

        if self.game.phase == "playing":
            self._accum += dt
            while self._accum >= FIXED_DT and self.game.phase == "playing":
                self._accum -= FIXED_DT
                fire = self._pending_fire
                self._pending_fire = False
                self.game.step(fire=fire)
                self._log_state("step")
            if self.game.phase == "ended":
                self.pointer.release()
                self._log_state("ended")

        self._draw()
        self._schedule_tick()

    def _draw_segment(self, a: tuple[float, float, float], b: tuple[float, float, float], color: str, width: int = 1) -> None:
        g = self.game
        p1 = project_point(a, g.yaw_deg, g.pitch_deg)
        p2 = project_point(b, g.yaw_deg, g.pitch_deg)
        if p1 is None or p2 is None:
            return
        self.canvas.create_line(p1[0], p1[1], p2[0], p2[1], fill=color, width=width)

    def _draw_world_grid(self) -> None:
        # Ground grid lines on y = 0
        for x in range(-36, 37, 4):
            self._draw_segment((float(x), 0.0, 2.0), (float(x), 0.0, 38.0), self.FLOOR_GRID)
        for z in range(4, 39, 4):
            self._draw_segment((-36.0, 0.0, float(z)), (36.0, 0.0, float(z)), self.FLOOR_GRID)
        # Distant wall grid at z = 36
        for x in range(-36, 37, 6):
            self._draw_segment((float(x), 0.0, 36.0), (float(x), 12.0, 36.0), self.GRID)
        for y in range(0, 13, 3):
            self._draw_segment((-36.0, float(y), 36.0), (36.0, float(y), 36.0), self.GRID)

    def _draw_dummy(self) -> None:
        t = self.game.target
        if t is None:
            return
        c = self.canvas
        g = self.game
        flash = g.last_hit_flash_s > 0.0

        # Draw body bounding box silhouette
        corners = t.body_corners()
        xs: list[float] = []
        ys: list[float] = []
        for pt in corners:
            p = project_point(pt, g.yaw_deg, g.pitch_deg)
            if p is not None:
                xs.append(p[0])
                ys.append(p[1])
        if xs and ys:
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            if x1 >= 0 and x0 <= WINDOW_WIDTH and y1 >= 0 and y0 <= WINDOW_HEIGHT:
                c.create_rectangle(
                    x0,
                    y0,
                    x1,
                    y1,
                    fill=self.HIT_COLOR if flash else self.BODY_COLOR,
                    outline="#e0f2fe",
                    width=2,
                )

        # Draw head sphere circle on top
        hp = project_point(t.head_center(), g.yaw_deg, g.pitch_deg)
        if hp is not None:
            hx, hy, hz = hp
            r = max(2.0, (HEAD_RADIUS / hz) * FOCAL_PX)
            if -r <= hx <= WINDOW_WIDTH + r and -r <= hy <= WINDOW_HEIGHT + r:
                c.create_oval(
                    hx - r,
                    hy - r,
                    hx + r,
                    hy + r,
                    fill=self.HIT_COLOR if flash else self.HEAD_COLOR,
                    outline="#ffedd5",
                    width=2,
                )

    def _draw_button(self, x: int, y: int, w: int, h: int, text: str, fill: str = "#0284c7", outline: str = "#7dd3fc") -> None:
        self.canvas.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline, width=2)
        self.canvas.create_text(
            x + w / 2,
            y + h / 2,
            text=text,
            fill=self.TEXT,
            font=("Microsoft YaHei UI", 18, "bold"),
        )

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        g = self.game
        self._draw_world_grid()
        self._draw_dummy()

        # Crosshair in center
        cx, cy = CENTER_X, CENTER_Y
        c.create_line(cx - 10, cy, cx - 3, cy, fill="#22c55e", width=2)
        c.create_line(cx + 3, cy, cx + 10, cy, fill="#22c55e", width=2)
        c.create_line(cx, cy - 10, cx, cy - 3, fill="#22c55e", width=2)
        c.create_line(cx, cy + 3, cx, cy + 10, fill="#22c55e", width=2)

        # HUD top bar
        c.create_rectangle(0, 0, WINDOW_WIDTH, 54, fill=self.HUD_BG, outline="")
        remain = max(0.0, g.lifetime_s - g.target.age_s) if g.target is not None else 0.0
        hud = (
            f"假人靶场    第 {g.spawned_count}/{g.config.count} 个    "
            f"击倒：{g.knockdowns}    爆头：{g.headshot_knockdowns}    "
            f"剩余时间：{remain:.2f}s"
        )
        c.create_text(24, 27, anchor="w", text=hud, fill=self.TEXT, font=("Microsoft YaHei UI", 14, "bold"))
        c.create_text(
            WINDOW_WIDTH - 24,
            27,
            anchor="e",
            text=f"速度：{SPEED_LABELS_ZH[g.config.speed]}    移动：{'开' if g.config.move else '关'}",
            fill=self.MUTED,
            font=("Microsoft YaHei UI", 12),
        )

        layout = compute_layout(g.phase)
        if g.phase == "start":
            c.create_rectangle(280, 140, 1000, 540, fill=self.PANEL, outline=self.BORDER, width=2)
            c.create_text(640, 220, text="假人靶场", fill=self.TEXT, font=("Microsoft YaHei UI", 36, "bold"))
            c.create_text(
                640,
                315,
                text=(
                    f"共 {g.config.count} 个假人，爆头 1 枪击倒，身体 3 枪击倒\n"
                    "点击“开始”后锁定鼠标；进行中按 Esc 暂停并解锁光标\n"
                    f"灵敏度：{g.config.sens} 度/像素    种子：{g.config.seed}"
                ),
                fill=self.MUTED,
                font=("Microsoft YaHei UI", 14),
                justify="center",
            )
            r = layout["btn_start"]
            self._draw_button(r.x, r.y, r.w, r.h, "开始")
        elif g.phase == "paused":
            c.create_rectangle(360, 180, 920, 520, fill=self.PANEL, outline=self.BORDER, width=2)
            c.create_text(640, 260, text="已暂停（鼠标已解锁）", fill=self.TEXT, font=("Microsoft YaHei UI", 26, "bold"))
            r1 = layout["btn_resume"]
            r2 = layout["btn_quit"]
            self._draw_button(r1.x, r1.y, r1.w, r1.h, "继续")
            self._draw_button(r2.x, r2.y, r2.w, r2.h, "退出", fill="#475569", outline="#94a3b8")
        elif g.phase == "ended":
            c.create_rectangle(260, 120, 1020, 580, fill=self.PANEL, outline=self.BORDER, width=2)
            c.create_text(640, 200, text="训练结束", fill="#22c55e", font=("Microsoft YaHei UI", 34, "bold"))
            s = g.summary()
            stats = (
                f"击倒数：{s['knockdowns']} / {s['count']}（击倒率 {s['knockdown_rate'] * 100:.1f}%）\n"
                f"爆头击倒占比：{s['headshot_rate'] * 100:.1f}%    开枪命中率：{s['accuracy'] * 100:.1f}%\n"
                f"平均击倒用时：{s['avg_ttk_s']:.3f}s    种子：{s['seed']}"
            )
            c.create_text(640, 330, text=stats, fill=self.TEXT, font=("Microsoft YaHei UI", 16), justify="center")
            r = layout["btn_replay"]
            self._draw_button(r.x, r.y, r.w, r.h, "再来一局")

    def _on_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.pointer.release()
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if self.logger is not None:
            self.logger.close()
            self.logger = None
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    config, log_path = parse_args(argv)
    free = build_parser().parse_args(argv).free_cursor
    app = RangeApp(config=config, log_path=log_path, free_cursor=free)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
