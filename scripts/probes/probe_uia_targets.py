"""List UIA candidate targets (named, visible, clickable-sized) across all visible top-level windows + taskbar.
Writes probe_uia_targets.out.txt. Read-only: no clicks, no focus changes."""
import ctypes
import ctypes.wintypes as wt

import comtypes.client as cc

user32 = ctypes.windll.user32
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
UIA = cc.GetModule("UIAutomationCore.dll")
uia = cc.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
out = []

out.append(f"SM_CXSCREEN={user32.GetSystemMetrics(0)} SM_CYSCREEN={user32.GetSystemMetrics(1)} "
           f"virtual=({user32.GetSystemMetrics(76)},{user32.GetSystemMetrics(77)},{user32.GetSystemMetrics(78)},{user32.GetSystemMetrics(79)}) "
           f"dpi_system={user32.GetDpiForSystem()}")
fg = user32.GetForegroundWindow()
out.append(f"dpi_fg_window={user32.GetDpiForWindow(fg)}")

wins = []
EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


def cb(h, _):
    if user32.IsWindowVisible(h) and not user32.IsIconic(h):
        n = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(h, n, 256)
        c = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(h, c, 256)
        r = wt.RECT()
        user32.GetWindowRect(h, ctypes.byref(r))
        if r.right - r.left > 50 and r.bottom - r.top > 20:
            wins.append((h, n.value, c.value, (r.left, r.top, r.right, r.bottom)))
    return True


user32.EnumWindows(EnumProc(cb), 0)
out.append("== top-level windows (z-order) ==")
for w in wins[:25]:
    out.append(f"  hwnd={w[0]} title={w[1]!r} class={w[2]} rect={w[3]}")

cr = uia.CreateCacheRequest()
for pid in (30005, 30003, 30001, 30022, 30010, 30011, 30012):  # Name, ControlType, Rect, Offscreen, Enabled, AutomationId, ClassName
    cr.AddProperty(pid)
want = {50000: "Button", 50011: "MenuItem", 50019: "TabItem", 50004: "Edit", 50005: "Hyperlink",
        50007: "ListItem", 50024: "TreeItem", 50002: "CheckBox", 50003: "ComboBox", 50040: "SplitButton"}
for w in wins[:12]:
    try:
        root = uia.ElementFromHandle(w[0])
        arr = root.FindAllBuildCache(4, uia.CreateTrueCondition(), cr)
    except Exception as e:  # noqa: BLE001
        out.append(f"== {w[1]!r}: UIA error {e}")
        continue
    out.append(f"== {w[1]!r} ({w[2]}) elements={arr.Length}")
    k = 0
    for i in range(arr.Length):
        e = arr.GetElement(i)
        try:
            ct = e.CachedControlType
            if ct not in want or e.CachedIsOffscreen:
                continue
            name = e.CachedName
            r = e.CachedBoundingRectangle
            bw, bh = r.right - r.left, r.bottom - r.top
            if not name or bw < 8 or bh < 8 or bw > 600 or bh > 200:
                continue
            out.append(f"  {want[ct]:<9} {name[:50]!r:<54} rect=({r.left},{r.top},{r.right},{r.bottom}) aid={e.CachedAutomationId!r}")
            k += 1
            if k >= 60:
                break
        except Exception:  # noqa: BLE001
            continue
open(__file__.replace(".py", ".out.txt"), "w", encoding="utf-8").write("\n".join(out) + "\n")
