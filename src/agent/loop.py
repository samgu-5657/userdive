"""The loop: command -> plan -> one step -> check -> next step, with hard limits and honest results."""
from __future__ import annotations

import json
import threading
import time
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass, field, replace
from typing import Callable

from executor.safety import SafetyState
from model_client.exceptions import ModelClientError, RequestCancelledError

from .hands import ASIDE, Hands, Outcome
from .mind import Context
from .plan import LEFT, MAX_STEPS, Plan, PlanError, Step
from .sounds import digits
from .stopping import quick_command


@dataclass(frozen=True)
class Limits:
    steps: int = MAX_STEPS
    seconds: float = 300.0
    tries: int = 2                           # per step, and only while nothing was changed
    step_seconds: float = 25.0               # so long one step, or one move of the mind, may search and think
    asides: int = 3                          # so often new words may interrupt one task before it is finished first
    patience: float = 12.0                   # so long, if the user has already said what to do next


@dataclass(frozen=True)
class TaskResult:
    status: str                              # done | unsure | failed | stopped | ask | refused | ignored | aside (left for the user's next words)
    message: str
    log: list[tuple[str, str, str]] = field(default_factory=list)      # step, status, message
    seconds: float = 0.0
    told: str = ""                           # the answer itself, if the user asked for one
    goes_on: bool = False                    # these words changed nothing: call resume() for the task they interrupted


@dataclass(frozen=True)
class Rest:
    """What a paused task still has to do."""
    steps: tuple[Step, ...]                  # the whole plan
    at: int                                  # index of the step to go on with
    log: tuple[tuple[str, str, str], ...]    # what was done before


class Agent:
    def __init__(self, ctl, interpreter, hands: Hands, *, typed=None, limits: Limits = Limits(),
                 on_status: Callable[[str, str], None] = lambda step, state: None):
        """typed: the interpreter for typed commands, if the other one is for speech and may ignore what it hears."""
        self.ctl, self.interpreter, self.hands = ctl, interpreter, hands
        self.typed = typed or interpreter
        self.memory = None                   # what was learned from this user (agent.memory.Memory)
        self.past: deque[tuple[str, str]] = deque(maxlen=4)            # what was said and planned, for corrections; in memory only
        self.story: deque[tuple[str, str]] = deque(maxlen=4)           # the same for the mind, with the results in words
        self.context = Context()             # what the mind knows besides the screen
        self._minding = False
        if hands is not None:
            hands.context = self.context
        self.next_waits: Callable[[], bool] = lambda: False            # another command has been given meanwhile
        self.something_else: Callable[[], bool] = lambda: False        # and it may change the running one
        self._asides = 0                     # how often the running task has been left for new words
        self._words = ""                     # the command of the running task
        if hands is not None:
            hands.something_else = self._leave_it
            hands.next_waits = lambda: self.next_waits()
            hands.step_s, hands.patience_s = limits.step_seconds, limits.patience
        self.rest: Rest | None = None        # set when a task was paused or taken over, for resume()
        self.limits, self.on_status = limits, on_status
        self._ahead: tuple[str, Future, Callable[[], None]] | None = None      # sentence, its plan, cancel

    def _remember(self, text: str, plan: Plan, result: TaskResult) -> None:
        """Twice: for the first glance only the plan and how it ended, never text from the screen; for the mind, which sees
        the screen anyway, also the result in words."""
        ended = {"done": "worked", "unsure": "seems done, the user has not confirmed it", "stopped": "not finished, stopped by the user",
                 "ask": "not finished, waiting for the user's answer or for them to sign in"}.get(result.status, "not finished, did not work")
        said = lambda steps: json.dumps([[s.intent, *s.slots.values()] for s in steps], ensure_ascii=False)  # noqa: E731
        if result.status == "aside" and self.rest:
            ended = "not finished"
            did = f"{said(self.rest.steps[:self.rest.at])} done. {LEFT}{said(self.rest.steps[self.rest.at:])}"
        elif plan.kind == "steps":
            did = said(plan.steps) + " " + ended
        elif plan.kind in ("ask", "say"):
            did = f"{'asked' if plan.kind == 'ask' else 'said'} {json.dumps(plan.message, ensure_ascii=False)}"
        else:
            return
        self.past.append((text, did if len(did) <= 600 else did[:600] + "…"))
        new = " (in a new browser tab; the page before is still open in its own tab)" if any(s.intent in ("search", "open_url") for s in plan.steps) else ""
        self.story.append((text, f"{ended}: {result.message[:160]}{new}" if plan.kind == "steps" else did[:200]))

    # ------------------------------------------------------------ said while a task is running
    def interject(self, text: str) -> bool:
        """The mind hears it before its next move. False: nothing is running that could use it."""
        if not self._minding:
            return False
        self.context.news.append(digits(text))
        return True

    def _leave_it(self) -> bool:
        """New words have come that may change the running task: look at them before doing more of it. Not without end:
        somebody who keeps talking must not keep it from ever being finished."""
        return self._asides < self.limits.asides and self.something_else()

    def unread(self) -> list[str]:
        """What was said too late for the task that has just ended: these are new commands."""
        left = list(self.context.news)
        self.context.news.clear()
        return left

    def interrupt(self, text: str) -> TaskResult | None:
        """Stop and pause go straight to the executor. Safe to call from another thread while a task runs."""
        kind = quick_command(text)
        if kind == "stop":
            self.ctl.emergency_stop("user said stop")
            return TaskResult("stopped", "已停止")
        if kind == "pause":
            self.ctl.safety.pause("user said pause")
            return TaskResult("stopped", "已暂停")
        return None

    def think_ahead(self, text: str) -> None:
        """Start understanding a sentence that is probably complete. Nothing is carried out: only run() does that,
        and it uses the plan only if the finished sentence is the same. A wrong guess is cancelled."""
        if self._ahead and self._ahead[0] == text:
            return
        self._drop_guess()
        cancel, result = self.interpreter.guess(text, tuple(self.past))
        plan: Future = Future()
        self._ahead = text, plan, cancel
        threading.Thread(target=lambda: plan.set_result(result()), daemon=True, name="think-ahead").start()

    def _drop_guess(self) -> None:
        ahead, self._ahead = self._ahead, None
        if ahead and not ahead[1].done():
            ahead[2]()

    def understand(self, text: str, typed: bool = False) -> Plan | TaskResult:
        plan = self._ahead[1].result() if self._ahead and self._ahead[0] == text else None
        self._drop_guess()
        if plan and plan.kind != "ask":
            return plan
        return self._understand(text, self.typed if typed else self.interpreter, plan)

    def _understand(self, text: str, interpreter, asked: Plan | None) -> Plan | TaskResult:
        try:
            return interpreter.interpret(text, tuple(self.past), asked)
        except ModelClientError as e:
            return TaskResult("failed", f"本地模型不可用，已停止，没有执行任何操作（{type(e).__name__}）")
        except PlanError:
            return TaskResult("failed", "没有听懂这条指令，没有执行任何操作，请换个说法")

    def _halted(self) -> str | None:
        s = self.ctl.safety
        if s.state is SafetyState.RUNNING:
            return None
        return {SafetyState.STOPPED: "已停止", SafetyState.PAUSED: "已暂停"}.get(s.state, "你接管了鼠标键盘，任务已停止")

    def run(self, text: str, typed: bool = False) -> TaskResult:
        t0 = time.monotonic()
        text = text if typed else digits(text)
        left = self.rest if self.past and LEFT in self.past[-1][1] else None      # interrupted by these very words
        self.rest = None                     # a new command replaces what was left of the old one
        said = self.interrupt(text)
        if said is not None:
            return said
        if self.memory:
            self.memory.heard(text)
        site = self.memory.site(text) if self.memory else None
        if site:                             # been there before: no need to think or to search
            self._drop_guess()
            plan = Plan("steps", (Step("open_url", {"url": site[1]}),))
        else:
            self.on_status("理解指令", "running")
            plan = self.understand(text, typed)
        if left and (isinstance(plan, TaskResult) or plan.kind in ("say", "ignore", "refuse")):      # no change of the task
            self.rest = left
            if isinstance(plan, TaskResult):
                return replace(plan, goes_on=True)
            return replace(self._act(plan, t0), goes_on=True)
        if isinstance(plan, TaskResult):
            return plan
        self._asides, self._words = self._asides if left else 0, text
        c = self.context
        c.words, c.story, c.done = text, list(self.story), []
        c.names = self.memory.vocabulary() if self.memory else []
        result = self._act(plan, t0)
        self._remember(text, plan, result)
        if self.memory and plan.kind == "steps":
            self._learn(text, plan, result, known=site is not None)
        return result

    def _learn(self, text: str, plan: Plan, result: TaskResult, known: bool) -> None:
        """Only from what was reached by looking, and only what fits the name of the page it ended on. Kept if the user does
        not object with their next sentence (Memory.heard)."""
        moves, self.hands.moves = self.hands.moves, []
        if known or not moves or result.status not in ("done", "unsure"):
            return
        self.memory.learn_word(text, self.hands.arrived)
        self.memory.learn_way(text, moves)
        self.memory.learn_site(text, self.hands.web_page(), self.hands.arrived)

    def _act(self, plan: Plan, t0: float) -> TaskResult:
        if plan.kind == "say":
            return TaskResult("done", plan.message, told=plan.message)
        if plan.kind == "drop":
            return TaskResult("done", "好，不做了")
        if plan.kind != "steps":
            return TaskResult({"ask": "ask", "ignore": "ignored"}.get(plan.kind, "refused"), plan.message)
        if len(plan.steps) > self.limits.steps:
            return TaskResult("failed", f"这个任务超过 {self.limits.steps} 步，没有执行")
        safety = self.ctl.safety
        if safety.state is SafetyState.TAKEOVER and (safety.reason or "").startswith("physical"):
            safety.resume()                  # the mouse moved while we were only thinking: nothing was taken from us
        self.hands.wrote_in = None if any(s.intent == "type_text" for s in plan.steps) else self.hands.wrote_in
        self.hands.progress = lambda text: self.on_status(text, "running")
        self.hands.moves = []
        self.hands.copied, self.hands.told = [], []      # what an earlier task copied is gone
        return self._carry_out(plan.steps, 0, [], t0)

    def resume(self) -> TaskResult:
        """Go on with a task that was paused or taken over. The step it was interrupted in is begun again, but only if
        nothing had been changed by it; copied text and the window in use are still known."""
        rest, self.rest = self.rest, None
        if rest is None:
            return TaskResult("refused", "没有停在一半的任务")
        result = self._carry_out(rest.steps, rest.at, list(rest.log), time.monotonic())
        if self.past and LEFT in self.past[-1][1]:       # it had been interrupted: now it is known how it ended
            self.past.pop()
            self.story.pop()
            self._remember(self._words, Plan("steps", rest.steps), result)
        return result

    def _keep(self, steps, at: int, log) -> None:
        if self.ctl.safety.state is not SafetyState.STOPPED and at < len(steps):         # a stop is a stop
            self.rest = Rest(tuple(steps), at, tuple(log))

    def _carry_out(self, steps, begin: int, log: list[tuple[str, str, str]], t0: float) -> TaskResult:
        def end(status: str, message: str) -> TaskResult:
            self.on_status(message, status)
            told = "。".join(self.hands.told) if status in ("done", "unsure") else ""
            return TaskResult(status, message, log, round(time.monotonic() - t0, 1), told)

        for i, step in enumerate(steps[begin:], begin + 1):
            where = f"第 {i}/{len(steps)} 步（{step.describe()}）"
            for attempt in range(1, self.limits.tries + 1):
                why = self._halted()
                if why:
                    self._keep(steps, i - 1, log)
                    return end("stopped", f"{why}，停在{where}")
                if time.monotonic() - t0 > self.limits.seconds:
                    return end("failed", f"超过 {self.limits.seconds:.0f} 秒，停在{where}")
                if self._leave_it():
                    self._keep(steps, i - 1, log)
                    self._asides += 1
                    return end("aside", ASIDE)
                self.on_status(where, "running")
                if step.intent == "see":
                    self.context.done = [f"{what} -> {'worked' if status == 'done' else 'nothing changed' if status == 'unsure' else status}" for what, status, _ in log]
                out = self._do(step, steps[i:])
                if out.status == "failed" and self.hands.gave_up == ASIDE and self._halted() is None:
                    self._keep(steps, i - 1, log)
                    self._asides += 1
                    return end("aside", ASIDE)
                if out.status != "failed" or not out.retry or attempt == self.limits.tries:
                    break
                time.sleep(0.5)
            if out.status == "failed" and self._may_rethink(step, out, steps[i:]):
                self.on_status(f"{out.message[:40]}。换个办法，看着屏幕做", "running")
                self.context.done = [f"{what} -> {status}" for what, status, _ in log] + [f"{step.describe()} -> did not work: {out.message[:80]}"]
                out = self._think(log)
                log.append(("看着屏幕接着做", out.status, out.message))
                if out.status in ("done", "unsure"):
                    break                    # it worked towards the whole goal: nothing is left of the old plan
                why = self._halted()
                return end("stopped", f"{why}，停在{where}") if why else end(out.status, out.message if out.status == "ask" else f"卡在{where}：{out.message}")
            if out.status == "ask":
                return end("ask", out.message)
            log.append((step.describe(), out.status, out.message))
            why = self._halted()
            if why and out.status != "done":
                if out.status == "unsure":                       # it was done, only not seen to be done
                    self._keep(steps, i, log)
                elif not out.message.startswith("已"):            # nothing was changed: this step again
                    self._keep(steps, i - 1, log[:-1])
                return end("stopped", f"{why}，停在{where}")
            if out.status == "failed":
                return end("failed", f"卡在{where}：{out.message}")
        doubts = [m for _, st, m in log if st == "unsure"]
        if doubts:
            return end("unsure", "都执行了，但有的没能确认：" + "；".join(doubts))
        return end("done", "完成：" + "；".join(m for _, _, m in log))

    def _may_rethink(self, step: Step, out: Outcome, coming) -> bool:
        """Something on the screen was not as planned. Not after a no of the user, a stop, or something that may have worked,
        and not if a note is still to be written: looking step by step cannot do that."""
        note = any(s.intent in ("open_app", "save") or (s.intent == "type_text" and "target" not in s.slots) for s in coming)
        on_screen = step.intent in ("click", "copy_text", "press") or (step.intent == "type_text" and "target" in step.slots)
        return self.hands.mind is not None and on_screen and not note and not self.hands.gave_up and self._halted() is None and not out.message.startswith("已") \
            and "没有同意" not in out.message and "请你自己来" not in out.message and "模型不可用" not in out.message

    def _think(self, log) -> Outcome:
        try:
            return self._do(Step("see"), ())
        finally:
            self._minding = False

    def _do(self, step: Step, coming) -> Outcome:
        self.hands.coming = tuple(coming)
        self._minding = step.intent in ("see", "play")
        self.hands.minding = step.intent == "see"
        self.hands.begin(step.intent)
        try:
            return self.hands.do(step)
        except RequestCancelledError:
            return Outcome("failed", self.hands.gave_up or "被你中断了")
        except ModelClientError as e:        # no second provider, no guessing: the task ends here
            return Outcome("failed", f"本地模型不可用（{type(e).__name__}）")
        finally:
            self._minding = False
