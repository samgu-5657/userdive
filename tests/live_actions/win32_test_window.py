"""Dedicated native Win32 test window for live executor tests (runs as its own process).

Controls: Edit (id 101), "Click Me" button (102), ListBox with 100 items (103), "Allow" button (104,
used to verify that permission-looking controls are blocked). Counters are shown in the title:
    LCA Test Window | clicks=N guarded=N dbl=N rclick=N
Prints one line "READY hwnd=.. edit=.. button=.. allow=.. list=.." on stdout, then runs until closed.
"""
import ctypes
import ctypes.wintypes as wt
import sys

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wt.WORD
user32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.LoadCursorW.argtypes = [wt.HINSTANCE, wt.LPVOID]
user32.LoadCursorW.restype = wt.HANDLE
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE

WS_OVERLAPPEDWINDOW, WS_VISIBLE, WS_CHILD = 0x00CF0000, 0x10000000, 0x40000000
WS_BORDER, WS_VSCROLL, WS_TABSTOP = 0x00800000, 0x00200000, 0x00010000
ES_AUTOHSCROLL, LBS_NOTIFY = 0x0080, 0x0001
WS_EX_TOPMOST, WS_EX_CLIENTEDGE = 0x00000008, 0x00000200
WM_COMMAND, WM_DESTROY, WM_RBUTTONUP, LB_ADDSTRING = 0x0111, 0x0002, 0x0205, 0x0180

state = {"clicks": 0, "guarded": 0, "dbl": 0, "rclick": 0}
handles = {}


def option(name: str, default: str | None = None) -> str | None:
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def title() -> str:
    return option("--title") or "LCA Test Window | " + " ".join(f"{k}={v}" for k, v in state.items())


class TCITEMW(ctypes.Structure):
    _fields_ = [("mask", wt.UINT), ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("pszText", wt.LPWSTR),
                ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", wt.LPARAM)]


def add_tabs(parent, hinst, count: int) -> None:
    """Native tab control (stand-in for a tabbed application)."""
    ctypes.WinDLL("comctl32").InitCommonControls()
    tab = user32.CreateWindowExW(0, "SysTabControl32", "", WS_CHILD | WS_VISIBLE, 440, 130, 240, 60, parent,
                                 wt.HMENU(105), hinst, None)
    for i in range(count):
        item = TCITEMW(mask=1, pszText=f"document {i + 1}")          # TCIF_TEXT
        user32.SendMessageW(tab, 0x133E, i, ctypes.addressof(item))  # TCM_INSERTITEMW


def wndproc(hwnd, msg, wp, lp):
    if msg == WM_COMMAND:
        cid, code = wp & 0xFFFF, (wp >> 16) & 0xFFFF
        if cid == 102 and code == 0:
            state["clicks"] += 1
        elif cid == 104 and code == 0:
            state["guarded"] += 1
        elif cid == 103 and code == 2:   # LBN_DBLCLK
            state["dbl"] += 1
        user32.SetWindowTextW(hwnd, title())
        return 0
    if msg == WM_RBUTTONUP:
        state["rclick"] += 1
        user32.SetWindowTextW(hwnd, title())
        return 0
    if msg == WM_DESTROY:
        user32.PostQuitMessage(0)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wp, lp)


PROC = WNDPROC(wndproc)


def main() -> None:
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = PROC
    wc.hInstance = hinst
    wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))
    wc.hbrBackground = wt.HBRUSH(6)   # COLOR_WINDOW + 1
    wc.lpszClassName = "LCATestWindow"
    user32.RegisterClassExW(ctypes.byref(wc))
    main_hwnd = user32.CreateWindowExW(WS_EX_TOPMOST, "LCATestWindow", title(), WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                                       300, 200, 720, 560, None, None, hinst, None)

    def child(cls, text, style, x, y, w, h, cid, ex=0):
        return user32.CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, w, h, main_hwnd,
                                      wt.HMENU(cid), hinst, None)

    handles["edit"] = child("EDIT", "", WS_TABSTOP | ES_AUTOHSCROLL, 20, 20, 660, 32, 101, WS_EX_CLIENTEDGE)
    handles["button"] = child("BUTTON", "Click Me", WS_TABSTOP, 20, 70, 180, 44, 102)
    handles["allow"] = child("BUTTON", "Allow", WS_TABSTOP, 220, 70, 180, 44, 104)
    handles["list"] = child("LISTBOX", "", WS_VSCROLL | WS_BORDER | LBS_NOTIFY | WS_TABSTOP, 20, 130, 400, 260, 103)
    for i in range(100):
        s = ctypes.c_wchar_p(f"Item {i:03d}")
        user32.SendMessageW(handles["list"], LB_ADDSTRING, 0, ctypes.cast(s, ctypes.c_void_p).value)
    if option("--tabs"):
        add_tabs(main_hwnd, hinst, int(option("--tabs")))
    user32.ShowWindow(main_hwnd, 5)
    print("READY hwnd={} edit={} button={} allow={} list={}".format(
        main_hwnd, handles["edit"], handles["button"], handles["allow"], handles["list"]), flush=True)
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


if __name__ == "__main__":
    main()
