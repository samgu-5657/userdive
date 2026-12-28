"""The loop: command -> plan -> one step -> check -> next step, with hard limits and honest results."""
from __future__ import annotations

import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Callable

from executor.safety import SafetyState
from model_client.exceptions import ModelClientError

from .hands import Hands, Outcome
from .plan import MAX_STEPS, Plan, PlanError, Step
from .stopping import quick_command


@dataclass(frozen=True)
class Limits:
    steps: int = MAX_STEPS
    seconds: float = 300.0
    tries: int = 2                           # per step, and only while nothing was changed


@dataclass(frozen=True)
class TaskResult:
    status: str                              # done | unsure | failed | stopped | ask | refused | ignored
    message: str
    log: list[tuple[str, str, str]] = field(default_factory=list)      # step, status, message
    seconds: float = 0.0


class Agent:
    def __init__(self, ctl, interpreter, hands: Hands, *, limits: Limits = Limits(),
                 on_status: Callable[[str, str], None] = lambda step, state: None):
        self.ctl, self.interpreter, self.hands = ctl, interpreter, hands
        self.limits, self.on_status = limits, on_status
        self._ahead: tuple[str, Future, Callable[[], None]] | None = None      # sentence, its plan, cancel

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
        cancel, result = self.interpreter.guess(text)
        plan: Future = Future()
        self._ahead = text, plan, cancel
        threading.Thread(target=lambda: plan.set_result(result()), daemon=True, name="think-ahead").start()

    def _drop_guess(self) -> None:
        ahead, self._ahead = self._ahead, None
        if ahead and not ahead[1].done():
            ahead[2]()

    def understand(self, text: str) -> Plan | TaskResult:
        plan = self._ahead[1].result() if self._ahead and self._ahead[0] == text else None
        self._drop_guess()
        return plan or self._understand(text)

    def _understand(self, text: str) -> Plan | TaskResult:
        try:
            return self.interpreter.interpret(text)
        except ModelClientError as e:
            return TaskResult("failed", f"本地模型不可用，已停止，没有执行任何操作（{type(e).__name__}）")
        except PlanError:
            return TaskResult("failed", "没有听懂这条指令，没有执行任何操作，请换个说法")

    def _halted(self) -> str | None:
        s = self.ctl.safety
        if s.state is SafetyState.RUNNING:
            return None
        return {SafetyState.STOPPED: "已停止", SafetyState.PAUSED: "已暂停"}.get(s.state, "你接管了鼠标键盘，任务已停止")

    def run(self, text: str) -> TaskResult:
        t0 = time.monotonic()
        said = self.interrupt(text)
        if said is not None:
            return said
        self.on_status("理解指令", "running")
        plan = self.understand(text)
        if isinstance(plan, TaskResult):
            return plan
        if plan.kind != "steps":
            return TaskResult({"ask": "ask", "ignore": "ignored"}.get(plan.kind, "refused"), plan.message)
        if len(plan.steps) > self.limits.steps:
            return TaskResult("failed", f"这个任务超过 {self.limits.steps} 步，没有执行")
        safety = self.ctl.safety
        if safety.state is SafetyState.TAKEOVER and (safety.reason or "").startswith("physical"):
            safety.resume()                  # the mouse moved while we were only thinking: nothing was taken from us
        log: list[tuple[str, str, str]] = []
        self.hands.copied = []               # what an earlier task copied is gone

        def end(status: str, message: str) -> TaskResult:
            self.on_status(message, status)
            return TaskResult(status, message, log, round(time.monotonic() - t0, 1))

        for i, step in enumerate(plan.steps, 1):
            where = f"第 {i}/{len(plan.steps)} 步（{step.describe()}）"
            for attempt in range(1, self.limits.tries + 1):
                why = self._halted()
                if why:
                    return end("stopped", f"{why}，停在{where}")
                if time.monotonic() - t0 > self.limits.seconds:
                    return end("failed", f"超过 {self.limits.seconds:.0f} 秒，停在{where}")
                self.on_status(where, "running")
                out = self._do(step, plan.steps[i:])
                if out.status != "failed" or not out.retry or attempt == self.limits.tries:
                    break
                time.sleep(0.5)
            log.append((step.describe(), out.status, out.message))
            why = self._halted()
            if why and out.status != "done":
                return end("stopped", f"{why}，停在{where}")
            if out.status == "failed":
                return end("failed", f"卡在{where}：{out.message}")
        doubts = [m for _, st, m in log if st == "unsure"]
        if doubts:
            return end("unsure", "都执行了，但有的没能确认：" + "；".join(doubts))
        return end("done", "完成：" + "；".join(m for _, _, m in log))

    def _do(self, step: Step, coming) -> Outcome:
        self.hands.coming = tuple(coming)
        try:
            return self.hands.do(step)
        except ModelClientError as e:        # no second provider, no guessing: the task ends here
            return Outcome("failed", f"本地模型不可用（{type(e).__name__}）")
