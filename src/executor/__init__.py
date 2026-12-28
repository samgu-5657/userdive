"""Windows Action Executor.

Public interface: ExecutorController (and AgentExecutor from ctl.agent_interface()). Mouse,
keyboard, window, application and file back ends are internal: their write functions only work
inside ExecutorController.execute() (see the guard package).

Importing this package makes the process per-monitor DPI aware (v2) so every coordinate used by
SendInput, UI Automation, window APIs and screen capture is a physical pixel.
"""
from screen.coordinate_mapper import enable_per_monitor_dpi_awareness

enable_per_monitor_dpi_awareness()

from .actions import ACTIONS, Action, ActionSpec  # noqa: E402
from .applications import AppSpec, LaunchResult  # noqa: E402
from .config import ExecutorConfig  # noqa: E402
from .controller import AgentExecutor, ExecutionMetrics, ExecutorController  # noqa: E402
from .results import ActionResult, ErrorCode, ExecutorError  # noqa: E402
from .safety import ElementContext, SafetyController, SafetyState  # noqa: E402
from .windows import WindowInfo  # noqa: E402

__all__ = ["ExecutorController", "AgentExecutor", "ExecutorConfig", "Action", "ActionSpec", "ACTIONS",
           "ActionResult", "ErrorCode", "ExecutorError", "SafetyController", "SafetyState", "ElementContext",
           "WindowInfo", "AppSpec", "LaunchResult", "ExecutionMetrics"]
