"""Native touches on pywebview's windows: title bar colors, size and position, icon, theme."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from .config import BG, ICON


def system_theme() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
    except OSError:
        return "dark"


def titlebar(window, theme: str):
    """Match the Windows title bar to the theme (Windows 10 20H1+ / 11; ignored elsewhere)."""
    try:
        hwnd = window.native.Handle.ToInt64()
        dark = ctypes.c_int(1 if theme == "dark" else 0)
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 20, ctypes.byref(dark), ctypes.sizeof(dark))
        r, g, b = (int(BG[theme][i:i + 2], 16) for i in (1, 3, 5))
        color = ctypes.c_int(b << 16 | g << 8 | r)
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), 35, ctypes.byref(color), ctypes.sizeof(color))
    except Exception:
        pass


def window_geometry(want_w=1240, want_h=760, margin=24):
    """Size and position (logical pixels, as pywebview takes them) that fit the primary
    screen's work area, i.e. without the taskbar, centered in it."""
    try:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # what pywebview sets; real pixels below
        except OSError:
            pass
        rect = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)   # SPI_GETWORKAREA
        scale = ctypes.windll.shcore.GetScaleFactorForDevice(0) / 100 or 1
        left, top = rect.left / scale, rect.top / scale
        avail_w, avail_h = (rect.right - rect.left) / scale, (rect.bottom - rect.top) / scale
        chrome = 32      # title bar and borders, which pywebview may add on top of the height
        w = int(min(want_w, avail_w - 2 * margin))
        h = int(min(want_h, avail_h - 2 * margin - chrome))
        return w, h, int(left + (avail_w - w) / 2), int(top + (avail_h - h - chrome) / 2)
    except Exception:
        return want_w, want_h, None, None


def free_port() -> int:
    """pywebview's fixed port outside private mode could be taken (another Shotgun, say)."""
    import socket
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


def own_taskbar_entry():
    """Without its own id, the taskbar files the window under Python, with Python's icon."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Shotgun.App")


def set_icon(hwnd: int):
    """Put Shotgun's icon on the window: the title bar, the taskbar and Alt+Tab."""
    if sys.platform != "win32" or not hwnd:
        return
    user32 = ctypes.WinDLL("user32")
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.HANDLE]
    for which, metric in ((0, 49), (1, 11)):        # ICON_SMALL/SM_CXSMICON, ICON_BIG/SM_CXICON
        size = user32.GetSystemMetrics(metric)
        icon = user32.LoadImageW(None, str(ICON), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
        if icon:
            user32.SendMessageW(hwnd, 0x80, which, icon)               # WM_SETICON
