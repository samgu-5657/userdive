"""Text (later speech) commands -> a short plan -> checked steps on the desktop, through the executor only."""
from .hands import Approver, Hands, Outcome
from .loop import Agent, Limits, TaskResult
from .mind import Mind
from .plan import Interpreter, Plan, PlanError, Step
from .reading import Reader
from .stopping import quick_command

__all__ = ["Agent", "Approver", "Hands", "Interpreter", "Limits", "Mind", "Outcome", "Plan", "PlanError", "Reader", "Step", "TaskResult",
           "quick_command"]
