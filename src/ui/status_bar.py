"""Top-edge tkinter status bar that does not steal focus or block mouse clicks."""
from __future__ import annotations

import tkinter as tk

from .logic import AgentStatus, StatusSnapshot, compute_top_bar_geometry
from .win_overlay import apply_click_through_no_activate


class StatusBar:
    """Borderless topmost status bar showing task, current step, and agent state."""

    def __init__(
        self,
        master: tk.Misc | None = None,
        initial: StatusSnapshot | None = None,
        bar_width: int = 780,
        bar_height: int = 44,
        top_margin: int = 10,
    ) -> None:
        self._owns_root = master is None
        self.window: tk.Tk | tk.Toplevel = tk.Tk() if master is None else tk.Toplevel(master)
        self._bar_width = bar_width
        self._bar_height = bar_height
        self._top_margin = top_margin
        self._closed = False

        self.window.title("LCA 状态条（演示）")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        try:
            self.window.attributes("-alpha", 0.92)
        except tk.TclError:
            pass
        self.window.configure(bg="#1d2430")
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        container = tk.Frame(self.window, bg="#1d2430", padx=12, pady=6)
        container.pack(fill=tk.BOTH, expand=True)

        self._status_badge = tk.Label(
            container,
            text="",
            fg="#ffffff",
            bg="#1f7a4c",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=10,
            pady=3,
            takefocus=0,
        )
        self._status_badge.pack(side=tk.LEFT, padx=(0, 12))

        self._task_label = tk.Label(
            container,
            text="",
            fg="#f1f5f9",
            bg="#1d2430",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
            takefocus=0,
        )
        self._task_label.pack(side=tk.LEFT, padx=(0, 14))

        self._step_label = tk.Label(
            container,
            text="",
            fg="#cbd5e1",
            bg="#1d2430",
            font=("Microsoft YaHei UI", 10),
            anchor="w",
            takefocus=0,
        )
        self._step_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        screen_w = self.window.winfo_screenwidth()
        width, height, x, y = compute_top_bar_geometry(
            screen_w, self._bar_width, self._bar_height, self._top_margin
        )
        self.window.geometry(f"{width}x{height}+{x}+{y}")

        self.update_status(
            initial or StatusSnapshot(task="等待任务", step="暂无步骤", status=AgentStatus.PAUSED)
        )
        self.window.update_idletasks()
        apply_click_through_no_activate(self.window.winfo_id())

    def update_status(self, snapshot: StatusSnapshot) -> None:
        if self._closed:
            return
        self._status_badge.configure(text=snapshot.status_label, bg=snapshot.status_color)
        self._task_label.configure(text=f"任务：{snapshot.task}")
        self._step_label.configure(text=f"步骤：{snapshot.step}")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.window.destroy()
        except tk.TclError:
            pass
