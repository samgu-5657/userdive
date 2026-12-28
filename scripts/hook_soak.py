"""Passive long-run check of the input hooks: are they still alive, and which input do they not see?

    .venv\\Scripts\\python.exe scripts\\hook_soak.py --minutes 60

Use the computer normally meanwhile; also work in an administrator window for a minute. Sends no input and
records no keys, positions or titles, only counts. Every second it compares two independent sources:
Windows' own "last input" time (GetLastInputInfo) and the events the hooks delivered. Seconds with input
that the hooks did not see are expected while an administrator window is in front (Windows does not deliver
that input to us); in any other window they mean the hooks were removed or are too slow.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from executor import win32  # noqa: E402
from executor.input_monitor import InputMonitor  # noqa: E402

u32, k32, adv = win32.user32, win32.kernel32, ctypes.WinDLL("advapi32", use_last_error=True)
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.CloseHandle.argtypes = [wt.HANDLE]
adv.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
adv.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def last_input_tick() -> int:
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    u32.GetLastInputInfo(ctypes.byref(info))
    return info.dwTime


def front_window_kind() -> str:
    """"normal", "elevated", or "unknown" (no window, or Windows refuses to tell, as for admin processes)."""
    pid = wt.DWORD()
    u32.GetWindowThreadProcessId(wt.HWND(win32.foreground()), ctypes.byref(pid))
    proc = k32.OpenProcess(0x1000, False, pid.value) if pid.value else None
    if not proc:
        return "unknown"
    token = wt.HANDLE()
    try:
        if not adv.OpenProcessToken(proc, 0x0008, ctypes.byref(token)):
            return "unknown"
        value, size = wt.DWORD(), wt.DWORD()
        ok = adv.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size))      # TokenElevation
        return "unknown" if not ok else "elevated" if value.value else "normal"
    finally:
        if token:
            k32.CloseHandle(token)
        k32.CloseHandle(proc)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=60)
    minutes = ap.parse_args().minutes
    mon, events = InputMonitor(), [0]
    for name in ("handle_mouse", "handle_key"):
        def count(*a, _inner=getattr(mon, name)):
            events[0] += 1
            _inner(*a)
        setattr(mon, name, count)
    if not mon.start():
        print("hooks could not be installed")
        return 1
    seconds = {k: {"input_seen": 0, "input_missed": 0} for k in ("normal", "elevated", "unknown")}
    start, longest, run = time.monotonic(), 0, 0
    tick, seen, kind = last_input_tick(), events[0], front_window_kind()
    aborted = None
    try:
        while time.monotonic() - start < minutes * 60 and mon.healthy():
            time.sleep(1)
            now_kind, now_tick, now_seen = front_window_kind(), last_input_tick(), events[0]
            if now_tick != tick and now_kind == kind:         # skip seconds in which the front window changed
                missed = now_seen == seen
                seconds[kind]["input_missed" if missed else "input_seen"] += 1
                run = run + 1 if missed and kind == "normal" else 0
                longest = max(longest, run)
            tick, seen, kind = now_tick, now_seen, now_kind
    except KeyboardInterrupt:
        aborted = "Ctrl+C"
    ran = (time.monotonic() - start) / 60
    out = {"run_id": time.strftime("%Y%m%d_%H%M%S"), "minutes": round(ran, 1), "aborted": aborted,
           "hooks_alive_at_end": mon.healthy(), "hook_events": events[0], "callback_errors": mon.errors,
           "seconds_by_front_window": seconds, "longest_missed_run_normal_s": longest}
    mon.stop()
    path = ROOT / "reports" / "runs" / f"m1_hook_soak_{out['run_id']}.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out, indent=2), f"\nReport: {path}")
    return 0 if out["hooks_alive_at_end"] and longest < 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
