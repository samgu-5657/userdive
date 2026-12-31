"""The home window: choose how to use the assistant, see and change the model, change the settings.

It draws and passes on; what happens is in app.main.Desk. Everything here runs in the main thread.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog
from typing import Callable

from PIL import ImageTk

from . import paint
from .paint import ACCENT, ACCENT_SOFT, GROUND, INK, LINE, PAPER, SOFT

FONT = "Microsoft YaHei UI"
W, H, SIDE = 1000, 700, 176
MODES = (("voice", "mic", "用说的", "打开悬浮小球，点一下开始说话，再点一下结束"),
         ("type", "keys", "用打字的", "在下面输入要做的事，按回车就去做"),
         ("plan", "eye", "只看计划", "说或打字都行，只告诉你打算怎么做，不动电脑"))
MODEL_LOOK = {"off": ("#98a2b3", "没有启动"), "starting": (paint.ORANGE, "正在启动"), "ready": (paint.GREEN, "已就绪"),
              "failed": (paint.RED, "启动失败"), "foreign": (paint.BLUE, "由别的窗口启动")}


class Button(tk.Canvas):
    def __init__(self, master, text: str, command: Callable[[], None], *, w: int = 0, h: int = 36, main: bool = False, icon: str = "",
                 ground: str = ""):
        self.ground = ground or master.cget("bg")
        self.main, self.icon, self.command, self.enabled = main, icon, command, True
        w = w or 28 + 15 * len(text) + (22 if icon else 0)
        super().__init__(master, width=w, height=h, bg=self.ground, highlightthickness=0, cursor="hand2")
        self.size, self.text, self._keep = (w, h), text, []
        self.bind("<Enter>", lambda e: self._paint(True))
        self.bind("<Leave>", lambda e: self._paint(False))
        self.bind("<ButtonRelease-1>", self._pressed)
        self._paint(False)

    def _pressed(self, e) -> None:
        if self.enabled and 0 <= e.x <= self.size[0] and 0 <= e.y <= self.size[1]:
            self.command()

    def set(self, *, text: str | None = None, enabled: bool | None = None, icon: str | None = None, main: bool | None = None) -> None:
        new = (self.text if text is None else text, self.enabled if enabled is None else enabled,
               self.icon if icon is None else icon, self.main if main is None else main)
        if new != (self.text, self.enabled, self.icon, self.main):
            self.text, self.enabled, self.icon, self.main = new
            self.configure(cursor="hand2" if self.enabled else "arrow")
            self._paint(False)

    def _paint(self, over: bool) -> None:
        w, h = self.size
        over = over and self.enabled
        fill, ink, line = ((("#18664c" if over else ACCENT), "#ffffff", "") if self.main else (("#eef1f5" if over else PAPER), INK, LINE))
        if not self.enabled:
            fill, ink, line = "#eceff3", "#98a2b3", LINE
        self.delete("all")
        self._keep = [ImageTk.PhotoImage(paint.rounded(w, h, 9, fill, line, self.ground), master=self)]
        self.create_image(0, 0, image=self._keep[0], anchor="nw")
        x = w / 2
        if self.icon:
            self._keep.append(ImageTk.PhotoImage(paint.picture(self.icon, 18, ink, fill), master=self))
            wide = 15 * len(self.text)
            self.create_image((w / 2 - wide / 2 - 4) if self.text else w / 2, h / 2, image=self._keep[1])
            x = w / 2 + 11
        self.create_text(x, h / 2, text=self.text, fill=ink, font=(FONT, 10, "bold" if self.main else "normal"))


class Switch(tk.Canvas):
    def __init__(self, master, on: bool, changed: Callable[[bool], None]):
        super().__init__(master, width=46, height=26, bg=master.cget("bg"), highlightthickness=0, cursor="hand2")
        self.on, self._changed = on, changed
        self.bind("<ButtonRelease-1>", self._flip)
        self._paint()

    def _flip(self, _e) -> None:
        self.on = not self.on
        self._paint()
        self._changed(self.on)

    def _paint(self) -> None:
        self.delete("all")
        ground = self.cget("bg")
        self._keep = [ImageTk.PhotoImage(paint.rounded(44, 24, 12, ACCENT if self.on else "#c3cad5", "", ground), master=self),
                      ImageTk.PhotoImage(paint.rounded(18, 18, 9, "#ffffff", "", ACCENT if self.on else "#c3cad5"), master=self)]
        self.create_image(1, 1, image=self._keep[0], anchor="nw")
        self.create_image(24 if self.on else 4, 4, image=self._keep[1], anchor="nw")


class Card(tk.Canvas):
    """One of the three ways to use the assistant."""

    def __init__(self, master, icon: str, title: str, words: str, command: Callable[[], None], w: int, h: int = 128):
        super().__init__(master, width=w, height=h, bg=GROUND, highlightthickness=0, cursor="hand2")
        self.w, self.h, self.icon, self.title, self.words = w, h, icon, title, words
        self.chosen = self._over = False
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", lambda e: command())
        self._paint()

    def _hover(self, over: bool) -> None:
        self._over = over
        self._paint()

    def choose(self, yes: bool) -> None:
        if yes != self.chosen:
            self.chosen = yes
            self._paint()

    def _paint(self) -> None:
        self.delete("all")
        line = ACCENT if self.chosen or self._over else LINE
        self._keep = [ImageTk.PhotoImage(paint.rounded(self.w, self.h, 14, PAPER, line, GROUND, 2 if self.chosen else 1), master=self),
                      ImageTk.PhotoImage(paint.rounded(40, 40, 11, ACCENT if self.chosen else ACCENT_SOFT, "", PAPER), master=self),
                      ImageTk.PhotoImage(paint.picture(self.icon, 24, "#ffffff" if self.chosen else ACCENT, ACCENT if self.chosen else ACCENT_SOFT),
                                         master=self)]
        self.create_image(0, 0, image=self._keep[0], anchor="nw")
        self.create_image(18, 18, image=self._keep[1], anchor="nw")
        self.create_image(38, 38, image=self._keep[2])
        self.create_text(70, 38, text=self.title, anchor="w", fill=INK, font=(FONT, 13, "bold"))
        if self.chosen:
            self.create_text(self.w - 18, 38, text="使用中", anchor="e", fill=ACCENT, font=(FONT, 9, "bold"))
        self.create_text(18, 72, text=self.words, anchor="nw", width=self.w - 36, fill=SOFT, font=(FONT, 9))


def label(master, text="", size=10, colour=INK, bold=False, **more) -> tk.Label:
    return tk.Label(master, text=text, bg=master.cget("bg"), fg=colour, font=(FONT, size, "bold" if bold else "normal"), **more)


def field(master, width: int, **more) -> tk.Entry:
    return tk.Entry(master, width=width, font=(FONT, 10), relief=tk.FLAT, bg=PAPER, fg=INK, highlightthickness=1, highlightbackground="#c3cad5",
                    highlightcolor=ACCENT, **more)


def panel(master, **pack) -> tk.Frame:
    outer = tk.Frame(master, bg=LINE, padx=1, pady=1)
    outer.pack(**{"fill": tk.X, **pack})
    inner = tk.Frame(outer, bg=PAPER, padx=18, pady=14)
    inner.pack(fill=tk.BOTH, expand=True)
    return inner


class Home:
    def __init__(self, root: tk.Tk, desk):
        self.root, self.desk = root, desk
        root.title("桌面助手")
        root.configure(bg=GROUND)
        root.resizable(False, False)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{W}x{H}+{max(0, (sw - W) // 2)}+{max(0, (sh - H) // 2 - 20)}")
        self._icon = ImageTk.PhotoImage(paint.ball(66, "listening", True, False, False, False).crop((0, 0, 82, 82)).resize((48, 48)), master=root)
        root.iconphoto(True, self._icon)
        side = tk.Frame(root, bg=PAPER, width=SIDE)
        side.pack(side=tk.LEFT, fill=tk.Y)
        side.pack_propagate(False)
        tk.Frame(root, bg=LINE, width=1).pack(side=tk.LEFT, fill=tk.Y)
        label(side, "桌面助手", 14, bold=True, anchor="w").pack(fill=tk.X, padx=20, pady=(24, 18))
        self._tabs, self.pages = {}, {}
        for name, text in (("home", "主页"), ("model", "模型"), ("memory", "记忆"), ("settings", "设置")):
            tab = label(side, text, 11, anchor="w", padx=16, pady=9, cursor="hand2")
            tab.pack(fill=tk.X, padx=10, pady=2)
            tab.bind("<ButtonRelease-1>", lambda e, n=name: self.open(n))
            self._tabs[name] = tab
        label(side, "急停：Ctrl+Alt+Shift+S\n任何时候都有效", 9, SOFT, justify=tk.LEFT, anchor="w").pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=18)
        body = tk.Frame(root, bg=GROUND)
        body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for name in self._tabs:
            self.pages[name] = tk.Frame(body, bg=GROUND, padx=26, pady=22)
        self._home(self.pages["home"])
        self._model(self.pages["model"])
        self._memory(self.pages["memory"])
        self._settings(self.pages["settings"])
        self.page = ""
        self.open("home")

    def open(self, name: str) -> None:
        for n, page in self.pages.items():
            on = n == name
            page.pack(fill=tk.BOTH, expand=True) if on else page.pack_forget()
            self._tabs[n].configure(bg=ACCENT_SOFT if on else PAPER, fg=ACCENT if on else INK, font=(FONT, 11, "bold" if on else "normal"))
        self.page = name
        if name == "model":
            self.desk.refresh_models()
        elif name == "memory":
            self.desk.show_memory()

    # ------------------------------------------------------------ home page
    def _home(self, page: tk.Frame) -> None:
        top = tk.Frame(page, bg=GROUND)
        top.pack(fill=tk.X)
        label(top, "你想怎么用？", 16, bold=True).pack(side=tk.LEFT)
        self.model_button = Button(top, "启动模型", self.desk.model_on_off, w=92, h=32)
        self.model_button.pack(side=tk.RIGHT)
        self.model_line = label(top, "", 10, SOFT)
        self.model_line.pack(side=tk.RIGHT, padx=(6, 12))
        self.model_dot = label(top, "●", 10, "#98a2b3")
        self.model_dot.pack(side=tk.RIGHT)
        row = tk.Frame(page, bg=GROUND)
        row.pack(fill=tk.X, pady=(18, 14))
        wide = (W - SIDE - 1 - 52 - 28) // 3
        self.cards = {}
        for i, (mode, icon, title, words) in enumerate(MODES):
            c = Card(row, icon, title, words, lambda m=mode: self.desk.choose(m), wide)
            c.pack(side=tk.LEFT, padx=(0 if i == 0 else 14, 0))
            self.cards[mode] = c
        foot = tk.Frame(page, bg=GROUND)
        foot.pack(side=tk.BOTTOM, fill=tk.X, pady=(12, 0))
        self.ball_button = Button(foot, "悬浮小球", self.desk.ball_on_off, w=112)
        self.ball_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.stop_button = Button(foot, "停止", self.desk.stop, w=64)
        self.stop_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.task_button = Button(foot, "暂停", self.desk.pause_or_go_on, w=84, icon="pause")
        self.task_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.mic_button = Button(foot, "开麦克风", self.desk.mic, w=126, icon="mic")
        self.mic_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.speak_switch = Switch(foot, self.desk.settings.speak, lambda on: self.desk.change("speak", on))
        self.speak_switch.pack(side=tk.LEFT)
        label(foot, "读出结果", 10).pack(side=tk.LEFT, padx=(6, 10))
        Button(foot, "再读一遍", self.desk.read_again, w=84).pack(side=tk.LEFT)
        line = tk.Frame(page, bg=LINE, padx=1, pady=1)
        line.pack(side=tk.BOTTOM, fill=tk.X)
        inner = tk.Frame(line, bg=PAPER)
        inner.pack(fill=tk.X)
        self.entry = tk.Entry(inner, relief=tk.FLAT, bg=PAPER, fg=INK, font=(FONT, 11), insertbackground=INK, disabledbackground="#f7f8fa")
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=14, pady=11)
        self.entry.bind("<Return>", lambda e: self._send())
        self.send_button = Button(inner, "发送", self._send, w=72, h=34, main=True)
        self.send_button.pack(side=tk.RIGHT, padx=6)
        self.state_line = label(page, "", 9, SOFT, anchor="w")
        self.state_line.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 6))
        box = tk.Frame(page, bg=LINE, padx=1, pady=1)
        box.pack(fill=tk.BOTH, expand=True)
        self.talk = tk.Text(box, relief=tk.FLAT, bg=PAPER, fg=INK, font=(FONT, 10), wrap=tk.WORD, padx=16, pady=12, spacing3=6, state=tk.DISABLED,
                            cursor="arrow", height=5)
        self.talk.pack(fill=tk.BOTH, expand=True)
        for tag, colour, bold in (("you", INK, True), ("result", ACCENT, False), ("hint", SOFT, False), ("bad", paint.RED, False)):
            self.talk.tag_configure(tag, foreground=colour, font=(FONT, 10, "bold" if bold else "normal"))

    def _send(self) -> None:
        text = self.entry.get().strip()
        if text and self.desk.typed(text):
            self.entry.delete(0, tk.END)

    def write(self, kind: str, text: str) -> None:
        self.talk.configure(state=tk.NORMAL)
        self.talk.insert(tk.END, text + "\n", kind)
        if int(self.talk.index("end-1c").split(".")[0]) > 400:
            self.talk.delete("1.0", "100.0")
        self.talk.configure(state=tk.DISABLED)
        self.talk.see(tk.END)

    def show_model(self, state: str, name: str, message: str) -> None:
        colour, words = MODEL_LOOK[state]
        self.model_dot.configure(fg=colour)
        name = name if len(name) <= 34 else name[:33] + "…"
        self.model_line.configure(text=f"{name}  {words}" if name else words)
        self.model_button.set(text={"ready": "关闭模型", "starting": "取消"}.get(state, "启动模型"), enabled=state != "foreign")
        self.using_state.configure(text=words + (f"：{message}" if message and state != "foreign" else ""), fg=colour if state != "off" else SOFT)

    def show_state(self, mode: str, text: str, *, mic: bool, can_mic: bool, busy: bool, go_on: bool, ball: bool) -> None:
        for m, c in self.cards.items():
            c.choose(m == mode)
        self.state_line.configure(text=text)
        self.mic_button.set(text="关麦克风" if mic else "开麦克风", icon="mic" if mic else "mic-off", enabled=can_mic, main=mic)
        self.task_button.set(text="继续" if go_on else "暂停", icon="play" if go_on else "pause", enabled=busy or go_on, main=go_on)
        self.stop_button.set(enabled=busy or go_on)
        self.ball_button.set(text="收起小球" if ball else "悬浮小球", enabled=bool(mode))
        self.send_button.set(enabled=bool(mode))

    # ------------------------------------------------------------ model page
    def _model(self, page: tk.Frame) -> None:
        label(page, "模型", 16, bold=True, anchor="w").pack(fill=tk.X, pady=(0, 14))
        now = panel(page)
        label(now, "现在使用", 9, SOFT, anchor="w").pack(fill=tk.X)
        self.using = label(now, "", 14, bold=True, anchor="w")
        self.using.pack(fill=tk.X, pady=(2, 0))
        self.using_state = label(now, "", 10, SOFT, anchor="w", justify=tk.LEFT, wraplength=700)
        self.using_state.pack(fill=tk.X)
        self.using_file = label(now, "", 9, SOFT, anchor="w", justify=tk.LEFT, wraplength=700)
        self.using_file.pack(fill=tk.X, pady=(4, 0))
        row = tk.Frame(now, bg=PAPER)
        row.pack(fill=tk.X, pady=(10, 0))
        label(row, "显卡层数", 10).pack(side=tk.LEFT)
        self.layers = field(row, 6, justify=tk.CENTER)
        self.layers.pack(side=tk.LEFT, padx=8, ipady=3)
        self.layers.bind("<Return>", lambda e: self.desk.set_layers(self.layers.get()))
        Button(row, "应用", lambda: self.desk.set_layers(self.layers.get()), w=60, h=30).pack(side=tk.LEFT)
        self.layers_hint = label(row, "", 9, SOFT)
        self.layers_hint.pack(side=tk.LEFT, padx=10)
        self.try_button = Button(row, "试一试这个模型", self.desk.try_model, w=136, h=30)
        self.try_button.pack(side=tk.RIGHT)
        self.try_line = label(now, "", 9, SOFT, anchor="w", justify=tk.LEFT, wraplength=700)
        self.try_line.pack(fill=tk.X, pady=(8, 0))
        head = tk.Frame(page, bg=GROUND)
        head.pack(fill=tk.X, pady=(18, 8))
        label(head, "这台电脑上的模型", 11, bold=True).pack(side=tk.LEFT)
        Button(head, "选别处的文件", self._choose_file, w=116, h=30).pack(side=tk.RIGHT)
        Button(head, "刷新", self.desk.refresh_models, w=60, h=30).pack(side=tk.RIGHT, padx=8)
        Button(head, "打开模型文件夹", self.desk.open_models_folder, w=130, h=30).pack(side=tk.RIGHT)
        self.how = label(page, "", 9, SOFT, anchor="w", justify=tk.LEFT, wraplength=W - SIDE - 60)
        self.how.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
        self.list = self._scrolled(page)

    @staticmethod
    def _scrolled(page: tk.Frame) -> tk.Frame:
        """A frame for rows that may be longer than the page."""
        box = tk.Frame(page, bg=LINE, padx=1, pady=1)
        box.pack(fill=tk.BOTH, expand=True)
        view = tk.Canvas(box, bg=PAPER, highlightthickness=0)
        bar = tk.Scrollbar(box, command=view.yview)
        bar.pack(side=tk.RIGHT, fill=tk.Y)
        view.pack(fill=tk.BOTH, expand=True)
        view.configure(yscrollcommand=bar.set)
        rows = tk.Frame(view, bg=PAPER)
        view.create_window(0, 0, window=rows, anchor="nw", width=W - SIDE - 80)
        rows.bind("<Configure>", lambda e: view.configure(scrollregion=view.bbox("all")))
        view.bind("<Enter>", lambda e: view.bind_all("<MouseWheel>", lambda e: view.yview_scroll(-e.delta // 120, "units")))
        view.bind("<Leave>", lambda e: view.unbind_all("<MouseWheel>"))
        return rows

    # ------------------------------------------------------------ memory page
    def _memory(self, page: tk.Frame) -> None:
        top = tk.Frame(page, bg=GROUND)
        top.pack(fill=tk.X, pady=(0, 6))
        label(top, "记忆", 16, bold=True).pack(side=tk.LEFT)
        Button(top, "全部忘记", self.desk.forget_all, w=92, h=32).pack(side=tk.RIGHT)
        Switch(top, self.desk.settings.remember, lambda on: self.desk.change("remember", on)).pack(side=tk.RIGHT, padx=(6, 16))
        label(top, "记住经验", 10).pack(side=tk.RIGHT)
        label(page, "它从做成的事里学到的：你常说的词、常去的网站、做成过的步骤。只存在这台电脑上，不对的可以删掉。\n"
                    "你说“不是，……”时，刚才那次就不会记下来。不记你写的内容和密码。", 9, SOFT, anchor="w", justify=tk.LEFT).pack(fill=tk.X, pady=(0, 12))
        self.memories = self._scrolled(page)

    def show_memory(self, lines: list[tuple[str, str, str]]) -> None:
        for child in self.memories.winfo_children():
            child.destroy()
        for table, name, text in lines:
            row = tk.Frame(self.memories, bg=PAPER, padx=16, pady=6)
            row.pack(fill=tk.X)
            Button(row, "删除", lambda t=table, n=name: self.desk.forget(t, n), w=58, h=28).pack(side=tk.RIGHT, padx=(10, 0))
            label(row, text, 10, anchor="w", justify=tk.LEFT, wraplength=W - SIDE - 210).pack(fill=tk.X)
        if not lines:
            label(self.memories, "还没有记住什么。多用几次就有了", 10, SOFT).pack(pady=24)

    def _choose_file(self) -> None:
        path = filedialog.askopenfilename(parent=self.root, title="选一个模型文件", filetypes=[("模型文件", "*.gguf")])
        if path:
            self.desk.use_file(path)

    def show_card(self, **_card: object) -> None:
        """This window says it in the lines about the model in use: see runs_on in show_models."""

    def show_models(self, rows: list[dict], using: dict | None, how: str) -> None:
        """rows: title, detail, path, using, usable"""
        for child in self.list.winfo_children():
            child.destroy()
        for i, r in enumerate(rows):
            if i:
                tk.Frame(self.list, bg=LINE, height=1).pack(fill=tk.X, padx=16)
            line = tk.Frame(self.list, bg=PAPER, padx=16, pady=9)
            line.pack(fill=tk.X)
            if r["using"]:
                label(line, "使用中", 10, ACCENT, True).pack(side=tk.RIGHT, padx=8)
            else:
                b = Button(line, "使用", lambda p=r["path"]: self.desk.use_file(p), w=64, h=30)
                b.pack(side=tk.RIGHT)
                b.set(enabled=r["usable"])
            label(line, r["title"], 11, bold=r["using"], anchor="w").pack(fill=tk.X)
            label(line, r["detail"], 9, SOFT if r["usable"] else paint.RED, anchor="w").pack(fill=tk.X)
        if not rows:
            label(self.list, "还没有找到模型文件", 10, SOFT).pack(pady=24)
        self.using.configure(text=using["title"] if using else "还没有选模型")
        self.using_file.configure(text=using["detail"] + using.get("runs_on", "") if using else "")
        self.layers_hint.configure(text=using["layers_hint"] if using else "")
        if self.root.focus_get() is not self.layers:
            self.layers.delete(0, tk.END)
            self.layers.insert(0, using["layers"] if using else "")
        self.how.configure(text=how)

    # ------------------------------------------------------------ settings page
    def _settings(self, page: tk.Frame) -> None:
        s = self.desk.settings
        label(page, "设置", 16, bold=True, anchor="w").pack(fill=tk.X, pady=(0, 14))
        self.rows = panel(page)
        self._entries: dict[str, tk.Entry] = {}

        def row(title: str, words: str) -> tk.Frame:
            f = tk.Frame(self.rows, bg=PAPER, pady=9)
            f.pack(fill=tk.X)
            text = tk.Frame(f, bg=PAPER)
            text.pack(side=tk.LEFT)
            label(text, title, 11, anchor="w").pack(fill=tk.X)
            label(text, words, 9, SOFT, anchor="w", justify=tk.LEFT, wraplength=390).pack(fill=tk.X)
            return f

        def text(name: str, title: str, words: str, browse: bool = False) -> None:
            f = row(title, words)
            Button(f, "保存", lambda: self.desk.change(name, self._entries[name].get()), w=58, h=30).pack(side=tk.RIGHT)
            if browse:
                Button(f, "浏览", lambda: self._browse(name), w=58, h=30).pack(side=tk.RIGHT, padx=6)
            e = self._entries[name] = field(f, 24)
            e.insert(0, getattr(s, name))
            e.xview_moveto(1)
            e.bind("<Return>", lambda _: self.desk.change(name, e.get()))
            e.pack(side=tk.RIGHT, padx=6, ipady=3)

        def switch(name: str, title: str, words: str) -> None:
            Switch(row(title, words), getattr(s, name), lambda on: self.desk.change(name, on)).pack(side=tk.RIGHT)

        switch("start_model", "打开主页时启动模型", "大模型会占满约 20 GB 显存。关掉的话，用的时候再启动")
        f = row("朗读的速度", "主页上可以开关“读出结果”。用 Windows 自带的语音，全在这台电脑上")
        self.rates = {}
        for rate in ("快", "正常", "慢"):
            b = self.rates[rate] = Button(f, rate, lambda v=rate: self.desk.change("speak_rate", v), w=52, h=30, main=s.speak_rate == rate)
            b.pack(side=tk.RIGHT, padx=3)
        f = row("用什么搜索", "说“搜索……”时打开哪个网站")
        self.engines = {}
        for engine in ("百度", "必应", "谷歌"):
            b = self.engines[engine] = Button(f, engine, lambda v=engine: self.desk.change("engine", v), w=52, h=30, main=s.engine == engine)
            b.pack(side=tk.RIGHT, padx=3)
        f = row("小球大小", "小球可以拖到屏幕上任何地方，下次还在那里")
        self.ball_sizes = {}
        for size in ("大", "中", "小"):
            b = self.ball_sizes[size] = Button(f, size, lambda v=size: self.desk.change("ball", v), w=44, h=30, main=s.ball == size)
            b.pack(side=tk.RIGHT, padx=3)
        switch("strip", "屏幕底部的文字条", "显示它听到了什么、正在做什么")
        text("talk_key", "说话的快捷键", "不想用小球时，按它开关麦克风")
        text("notes_folder", "笔记保存在", "它写的记事本文件放在这里", browse=True)
        text("server_folder", "模型程序的文件夹", "里面有 llama-server.exe；新模型放在它下面的 models 文件夹", browse=True)
        self.settings_line = label(page, "", 10, SOFT, anchor="w", justify=tk.LEFT, wraplength=W - SIDE - 60)
        self.settings_line.pack(fill=tk.X, pady=(12, 0))

    def _browse(self, name: str) -> None:
        path = filedialog.askdirectory(parent=self.root, title="选一个文件夹")
        if path:
            self.show_setting(name, path)
            self.desk.change(name, path)

    def show_setting(self, name: str, value) -> None:
        if name in self._entries:
            self._entries[name].delete(0, tk.END)
            self._entries[name].insert(0, value)
            self._entries[name].xview_moveto(1)
        for setting, buttons in (("ball", self.ball_sizes), ("speak_rate", self.rates), ("engine", self.engines)):
            for text, b in buttons.items() if name == setting else ():
                b.set(main=text == value)

    def ring(self, text: str) -> None:
        """A small window on top of everything, until it is closed."""
        w = tk.Toplevel(self.root, bg=PAPER, padx=26, pady=20)
        w.title("提醒")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        label(w, "提醒", 10, SOFT, anchor="w").pack(fill=tk.X)
        label(w, text, 15, bold=True, wraplength=420, justify=tk.LEFT, anchor="w").pack(fill=tk.X, pady=(4, 16))
        Button(w, "知道了", w.destroy, w=84, main=True).pack(anchor="e")
        w.update_idletasks()
        w.geometry(f"+{(w.winfo_screenwidth() - w.winfo_reqwidth()) // 2}+{w.winfo_screenheight() // 4}")

    def say_setting(self, text: str, good: bool) -> None:
        self.settings_line.configure(text=text, fg=ACCENT if good else paint.RED)
