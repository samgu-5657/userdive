"""Probe apps and UIA availability. Writes probe_env.out.txt."""
import ctypes
import os
import shutil
import time
import winreg

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
out = []


def app_path(exe):
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                return winreg.QueryValueEx(k, "")[0]
        except OSError:
            pass
    return None


for exe in ["msedge.exe", "chrome.exe", "firefox.exe", "Code.exe", "notepad.exe"]:
    out.append(f"AppPath {exe}: {app_path(exe)}")
for cmd in ["code", "notepad", "explorer", "msedge"]:
    out.append(f"which {cmd}: {shutil.which(cmd)}")
la = os.environ.get("LOCALAPPDATA", "")
for p in [rf"{la}\Programs\Microsoft VS Code\Code.exe", r"C:\Program Files\Microsoft VS Code\Code.exe",
          rf"{la}\Programs\Kiro\Kiro.exe"]:
    out.append(f"exists {p}: {os.path.exists(p)}")

try:
    import comtypes
    import comtypes.client as cc
    t0 = time.perf_counter()
    UIA = cc.GetModule("UIAutomationCore.dll")
    uia = cc.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
    out.append(f"UIA init {time.perf_counter()-t0:.3f}s")
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    root = uia.ElementFromHandle(hwnd)
    cr = uia.CreateCacheRequest()
    for pid in (30005, 30003, 30001, 30011, 30010, 30022, 30031, 30043):
        cr.AddProperty(pid)
    cond = uia.CreatePropertyCondition(30016, True)
    t0 = time.perf_counter()
    arr = root.FindAllBuildCache(4, cond, cr)
    n = arr.Length
    out.append(f"FindAllBuildCache fg={root.CurrentName!r} n={n} {time.perf_counter()-t0:.3f}s")
    for i in range(min(n, 15)):
        e = arr.GetElement(i)
        r = e.CachedBoundingRectangle
        out.append(f"  {e.CachedControlType} {e.CachedName!r} rect=({r.left},{r.top},{r.right},{r.bottom}) "
                   f"invoke={e.GetCachedPropertyValue(30031)}")
except Exception as ex:  # noqa: BLE001
    import traceback
    out.append("UIA ERROR " + traceback.format_exc())
open(__file__.replace(".py", ".out.txt"), "w", encoding="utf-8").write("\n".join(out) + "\n")
