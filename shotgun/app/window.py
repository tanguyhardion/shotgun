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


class _PLACEMENT(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


def get_placement(hwnd: int) -> dict | None:
    """Where the window is, to save at close: its restored rectangle (real pixels, workspace
    coordinates) and whether it's maximized, also when it was minimized from maximized."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        p = _PLACEMENT()
        p.length = ctypes.sizeof(p)
        if not ctypes.windll.user32.GetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(p)):
            return None
        r = p.rcNormalPosition
        maximized = p.showCmd == 3 or (p.showCmd == 2 and bool(p.flags & 2))   # SW_SHOWMAXIMIZED; WPF_RESTORETOMAXIMIZED
        return {"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top, "max": maximized}
    except Exception:
        return None


def valid_placement(saved) -> dict | None:
    """The saved placement, if it's well formed and its title bar is still on a screen (a monitor
    may have been unplugged since)."""
    if sys.platform != "win32" or not isinstance(saved, dict):
        return None
    try:
        x, y, w, h = (int(saved[k]) for k in ("x", "y", "w", "h"))
        if w < 200 or h < 150:
            return None
        bar = wintypes.RECT(x + 40, y, x + w - 40, y + 32)
        if not ctypes.windll.user32.MonitorFromRect(ctypes.byref(bar), 0):   # MONITOR_DEFAULTTONULL
            return None
        return {"x": x, "y": y, "w": w, "h": h, "max": bool(saved.get("max"))}
    except Exception:
        return None


def set_placement(hwnd: int, saved: dict):
    """Put a window that isn't shown yet back where get_placement found it. Maximizing is left to
    WinForms (pywebview's `maximized`), so it knows the window's state."""
    try:
        p = _PLACEMENT()
        p.length = ctypes.sizeof(p)
        p.showCmd = 0       # SW_HIDE: set the rectangle, show nothing yet
        p.rcNormalPosition = wintypes.RECT(saved["x"], saved["y"], saved["x"] + saved["w"], saved["y"] + saved["h"])
        ctypes.windll.user32.SetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(p))
    except Exception:
        pass


def track_placement(window, saved: dict | None, store):
    """Restore a pywebview window to `saved` (from valid_placement; create it with
    maximized=saved["max"] and an x and y, so WinForms doesn't center it) before it's shown, and
    call store(placement) as it closes."""
    def before_show():
        if saved:
            try:
                form = window.native
                state = form.WindowState
                set_placement(form.Handle.ToInt64(), saved)
                form.WindowState = state    # the resize just made WinForms think it's Normal again
            except Exception:
                pass

    def closing():
        try:
            p = get_placement(window.native.Handle.ToInt64())
        except Exception:
            p = None
        if p:
            store(p)
    window.events.before_show += before_show
    window.events.closing += closing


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
