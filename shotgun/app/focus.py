"""Window focus (Win32 through ctypes) and the chat's message box (UI Automation through pythonnet):
taking the keyboard when a block needs review, and giving it back to the chat with the results."""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class Focus:
    """Which window has the keyboard, and handing it to another one. Windows only lets the
    foreground app give focus away, so `activate` briefly attaches to its input queue first."""
    SW_RESTORE = 9

    def __init__(self):
        u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        for f in ("SetForegroundWindow", "BringWindowToTop", "IsIconic", "IsWindow", "IsWindowVisible"):
            getattr(u, f).argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInput)]
        k.GetTickCount.restype = wintypes.DWORD
        self.u, self.k = u, k

    def current(self) -> int:
        return self.u.GetForegroundWindow() or 0

    def title(self, hwnd) -> str:
        """The window's title: in a browser, the open tab's (and the browser's name)."""
        try:
            n = self.u.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            self.u.GetWindowTextW(hwnd, buf, n + 1)
            return buf.value
        except Exception:
            return ""

    def idle(self) -> float:
        """Seconds since the user last touched the keyboard or the mouse (anywhere in Windows)."""
        info = _LastInput(ctypes.sizeof(_LastInput), 0)
        if not self.u.GetLastInputInfo(ctypes.byref(info)):
            return 99.0
        return ((self.k.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000

    def wait_idle(self, quiet: float = 0.6, limit: float = 8.0) -> bool:
        """Waits until the user has been still for `quiet` seconds, so taking the keyboard or typing for
        them can't mix with what they're typing. False if they were still busy after `limit` seconds."""
        end = time.monotonic() + limit
        while self.idle() < quiet:
            if time.monotonic() >= end:
                return False
            time.sleep(0.1)
        return True

    def alive(self, hwnd) -> bool:
        return bool(hwnd) and bool(self.u.IsWindow(hwnd)) and bool(self.u.IsWindowVisible(hwnd))

    def activate(self, hwnd) -> bool:
        """Give `hwnd` the keyboard. True if it has it afterwards."""
        if not self.alive(hwnd):
            return False
        if self.u.IsIconic(hwnd):
            self.u.ShowWindow(hwnd, self.SW_RESTORE)
        fg = self.current()
        if fg == hwnd:
            return True
        me = self.k.GetCurrentThreadId()
        other = self.u.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = bool(other) and other != me and bool(self.u.AttachThreadInput(me, other, True))
        try:
            self.u.BringWindowToTop(hwnd)
            self.u.SetForegroundWindow(hwnd)
        finally:
            if attached:
                self.u.AttachThreadInput(me, other, False)
        return self.current() == hwnd

    def _held(self) -> bool:
        return any(self.u.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def keys(self, *combos, pause: float = 0.25):
        """Type key combos into the focused window, e.g. keys((CTRL, V), (ENTER,)). Waits (up to 2s)
        until the user lets go of Shift/Ctrl/Alt/Win, so a held Ctrl from Ctrl+Enter can't mix in.
        `pause`: seconds after each combo, for the page to take it (a big paste takes longer)."""
        for _ in range(40):
            if not self._held():
                break
            time.sleep(0.05)
        for combo in combos:
            for vk in combo:
                self.u.keybd_event(vk, 0, 0, 0)
            for vk in reversed(combo):
                self.u.keybd_event(vk, 0, 2, 0)    # KEYEVENTF_KEYUP
            time.sleep(pause)                      # let the page take the paste before Enter


class Composer:
    """The chat's message box, found through UI Automation. Clicking a copy button in a web chat moves
    the keyboard from the message box to that button, so a paste would land nowhere (and Enter would
    press the button again). `focus` puts the keyboard back in the box first.

    Uses .NET's System.Windows.Automation through pythonnet, which pywebview already loads on Windows.
    Anything missing or failing makes `focus` answer None (don't know), never an exception."""

    def __init__(self):
        self._lock = threading.Lock()
        self._uia = None            # the .NET names, once loaded; False if they can't be
        self._found: dict[int, object] = {}     # hwnd -> its message box, as last found

    def _load(self):
        if self._uia is None:
            try:
                import clr
                # full names: pythonnet 3.2 doesn't find these .NET Framework assemblies by short name
                for name in ("UIAutomationClient", "UIAutomationTypes"):
                    clr.AddReference(name + ", Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
                import System
                from System.Windows import Automation as A
                self._uia = (A, System)
            except Exception:
                self._uia = False
        return self._uia

    @staticmethod
    def _editable(A, el) -> bool:
        """A text box the user can type in (a textarea or contenteditable in a page)."""
        try:
            cur = el.Current
            if not (cur.IsEnabled and cur.IsKeyboardFocusable) or cur.IsOffscreen:
                return False
            if el.GetCurrentPropertyValue(A.AutomationElement.IsValuePatternAvailableProperty):
                return not el.GetCurrentPropertyValue(A.ValuePattern.IsReadOnlyProperty)
            return cur.ControlType.Id == A.ControlType.Edit.Id
        except Exception:
            return False

    def _find(self, A, System, hwnd):
        """The lowest text box on screen in the window: in a chat page, the message box (the
        browser's address bar and any search field sit above it)."""
        root = A.AutomationElement.FromHandle(System.IntPtr(hwnd))
        cond = A.OrCondition(A.PropertyCondition(A.AutomationElement.ControlTypeProperty, A.ControlType.Edit),
                             A.PropertyCondition(A.AutomationElement.IsValuePatternAvailableProperty, True))
        best, bottom = None, None
        for el in root.FindAll(A.TreeScope.Descendants, cond):
            if not self._editable(A, el):
                continue
            r = el.Current.BoundingRectangle
            if r.IsEmpty or r.Width < 40:
                continue
            if bottom is None or r.Bottom > bottom:
                best, bottom = el, r.Bottom
        return best

    def prefetch(self, hwnd):
        """Look for the box ahead of time (while the user reviews the block), so `focus` is quick."""
        if hwnd:
            threading.Thread(target=self._lookup, args=(hwnd,), daemon=True).start()

    def _lookup(self, hwnd, fresh=False):
        uia = self._load()
        if not uia:
            return None
        A, System = uia
        with self._lock:
            el = None if fresh else self._found.get(hwnd)
            if el is not None and not self._editable(A, el):
                el = None                          # gone or hidden (the page changed)
            if el is None:
                try:
                    el = self._find(A, System, hwnd)
                except Exception:
                    el = None
                self._found[hwnd] = el
            return el

    def in_box(self) -> bool | None:
        uia = self._load()
        if not uia:
            return None
        A, _ = uia
        try:
            return self._editable(A, A.AutomationElement.FocusedElement)
        except Exception:
            return None

    def focus(self, hwnd) -> bool | None:
        """Put the keyboard in the message box of `hwnd` (already in the foreground). True if it's in
        a text box afterwards, False if not, None if UI Automation isn't available."""
        now = self.in_box()
        if now is None or now:
            return now
        for fresh in ((False, True) if self._found.get(hwnd) is not None else (True,)):
            el = self._lookup(hwnd, fresh)
            if el is None:
                continue
            try:
                el.SetFocus()
                time.sleep(0.05)
            except Exception:
                continue
            if self.in_box():
                return True
        return False
