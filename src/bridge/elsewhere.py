"""On macOS and Linux the assistant understands, answers and plans, but operates nothing.

The packages it shares with Windows bind to Windows libraries as soon as they are imported. stand_in() puts something in
their place that can be imported and never called: every call raises. PlanSession then runs without an executor at all.
"""
from __future__ import annotations

import ctypes
import sys
import types
from types import SimpleNamespace
from typing import Any, Callable


class OnlyOnWindows(OSError):
    pass


class _Missing:
    """Takes any setting (argtypes, restype), refuses every call."""

    def __init__(self, name: str):
        self.__dict__["_name"] = name

    def __getattr__(self, name: str) -> "_Missing":
        if name.startswith("__"):
            raise AttributeError(name)
        found = self.__dict__[name] = _Missing(f"{self._name}.{name}")
        return found

    def __call__(self, *_: Any, **__: Any) -> Any:
        raise OnlyOnWindows(f"{self._name} exists on Windows only")


def stand_in(platform: str = sys.platform) -> bool:
    """Call before anything of the assistant is imported. Does nothing on Windows."""
    if platform == "win32":
        return False
    import _ctypes
    ctypes.WinDLL = lambda name, *a, **k: _Missing(name)                       # type: ignore[attr-defined]
    ctypes.windll = _Missing("windll")                                         # type: ignore[attr-defined]
    ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE                                      # type: ignore[attr-defined]
    if not hasattr(ctypes, "HRESULT"):
        ctypes.HRESULT = ctypes.c_long                                         # type: ignore[attr-defined]
    if not hasattr(_ctypes, "COMError"):
        _ctypes.COMError = type("COMError", (Exception,), {})                  # type: ignore[attr-defined]
    for name in ("winreg", "comtypes", "comtypes.client"):
        module = types.ModuleType(name)
        module.__getattr__ = _Missing(name).__getattr__                        # type: ignore[method-assign]
        module.__path__ = []                                                   # type: ignore[attr-defined]
        sys.modules[name] = module
    sys.modules["comtypes"].client = sys.modules["comtypes.client"]            # type: ignore[attr-defined]
    return True


class _Nothing:
    """In place of the executor: there is nothing to stop, and nothing that could act."""

    def __init__(self) -> None:
        from executor.safety import SafetyState
        self.safety = SimpleNamespace(state=SafetyState.RUNNING, reason=None, pause=lambda *_: None, resume=lambda: None, reset=lambda: None)

    def emergency_stop(self, *_: Any) -> None: ...


class PlanSession:
    """Has the shape of app.session.Session, for "只看计划" only."""
    voice_problem = "现在只能打字"
    key_problem = ""
    live = False

    def __init__(self, settings: Any, *, show: Callable[[str, str], None], memory: Any = None, make_client: Callable | None = None, **_: Any):
        from agent import Agent, Interpreter
        from app.session import NoMicrophone, PlanOnly
        from model_client import LocalModelClient
        from speech.conversation import Conversation
        self.client = (make_client or LocalModelClient)()
        ctl, ears = _Nothing(), NoMicrophone()
        agent = Agent(ctl, Interpreter(self.client, quick=True), hands=None)
        if memory:
            agent.interpreter.vocabulary = memory.vocabulary
        self.talk = Conversation(PlanOnly(agent), ctl, ears, ears, ears.sample_rate, show=show)
        self.voice_problem = ""              # said once by the front end's guide, not at every start
        self.talk.toggle = lambda: False     # there is no microphone here

    def state(self) -> str:
        return "thinking" if self.talk.busy else "off"

    def close(self) -> None:
        self.talk.close()
        self.client.close()
