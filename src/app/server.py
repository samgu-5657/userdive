"""Start and stop the local model server (llama-server) for one model file. The server ends with this program."""
from __future__ import annotations

import ctypes
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .models import TABLE, ModelFile

PORT = 8080
START_S = 240.0
CONTEXT = 4096
# The largest picture anybody here sends (locator.VisionOptions). The server keeps room on the graphics card for this size;
# with 4096 it did not fit beside the desktop, and every new picture took 28 s instead of 9 s (measured 2026-12-30).
PICTURE = 2116


def command(exe: Path, model: ModelFile, vision: ModelFile | None, layers: int, port: int = PORT, device: str = "") -> list[str]:
    """A model with a table (Qwen4) reads it from the disk while it works; the rest of it takes little room beside its weights, so it
    gets more context and bigger bites. It also sees small pictures wrongly, up and down by half, with less than 1024 tokens."""
    table = model.kind in TABLE
    eyes = ["--mmproj", str(vision.path), "--image-max-tokens", str(PICTURE), *(["--image-min-tokens", "1024"] if table else [])] if vision else []
    return [str(exe), "-m", str(model.path), *eyes, "-ngl", str(layers), "-fa", "on", "--host", "127.0.0.1", "--port", str(port),
            "-c", str(4 * CONTEXT if table else CONTEXT), "-np", "1", "-ub", "512" if table else "128", "--reasoning", "off", "--fit", "off",
            *(["-lm", "mmap", "-lzm", "on"] if table else ["-lm", "none"]), *(["--device", device] if device else []),
            # measured 2026-12-30: a sentence is understood in 0.53 s instead of 0.67, the answers stay the same
            *(["--spec-type", "draft-mtp", "--spec-draft-n-max", "3"] if table and model.drafts else [])]


def what_went_wrong(log: str) -> str:
    """The server's own messages, in words the user can act on."""
    if re.search(r"out of memory|failed to allocate|unable to allocate|OutOfDeviceMemory|OutOfMemory", log, re.I):
        return "显存不够。请关掉占显存的程序，或在模型页把“显卡层数”调小"
    if re.search(r"unknown model architecture|unsupported.*(architecture|projector)|unknown projector", log, re.I):
        return "这个 llama-server 版本还不认识这种模型，要换新版的 llama-server"
    if re.search(r"unspecified launch failure|ROCm error|HIP error|CUDA error|DeviceLost", log, re.I):
        return "显卡报了计算错误。再试一次；如果又出现，请把显卡超频调回默认"
    if re.search(r"address already in use|couldn't bind|failed to bind", log, re.I):
        return f"端口 {PORT} 被别的程序占用了"
    if re.search(r"failed to load|corrupt|invalid magic|tensor .* (data|is) (out|not)", log, re.I):
        return "模型文件读不出来，可能没有下载完整，或视觉文件不配套"
    return "模型没有启动成功，详细信息在 logs 文件夹的 model_server.log"


class _Job:
    """Windows ends everything in the job when this program ends, however it ends."""

    def __init__(self):
        self.handle = None
        if sys.platform != "win32":
            return
        k = self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = ctypes.c_void_p
        k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.handle = k.CreateJobObjectW(None, None)
        info = (ctypes.c_uint8 * (144 if ctypes.sizeof(ctypes.c_void_p) == 8 else 112))()
        info[17] = 0x20                      # LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE (0x2000)
        k.SetInformationJobObject(self.handle, 9, info, len(info))

    def add(self, process: subprocess.Popen) -> None:
        if self.handle:
            self.k.AssignProcessToJobObject(self.handle, int(process._handle))


def bytes_read(process: subprocess.Popen) -> int:
    """What a program has read from the disk since it began; 0 if unknown."""
    if sys.platform != "win32" or not hasattr(process, "_handle"):
        return 0
    counts = (ctypes.c_uint64 * 6)()                 # IO_COUNTERS: three numbers of operations, then bytes read, written, other
    k = ctypes.WinDLL("kernel32")
    k.GetProcessIoCounters.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return counts[3] if k.GetProcessIoCounters(int(process._handle), counts) else 0


def bytes_mapped(process: subprocess.Popen) -> int:
    """How much memory a program has touched: files that are mapped into memory are never "read". 0 if unknown."""
    if sys.platform != "win32" or not hasattr(process, "_handle"):
        return 0
    sizes = (ctypes.c_size_t * 9)()                  # PROCESS_MEMORY_COUNTERS: two short numbers, peak, then the working set
    k = ctypes.WinDLL("kernel32")
    k.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    return sizes[2] if k.K32GetProcessMemoryInfo(int(process._handle), sizes, ctypes.sizeof(sizes)) else 0


class ModelServer:
    """state: off | starting | ready | failed | foreign (one that somebody else started is answering)"""

    def __init__(self, log: Path, *, port: int = PORT, popen=subprocess.Popen, ask=None):
        self.log, self.port, self._popen = log, port, popen
        self._ask = ask or self._http
        self._job, self._lock = _Job(), threading.RLock()
        self._process: subprocess.Popen | None = None
        self.model: ModelFile | None = None
        self.vision: ModelFile | None = None
        self.layers = 0
        self.state, self.message = "off", ""

    def _http(self, path: str) -> dict | None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=2) as r:
                return json.loads(r.read())
        except (OSError, ValueError):
            return None

    def _answers(self) -> bool:
        return (self._ask("/health") or {}).get("status") == "ok"

    @property
    def progress(self) -> float:
        """How much of the model is loaded, 0 to 1. Measured, not guessed: the files are read once from the beginning to the end.
        The last bit is the preparation after that, which nothing can be measured of."""
        p, m = self._process, self.model
        if self.state == "ready":
            return 1.0
        if self.state != "starting" or p is None or m is None:
            return 0.0
        done = bytes_read(p) + (bytes_mapped(p) if m.table else 0)
        return min(0.95, done / max(1, m.size - m.table + (self.vision.size if self.vision else 0)))

    def look(self) -> str:
        """Bring the state up to date. Quick; call it now and then."""
        with self._lock:
            if self.state == "starting":
                return self.state
            if self._process is not None:
                if self._process.poll() is not None:
                    self._process = None
                    self.state, self.message = "failed", "模型自己退出了。" + self._reason()
                return self.state
            if self._answers():
                data = (self._ask("/v1/models") or {}).get("data") or [{}]
                self.state, self.message = "foreign", str(data[0].get("id", "")).replace("\\", "/").split("/")[-1]
            elif self.state in ("foreign", "ready"):
                self.state, self.message = "off", ""
            return self.state

    def _reason(self) -> str:
        try:
            return what_went_wrong(self.log.read_text(encoding="utf-8", errors="replace")[-20000:])
        except OSError:
            return what_went_wrong("")

    def start(self, exe: Path, model: ModelFile, vision: ModelFile | None, layers: int, device: str = "") -> bool:
        """Blocks until the model answers or has failed. A model started here before is ended first.
        device: which graphics card, if the program sees several."""
        with self._lock:
            self.stop()
            if self._answers():
                self.look()
                return False
            self.model, self.vision, self.layers = model, vision, layers
            if not exe.exists():
                self.state, self.message = "failed", f"没有找到 {exe}"
                return False
            self.state, self.message = "starting", ""
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log, "wb") as out:
                p = self._process = self._popen(command(exe, model, vision, layers, self.port, device), cwd=str(exe.parent), stdin=subprocess.DEVNULL,
                                                stdout=out, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if sys.platform == "win32" and isinstance(p, subprocess.Popen):
                self._job.add(p)
        end = time.monotonic() + START_S
        while time.monotonic() < end:
            with self._lock:
                if self._process is not p:               # stopped, or another start, meanwhile
                    return False
                if p.poll() is not None:
                    self._process = None
                    self.state, self.message = "failed", self._reason()
                    return False
            if self._answers():
                with self._lock:
                    if self._process is p:
                        self.state = "ready"
                        return True
                return False
            time.sleep(0.3)
        self.stop()
        self.state, self.message = "failed", "等了很久模型还没有准备好，已经关掉"
        return False

    def stop(self) -> None:
        """Only ever ends the server that was started here."""
        with self._lock:
            p, self._process = self._process, None
            if p is not None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(10)
            if self.state != "foreign":
                self.state, self.message = "off", ""
