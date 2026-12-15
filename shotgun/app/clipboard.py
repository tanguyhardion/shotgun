"""The Windows clipboard through ctypes: text, and pictures for ATTACH. No GUI toolkit involved."""
from __future__ import annotations

import ctypes
import hashlib
import threading
import time
from ctypes import wintypes
from pathlib import Path

from .config import PICTURE_MAX


def digest(s: str) -> str:
    """Identifies a text on the clipboard or a block, without keeping it."""
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()


class Clipboard:
    """Unicode text on the Windows clipboard, with no GUI toolkit involved."""
    CF_UNICODETEXT = 13
    CF_DIB = 8
    GMEM_MOVEABLE = 0x0002

    def __init__(self):
        u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = wintypes.HANDLE
        u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        u.SetClipboardData.restype = wintypes.HANDLE
        u.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
        u.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        u.RegisterClipboardFormatW.restype = wintypes.UINT
        u.GetClipboardSequenceNumber.restype = wintypes.DWORD
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        k.GlobalFree.argtypes = [wintypes.HGLOBAL]
        self.u, self.k = u, k
        self.lock = threading.Lock()

    def seq(self) -> int:
        return self.u.GetClipboardSequenceNumber()

    def _open(self) -> bool:
        for _ in range(10):             # another app may hold it for a moment
            if self.u.OpenClipboard(None):
                return True
            time.sleep(0.03)
        return False

    def get(self) -> str | None:
        with self.lock:
            if not self.u.IsClipboardFormatAvailable(self.CF_UNICODETEXT) or not self._open():
                return None
            try:
                h = self.u.GetClipboardData(self.CF_UNICODETEXT)
                if not h:
                    return None
                p = self.k.GlobalLock(h)
                if not p:
                    return None
                try:
                    return ctypes.wstring_at(p).replace("\r\n", "\n")
                finally:
                    self.k.GlobalUnlock(h)
            finally:
                self.u.CloseClipboard()

    def set(self, text: str) -> bool:
        data = text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-16-le") + b"\0\0"
        return self._put({self.CF_UNICODETEXT: data})

    def set_picture(self, png: bytes | None, dib: bytes | None) -> bool:
        """An image: as PNG (the "PNG" format browsers paste from) and/or a DIB (everything else)."""
        formats = {}
        if png:
            formats[self.u.RegisterClipboardFormatW("PNG")] = png
        if dib:
            formats[self.CF_DIB] = dib
        return bool(formats) and self._put(formats)

    def _put(self, formats: dict) -> bool:
        with self.lock:
            handles = []
            for fmt, data in formats.items():
                h = self.k.GlobalAlloc(self.GMEM_MOVEABLE, len(data))
                if not h:
                    break
                p = self.k.GlobalLock(h)
                ctypes.memmove(p, data, len(data))
                self.k.GlobalUnlock(h)
                handles.append((fmt, h))
            if len(handles) < len(formats) or not self._open():
                for _, h in handles:
                    self.k.GlobalFree(h)
                return False
            try:
                self.u.EmptyClipboard()
                ok = True
                for fmt, h in handles:
                    if not self.u.SetClipboardData(fmt, h):     # else the clipboard owns the memory now
                        self.k.GlobalFree(h)
                        ok = False
                return ok
            finally:
                self.u.CloseClipboard()


def picture_data(path: Path) -> tuple[bytes | None, bytes | None] | None:
    """An image file as (PNG bytes, DIB bytes) for the clipboard. With Pillow, any image; without it,
    PNG and BMP files only. None if it can't be put there."""
    try:
        if path.stat().st_size > PICTURE_MAX:
            return None
        ext = path.suffix.lower()
        import importlib.util
        if importlib.util.find_spec("PIL"):
            import io
            from PIL import Image
            with Image.open(path) as im:
                im.load()
                png, bmp = io.BytesIO(), io.BytesIO()
                (im if im.mode in ("RGB", "RGBA", "L", "LA", "P") else im.convert("RGBA")).save(png, "PNG")
                im.convert("RGB").save(bmp, "BMP")
            return png.getvalue(), bmp.getvalue()[14:]      # a DIB is a .bmp without its file header
        data = path.read_bytes()
        if ext == ".png":
            return data, None
        if ext == ".bmp" and data[:2] == b"BM":
            return None, data[14:]
    except Exception:
        pass
    return None
