"""A running conversation: one press starts listening, every sentence is carried out, listening goes on until the
next press.

- Stop words work the whole time and never wait for the model or for the task.
- One task at a time. A command said meanwhile waits its turn, but never for a task that is stuck: the agent asks
  waits_for_its_turn() and gives up a step that gets nowhere. A stop also drops everything that waits.
- What is only talk is not kept while a task runs: it would take the place of a command and be answered much too late.
- A new command is weighed against the running one: the agent leaves what it is doing (Agent.something_else) and is told
  what was still open, so "不对，点右边那个" changes the task. Only "然后…" waits for its end, and "算了" simply ends it.
- The microphone also counts while she reads aloud: her own words are taken out of what was heard (echo.py), and whoever
  speaks in between silences her.
- Fillers, and faint voices far from the usual loudness that ask for nothing, are passed over in silence.
- Using the mouse or the keyboard ends the running task. A new sentence is a new command then, begun once the hands are
  off again; "继续" goes on with the old task. After a stop or pause hotkey nothing is carried out until "继续".
"""
from __future__ import annotations

import queue
import re
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from agent import quick_command
from executor.safety import SafetyState

from .chatter import asks_for_something, comes_after, filler, only_talk, takes_back, unfinished
from .echo import without_echo
from .normalize import normalize
from .recorder import DEFAULT_SAMPLE_RATE_OUT, StreamingResampler

GO_ON = re.compile(r"^(?:请|你|那|好|可以|行|了|吧|\s|[，,。])*(?:继续|接着做|接着来|恢复)(?:吧|了|做|任务|执行|听|\s|[，,。!！])*$")
AGAIN = re.compile(r"^(?:请|把|你|那|好|再|把?(?:刚才的)?结果|\s|[，,。])*(?:再(?:读|念)(?:一遍|一次|一下)|结果(?:读|念)(?:一下|一遍|出来|给我听))(?:吧|\s|[，,。!！])*$")
MAX_WAITING = 3
AHEAD_S = 0.6                            # so long a silence: start understanding, before the sentence has surely ended.
                                         # Sooner, the last word is often still missing and the early start was in vain
LATE_S = 1.5                             # so long after a word it may still be written down
CLOSE_S = 1.0                            # so long a silence ends the sentence; the recogniser alone takes 1.7 s (measured)
HOLD_S = 2.5                             # so long a sentence that breaks off ("帮我把…") waits for its other half
FAINT = 0.2                              # of the usual loudness of commands: less is somebody else, a video, the next room
ANSWER_S = 20.0                          # so long "好" may be the answer to something she said
ENOUGH = re.compile(r"停|别[说念讲读吵]了?|不用[说念讲读]|闭嘴|安静|住口|\b(?:stop|quiet|shut up)\b", re.I)     # said while she reads aloud
SKIP_ENDS_S = 1.5                        # longer than the pause that ends a sentence
LAST = "last"                            # instead of typed: said just before the key was pressed, so it still counts
FINISH = "finish"                        # in the place of sound: the key was pressed, the sentence is over
RESUME = "\0resume"                     # stands for "the rest of the paused task" among the sentences
LOADS = "正在载入语音识别，约两秒。可以先说，不会漏掉"
NO_EARS = "语音识别模型载入失败，现在只能打字。请在“模型”页看看它还在不在"
OWN_WORDS = "voice"                      # reason given to the executor: this halt came from the conversation itself


@dataclass
class Halt:
    """One stop by voice, measured. The microphone's own delay (some hundredths of a second) is not in it."""
    words: str
    after_s: float                       # from the end of the spoken word to the stop; 0: stopped before it had ended
    ended_s: float | None = None         # from the stop until the task had really returned


def clean(raw: str) -> str:
    return normalize(raw).text.strip(" ，,。.")


class Conversation:
    def __init__(self, agent, ctl, ears, source, sample_rate: int, *, show: Callable[[str, str], None] = lambda kind, text: None,
                 hands_off: Callable[[], None] = lambda: None,
                 saying: Callable[[float], str] = lambda at: "", hush: Callable[[], None] = lambda: None):
        """show(kind, text): kind is mic | hearing | said | doing | result | waiting | halted | crash, passed (for the log, not for the user)
        hands_off: waits until the user has let go of mouse and keyboard, after a button or a typed command.
        saying(time): what the computer was reading aloud then, or "". hush: makes it fall silent."""
        self._saying, self._hush, self._over = saying, hush, ""            # over: her words that may be in this sentence
        self._over_until = 0.0
        self._hands_off = hands_off
        self.agent, self.ctl, self.ears, self.source, self.show = agent, ctl, ears, source, show
        self._rate = sample_rate
        self._sound: queue.SimpleQueue = queue.SimpleQueue()
        self._todo: queue.Queue = queue.Queue(MAX_WAITING)
        self._lock = threading.Lock()
        self._listening = False
        self._round = 0                  # sound and sentences of an earlier round are ignored
        self._busy = threading.Event()
        self._stopped = False            # a stop was heard during the current task
        self._need_go_on = False
        self._go_on = False              # the user said so, or pressed the talk key
        self._skip = False               # the rest of a sentence that already stopped the task
        self._level = 0.0
        self._partial, self._loud, self._quiet_s = "", 0.0, 0.0            # words so far; recent loudness; silence since
        self._raw = ""                                     # the same words as the recogniser has them, her own included
        self._floor = 1.0                                  # how loud the room is when nobody speaks
        self._peak = 0.0                                   # the loudest of this sentence
        self._usual: deque[float] = deque(maxlen=8)        # the same of the last commands that were carried out
        self._loudness: deque[tuple[str, float]] = deque(maxlen=8)
        self._held, self._held_at = "", 0.0                # the first half of a sentence
        self._ending = -1                                  # the round whose last sound is still to be heard
        self._forget = False                               # the voice is being switched off for good: unfinished words start nothing
        self._asked_at = -ANSWER_S                         # when she last said something that ended with a question mark
        self.halts: list[Halt] = []
        self._halted_at = self._came_at = 0.0
        self._question: str | None = None                  # the command the agent asked back about
        self._closing = False
        self._now = ""                                     # the command that is being carried out
        if hasattr(agent, "next_waits"):
            agent.next_waits = self.waits_for_its_turn
        if hasattr(agent, "something_else"):
            agent.something_else = self.something_else
        self._threads = [threading.Thread(target=t, daemon=True, name=n)
                         for t, n in ((self._hear, "voice-hear"), (self._work, "voice-work"))]
        for t in self._threads:
            t.start()

    # ------------------------------------------------------------ the key
    @property
    def listening(self) -> bool:
        return self._listening

    @property
    def level(self) -> float:
        """How loud it is at the microphone now, 0 to 1: speech is about 0.3 to 1, a quiet room 0."""
        if not self._listening or time.monotonic() - self._came_at > 0.5:
            return 0.0
        return min(1.0, max(0.0, self._level - 0.004) * 12)

    @property
    def asking(self) -> bool:
        """The last thing it said was a question."""
        return self._question is not None and not self.busy

    @property
    def loudest(self) -> float:
        """The loudest of the last seconds, as measured (0 to 1)."""
        return self._loud

    @property
    def busy(self) -> bool:
        return self._busy.is_set()

    def waits_for_its_turn(self) -> bool:
        """Another command has been given while this one is still being carried out."""
        return not self._todo.empty()

    def something_else(self) -> bool:
        """The same, but it does not say that it can wait: it may change, replace or take back what is being done."""
        with self._todo.mutex:
            return any(item and item[0] != RESUME and not comes_after(item[0]) for item in self._todo.queue)

    @property
    def stopped(self) -> bool:
        """The task that ended last, or is ending, was stopped by voice."""
        return self._stopped

    @property
    def can_go_on(self) -> bool:
        """Something is left of a paused task."""
        return not self.busy and getattr(self.agent, "rest", None) is not None

    # ------------------------------------------------------------ buttons and typed commands
    def submit(self, text: str) -> None:
        """A typed command. It is clearly meant for us, so it also ends a wait for "go on"."""
        text = text.strip()
        if not text:
            return
        kind = quick_command(text)
        if kind:
            self.pause() if kind == "pause" else self.stop()
        elif GO_ON.match(text):
            self.go_on()
        elif AGAIN.match(text):
            self.show("again", "")
        else:
            self._need_go_on, self._go_on = False, True
            self.show("said", text)
            self._put(text, True)

    def pause(self) -> None:
        if self.busy and not self._stopped and self.ctl.safety.state is SafetyState.RUNNING:
            self._halt("pause", "暂停", spoken=False)

    def stop(self) -> None:
        """Ends the task for good, also one that is only paused."""
        if self.busy:
            if not self._stopped:
                self._halt("stop", "停止", spoken=False)
        elif not self._forget_rest():
            self.show("waiting", "现在没有正在做的事")

    def go_on(self) -> None:
        self._need_go_on, self._go_on = False, True
        if self.can_go_on:
            self._put(RESUME, True)
        else:
            self.show("waiting", "没有停在一半的任务，请说新的指令")

    def _forget_rest(self) -> bool:
        if not self.can_go_on:
            return False
        self.agent.rest = None
        self.show("waiting", "好，剩下的不做了")
        return True

    def _pass(self, why: str, text: str) -> None:
        self.show("passed", f"{why}：{text}")

    def _put(self, text: str, typed) -> None:
        if self.busy and text != RESUME and not self._stopped:
            if takes_back(text):
                self._halt("stop", text, spoken=False)
                return
            if text == self._now:
                self.show("waiting", f"正在做“{text[:20]}”呢")
                return
        if self.busy and not typed and only_talk(text):
            self.show("waiting", f"我还在做“{self._now[:20]}”，做完再聊")
            return
        with self._todo.mutex:
            again = (text, typed) in self._todo.queue
        if again:                                          # said once more because nothing happened yet: once is enough
            self.show("waiting", f"记着呢，“{text}”马上就做")
            return
        tell = getattr(self.agent, "interject", None)
        if self.busy and text != RESUME and not self._stopped and tell and tell(text):
            self.show("waiting", f"听到了“{text}”，马上照你说的来")
            return
        try:
            self._todo.put_nowait((text, typed))
            if self.busy and text != RESUME:
                later = self._stopped or comes_after(text) or not hasattr(self.agent, "something_else")
                self.show("waiting", f"听到了“{text}”，等手上这件做完就做" if later else f"听到了“{text}”，马上照新的来")
        except queue.Full:
            self.show("waiting", f"等着做的已经有 {MAX_WAITING} 件，没有记下“{text}”")

    def toggle(self) -> bool:
        """The talk key. Returns whether the microphone is on now."""
        with self._lock:
            if self._listening:
                self._close_mic()
                return False
            self._round += 1
            self._need_go_on, self._go_on, self._skip = False, True, False     # pressing the key is a clear "go on"
            n, resampler = self._round, StreamingResampler(self._rate, DEFAULT_SAMPLE_RATE_OUT)

            def take(chunk: np.ndarray) -> None:          # audio thread: only hand over
                mono = chunk.reshape(len(chunk), -1).mean(axis=1) if chunk.ndim > 1 else chunk
                self._sound.put((n, resampler.process(mono), time.monotonic()))
            loads = not getattr(self.ears, "loaded", True)
            if loads:
                self.ears.wake()
            self._sound.put((n, None, 0.0))   # makes the hearing thread load what it needs and forget the last round
            try:
                self.source.start(take)
            except BaseException:
                self._rest_ears()
                raise
            self._listening = True
            self._held, self._forget = "", False
            self.show("mic", "on")
            if loads:
                self.show("waiting", LOADS)
        return True

    def _rest_ears(self) -> None:
        """The models leave the memory; the next press loads them again."""
        if hasattr(self.ears, "rest"):
            self.ears.rest()

    def _ears_are_there(self, n: int) -> None:
        """In the hearing thread, after loading."""
        with self._lock:
            if self._listening and n == self._round:
                if getattr(self.ears, "problem", ""):
                    self.show("waiting", NO_EARS)
                else:
                    self.show("mic", "on")

    def forget_last(self) -> None:
        """Before the voice is switched off because she goes to sleep: words that were not finished start nothing any more."""
        self._forget = True

    def _close_mic(self) -> None:
        self._listening = False
        self.source.stop()
        self._ending, self._round = self._round, self._round + 1
        if not getattr(self.ears, "loaded", True):
            self._forget = True                            # switched off again before it could hear: nothing is left to do
            self._rest_ears()
        self._drop_waiting()
        self._sound.put((self._ending, FINISH, time.monotonic()))          # what was said just before still counts
        self.show("mic", "off")

    def close(self) -> None:
        with self._lock:
            if self._listening:
                self._close_mic()
            self._closing = True
        self._sound.put((0, None, 0.0))
        self._drop_waiting()
        self._todo.put(None)
        for t in self._threads:
            t.join(5)
        self._rest_ears()

    def _drop_waiting(self) -> None:
        while True:
            try:
                self._todo.get_nowait()
            except queue.Empty:
                return

    # ------------------------------------------------------------ hearing
    def _hear(self) -> None:
        while True:
            n, samples, self._came_at = self._sound.get()
            if self._closing:
                return
            if samples is None:
                loads = not getattr(self.ears, "loaded", True)
                self.ears.reset()
                self._partial = self._raw = self._over = ""
                self._peak = self._quiet_s = 0.0
                if loads:
                    self._ears_are_there(n)
                continue
            if samples is FINISH:
                if self._forget:
                    self._raw = self._held = self._partial = ""
                self._finish()
                self._let_go(LAST)
                self._ending = -1
                with self._lock:
                    if not self._listening:                # only now: the last words were still to be written down
                        self._rest_ears()
                if not self._listening and self._todo.empty():
                    self._question = None
                continue
            if n not in (self._round, self._ending) or not len(samples):
                continue
            now = self._saying(self._came_at)
            if now:
                self._over, self._over_until = now, self._came_at + LATE_S
            self._measure(samples, hers=bool(now))
            for heard in self.ears.feed(samples):
                self._on(heard)
            if self._raw and self._quiet_s >= CLOSE_S:
                self._finish()
            elif self._over and not self._raw and self._came_at > self._over_until:
                self._over = ""                            # her last words would have been written down by now
            if self._held and not self._raw and time.monotonic() - self._held_at > HOLD_S:
                self._let_go()
            self._think_ahead()

    def _finish(self) -> None:
        """The sentence is over, before the recogniser notices."""
        finish = getattr(self.ears, "finish", None)
        for heard in finish() if finish and self._raw else ():
            self._on(heard)
        self._raw = ""

    def _let_go(self, typed=False) -> None:
        """No other half came for the sentence that broke off."""
        text, self._held = self._held, ""
        if text:
            self._take(text, typed)

    def _measure(self, samples: np.ndarray, hers: bool = False) -> None:
        """Judged by loudness: the recogniser writes new words only every half second, also in the middle of a sentence."""
        level = self._level = float(np.sqrt(np.mean(samples ** 2)))
        self._loud = max(level, self._loud * 0.98)
        self._floor = min(max(level, 1e-5), self._floor * 1.005)
        if not hers:
            self._peak = max(self._peak, level)
        room = 1.6 * self._floor if 1.6 * self._floor < 0.5 * self._loud else 0.0          # a quiet voice in a room that hums
        self._quiet_s = self._quiet_s + len(samples) / DEFAULT_SAMPLE_RATE_OUT if level <= max(0.12 * self._loud, room) else 0.0
        if self._quiet_s > SKIP_ENDS_S:
            self._skip = False               # the sentence with the stop word is over, even if nothing of it was written down

    def _think_ahead(self) -> None:
        if self._quiet_s < AHEAD_S or not self._partial:
            return
        text, self._partial = clean(self._partial), ""         # once for these words
        ahead = getattr(self.agent, "think_ahead", None)
        text = f"{self._held} {text}" if self._held else text
        if ahead and text and not (self.busy or self._need_go_on or self._question or self._skip) and self._todo.empty() and not filler(text) \
                and not quick_command(text) and not GO_ON.match(text) and not AGAIN.match(text):
            ahead(text)

    def _on(self, heard) -> None:
        self._partial = ""
        if heard.kind != "keyword":
            self._raw = heard.text if heard.kind == "partial" else ""
        over = self._over
        if over and (heard.kind != "keyword" or not self.busy):               # she is, or was just, reading something aloud
            speaking, enough = bool(self._saying(time.monotonic())), ENOUGH.search(heard.text) and not ENOUGH.search(over)
            if speaking and enough:
                self._hush()
                self._skip = heard.kind != "sentence"
                return
            if heard.kind == "keyword":
                return
            words = heard.text if enough else without_echo(heard.text, over)
            if not words:
                return
            if speaking:
                self._hush()                               # somebody talks to her: she listens
            heard = type(heard)(heard.kind, words)
        if self._skip and heard.kind != "keyword":
            self._skip = heard.kind != "sentence"
            return
        if self.busy:
            kind = (("pause" if heard.text == "暂停" else "stop") if heard.kind == "keyword"
                    else quick_command(heard.text, running=True))
            if kind:
                self._skip = heard.kind != "sentence"
                return self._halt(kind, heard.text)
        if heard.kind == "partial":
            self._partial = heard.text
            self.show("hearing", f"{self._held} {heard.text}" if self._held else heard.text)
        elif heard.kind == "sentence":
            self._sentence(heard.text)

    def _halt(self, kind: str, words: str, spoken: bool = True) -> None:
        if self._stopped:                                  # both listeners and every partial text report it
            return
        self._stopped = True
        if kind == "stop":
            self.ctl.emergency_stop(OWN_WORDS)
        else:
            self.ctl.safety.pause(OWN_WORDS)
        self._halted_at = time.monotonic()
        if spoken:
            self.halts.append(Halt(words, self._quiet_s + max(0.0, self._halted_at - self._came_at)))
        self._drop_waiting()
        self.show("halted", words)

    def _sentence(self, raw: str) -> None:
        text, loud, self._peak = clean(raw), self._peak, 0.0
        typed = LAST if not self._listening else False
        if not text:
            return
        if self._held:
            text, self._held = f"{self._held} {text}", ""
        elif unfinished(text) and typed is False:
            self._held, self._held_at = text, time.monotonic()
            return
        usual = sorted(self._usual)
        if len(usual) >= 3 and loud < FAINT * usual[len(usual) // 2] and not asks_for_something(text):
            return self._pass("声音很远", text)
        self._loudness.append((text, loud))
        self._take(text, typed)

    def _take(self, text: str, typed=False) -> None:
        """A whole sentence of the user."""
        if filler(text) and self._question is None and (self.busy or time.monotonic() - self._asked_at > ANSWER_S):
            return self._pass("没有内容", text)
        if quick_command(text):          # nothing is running: this ends an open question at most
            self._question = None
            if not self._forget_rest():
                self.show("waiting", f"听到“{text}”，现在没有正在做的事")
            return
        if GO_ON.match(text):
            self.show("said", text)
            self.go_on()
            return
        if AGAIN.match(text):
            self.show("again", "")
            return
        if self._need_go_on:
            self.show("waiting", f"没有执行“{text}”。你接管过，说“继续”我再接着听指令")
            return
        self.show("said", text)
        self._put(text, typed)

    # ------------------------------------------------------------ doing
    def _by_hand(self) -> bool:
        safety = self.ctl.safety
        return safety.state is SafetyState.TAKEOVER and (safety.reason or "").startswith("physical")

    def _ready(self) -> bool:
        """Between tasks the user works normally with mouse and keyboard, which the executor books as a takeover.
        A new command clears that, and a halt by voice. A halt by hotkey needs a clear "go on" first."""
        safety, allowed = self.ctl.safety, self._go_on
        self._go_on = False
        if safety.state is SafetyState.RUNNING:
            return True
        by_voice = safety.reason == OWN_WORDS
        if not (by_voice or self._by_hand() or allowed):
            return False
        safety.reset() if safety.state is SafetyState.STOPPED else safety.resume()
        return True

    def _work(self) -> None:
        go_on = False                                      # the words in between were no command: back to the task
        while True:
            back, go_on = go_on and self._todo.empty(), False
            item = (RESUME, True) if back else self._todo.get()
            if item is None or self._closing:
                return
            text, typed = item
            if self._need_go_on or not (self._listening or typed):
                continue
            again = text == RESUME
            if again:
                text, self._question = self._now if back else "继续刚才的任务", None
            if self._question and getattr(self.agent, "past", None) is not None:
                self._question = None                      # it knows what it asked, and whether this is an answer to it
            if self._question:
                text, self._question = f"{self._question}（补充：{text}）", None
            self._stopped = False
            if typed or self._by_hand():
                self._hands_off()
            if not self._ready():
                self._need_go_on = True
                self.show("waiting", f"没有执行“{text}”。你按过停止或暂停键，说“继续”我再接着听指令")
                continue
            self._now = text
            self._busy.set()
            self.show("doing", text)
            try:
                r = self.agent.resume() if again else self.agent.run(text, typed=True) if typed is True else self.agent.run(text)
            except Exception as e:  # noqa: BLE001 - one failed task must not end the conversation
                self.show("crash", traceback.format_exc())
                self.show("result", f"出错了，已停下：{type(e).__name__}")
                self.ctl.emergency_stop("task crashed")
                self._need_go_on = True
                continue
            finally:
                self._busy.clear()
                late = getattr(self.agent, "unread", list)()
                if not self._stopped and self.ctl.safety.state is SafetyState.RUNNING:
                    for words in late:                     # said just as the task ended: a command of its own
                        self._put(words, typed)
                if self._stopped and self.halts and self.halts[-1].ended_s is None:
                    self.halts[-1].ended_s = time.monotonic() - self._halted_at
            if r.status == "aside" and not self._stopped and not self._todo.empty():
                continue                                   # the next words are weighed against what is left of it
            go_on = getattr(r, "goes_on", False) and not self._stopped
            if r.log and not self._stopped:
                self._usual.extend(loud for said, loud in self._loudness if said == text and loud > 0)
            self._asked_at = time.monotonic() if (r.told or r.message).rstrip().endswith(("？", "?")) else -ANSWER_S
            if r.status == "ignored" and not r.message:
                self._pass("不是对她说的", text)
            if r.status == "ask":
                self._question = text
            # Done, e.g. the mouse still moved after a click on "执行"; or nothing was even begun.
            finished = r.status in ("done", "unsure", "ask", "refused", "ignored") or (r.status == "failed" and not r.log)
            if self.ctl.safety.state is not SafetyState.RUNNING and not self._stopped and not finished:
                self._drop_waiting()                       # hands on the mouse, or a hotkey: the user is in charge
                if self._by_hand():
                    self.show("result", r.message)
                    self.show("waiting", "你动了鼠标或键盘，已停下。说“继续”接着做，或直接说新的指令")
                    continue
                self._need_go_on = True
            if getattr(r, "told", ""):
                self.show("told", r.told)
            self.show("result", r.message)
            if r.status == "ask":
                self.show("question", r.message)
            if self._need_go_on:
                self.show("waiting", "你按过停止或暂停键。说“继续”，我再接着听指令")
