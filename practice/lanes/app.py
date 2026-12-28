"""Tkinter UI and CLI entry point for LCA Lanes (双路对战).

This program never presses keys, clicks, or moves the mouse programmatically.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time
import tkinter as tk
from typing import Sequence

from .core import (
    ARENA_H,
    ARENA_RECT,
    ARENA_W,
    BRIDGE_HALF_W,
    CARD_SPECS,
    FIXED_DT,
    LEFT_BRIDGE_X,
    LOG_EVERY_STEPS,
    MATCH_DURATION_S,
    MAX_ENERGY,
    RIGHT_BRIDGE_X,
    RIVER_HALF_H,
    RIVER_Y,
    SCALE_PX,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    Difficulty,
    JsonlLogger,
    LanesConfig,
    LanesGame,
    arena_to_screen,
    compute_layout,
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
        prog="practice.lanes",
        description="LCA Lanes（双路对战）：实时双路卡牌对战练习游戏。",
    )
    parser.add_argument(
        "--difficulty",
        choices=[d.value for d in Difficulty],
        default=Difficulty.NORMAL.value,
        help="电脑难度：easy / normal / hard，默认 normal。",
    )
    parser.add_argument("--seed", type=int, default=42, help="随机种子，默认 42。")
    parser.add_argument("--log", type=str, default=None, help="JSONL 日志路径（每 3 步与每次出牌追加并 flush）。")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> tuple[LanesConfig, Path | None]:
    args = build_parser().parse_args(argv)
    return LanesConfig(difficulty=Difficulty(args.difficulty), seed=args.seed), Path(args.log) if args.log else None


class LanesApp:
    """Tkinter wrapper decoupling fixed-timestep simulation from rendering."""

    BG = "#0f172a"
    GRASS = "#14532d"
    GRASS_ALT = "#166534"
    RIVER = "#0284c7"
    BRIDGE = "#92400e"
    PANEL = "#1e293b"
    BORDER = "#475569"
    TEXT = "#f8fafc"
    MUTED = "#94a3b8"
    PLAYER_EDGE = "#38bdf8"
    ENEMY_EDGE = "#f87171"
    ENERGY = "#a855f7"

    def __init__(self, config: LanesConfig, log_path: Path | None = None) -> None:
        self.config = config
        self.game = LanesGame(config)
        self.logger = JsonlLogger(log_path) if log_path else None
        self._start_mono = time.monotonic()
        self._last_mono = self._start_mono
        self._accum = 0.0
        self._closed = False
        self._after_id: str | None = None
        self._summary_emitted = False

        self.root = tk.Tk()
        self.root.title("LCA Lanes - 双路对战")
        self.root.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.root.resizable(False, False)
        self.root.configure(bg=self.BG)

        self.canvas = tk.Canvas(
            self.root,
            width=WINDOW_WIDTH,
            height=WINDOW_HEIGHT,
            bg=self.BG,
            highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Button-1>", self._on_click)
        for key, idx in (("1", 0), ("2", 1), ("3", 2), ("4", 3)):
            self.root.bind(key, lambda _e, slot=idx: self._on_hotkey(slot))
        self.root.bind("<Escape>", lambda _: self._on_close())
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
                "visible": self.game.visible_state("player", origin_x=ox, origin_y=oy),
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

    def _on_hotkey(self, slot: int) -> None:
        if self.game.phase == "playing":
            self.game.toggle_slot(slot)
            self._draw()

    def _on_click(self, event: tk.Event[tk.Misc]) -> None:
        if self._closed:
            return
        label = self.game.handle_click(event.x, event.y)
        if label is None:
            return
        if label in ("start", "restart"):
            self._summary_emitted = False
            self._last_mono = time.monotonic()
            self._accum = 0.0
        if label in ("start", "restart", "play_card"):
            self._log_state(label)
        self._draw()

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
                ai_events = self.game.step(run_enemy_ai=True)
                for _ev in ai_events:
                    self._log_state("play_card")
                if self.game.step_index % LOG_EVERY_STEPS == 0:
                    self._log_state("step")
            if self.game.phase == "ended":
                self._log_state("ended")

        self._draw()
        self._schedule_tick()

    def _draw_unit_icon(self, cx: float, cy: float, r: float, card_id: str, edge: str) -> None:
        c = self.canvas
        if card_id == "knight":
            c.create_rectangle(cx - r, cy - r, cx + r, cy + r, fill="#cbd5e1", outline=edge, width=3)
        elif card_id == "swarm":
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#fde047", outline=edge, width=2)
        elif card_id == "archer":
            pts = [cx, cy - r * 1.15, cx - r, cy + r, cx + r, cy + r]
            c.create_polygon(pts, fill="#34d399", outline=edge, width=3)
        elif card_id == "giant":
            pts = [cx, cy - r * 1.1, cx + r * 1.1, cy, cx, cy + r * 1.1, cx - r * 1.1, cy]
            c.create_polygon(pts, fill="#94a3b8", outline=edge, width=4)
        elif card_id == "drone":
            pts = [cx, cy - r, cx + r * 1.3, cy + r * 0.2, cx, cy + r, cx - r * 1.3, cy + r * 0.2]
            c.create_polygon(pts, fill="#c084fc", outline=edge, width=3)
        elif card_id == "bomber":
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#fb923c", outline=edge, width=3)
        elif card_id == "zap":
            pts = [cx + r * 0.2, cy - r, cx - r * 0.5, cy + r * 0.1, cx + r * 0.1, cy + r * 0.1, cx - r * 0.2, cy + r, cx + r * 0.5, cy - r * 0.1, cx - r * 0.1, cy - r * 0.1]
            c.create_polygon(pts, fill="#facc15", outline="#fef08a", width=2)
        else:  # meteor
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#ea580c", outline="#fed7aa", width=3)

    def _draw_button(self, x: int, y: int, w: int, h: int, text: str, font_size: int = 20) -> None:
        self.canvas.create_rectangle(x, y, x + w, y + h, fill="#0284c7", outline="#7dd3fc", width=2)
        self.canvas.create_text(x + w / 2, y + h / 2, text=text, fill=self.TEXT, font=("Microsoft YaHei UI", font_size, "bold"))

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        g = self.game
        layout = compute_layout(g.phase)

        # Header
        c.create_rectangle(0, 0, WINDOW_WIDTH, 50, fill=self.PANEL, outline="")
        c.create_text(24, 25, anchor="w", text="双路对战", fill=self.TEXT, font=("Microsoft YaHei UI", 20, "bold"))
        diff_zh = {"easy": "简单", "normal": "普通", "hard": "困难"}[g.config.difficulty.value]
        remain = max(0.0, MATCH_DURATION_S - g.elapsed_s)
        c.create_text(
            WINDOW_WIDTH - 24,
            25,
            anchor="e",
            text=f"难度：{diff_zh}    剩余时间：{remain:.1f}s    种子：{g.config.seed}",
            fill=self.MUTED,
            font=("Microsoft YaHei UI", 13),
        )

        if g.phase == "start":
            c.create_rectangle(290, 140, 990, 540, fill=self.PANEL, outline=self.BORDER, width=2)
            c.create_text(640, 220, text="双路对战", fill=self.TEXT, font=("Microsoft YaHei UI", 36, "bold"))
            c.create_text(
                640,
                318,
                text=(
                    f"实时双路出牌拆塔（每局 120 秒）\n难度：{diff_zh}    种子：{g.config.seed}\n"
                    "按 1–4 或点击手牌选牌，再点场地放置；Esc 退出"
                ),
                fill=self.MUTED,
                font=("Microsoft YaHei UI", 15),
                justify="center",
            )
            r = layout["btn_start"]
            self._draw_button(r.x, r.y, r.w, r.h, "开始")
            return

        if g.phase == "ended":
            c.create_rectangle(260, 120, 1020, 570, fill=self.PANEL, outline=self.BORDER, width=2)
            if g.winner == "player":
                title, col = "你赢了！", "#22c55e"
            elif g.winner == "enemy":
                title, col = "你输了", "#ef4444"
            else:
                title, col = "平局", "#facc15"
            c.create_text(640, 205, text=title, fill=col, font=("Microsoft YaHei UI", 36, "bold"))
            s = g.summary()
            stats = (
                f"剩余塔数：玩家 {s['player_towers']} / 电脑 {s['enemy_towers']}\n"
                f"主塔生命：玩家 {s['player_main_hp_pct']*100:.0f}% / 电脑 {s['enemy_main_hp_pct']*100:.0f}%\n"
                f"出牌数：玩家 {s['player_cards_played']} / 电脑 {s['enemy_cards_played']}    用时：{s['elapsed_s']:.1f}s"
            )
            c.create_text(640, 330, text=stats, fill=self.TEXT, font=("Microsoft YaHei UI", 16), justify="center")
            r = layout["btn_replay"]
            self._draw_button(r.x, r.y, r.w, r.h, "再来一局")
            return

        # Arena background & lane stripes
        ar = ARENA_RECT
        c.create_rectangle(ar.x, ar.y, ar.x + ar.w, ar.y + ar.h, fill=self.GRASS, outline=self.BORDER, width=2)
        for bx in (LEFT_BRIDGE_X, RIGHT_BRIDGE_X):
            x0, _ = arena_to_screen(bx - 1.4, 0)
            x1, _ = arena_to_screen(bx + 1.4, 0)
            c.create_rectangle(x0, ar.y, x1, ar.y + ar.h, fill=self.GRASS_ALT, outline="")

        # River
        _, ry0 = arena_to_screen(0, RIVER_Y - RIVER_HALF_H)
        _, ry1 = arena_to_screen(0, RIVER_Y + RIVER_HALF_H)
        c.create_rectangle(ar.x, ry0, ar.x + ar.w, ry1, fill=self.RIVER, outline="")

        # Bridges
        for bx in (LEFT_BRIDGE_X, RIGHT_BRIDGE_X):
            x0, _ = arena_to_screen(bx - BRIDGE_HALF_W, 0)
            x1, _ = arena_to_screen(bx + BRIDGE_HALF_W, 0)
            c.create_rectangle(x0, ry0 - 3, x1, ry1 + 3, fill=self.BRIDGE, outline="#fde68a", width=2)

        # Spell effects
        for eff in g.effects:
            sx, sy = arena_to_screen(eff.x, eff.y)
            rp = eff.radius * SCALE_PX
            c.create_oval(sx - rp, sy - rp, sx + rp, sy + rp, outline=eff.color, width=4)

        # Pending spells
        for sp in g.spells:
            sx, sy = arena_to_screen(sp.x, sp.y)
            rp = sp.radius * SCALE_PX
            c.create_oval(sx - rp, sy - rp, sx + rp, sy + rp, outline="#fef08a", width=2, dash=(6, 4))

        # Towers
        for t in g.towers:
            sx, sy = arena_to_screen(t.x, t.y)
            rp = t.radius * SCALE_PX * 0.85
            edge = self.PLAYER_EDGE if t.side == "player" else self.ENEMY_EDGE
            if t.hp <= 0:
                c.create_rectangle(sx - rp * 0.7, sy - rp * 0.7, sx + rp * 0.7, sy + rp * 0.7, fill="#1f2937", outline="#475569", width=2)
                continue
            c.create_rectangle(sx - rp, sy - rp, sx + rp, sy + rp, fill="#334155", outline=edge, width=4)
            c.create_text(sx, sy, text=f"{int(t.hp)}", fill=self.TEXT, font=("Microsoft YaHei UI", 10, "bold"))

        # Units + HP bars
        for u in g.units:
            spec = CARD_SPECS[u.card_id]
            sx, sy = arena_to_screen(u.x, u.y)
            rp = max(7.0, spec.radius * SCALE_PX)
            edge = self.PLAYER_EDGE if u.side == "player" else self.ENEMY_EDGE
            self._draw_unit_icon(sx, sy, rp, u.card_id, edge)
            # HP bar
            bw = 26
            frac = max(0.0, min(1.0, u.hp / u.max_hp))
            c.create_rectangle(sx - bw / 2, sy - rp - 8, sx + bw / 2, sy - rp - 3, fill="#0f172a", outline="")
            c.create_rectangle(sx - bw / 2, sy - rp - 8, sx - bw / 2 + bw * frac, sy - rp - 3, fill=edge, outline="")

        # Left side tower HP panel
        c.create_rectangle(24, 56, 256, 400, fill=self.PANEL, outline=self.BORDER, width=2)
        c.create_text(40, 82, anchor="w", text="防御塔生命", fill=self.TEXT, font=("Microsoft YaHei UI", 14, "bold"))
        y_off = 118
        slot_zh = {"left": "左塔", "right": "右塔", "main": "主塔"}
        for side, label, col in (("enemy", "电脑", self.ENEMY_EDGE), ("player", "玩家", self.PLAYER_EDGE)):
            c.create_text(40, y_off, anchor="w", text=label, fill=col, font=("Microsoft YaHei UI", 13, "bold"))
            y_off += 28
            for t in g.towers:
                if t.side == side:
                    c.create_text(
                        48,
                        y_off,
                        anchor="w",
                        text=f"{slot_zh[t.slot]}：{int(t.hp)}/{int(t.max_hp)}",
                        fill=self.TEXT if t.hp > 0 else self.MUTED,
                        font=("Microsoft YaHei UI", 12),
                    )
                    y_off += 26
            y_off += 12

        # Right side info panel
        c.create_rectangle(1024, 56, 1256, 300, fill=self.PANEL, outline=self.BORDER, width=2)
        c.create_text(1040, 84, anchor="w", text="操作说明", fill=self.TEXT, font=("Microsoft YaHei UI", 14, "bold"))
        c.create_text(
            1040,
            150,
            anchor="w",
            text="1–4 / 点牌：选牌\n再点同一张：取消\n点击场地：放置\n单位仅限己方半场\n法术可放任意位置",
            fill=self.MUTED,
            font=("Microsoft YaHei UI", 12),
        )
        c.create_text(1040, 240, anchor="w", text="蓝框=己方 红框=敌方", fill=self.TEXT, font=("Microsoft YaHei UI", 12))

        # Bottom energy bar
        c.create_rectangle(278, 612, 410, 704, fill=self.PANEL, outline=self.ENERGY, width=2)
        c.create_text(344, 638, text="能量", fill=self.MUTED, font=("Microsoft YaHei UI", 12))
        c.create_text(344, 668, text=f"{g.energy['player']:.1f}/{int(MAX_ENERGY)}", fill=self.TEXT, font=("Microsoft YaHei UI", 16, "bold"))
        frac = max(0.0, min(1.0, g.energy["player"] / MAX_ENERGY))
        c.create_rectangle(290, 686, 398, 696, fill="#0f172a", outline="")
        c.create_rectangle(290, 686, 290 + 108 * frac, 696, fill=self.ENERGY, outline="")

        # Hand cards
        for i in range(4):
            r = layout[f"card_{i}"]
            cid = g.hands["player"][i]
            spec = CARD_SPECS[cid]
            affordable = g.energy["player"] + 1e-9 >= spec.cost
            selected = g.selected_slot == i
            c.create_rectangle(
                r.x,
                r.y,
                r.x + r.w,
                r.y + r.h,
                fill="#1e3a8a" if selected else (self.PANEL if affordable else "#111827"),
                outline="#facc15" if selected else (self.PLAYER_EDGE if affordable else "#334155"),
                width=4 if selected else 2,
            )
            self._draw_unit_icon(r.x + r.w / 2, r.y + 34, 15, cid, self.PLAYER_EDGE)
            c.create_text(r.x + r.w / 2, r.y + 66, text=spec.label_zh, fill=self.TEXT if affordable else self.MUTED, font=("Microsoft YaHei UI", 12, "bold"))
            c.create_text(r.x + 14, r.y + 14, text=f"{spec.cost}", fill="#e9d5ff", font=("Microsoft YaHei UI", 11, "bold"))
            c.create_text(r.x + r.w - 14, r.y + 14, text=f"[{i+1}]", fill=self.MUTED, font=("Microsoft YaHei UI", 10))

        # Next card preview
        nxt = CARD_SPECS[g.queues["player"][0]]
        c.create_rectangle(906, 612, 1002, 704, fill=self.PANEL, outline=self.BORDER, width=2)
        c.create_text(954, 628, text="下一张", fill=self.MUTED, font=("Microsoft YaHei UI", 11))
        self._draw_unit_icon(954, 658, 12, nxt.id, self.PLAYER_EDGE)
        c.create_text(954, 686, text=f"{nxt.label_zh}({nxt.cost})", fill=self.TEXT, font=("Microsoft YaHei UI", 10))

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
        if self.logger is not None:
            self.logger.close()
            self.logger = None
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    config, log_path = parse_args(argv)
    app = LanesApp(config=config, log_path=log_path)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
