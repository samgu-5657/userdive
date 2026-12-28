"""Tkinter UI and CLI entry point for LCA Liars (吹牛牌).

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
    BASE_OPPONENT_DELAY_S,
    CARD_LABELS_ZH,
    CYLINDER_SLOTS,
    NUM_PLAYERS,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    JsonlLogger,
    LiarsConfig,
    LiarsGame,
    compute_layout,
    seat_panel_rect,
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
        prog="practice.liars",
        description="LCA Liars（吹牛牌）：四人吹牛纸牌练习游戏。",
    )
    parser.add_argument("--seed", type=int, default=42, help="随机种子，默认 42。")
    parser.add_argument("--speed", type=float, default=1.0, help="对手行动速度倍率（越大越快），默认 1.0。")
    parser.add_argument("--log", type=str, default=None, help="JSONL 日志文件路径（追加写入并立即 flush）。")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> tuple[LiarsConfig, Path | None]:
    args = build_parser().parse_args(argv)
    return LiarsConfig(seed=args.seed, speed=args.speed), Path(args.log) if args.log else None


class LiarsApp:
    """Tkinter wrapper for :class:`LiarsGame`."""

    BG = "#0b1915"
    TABLE = "#14532d"
    PANEL = "#1e293b"
    BORDER = "#475569"
    TEXT = "#f8fafc"
    MUTED = "#94a3b8"
    ACCENT = "#38bdf8"
    WARN = "#f59e0b"
    DANGER = "#ef4444"
    OK = "#22c55e"
    DISABLED = "#334155"

    def __init__(self, config: LiarsConfig, log_path: Path | None = None) -> None:
        self.config = config
        self.game = LiarsGame(config)
        self.logger = JsonlLogger(log_path) if log_path else None
        self._start_mono = time.monotonic()
        self._closed = False
        self._bot_after: str | None = None
        self._summary_emitted = False

        self.root = tk.Tk()
        self.root.title("LCA Liars - 吹牛牌")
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
                "visible": self.game.visible_state(0, origin_x=ox, origin_y=oy),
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

    def _cancel_bot_timer(self) -> None:
        if self._bot_after is not None:
            try:
                self.root.after_cancel(self._bot_after)
            except tk.TclError:
                pass
            self._bot_after = None

    def _maybe_schedule_bot(self) -> None:
        self._cancel_bot_timer()
        if self._closed:
            return
        if self.game.phase == "playing" and self.game.turn != 0:
            delay_ms = max(50, int((BASE_OPPONENT_DELAY_S / self.config.speed) * 1000))
            self._bot_after = self.root.after(delay_ms, self._on_bot_tick)

    def _on_bot_tick(self) -> None:
        self._bot_after = None
        if self._closed or self.game.phase != "playing" or self.game.turn == 0:
            return
        act = self.game.opponent_step(pause_on_reveal=True)
        self._log_state(f"bot_{act}")
        self._draw()
        self._maybe_schedule_bot()

    def _on_click(self, event: tk.Event[tk.Misc]) -> None:
        if self._closed:
            return
        label = self.game.handle_click(event.x, event.y)
        if label is None:
            return
        if label in ("start", "restart"):
            self._summary_emitted = False
        self._log_state(label)
        self._draw()
        if self.game.phase == "ended":
            self._cancel_bot_timer()
        else:
            self._maybe_schedule_bot()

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
        font_size: int = 16,
    ) -> None:
        self.canvas.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline, width=2)
        self.canvas.create_text(
            x + w / 2,
            y + h / 2,
            text=text,
            fill=text_color,
            font=("Microsoft YaHei UI", font_size, "bold"),
        )

    def _draw_cylinder_dots(self, x: int, y: int, penalties: int) -> None:
        for i in range(CYLINDER_SLOTS):
            cx = x + i * 24
            filled = i < penalties
            self.canvas.create_oval(
                cx,
                y,
                cx + 16,
                y + 16,
                fill=self.DANGER if filled else "#0f172a",
                outline=self.DANGER if filled else "#64748b",
                width=2,
            )

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        g = self.game
        layout = compute_layout(
            g.phase,
            hand_size=len(g.hands[0]),
            can_play=g.can_play(0),
            can_challenge=g.can_challenge(0),
        )

        # Header
        c.create_rectangle(0, 0, WINDOW_WIDTH, 60, fill=self.PANEL, outline="")
        c.create_text(28, 30, anchor="w", text="吹牛牌", fill=self.TEXT, font=("Microsoft YaHei UI", 22, "bold"))
        c.create_text(
            WINDOW_WIDTH - 28,
            30,
            anchor="e",
            text=f"轮次：{g.round_number}    桌牌：{g.table_card}    种子：{g.config.seed}",
            fill=self.MUTED,
            font=("Microsoft YaHei UI", 13),
        )

        if g.phase == "start":
            c.create_rectangle(300, 140, 980, 540, fill=self.PANEL, outline=self.BORDER, width=2)
            c.create_text(640, 220, text="吹牛牌", fill=self.TEXT, font=("Microsoft YaHei UI", 36, "bold"))
            c.create_text(
                640,
                315,
                text="四人纸牌游戏：玩家对三位性格不同的电脑对手\nQ / K / A 各 6 张，王 2 张（可当任意牌）\n按 Esc 退出游戏",
                fill=self.MUTED,
                font=("Microsoft YaHei UI", 15),
                justify="center",
            )
            r = layout["btn_start"]
            self._draw_button(r.x, r.y, r.w, r.h, "开始", font_size=20)
            return

        if g.phase == "ended":
            c.create_rectangle(260, 120, 1020, 570, fill=self.PANEL, outline=self.BORDER, width=2)
            won = g.winner == 0
            title = "你赢了！" if won else f"已出局（第 {g.player_rank or 4} 名）"
            c.create_text(640, 205, text=title, fill=self.OK if won else self.DANGER, font=("Microsoft YaHei UI", 34, "bold"))
            s = g.summary()
            stats = (
                f"本局轮次：{s['rounds']}    出牌：{s['plays']} 次    质疑：{s['challenges']} 次\n"
                f"抓到吹牛：{s['lies_caught']} 次    误质疑：{s['false_challenges']} 次\n"
                f"本局种子：{s['seed']}"
            )
            c.create_text(640, 330, text=stats, fill=self.TEXT, font=("Microsoft YaHei UI", 16), justify="center")
            r = layout["btn_replay"]
            self._draw_button(r.x, r.y, r.w, r.h, "再来一局", font_size=20)
            return

        # Felt table center
        c.create_oval(300, 208, 980, 480, fill=self.TABLE, outline="#166534", width=6)
        c.create_text(640, 258, text=f"桌牌：{g.table_card}", fill="#fef08a", font=("Microsoft YaHei UI", 28, "bold"))
        if g.last_play is not None:
            lp_seat = int(g.last_play["seat"])
            lp_cnt = int(g.last_play["count"])
            lp_text = f"上次出牌：{g.names[lp_seat]} 出了 {lp_cnt} 张"
        else:
            lp_text = "上次出牌：无（本轮首家）"
        c.create_text(640, 326, text=lp_text, fill=self.TEXT, font=("Microsoft YaHei UI", 16, "bold"))
        c.create_text(640, 386, text=g.last_action, fill="#e2e8f0", font=("Microsoft YaHei UI", 13), width=560, justify="center")

        # Draw seat panels
        for s in range(NUM_PLAYERS):
            pr = seat_panel_rect(s)
            active = g.phase == "playing" and g.turn == s and g.alive[s]
            outline = self.WARN if active else (self.BORDER if g.alive[s] else "#334155")
            fill = self.PANEL if g.alive[s] else "#111827"
            c.create_rectangle(pr.x, pr.y, pr.x + pr.w, pr.y + pr.h, fill=fill, outline=outline, width=3 if active else 2)
            name = g.names[s] if s == 0 else g.names[s]
            c.create_text(
                pr.x + 14,
                pr.y + 24,
                anchor="w",
                text=name if g.alive[s] else f"{name}（出局）",
                fill=self.TEXT if g.alive[s] else self.MUTED,
                font=("Microsoft YaHei UI", 13, "bold"),
            )
            c.create_text(
                pr.x + 14,
                pr.y + 56,
                anchor="w",
                text=f"手牌：{len(g.hands[s])} 张",
                fill=self.ACCENT if s == 0 else "#cbd5e1",
                font=("Microsoft YaHei UI", 13),
            )
            c.create_text(
                pr.x + 14,
                pr.y + 84,
                anchor="w",
                text=f"受罚：{g.penalties[s]}/{CYLINDER_SLOTS}",
                fill=self.WARN if g.penalties[s] > 0 else self.MUTED,
                font=("Microsoft YaHei UI", 12),
            )
            if s != 0:
                self._draw_cylinder_dots(pr.x + 14, pr.y + 108, g.penalties[s])
            else:
                self._draw_cylinder_dots(pr.x + 14, pr.y + 112, min(g.penalties[s], 5))
                if g.penalties[s] == 6:
                    c.create_text(pr.x + 14, pr.y + 144, anchor="w", text="已满 6/6", fill=self.DANGER, font=("Microsoft YaHei UI", 11))

        # Player's hand cards
        for i, card in enumerate(g.hands[0]):
            r = layout.get(f"card_{i}")
            if r is None:
                # Non-clickable visual position when it's not player's turn
                card_w, card_h, gap = 104, 136, 20
                total_w = len(g.hands[0]) * card_w + max(0, len(g.hands[0]) - 1) * gap
                start_x = 460 - total_w // 2
                x, y, w, h = start_x + i * (card_w + gap), 524, card_w, card_h
            else:
                x, y, w, h = r.x, r.y, r.w, r.h
            sel = i in g.selected
            dy = -16 if sel else 0
            c.create_rectangle(
                x,
                y + dy,
                x + w,
                y + h + dy,
                fill="#fef9c3" if sel else "#f8fafc",
                outline=self.WARN if sel else "#334155",
                width=4 if sel else 2,
            )
            color = "#b91c1c" if card == "J" else ("#0369a1" if card == g.table_card else "#0f172a")
            c.create_text(x + w / 2, y + h / 2 + dy, text=CARD_LABELS_ZH[card], fill=color, font=("Microsoft YaHei UI", 30, "bold"))

        # Action buttons (grayed out when unusable)
        play_rect = compute_layout("playing", can_play=True)["btn_play"]
        chal_rect = compute_layout("playing", can_challenge=True)["btn_challenge"]
        can_play = g.can_play(0)
        can_chal = g.can_challenge(0)
        self._draw_button(
            play_rect.x,
            play_rect.y,
            play_rect.w,
            play_rect.h,
            f"出牌（{len(g.selected)}）",
            fill="#0284c7" if can_play else self.DISABLED,
            outline="#7dd3fc" if can_play else self.BORDER,
            text_color=self.TEXT if can_play else self.MUTED,
        )
        self._draw_button(
            chal_rect.x,
            chal_rect.y,
            chal_rect.w,
            chal_rect.h,
            "质疑",
            fill="#b91c1c" if can_chal else self.DISABLED,
            outline="#fca5a5" if can_chal else self.BORDER,
            text_color=self.TEXT if can_chal else self.MUTED,
        )

        hint = "提示：点击手牌选中（最多 3 张），再点“出牌”或“质疑” | Esc 退出"
        if g.phase == "playing" and g.turn == 0 and g.must_challenge(0):
            hint = "其他玩家手牌已打光，你必须点击“质疑”！"
        c.create_text(640, 694, text=hint, fill=self.MUTED, font=("Microsoft YaHei UI", 12))

        # Reveal overlay after challenge
        if g.phase == "reveal" and g.reveal_info is not None:
            c.create_rectangle(240, 150, 1040, 566, fill="#0b1220", outline=self.WARN, width=3)
            c.create_text(640, 220, text="质疑翻牌", fill=self.TEXT, font=("Microsoft YaHei UI", 28, "bold"))
            cards = g.reveal_info["cards"]
            cw, ch, gap = 110, 144, 24
            tx = 640 - (len(cards) * cw + (len(cards) - 1) * gap) / 2
            for idx, card in enumerate(cards):
                x = tx + idx * (cw + gap)
                c.create_rectangle(x, 268, x + cw, 268 + ch, fill="#f8fafc", outline=self.ACCENT, width=3)
                color = "#b91c1c" if card == "J" else ("#0369a1" if card == g.table_card else "#0f172a")
                c.create_text(x + cw / 2, 268 + ch / 2, text=CARD_LABELS_ZH[card], fill=color, font=("Microsoft YaHei UI", 32, "bold"))
            c.create_text(640, 446, text=g.reveal_info["text"], fill=self.WARN, font=("Microsoft YaHei UI", 15, "bold"), width=740, justify="center")
            rc = layout["btn_continue"]
            self._draw_button(rc.x, rc.y, rc.w, rc.h, "继续", font_size=18)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancel_bot_timer()
        if self.logger is not None:
            self.logger.close()
            self.logger = None
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main(argv: Sequence[str] | None = None) -> int:
    enable_dpi_awareness()
    config, log_path = parse_args(argv)
    app = LiarsApp(config=config, log_path=log_path)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
