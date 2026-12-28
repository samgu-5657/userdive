"""Tkinter UI and CLI entry point for LCA Roulette (轮盘对决).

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
    BASE_DEALER_DELAY_S,
    DEFAULT_LIVES,
    ITEM_LABELS_ZH,
    MAX_ITEMS,
    MAX_LIVES,
    MIN_LIVES,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    DealerMode,
    JsonlLogger,
    RouletteConfig,
    RouletteGame,
    compute_layout,
    slot_rect,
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
    """Create CLI parser for Roulette Duel."""
    parser = argparse.ArgumentParser(
        prog="practice.roulette",
        description="LCA Roulette（轮盘对决）：双人回合制道具轮盘练习游戏。",
    )
    parser.add_argument(
        "--lives",
        type=int,
        default=DEFAULT_LIVES,
        help=f"双方开局生命（{MIN_LIVES}–{MAX_LIVES}），默认 {DEFAULT_LIVES}。",
    )
    parser.add_argument(
        "--dealer",
        choices=[m.value for m in DealerMode],
        default=DealerMode.NORMAL.value,
        help="庄家策略：normal 或 smart，默认 normal。",
    )
    parser.add_argument("--seed", type=int, default=42, help="随机种子，默认 42。")
    parser.add_argument("--speed", type=float, default=1.0, help="庄家行动速度倍率（越大越快），默认 1.0。")
    parser.add_argument("--log", type=str, default=None, help="JSONL 日志文件路径（追加写入并立即 flush）。")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> tuple[RouletteConfig, Path | None]:
    args = build_parser().parse_args(argv)
    config = RouletteConfig(
        lives=args.lives,
        dealer=DealerMode(args.dealer),
        seed=args.seed,
        speed=args.speed,
    )
    return config, Path(args.log) if args.log else None


class RouletteApp:
    """Tkinter wrapper for :class:`RouletteGame`."""

    BG = "#0f172a"
    PANEL = "#1e293b"
    CARD = "#334155"
    BORDER = "#475569"
    TEXT = "#f8fafc"
    MUTED = "#94a3b8"
    ACCENT = "#38bdf8"
    DANGER = "#ef4444"
    WARN = "#f59e0b"
    OK = "#22c55e"
    DISABLED = "#1f2937"

    def __init__(self, config: RouletteConfig, log_path: Path | None = None) -> None:
        self.config = config
        self.game = RouletteGame(config)
        self.logger = JsonlLogger(log_path) if log_path else None
        self._start_mono = time.monotonic()
        self._closed = False
        self._dealer_after: str | None = None
        self._summary_emitted = False

        self.root = tk.Tk()
        self.root.title("LCA Roulette - 轮盘对决")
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
        self.root.bind("<Escape>", lambda _: self._on_close())
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.root.update_idletasks()
        self._log_state("init")
        self._draw()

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

    def _cancel_dealer_timer(self) -> None:
        if self._dealer_after is not None:
            try:
                self.root.after_cancel(self._dealer_after)
            except tk.TclError:
                pass
            self._dealer_after = None

    def _maybe_schedule_dealer(self) -> None:
        self._cancel_dealer_timer()
        if self._closed:
            return
        if self.game.phase == "playing" and self.game.turn == "dealer":
            delay_ms = max(50, int((BASE_DEALER_DELAY_S / self.config.speed) * 1000))
            self._dealer_after = self.root.after(delay_ms, self._on_dealer_tick)

    def _on_dealer_tick(self) -> None:
        self._dealer_after = None
        if self._closed or self.game.phase != "playing" or self.game.turn != "dealer":
            return
        act = self.game.dealer_step()
        self._log_state(f"dealer_{act}")
        self._draw()
        self._maybe_schedule_dealer()

    def _on_click(self, event: tk.Event[tk.Misc]) -> None:
        if self._closed:
            return
        prev_phase = self.game.phase
        label = self.game.handle_click(event.x, event.y)
        if label is None:
            return
        if label in ("start", "restart"):
            self._summary_emitted = False
        self._log_state(label)
        self._draw()
        if self.game.phase == "ended" and prev_phase != "ended":
            self._cancel_dealer_timer()
        else:
            self._maybe_schedule_dealer()

    def _draw_button(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        text: str,
        *,
        fill: str = "#0284c7",
        outline: str = "#7dd3fc",
        text_color: str = "#f8fafc",
        font_size: int = 15,
    ) -> None:
        self.canvas.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline, width=2)
        self.canvas.create_text(
            x + w / 2,
            y + h / 2,
            text=text,
            fill=text_color,
            font=("Microsoft YaHei UI", font_size, "bold"),
        )

    def _draw_hearts(self, x: int, y: int, current: int, maximum: int, color: str) -> None:
        for i in range(maximum):
            cx = x + i * 38
            fill = color if i < current else "#0f172a"
            outline = color if i < current else "#475569"
            self.canvas.create_oval(cx, y, cx + 28, y + 28, fill=fill, outline=outline, width=2)

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        g = self.game
        layout = compute_layout(
            g.phase,
            player_item_count=len(g.items["player"]),
            dealer_item_count=len(g.items["dealer"]),
            stealing=g.stealing,
            can_shoot=(g.phase == "playing" and g.turn == "player"),
        )

        # Header
        c.create_rectangle(0, 0, WINDOW_WIDTH, 64, fill=self.PANEL, outline="")
        dealer_zh = "普通庄家" if g.config.dealer == DealerMode.NORMAL else "聪明庄家"
        c.create_text(28, 32, anchor="w", text="轮盘对决", fill=self.TEXT, font=("Microsoft YaHei UI", 22, "bold"))
        c.create_text(
            WINDOW_WIDTH - 28,
            32,
            anchor="e",
            text=f"对手：{dealer_zh}    种子：{g.config.seed}    轮次：{g.round_number}",
            fill=self.MUTED,
            font=("Microsoft YaHei UI", 13),
        )

        if g.phase == "start":
            c.create_rectangle(300, 140, 980, 540, fill=self.PANEL, outline=self.BORDER, width=2)
            c.create_text(640, 220, text="轮盘对决", fill=self.TEXT, font=("Microsoft YaHei UI", 36, "bold"))
            c.create_text(
                640,
                310,
                text=f"与电脑庄家轮流使用道具与轮盘枪\n开局生命：{g.config.lives}    庄家：{dealer_zh}\n按 Esc 退出游戏",
                fill=self.MUTED,
                font=("Microsoft YaHei UI", 15),
                justify="center",
            )
            r = layout["btn_start"]
            self._draw_button(r.x, r.y, r.w, r.h, "开始", font_size=20)
            return

        if g.phase == "ended":
            c.create_rectangle(260, 120, 1020, 570, fill=self.PANEL, outline=self.BORDER, width=2)
            won = g.winner == "player"
            c.create_text(
                640,
                205,
                text="你赢了！" if won else "你输了",
                fill=self.OK if won else self.DANGER,
                font=("Microsoft YaHei UI", 36, "bold"),
            )
            s = g.summary()
            stats_text = (
                f"剩余生命：玩家 {s['player_lives']} / 庄家 {s['dealer_lives']}\n"
                f"轮次：{s['rounds']}    开枪次数：{s['shots_fired']}（实弹命中 {s['live_shots_hit']}）\n"
                f"使用道具：{s['items_used']} 次    本局种子：{s['seed']}"
            )
            c.create_text(
                640,
                330,
                text=stats_text,
                fill=self.TEXT,
                font=("Microsoft YaHei UI", 16),
                justify="center",
            )
            r = layout["btn_replay"]
            self._draw_button(r.x, r.y, r.w, r.h, "再来一局", font_size=20)
            return

        # Dealer panel
        c.create_rectangle(28, 76, 1252, 218, fill=self.PANEL, outline=self.BORDER, width=2)
        c.create_text(50, 104, anchor="w", text="电脑庄家", fill=self.WARN, font=("Microsoft YaHei UI", 16, "bold"))
        self._draw_hearts(50, 128, g.lives["dealer"], g.config.lives, self.WARN)
        d_status = "已铐住" if g.handcuffed["dealer"] else ("当前回合" if g.turn == "dealer" else "等待中")
        c.create_text(50, 184, anchor="w", text=f"生命：{g.lives['dealer']}/{g.config.lives}    状态：{d_status}", fill=self.TEXT, font=("Microsoft YaHei UI", 13))

        stealable = set(g.stealable_indices("player")) if g.stealing else set()
        for i in range(MAX_ITEMS):
            r = slot_rect("dealer", i)
            if i < len(g.items["dealer"]):
                label = ITEM_LABELS_ZH[g.items["dealer"][i]]
                is_steal = g.stealing and i in stealable
                c.create_rectangle(
                    r.x,
                    r.y,
                    r.x + r.w,
                    r.y + r.h,
                    fill="#7c2d12" if is_steal else self.CARD,
                    outline=self.WARN if is_steal else self.BORDER,
                    width=3 if is_steal else 1,
                )
                c.create_text(r.x + r.w / 2, r.y + r.h / 2, text=label, fill=self.TEXT, font=("Microsoft YaHei UI", 13, "bold"))
            else:
                c.create_rectangle(r.x, r.y, r.x + r.w, r.y + r.h, fill="#172033", outline="#334155", width=1)

        # Center table
        c.create_rectangle(28, 232, 1252, 466, fill="#162133", outline=self.BORDER, width=2)
        # Simple shotgun geometric shape
        c.create_rectangle(90, 290, 320, 322, fill="#64748b", outline="#cbd5e1", width=2)
        c.create_rectangle(52, 304, 108, 344, fill="#78350f", outline="#b45309", width=2)
        c.create_text(196, 266, text=f"弹匣剩余：{len(g.shells)} 发", fill=self.TEXT, font=("Microsoft YaHei UI", 15, "bold"))
        saw_txt = "伤害：2（已锯）" if g.saw_active else "伤害：1"
        c.create_text(196, 365, text=saw_txt, fill=self.DANGER if g.saw_active else self.MUTED, font=("Microsoft YaHei UI", 13, "bold"))

        last_zh = "无"
        if g.last_shell == "live":
            last_zh = "实弹（退弹）" if g.last_shell_source == "ejected" else "实弹（打出）"
        elif g.last_shell == "blank":
            last_zh = "空弹（退弹）" if g.last_shell_source == "ejected" else "空弹（打出）"
        last_color = self.DANGER if g.last_shell == "live" else (self.ACCENT if g.last_shell == "blank" else self.MUTED)
        c.create_text(400, 268, anchor="w", text=f"最近一发：{last_zh}", fill=last_color, font=("Microsoft YaHei UI", 15, "bold"))
        turn_zh = "你的回合" if g.turn == "player" else "庄家回合"
        c.create_text(1220, 268, anchor="e", text=f"当前：{turn_zh}", fill=self.OK if g.turn == "player" else self.WARN, font=("Microsoft YaHei UI", 15, "bold"))
        c.create_text(400, 318, anchor="w", text=g.last_action, fill=self.TEXT, font=("Microsoft YaHei UI", 14), width=820)

        if g.phase == "playing" and g.turn == "player":
            if g.stealing and "btn_cancel_steal" in layout:
                rb = layout["btn_cancel_steal"]
                self._draw_button(rb.x, rb.y, rb.w, rb.h, "取消", fill="#475569", outline="#94a3b8")
            elif "btn_shoot_opponent" in layout:
                r1 = layout["btn_shoot_opponent"]
                r2 = layout["btn_shoot_self"]
                self._draw_button(r1.x, r1.y, r1.w, r1.h, "打庄家", fill="#b91c1c", outline="#fca5a5")
                self._draw_button(r2.x, r2.y, r2.w, r2.h, "打自己", fill="#0369a1", outline="#7dd3fc")

        # Player panel
        c.create_rectangle(28, 480, 1252, 654, fill=self.PANEL, outline=self.BORDER, width=2)
        c.create_text(50, 514, anchor="w", text="玩家", fill=self.ACCENT, font=("Microsoft YaHei UI", 16, "bold"))
        self._draw_hearts(50, 538, g.lives["player"], g.config.lives, self.ACCENT)
        p_status = "已铐住" if g.handcuffed["player"] else ("当前回合" if g.turn == "player" else "等待中")
        c.create_text(50, 594, anchor="w", text=f"生命：{g.lives['player']}/{g.config.lives}    状态：{p_status}", fill=self.TEXT, font=("Microsoft YaHei UI", 13))

        usable = set(g.usable_indices("player"))
        for i in range(MAX_ITEMS):
            r = slot_rect("player", i)
            if i < len(g.items["player"]):
                label = ITEM_LABELS_ZH[g.items["player"][i]]
                active = i in usable and not g.stealing
                c.create_rectangle(
                    r.x,
                    r.y,
                    r.x + r.w,
                    r.y + r.h,
                    fill="#1d4ed8" if active else self.DISABLED,
                    outline=self.ACCENT if active else self.BORDER,
                    width=2 if active else 1,
                )
                c.create_text(
                    r.x + r.w / 2,
                    r.y + r.h / 2,
                    text=label,
                    fill=self.TEXT if active else self.MUTED,
                    font=("Microsoft YaHei UI", 13, "bold"),
                )
            else:
                c.create_rectangle(r.x, r.y, r.x + r.w, r.y + r.h, fill="#172033", outline="#334155", width=1)

        c.create_text(
            640,
            688,
            text="提示：点自己道具栏使用道具，再点“打庄家”或“打自己” | Esc 退出",
            fill=self.MUTED,
            font=("Microsoft YaHei UI", 12),
        )

        # Modal overlay for load_info or reveal
        if g.phase in ("load_info", "reveal"):
            c.create_rectangle(280, 170, 1000, 558, fill="#0b1220", outline=self.ACCENT, width=3)
            if g.phase == "load_info":
                live, blank = g._current_load_counts
                c.create_text(640, 248, text=f"第 {g.round_number} 轮装弹", fill=self.TEXT, font=("Microsoft YaHei UI", 26, "bold"))
                c.create_text(
                    640,
                    340,
                    text=f"实弹：{live} 发    空弹：{blank} 发\n请记住数量，点击“继续”后将隐藏",
                    fill=self.WARN,
                    font=("Microsoft YaHei UI", 20, "bold"),
                    justify="center",
                )
            else:
                rev = g._player_reveal or {}
                c.create_text(640, 248, text="查看结果", fill=self.TEXT, font=("Microsoft YaHei UI", 26, "bold"))
                c.create_text(
                    640,
                    340,
                    text=str(rev.get("text", "")),
                    fill=self.ACCENT,
                    font=("Microsoft YaHei UI", 20, "bold"),
                    justify="center",
                )
            rc = layout["btn_continue"]
            self._draw_button(rc.x, rc.y, rc.w, rc.h, "继续", font_size=18)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancel_dealer_timer()
        if self.logger is not None:
            self.logger.close()
            self.logger = None
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    config, log_path = parse_args(argv)
    app = RouletteApp(config=config, log_path=log_path)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
