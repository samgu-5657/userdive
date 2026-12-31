"""What app.main.Desk takes for its windows. Each one passes on what it is told; the front end does the drawing."""
from __future__ import annotations

import itertools
import time
from typing import Any, Callable

from ui import voice_bar
from ui.ball import Presses
from ui.logic import ConfirmRequest, ConfirmSession

from .wire import Wire

LOOKS = {voice_bar.OFF: "off", voice_bar.LISTENS: "listening", voice_bar.WORKS: "acting", voice_bar.WAITS: "paused", voice_bar.HALTED: "halted"}
STEPS_OF_LOUDNESS = 4
# This front end has no ways to choose from: whoever writes is understood, and one button calls her to the desktop
ELSEWHERE = {"选上面一种方式开始。第一次用，可以先点“只看计划”试试。": "想让我做什么，直接在下面写就行。", "先在上面选一种方式": "想说话就点她，想打字直接写",
             "可以打字了。它做事时请别碰鼠标键盘。": "我做事时请别碰鼠标键盘。想让我停下，动一下鼠标就行。", "它做事时请别碰": "她做事时请别碰", "重要的事先用“只看计划”试试": "重要的事做完请自己再看一眼",
             "已打开小球：点一下": "澪汐来了：点她一下", "点小球或": "点澪汐或", "点一下小球就不读了": "点她一下就不读了"}


class Root:
    """The clock of the main thread, and the main window."""

    def __init__(self, wire: Wire, clock: Callable[[], float] = time.monotonic):
        self.wire, self._clock, self.over = wire, clock, False
        self._due: list[tuple[float, int, Callable[[], None]]] = []
        self._count = itertools.count()

    def after(self, ms: int, fn: Callable[[], None]) -> None:
        self._due.append((self._clock() + ms / 1000, next(self._count), fn))

    def wait_s(self) -> float:
        return max(0.0, min((t for t, _, _ in self._due), default=self._clock() + 0.06) - self._clock())

    def run_due(self, failed: Callable[[], None]) -> None:
        now = self._clock()
        ready = sorted(d for d in self._due if d[0] <= now)
        self._due = [d for d in self._due if d[0] > now]
        for _, _, fn in ready:
            try:
                fn()
            except Exception:  # noqa: BLE001 - one bad moment must not end the program
                failed()

    def deiconify(self) -> None:
        self.wire.send("window", to="show")

    def destroy(self) -> None:
        self.over = True

    def protocol(self, *_: Any) -> None: ...
    def withdraw(self) -> None: ...
    def lift(self) -> None: ...
    def focus_force(self) -> None: ...
    def focus_set(self) -> None: ...


class _Line:
    """The one line of text on the model page."""

    def __init__(self, wire: Wire):
        self._wire = wire

    def configure(self, text: str = "") -> None:
        self._wire.send("model_line", text=placed(text))


class _Entry:
    def __init__(self, wire: Wire):
        self._wire = wire

    def focus_set(self) -> None:
        self._wire.send("window", to="type")


def placed(text: str) -> str:
    for old, new in ELSEWHERE.items():
        text = text.replace(old, new)
    return text


class Home:
    def __init__(self, root: Root, _desk: Any):
        self.wire = root.wire
        self.try_line, self.entry = _Line(self.wire), _Entry(self.wire)

    def write(self, kind: str, text: str) -> None:
        self.wire.send("write", kind=kind, text=placed(text) if kind in ("hint", "bad") else text)

    def show_model(self, state: str, name: str, message: str) -> None:
        self.wire.tell("model", state=state, name=name, message=message)

    def show_state(self, mode: str, text: str, **more: bool) -> None:
        self.wire.tell("state", mode=mode, text=placed(text), **more)

    def show_models(self, rows: list[dict], using: dict | None, how: str) -> None:
        self.wire.tell("models", rows=rows, using=using, how=how)

    def show_card(self, **card: Any) -> None:
        """name, memory, part (0 to 100), words, program, advice"""
        self.wire.tell("card", **card)

    def show_speech(self, rows: list[dict], using: dict | None, folder: str, line: str) -> None:
        self.wire.tell("speech", rows=rows, using=using, folder=folder, line=line)

    def show_memory(self, lines: list[tuple[str, str, str]]) -> None:
        self.wire.send("memory", rows=[{"table": t, "name": n, "text": text} for t, n, text in lines])

    def show_setting(self, name: str, value: Any) -> None:
        self.wire.send("setting", name=name, value=value)

    def ring(self, _text: str) -> None:
        """A reminder. Its words are already in the talk; the window comes to the front so that they are seen."""
        self.wire.send("window", to="show")

    def say_setting(self, text: str, good: bool) -> None:
        self.wire.send("setting_line", text=text, good=good)


class Ball:
    """What a press means is still decided by ui.ball.Presses."""

    def __init__(self, master: Root, size: int, at: list[int], do: Callable[[str], None], moved: Callable[[list[int]], None]):
        self.wire, self._do, self._moved, self.presses = master.wire, do, moved, Presses()
        self.wire.send("ball", open=True, size=size, at=at)

    def show(self, state: str, mic: bool, asks: bool = False, halted: bool = False, level: float = 0.0) -> None:
        self.presses.now(state)
        # While the assistant works with the mouse, clicks must go through the ball to what is below it.
        self.wire.tell("ball_state", mic=mic, go_on=self.presses.go_on, loud=min(STEPS_OF_LOUDNESS, round(level * STEPS_OF_LOUDNESS)),
                       through=state == "acting" and not asks)

    def pressed(self, what: str) -> None:
        self._do(self.presses.meaning(what))

    def moved(self, x: int, y: int) -> None:
        self._moved([x, y])

    def close(self) -> None:
        self.wire.send("ball", open=False, size=0, at=[])


class VoiceBar:
    """The strip of text at the bottom of the screen."""

    class _Window:
        def attributes(self, *_: Any) -> None: ...

    def __init__(self, master: Root):
        self.wire, self.listening, self.window = master.wire, False, self._Window()
        self.show("mic", "off")

    def show(self, kind: str, text: str) -> None:
        if kind == "mic":
            self.listening = text == "on"
        badge, colour, line = voice_bar.view(kind, text, self.listening)
        self.wire.tell("strip", open=True, badge=badge, look=LOOKS[colour], text=line)

    def close(self) -> None:
        self.wire.tell("strip", open=False, badge="", look="off", text="")


class ConfirmDialog:
    """The countdown and the decision stay on this side: no answer, a late answer or a lost front end is a no."""
    open: dict[int, "ConfirmDialog"] = {}
    _ids = itertools.count(1)

    def __init__(self, request: ConfirmRequest, master: Root, on_result: Callable[[Any], None], clock: Callable[[], float] = time.monotonic):
        self.id, self.root, self._on_result, self.session = next(self._ids), master, on_result, ConfirmSession(request, clock)
        self.open[self.id] = self
        master.wire.send("confirm", id=self.id, action=request.action, window=request.target_window, reason=request.reason,
                         seconds=self.session.remaining_whole_seconds())
        master.after(200, self._poll)

    def _poll(self) -> None:
        if not self.session.decided and self.session.tick() is None:
            self.root.after(200, self._poll)
        elif self.id in self.open:
            self._finish()

    def answer(self, yes: bool) -> None:
        self.session.approve() if yes else self.session.cancel()
        self._finish()

    def _finish(self) -> None:
        del self.open[self.id]
        self.root.wire.send("confirm_over", id=self.id)
        self._on_result(self.session.finalize_default())
