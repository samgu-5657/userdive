"""Confirmation dialog component defaulting to Cancel with a 30-second auto-cancel."""
from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from .logic import ConfirmOutcome, ConfirmRequest, ConfirmResult, ConfirmSession
from .win_overlay import bring_to_front

_POLL_INTERVAL_MS = 200


class ConfirmDialog:
    """Modal-style confirmation dialog that never defaults to approval."""

    def __init__(
        self,
        request: ConfirmRequest,
        master: tk.Misc | None = None,
        clock: Callable[[], float] | None = None,
        on_result: Callable[[ConfirmResult], None] | None = None,
    ) -> None:
        self.request = request
        self.session = ConfirmSession(request) if clock is None else ConfirmSession(request, clock=clock)
        self._on_result = on_result
        self._after_id: str | None = None
        self._destroyed = False
        self._owns_root = master is None

        self.window: tk.Tk | tk.Toplevel = tk.Tk() if master is None else tk.Toplevel(master)
        self.window.title("操作确认")
        self.window.resizable(False, False)
        self.window.attributes("-topmost", True)
        self.window.configure(bg="#f8fafc")
        self.window.protocol("WM_DELETE_WINDOW", self._on_close)

        body = tk.Frame(self.window, bg="#f8fafc", padx=20, pady=18)
        body.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            body,
            text="请确认是否执行以下操作",
            bg="#f8fafc",
            fg="#0f172a",
            font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 12))

        self._add_row(body, "要做什么：", request.action)
        self._add_row(body, "目标窗口：", request.target_window)
        self._add_row(body, "确认原因：", request.reason)

        self._countdown_label = tk.Label(
            body,
            text=self.session.countdown_text(),
            bg="#f8fafc",
            fg="#b45309",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self._countdown_label.pack(fill=tk.X, pady=(10, 14))

        buttons = tk.Frame(body, bg="#f8fafc")
        buttons.pack(fill=tk.X)

        self._cancel_btn = tk.Button(
            buttons,
            text=self.session.cancel_button_text(),
            command=self._on_cancel_click,
            width=14,
            default=tk.ACTIVE,
            bg="#e2e8f0",
            fg="#0f172a",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self._cancel_btn.pack(side=tk.RIGHT, padx=(10, 0))

        self._approve_btn = tk.Button(
            buttons,
            text="执行",
            command=self._on_approve_click,
            width=10,
            default=tk.NORMAL,
            bg="#ffffff",
            fg="#991b1b",
            font=("Microsoft YaHei UI", 10),
        )
        self._approve_btn.pack(side=tk.RIGHT)

        # Esc always cancels; Return only triggers the button that explicitly owns focus.
        self.window.bind("<Escape>", self._on_escape)
        self._cancel_btn.bind("<Return>", lambda _e: self._on_cancel_click())
        self._approve_btn.bind("<Return>", lambda _e: self._on_approve_click())

        self.window.update_idletasks()
        self._center()
        # Default focus MUST be on Cancel so accidental Enter never approves.
        self._cancel_btn.focus_set()
        self._front_tries = 3                # Windows may need a moment; Cancel has the focus, so Enter is harmless
        self.window.after(30, self._to_front)
        self._schedule_poll()

    def _to_front(self) -> None:
        if self._destroyed or self.session.decided or self._front_tries <= 0:
            return
        self._front_tries -= 1
        self.window.lift()
        if bring_to_front(self.window.winfo_id()):
            self._cancel_btn.focus_force()
        else:
            self.window.after(200, self._to_front)

    @staticmethod
    def _add_row(parent: tk.Widget, title: str, value: str) -> None:
        row = tk.Frame(parent, bg="#f8fafc")
        row.pack(fill=tk.X, pady=3)
        tk.Label(
            row,
            text=title,
            width=10,
            anchor="nw",
            bg="#f8fafc",
            fg="#475569",
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            row,
            text=value,
            wraplength=340,
            justify=tk.LEFT,
            anchor="w",
            bg="#f8fafc",
            fg="#0f172a",
            font=("Microsoft YaHei UI", 10),
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

    def _center(self) -> None:
        w = max(460, self.window.winfo_reqwidth())
        h = max(230, self.window.winfo_reqheight())
        sw = self.window.winfo_screenwidth()
        sh = self.window.winfo_screenheight()
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        self.window.geometry(f"{w}x{h}+{x}+{y}")

    def _schedule_poll(self) -> None:
        if self._destroyed or self.session.decided:
            return
        self._after_id = self.window.after(_POLL_INTERVAL_MS, self._poll)

    def _poll(self) -> None:
        self._after_id = None
        if self._destroyed:
            return
        result = self.session.tick()
        if result is not None:
            self._finish(result)
            return
        self._cancel_btn.configure(text=self.session.cancel_button_text())
        self._countdown_label.configure(text=self.session.countdown_text())
        self._schedule_poll()

    def _on_approve_click(self) -> None:
        self._finish(self.session.approve())

    def _on_cancel_click(self) -> None:
        self._finish(self.session.cancel(ConfirmOutcome.CANCELLED))

    def _on_escape(self, _event: tk.Event) -> str:
        self._finish(self.session.cancel(ConfirmOutcome.ESCAPED))
        return "break"

    def _on_close(self) -> None:
        self._finish(self.session.cancel(ConfirmOutcome.CLOSED))

    def _finish(self, result: ConfirmResult) -> None:
        if self._after_id is not None:
            try:
                self.window.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if not self._destroyed:
            self._destroyed = True
            try:
                self.window.destroy()
            except tk.TclError:
                pass
        if self._on_result is not None:
            callback = self._on_result
            self._on_result = None
            callback(result)

    def show(self) -> ConfirmResult:
        """Display the dialog until decided or closed, returning a safe result."""
        if self._owns_root:
            self.window.mainloop()
        else:
            self.window.wait_window()
        return self.session.finalize_default()
