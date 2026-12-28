"""Clipboard snapshot / restore, used for IME-safe text input (paste) without losing user data.

Text injected as Unicode key events is processed by an active CJK IME in TSF-based editors
(Windows 11 Notepad, browsers): punctuation becomes full-width, letters go into composition and
following shortcuts are swallowed. Pasting avoids the IME. The user's clipboard is captured first
and restored afterwards; temporary content is excluded from clipboard history / cloud clipboard.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import guard

from .results import InputFailed

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)


def _sig(fn, a, r):
    fn.argtypes, fn.restype = a, r


_sig(u32.OpenClipboard, [wt.HWND], wt.BOOL)
_sig(u32.CloseClipboard, [], wt.BOOL)
_sig(u32.EmptyClipboard, [], wt.BOOL)
_sig(u32.EnumClipboardFormats, [wt.UINT], wt.UINT)
_sig(u32.GetClipboardData, [wt.UINT], wt.HANDLE)
_sig(u32.SetClipboardData, [wt.UINT, wt.HANDLE], wt.HANDLE)
_sig(u32.RegisterClipboardFormatW, [wt.LPCWSTR], wt.UINT)
_sig(u32.GetClipboardSequenceNumber, [], wt.DWORD)
_sig(u32.CreateWindowExW, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID], wt.HWND)
_sig(u32.DestroyWindow, [wt.HWND], wt.BOOL)
_sig(k32.GlobalAlloc, [wt.UINT, ctypes.c_size_t], wt.HGLOBAL)
_sig(k32.GlobalLock, [wt.HGLOBAL], wt.LPVOID)
_sig(k32.GlobalUnlock, [wt.HGLOBAL], wt.BOOL)
_sig(k32.GlobalSize, [wt.HGLOBAL], ctypes.c_size_t)
_sig(k32.GlobalFree, [wt.HGLOBAL], wt.HGLOBAL)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
HWND_MESSAGE = wt.HWND(-3)
# GDI-handle formats cannot be copied as memory. CF_BITMAP / CF_ENHMETAFILE are fine to skip when the
# system can re-synthesize them from a memory format that we do keep (CF_DIB / CF_DIBV5 / CF_METAFILEPICT).
GDI_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}
SYNTH_FROM = {2: {8, 17}}
HISTORY_EXCLUSION = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                     "CanUploadToCloudClipboard")


@dataclass
class ClipboardSnapshot:
    formats: list[tuple[int, bytes]] = field(default_factory=list)
    complete: bool = True
    skipped: list[int] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.formats and self.complete


class Win32Clipboard:
    def __init__(self, open_retries: int = 25, retry_delay_s: float = 0.02):
        self.open_retries = open_retries
        self.retry_delay_s = retry_delay_s
        self._excl = [u32.RegisterClipboardFormatW(n) for n in HISTORY_EXCLUSION]

    @contextmanager
    def _open(self):
        hwnd = u32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None, None)
        try:
            for _ in range(self.open_retries):
                if u32.OpenClipboard(hwnd):
                    break
                time.sleep(self.retry_delay_s)
            else:
                raise InputFailed("clipboard is locked by another application")
            try:
                yield
            finally:
                u32.CloseClipboard()
        finally:
            if hwnd:
                u32.DestroyWindow(hwnd)

    def snapshot(self) -> ClipboardSnapshot:
        snap = ClipboardSnapshot()
        with self._open():
            fmts, f = [], 0
            while True:
                f = u32.EnumClipboardFormats(f)
                if not f:
                    break
                fmts.append(f)
            for f in fmts:
                if f in GDI_FORMATS or 0x0200 <= f <= 0x03FF:
                    if f in SYNTH_FROM and SYNTH_FROM[f] & set(fmts):
                        continue
                    snap.complete = False
                    snap.skipped.append(f)
                    continue
                h = u32.GetClipboardData(f)
                if not h:
                    snap.complete = False
                    snap.skipped.append(f)
                    continue
                size = k32.GlobalSize(h)
                p = k32.GlobalLock(h)
                if not p:
                    snap.complete = False
                    snap.skipped.append(f)
                    continue
                try:
                    snap.formats.append((f, ctypes.string_at(p, size)))
                finally:
                    k32.GlobalUnlock(h)
        return snap

    @staticmethod
    def _put(fmt: int, data: bytes) -> None:
        h = k32.GlobalAlloc(GMEM_MOVEABLE, max(1, len(data)))
        if not h:
            raise InputFailed("GlobalAlloc failed")
        p = k32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        k32.GlobalUnlock(h)
        if not u32.SetClipboardData(fmt, h):
            k32.GlobalFree(h)
            raise InputFailed(f"SetClipboardData({fmt}) failed (error {ctypes.get_last_error()})")

    def _put_exclusion(self, present: set[int]) -> None:
        for f in self._excl:
            if f and f not in present:
                self._put(f, b"\x00\x00\x00\x00")

    def set_text(self, text: str) -> None:
        data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\x00\x00"
        guard.require()
        with self._open():
            u32.EmptyClipboard()
            self._put(CF_UNICODETEXT, data)
            self._put_exclusion({CF_UNICODETEXT})

    def restore(self, snap: ClipboardSnapshot) -> None:
        guard.require(release_only=True)        # giving the user's clipboard back must work after a halt
        with self._open():
            u32.EmptyClipboard()
            for f, data in snap.formats:
                self._put(f, data)
            if snap.formats:
                self._put_exclusion({f for f, _ in snap.formats})

    def get_text(self) -> str | None:
        with self._open():
            h = u32.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return None
            p = k32.GlobalLock(h)
            try:
                return ctypes.wstring_at(p)
            finally:
                k32.GlobalUnlock(h)
