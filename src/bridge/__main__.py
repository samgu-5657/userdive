"""Started by the front end:   python -m bridge --data DIR --window-process PID

    --try-out     no session that could act, no model is started, nothing is asked: for tests and for checking a package
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import time
import traceback
from pathlib import Path

from .elsewhere import PlanSession, stand_in
from .wire import Wire

ALREADY_OPEN = 183


def only_one() -> bool:
    """The Tk window and this one share a lock: two assistants would fight over the mouse and the stop key."""
    if sys.platform != "win32":
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    k.CreateMutexW(None, False, "LCA-home-window")                              # kept until this process ends
    return ctypes.get_last_error() != ALREADY_OPEN


def main() -> int:
    p = argparse.ArgumentParser(prog="bridge")
    p.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[2])
    p.add_argument("--window-process", type=int, default=0)
    p.add_argument("--try-out", action="store_true")
    a = p.parse_args()
    data: Path = a.data.resolve()
    # Standard output belongs to the wire. Whatever else is printed goes to the errors.
    sink = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    wire = Wire(io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace"), sink)
    errors = data / "logs" / "home_errors.log"

    def failed() -> None:
        try:
            errors.parent.mkdir(parents=True, exist_ok=True)
            with open(errors, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n{traceback.format_exc()}\n")
        except OSError:
            pass
        wire.send("trouble", text=f"刚才出了点问题。详细信息在 {errors}")

    if not a.try_out and not only_one():
        wire.send("fatal", text="澪汐已经开着了。请先关掉那个窗口（旧版叫“桌面助手”），再打开这个。")
        return 2
    try:
        os.environ.setdefault("LCA_MODEL_LOG_DIR", str(data / "logs" / "model_calls"))
        stand_in()
        import executor  # noqa: F401 - sets how Windows scales what we see, before anything asks for a size
        from agent import hands
        from .desk import NoServer, RemoteDesk
        if a.window_process > 0:
            hands.OWN_PROCESSES.add(a.window_process)        # our window is no window to work in
        can_act = sys.platform == "win32" and not a.try_out
        more = {} if can_act else {"make_session": PlanSession}
        if a.try_out:
            more |= {"server": NoServer(data / "logs" / "model_server.log"), "card": 0}
        desk = RemoteDesk(wire, can_act=can_act, data=data, **more)
    except Exception:  # noqa: BLE001 - said in the window instead of vanishing
        failed()
        wire.send("fatal", text=f"后台没有启动成功。详细信息在 {errors}")
        return 1
    wire.listen()
    desk.run(failed)
    desk._worker.shutdown(wait=True)                     # a session that is still being closed lets go of its keys first
    sink.flush()
    sys.stderr.flush()
    os._exit(0)                                          # the thread waiting for standard input cannot be asked to end


if __name__ == "__main__":
    raise SystemExit(main())
