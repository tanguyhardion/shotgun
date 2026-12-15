"""Shotgun: run a web AI's action blocks on your local files, Claude Code style.

Flow: save Shotgun's instructions in a web AI agent once; per chat, copy the session
message into a new chat with the agent -> copy the AI's @@ACTIONS block ->
Shotgun shows it, you approve, it runs -> results land on your clipboard -> paste
them back into the chat. Run with:  python shotgun_app.py

The window is HTML/CSS/JS (ui/) shown by pywebview. This file is the bridge: the
`Api` methods are callable from JavaScript, and Python pushes events to the page
through `Bridge.emit`. Without pywebview, the Tkinter window (shotgun_app_tk.py) runs.
"""
from __future__ import annotations

import atexit
import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from ctypes import wintypes
from pathlib import Path

import shotgun_core as core

HERE = Path(__file__).resolve().parent
UI = HERE / "ui" / "index.html"
ICON = HERE / "ui" / "shotgun.ico"
CHAT_JS = HERE / "chat_watch.js"     # runs in the chat window's page
WEBVIEW_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Shotgun" / "WebView"   # the chat's login
TEMPLATE = HERE / "prompt_template.md"
CONFIG = Path.home() / ".shotgun_app.json"
OLD_CONFIG = Path.home() / ".sidecar_app.json"      # read until the first save
MODES = ["Ask every turn", "Auto-run read-only turns", "Auto-run everything"]   # stored in the config
BACK = ["copy", "paste", "send"]    # what happens to results in the chat: nothing, Ctrl+V, Ctrl+V then Enter
CHANGE_KINDS = {"WRITE", "EDIT", "ATTACH", "STOP", "MOVE", "COPY", "MKDIR"}  # everything else that isn't read-only runs code or deletes
BG = {"dark": "#08090A", "light": "#FBFBFC"}    # window background before the page paints
PICTURE_MAX = 15_000_000    # bytes: bigger pictures are left for the user to upload
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def _hash(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()


def system_theme() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
    except OSError:
        return "dark"


# --------------------------------------------------------------------------- Win32 clipboard (ctypes)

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


# --------------------------------------------------------------------------- Win32 window focus (ctypes)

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
        self.u, self.k = u, k

    def current(self) -> int:
        return self.u.GetForegroundWindow() or 0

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

    def keys(self, *combos):
        """Type key combos into the focused window, e.g. keys((CTRL, V), (ENTER,)). Waits (up to 2s)
        until the user lets go of Shift/Ctrl/Alt/Win, so a held Ctrl from Ctrl+Enter can't mix in."""
        for _ in range(40):
            if not self._held():
                break
            time.sleep(0.05)
        for combo in combos:
            for vk in combo:
                self.u.keybd_event(vk, 0, 0, 0)
            for vk in reversed(combo):
                self.u.keybd_event(vk, 0, 2, 0)    # KEYEVENTF_KEYUP
            time.sleep(0.25)                       # let the page take the paste before Enter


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
                clr.AddReference("UIAutomationClient")
                clr.AddReference("UIAutomationTypes")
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


# --------------------------------------------------------------------------- previews for the page

def _group(kind: str) -> str:
    return "read" if kind in core.READ_ONLY else "change" if kind in CHANGE_KINDS else "risky"


def describe(ws: core.Workspace, a: core.Action) -> dict:
    """One action as the page shows it: list row plus the full preview."""
    text = core.preview(ws, a) or ""
    head, _, body = text.partition("\n\n")
    fails = body.startswith("WILL FAIL:")
    if fails:
        mode = "fail"
    elif a.kind == "TODO":
        mode = "todo"
    elif a.kind in ("ASK", "PLAN"):
        mode = a.kind.lower()
    elif a.kind in ("PS", "PY"):
        mode = "code"
    elif head.startswith(("OVERWRITE", "EDIT")) and body.startswith("---"):
        mode = "diff"
    elif head.startswith("CREATE"):
        mode = "create"
    else:
        mode = "info"
    lines = body.split("\n")
    stats = ""
    if mode == "diff":
        add = sum(1 for l in lines if l.startswith("+") and not l.startswith("+++"))
        dele = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
        stats = f"+{add} −{dele}"
    elif mode == "create":
        stats = f"+{len(body.rstrip(chr(10)).split(chr(10))) if body.strip() else 0}"
    elif mode == "code":
        stats = f"{len(a.body.strip().splitlines())} lines"
        if core._truthy(a.attrs.get("background", "false")):
            stats += ", background"
    elif mode == "todo":
        stats = a.label()[len("TODO"):].strip()
    elif mode == "ask":
        stats = "several answers" if core._truthy(a.attrs.get("multi", "false")) else ""
    elif mode == "plan":
        stats = f"{len(a.body.strip().splitlines())} lines"
    label = a.label()
    target = a.attrs.get("goal") or "task list" if a.kind == "TODO" else label[len(a.kind):].strip()
    d = {"kind": a.kind, "group": _group(a.kind), "target": target,
         "label": label, "head": head, "body": body, "mode": mode, "stats": stats, "fails": fails,
         "lang": "powershell" if a.kind == "PS" else "python" if a.kind == "PY" else ""}
    if a.kind == "ASK":
        d.update(question=a.attrs["question"], options=a.options,
                 multi=core._truthy(a.attrs.get("multi", "false")))
    return d


# --------------------------------------------------------------------------- the bridge

class ChatBridge:
    """All the chat window's page can call (window.pywebview.api.* there): offer a block. It goes
    through the same review as a copied one; the page can't run anything itself."""

    def __init__(self, api: "Api"):
        self._api = api

    def offer(self, text: str):
        self._api._from_chat(text)


class Api:
    """Methods JavaScript calls (window.pywebview.api.*). Public attributes are exposed too, so
    everything that isn't a method for the page is private."""

    def __init__(self):
        self._cfg = self._load_cfg()
        self._settings = core.Settings()
        self._ws: core.Workspace | None = None
        self._pending: list[core.Action] | None = None
        self._busy = False
        self._lock = threading.RLock()
        self._window = None
        self._clip = Clipboard()
        self._focus = Focus()
        self._hwnd = 0              # Shotgun's own window, set once it's shown
        self._return_to = 0         # the window a block was copied from (the AI chat), to go back to
        self._composer = Composer()  # that chat's message box, to paste into
        self._block = (None, 0.0)   # the last block loaded, and when its answer went back
        self._webview = None        # the pywebview module, set by main()
        self._chat = None           # the chat window (open_chat), while it's open
        self._chat_hwnd = 0
        self._via_chat = False      # the pending block came from the chat window: answer there
        self._exiting = False
        self._out = ""              # the last text put on the clipboard
        self._last_clip = None
        self._procs = ""            # the background processes as last sent to the page
        self._pictures: list[Path] = []     # images the turn's ATTACH actions send to the chat
        self._ready = threading.Event()
        ws = self._cfg.get("workspace")
        if ws and Path(ws).is_dir():
            try:
                self._ws = core.Workspace(ws)
            except OSError:
                pass

    # ---- plumbing
    def _emit(self, event: str, data=None):
        if self._window is not None and self._ready.is_set():
            payload = json.dumps({"event": event, "data": data})
            try:
                self._window.evaluate_js(f"window.shotgun && window.shotgun.receive({payload})")
            except Exception:
                pass

    def _status(self, msg: str, kind: str = "idle"):
        self._emit("status", {"msg": msg, "kind": kind})

    def _load_cfg(self) -> dict:
        try:
            return json.loads((CONFIG if CONFIG.exists() else OLD_CONFIG).read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_cfg(self):
        self._cfg["workspace"] = str(self._ws.root) if self._ws else None
        try:
            CONFIG.write_text(json.dumps(self._cfg, indent=2), "utf-8")
        except OSError:
            pass

    def _theme(self) -> str:
        t = self._cfg.get("theme", "system")
        return t if t in ("dark", "light") else system_theme()

    def _ws_info(self):
        if not self._ws:
            return None
        root = self._ws.root
        return {"path": str(root), "name": root.name or str(root), "parent": str(root.parent)}

    def _copy(self, text: str, title: str, kind: str = "note", ok: bool = True, turn=None, pictures=None):
        """Put Shotgun output on the clipboard and show it in the results view."""
        self._clip.set(text)
        self._last_clip = _hash(text)
        self._out = text
        if kind != "turn":
            self._pictures = []
        self._emit("output", {"title": title, "kind": kind, "ok": ok, "turn": turn, "text": text,
                              "time": time.strftime("%H:%M"), "pictures": pictures or []})

    @staticmethod
    def _beep():
        try:
            import winsound
            winsound.MessageBeep()
        except Exception:
            pass

    def _attention(self):
        """Something needs the user here: take the keyboard (so Ctrl+Enter works at once)."""
        w = self._window
        if not w:
            return
        if not (self._hwnd and self._focus.activate(self._hwnd)):
            try:    # Windows refused the focus: at least show the window above the others
                w.restore()
                w.on_top = True
                threading.Timer(0.4, lambda: setattr(w, "on_top", False)).start()
            except Exception:
                pass
        self._beep()

    def _hand_back(self):
        """Shotgun's answer is on the clipboard: go back to the chat the block came from, ready
        for Ctrl+V. Without one (block pasted into Shotgun), come forward instead."""
        if self._via_chat:
            self._via_chat = False
            if self._chat_reply():
                return
        target, self._return_to = self._return_to, 0
        if not (target and self._focus.activate(target)):
            self._attention()
            return
        back = self._cfg.get("back", BACK[0])
        self._block = (self._block[0], time.monotonic())
        time.sleep(0.15)                           # the chat window settles after taking focus
        # Copying the block moved the keyboard to the chat's copy button: put it back in the message
        # box, so Ctrl+V works (and Enter can't press that button again).
        if self._focus.current() == target and self._composer.focus(target) is False:
            if back != BACK[0]:
                self._status("Results are on the clipboard. Click the chat's message box and press Ctrl+V.", "idle")
        elif back != BACK[0] and self._focus.current() == target:   # never type into a window the user switched to
            ctrl_v, enter = (0x11, 0x56), (0x0D,)
            if self._paste_pictures():
                self._focus.keys(ctrl_v)
                if back == "send":
                    time.sleep(2.5)                # the pictures upload before Send works
                    if self._focus.current() == target:
                        self._focus.keys(enter)
            else:
                self._focus.keys(ctrl_v, enter) if back == "send" else self._focus.keys(ctrl_v)
        self._beep()

    def _need_ws(self) -> bool:
        if not self._ws:
            self._status("Choose a workspace folder first.", "error")
            self._emit("need_workspace")
            return False
        return True

    # ---- page lifecycle
    def init(self):
        self._ready.set()
        mode = self._cfg.get("mode", MODES[0])
        back = self._cfg.get("back", BACK[0])
        return {"workspace": self._ws_info(), "mode": MODES.index(mode) if mode in MODES else 0,
                "back": BACK.index(back) if back in BACK else 0,
                "watch": self._cfg.get("watch", True), "theme": self._theme(),
                "themePref": self._cfg.get("theme", "system"), "todo": self._todo(), "procs": self._proc_list(),
                "chat": self._chat_info()}

    def _todo(self):
        return core.load_todo(self._ws) if self._ws else {"goal": "", "items": []}

    def _proc_list(self):
        return core.BACKGROUND.summary(self._ws) if self._ws else []

    def _send_procs(self, force=False):
        """The background processes, to the page, when they changed (one started, ended or was stopped)."""
        procs = self._proc_list()
        key = json.dumps([(p["id"], p["running"]) for p in procs])
        if force or key != self._procs:
            self._procs = key
            self._emit("procs", procs)

    def stop_process(self, pid: str):
        """The user stops a background process from the sidebar. The AI sees it in its next @@OUTPUT."""
        if self._ws and core.BACKGROUND.stop(self._ws, pid, "the user"):
            self._status(f"Stopped {pid}. The AI sees it the next time it checks its output.", "ok")
        self._send_procs(force=True)

    # ---- settings
    def set_mode(self, i: int):
        self._cfg["mode"] = MODES[max(0, min(int(i), 2))]
        self._save_cfg()

    def set_back(self, i: int):
        self._cfg["back"] = BACK[max(0, min(int(i), 2))]
        self._save_cfg()

    def set_watch(self, on: bool):
        self._cfg["watch"] = bool(on)
        self._save_cfg()
        if on:   # don't pick up whatever was copied while not watching
            self._last_clip = _hash(self._clip.get() or "")

    def set_theme(self, theme: str):
        self._cfg["theme"] = theme
        self._save_cfg()
        titlebar(self._window, self._theme())
        if self._chat is not None:
            titlebar(self._chat, self._theme())
        return self._theme()

    # ---- workspace
    def choose_workspace(self):
        import webview
        start = str(self._ws.root) if self._ws else str(Path.home())
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        if not res:
            return None
        try:
            self._ws = core.Workspace(res[0])
        except OSError as e:
            self._status(f"Can't use that folder: {e}", "error")
            return None
        self._save_cfg()
        self._emit("todo", self._todo())
        self._send_procs(force=True)
        self._status("Workspace set. Next: copy the session and paste it into a new chat with your agent.", "ready")
        return self._ws_info()

    def open_workspace(self):
        if self._ws:
            os.startfile(self._ws.root)

    # ---- clipboard / blocks
    def read_clipboard(self):
        self._check_clipboard(force=True)

    def _check_clipboard(self, force=False):
        if self._busy:
            return
        text = self._clip.get()
        if text is None:
            if force:
                self._status("The clipboard has no text.", "idle")
            return
        h = _hash(text)
        if h == self._last_clip and not force:
            return
        self._last_clip = h
        if not core.looks_like_block(text):     # ordinary text: leave it alone, never touch the clipboard
            if force:
                self._status("No @@ACTIONS block on the clipboard.", "idle")
            return
        if self._repeat(text) and not force:
            return
        fg = self._focus.current()               # where it was copied: the AI chat, unless it's us
        if fg and fg == self._chat_hwnd and self._chat is not None:
            self._from_chat(text, check=False)   # copied in Shotgun's chat window: answer there
            return
        self._via_chat = False
        self._return_to = fg if fg and fg != self._hwnd else 0
        if self._return_to:
            self._composer.prefetch(self._return_to)
        self._load_block(text)

    def load_text(self, text: str):
        if text and text.strip():
            self._return_to = 0
            self._via_chat = False
            self._load_block(text)

    def _repeat(self, text: str) -> bool:
        """The block that's pending or running, or whose answer just went back, once more: the chat
        window offered it and it was also copied, or the chat's copy button was pressed again."""
        block, handed = self._block
        return (_hash(text.strip()) == block
                and (self._pending is not None or self._busy or time.monotonic() - handed < 30))

    # ---- the chat window
    def _chat_info(self):
        return {"url": self._cfg.get("chat_url", ""), "open": self._chat is not None}

    def open_chat(self, url: str = ""):
        """Open the chat site in Shotgun's own window (or bring it forward). Without an address
        saved or given, answers {"need_url": True}."""
        url = (url or "").strip()
        if url:
            if not re.match(r"https?://", url, re.I):
                url = "https://" + url
            if not re.match(r"https?://[^/\s]+", url, re.I):
                return {"error": "That isn't a web address.", **self._chat_info()}
            changed = url != self._cfg.get("chat_url")
            self._cfg["chat_url"] = url
            self._save_cfg()
            if self._chat is not None and changed:
                self._chat.load_url(url)
        url = self._cfg.get("chat_url")
        if not url:
            return {"need_url": True, **self._chat_info()}
        if self._chat is not None:
            self._show_chat()
            return self._chat_info()
        if self._webview is None:
            return {"error": "The chat window needs pywebview.", **self._chat_info()}
        w, h, x, y = window_geometry(1000, 900)
        win = self._webview.create_window("Shotgun chat", url, js_api=ChatBridge(self), width=w, height=h,
                                          background_color=BG[self._theme()], text_select=True)
        self._chat = win

        def shown():
            titlebar(win, self._theme())
            try:
                self._chat_hwnd = win.native.Handle.ToInt64()
            except Exception:
                pass
            else:
                set_icon(self._chat_hwnd)

        def loaded():
            try:
                win.run_js(CHAT_JS.read_text("utf-8"))
            except Exception:
                pass

        def closed():
            self._chat, self._chat_hwnd, self._via_chat = None, 0, False
            if not self._exiting:
                self._cfg["chat_open"] = False
                self._save_cfg()
                self._emit("chat", self._chat_info())

        win.events.shown += shown
        win.events.loaded += loaded
        win.events.closed += closed
        self._cfg["chat_open"] = True
        self._save_cfg()
        self._emit("chat", self._chat_info())
        return self._chat_info()

    def _show_chat(self) -> bool:
        if not (self._chat_hwnd and self._focus.activate(self._chat_hwnd)):
            try:
                self._chat.restore()
                self._chat.show()
            except Exception:
                return False
        return True

    def _from_chat(self, text: str, check: bool = True):
        """A block from the chat window. `check`: only from the chat site's own pages (not from a sign-in
        page or anything else the window was sent to)."""
        win = self._chat
        if win is None or not text or not text.strip():
            return
        if check:
            try:
                here = urllib.parse.urlsplit(win.get_current_url() or "").hostname
            except Exception:
                here = None
            if here != urllib.parse.urlsplit(self._cfg.get("chat_url", "")).hostname:
                return
        if self._busy or self._repeat(text):
            return
        self._last_clip = _hash(text)
        self._return_to = 0
        self._via_chat = True
        self._load_block(text)

    def _chat_reply(self) -> bool:
        """Shotgun's answer, into the chat window's message box (pasted, or pasted and sent, as the
        Results setting says). False if the window is gone, so the answer goes the usual way."""
        win, back = self._chat, self._cfg.get("back", BACK[0])
        if win is None:
            return False
        self._block = (self._block[0], time.monotonic())
        self._show_chat()
        missed = 0
        for p in (self._pictures if back != BACK[0] else []):    # pictures first, as their own pastes
            try:
                b64 = base64.b64encode(p.read_bytes()).decode()
                res = win.run_js(f"window.__shotgun ? window.__shotgun.picture({json.dumps(b64)}, "
                                 f"{json.dumps(p.name)}, {json.dumps(MIME[p.suffix.lower()])}) : 'nobox'")
            except Exception:
                res = "nobox"
            missed += res not in ("pasted", "input")
        js = f"window.__shotgun ? window.__shotgun.reply({json.dumps(self._out)}, {json.dumps(back)}) : 'nobox'"
        try:
            res = win.run_js(js)
        except Exception:
            res = "nobox"
        if res == "nobox" and back != BACK[0]:
            self._status("Results are on the clipboard. Click the chat's message box and press Ctrl+V.", "idle")
        elif missed:
            self._status("The chat didn't take the picture: use Copy picture in the results and paste it there.",
                         "error")
        self._beep()
        return True

    def _load_block(self, text: str):
        if not self._need_ws():
            return
        try:
            actions = core.parse(text)
        except core.ParseError as e:
            self._copy(core.parse_error_message(e), "The block was malformed", "error", ok=False)
            self._status("The block was malformed: a message for the AI is on the clipboard. Paste it into the chat.",
                         "error")
            self._hand_back()
            return
        if actions is None:
            self._status("No actions found in that text.", "idle")
            return
        with self._lock:
            self._pending = actions
        self._block = (_hash(text.strip()), 0.0)
        items = [describe(self._ws, a) for a in actions]
        self._emit("pending", {"actions": items, "turn": self._peek_turn()})
        mode = self._cfg.get("mode", MODES[0])
        read_only = all(a.kind in core.READ_ONLY for a in actions)
        if core.needs_user(actions):            # questions and plans always wait for the user
            if any(a.kind == "PLAN" for a in actions):
                self._status("The AI proposes a plan. Approve it with Ctrl+Enter, or ask for changes.", "ready")
            else:
                self._status("The AI asks you something. Answer, then send with Ctrl+Enter.", "ready")
            self._attention()
        elif mode == MODES[2] or (mode == MODES[1] and read_only):
            self.run()
        else:
            n = len(actions)
            self._status(f"{n} action{'s' if n != 1 else ''} to review. Run with Ctrl+Enter, or reject.", "ready")
            self._attention()

    def _peek_turn(self):
        try:
            return json.loads((self._ws.meta / "state.json").read_text("utf-8")).get("turn", 0) + 1
        except FileNotFoundError:
            return 1
        except (OSError, ValueError, AttributeError):
            return None

    # ---- turns
    def run(self, answers: dict | None = None):
        """answers: {action index: text}, the user's answers to ASK and notes on a PLAN."""
        answers = {int(k): str(v) for k, v in (answers or {}).items()}
        with self._lock:
            if not self._pending or self._busy or not self._need_ws():
                return False
            missing = [i + 1 for i, a in enumerate(self._pending)
                       if a.kind == "ASK" and not answers.get(i, "").strip()]
            if missing:
                self._status(f"Answer question {', '.join(map(str, missing))} first.", "error")
                return False
            actions, self._pending = self._pending, None
            for i, a in enumerate(actions):
                if a.kind in core.INTERACTIVE:
                    a.answer = answers.get(i)
            self._busy = True
        turn = self._ws.next_turn()
        self._emit("running", {"turn": turn})
        self._status("Running…", "busy")
        self._pictures = []
        runner = core.Runner(self._ws, self._settings, attach_cb=self._attach)

        def progress(msg):
            m = re.match(r"Running (\d+)/(\d+)", msg)
            self._emit("progress", {"i": int(m.group(1)) - 1 if m else None, "msg": msg})
            self._status(msg, "busy")

        def work():
            try:
                text, _rec, ok = runner.run_turn(actions, turn, progress=progress)
            except Exception as e:      # last-resort guard so the UI never stays busy
                text, ok = core.MARKER + f" RESULTS (Shotgun crashed: {type(e).__name__}: {e})", False
            with self._lock:
                self._busy = False
            self._emit("todo", self._todo())
            self._send_procs()
            self._copy(text, f"Turn {turn}", "turn", ok=ok, turn=turn,
                       pictures=[{"name": p.name, "path": str(p)} for p in self._pictures])
            pics = " Add the picture too (Copy picture)." if self._pictures else ""
            self._status(("Done" if ok else "Done, with a failure") +
                         ": results are on the clipboard. Paste them into the AI chat." + pics, "ok" if ok else "error")
            self._hand_back()
        threading.Thread(target=work, daemon=True).start()
        return True

    def _attach(self, path: Path) -> str:
        """ATTACH: an image goes into the chat with the results (pasted before them); any other file,
        or a picture Shotgun can't paste, is shown in Explorer for the user to upload."""
        rel = self._ws.rel(path)
        ext = path.suffix.lower()
        chat = self._chat is not None and self._via_chat
        if ext in MIME and path.stat().st_size <= PICTURE_MAX and (chat or picture_data(path)):
            self._pictures.append(path)
            return (f"the picture {rel} goes into the chat with these results; if you don't see it, the user "
                    "couldn't paste it (they can upload it themselves)")
        subprocess.Popen(["explorer", "/select,", str(path)])
        return f"showed {rel} to the user in Explorer, to upload to the chat; wait for the upload"

    def copy_picture(self, path: str) -> bool:
        """The Results view's Copy picture button: an attached image onto the clipboard."""
        p = Path(path)
        if not self._ws or self._ws.root not in p.parents:
            return False
        data = picture_data(p)
        if data and self._clip.set_picture(*data):
            self._status(f"Picture copied: paste it into the chat with Ctrl+V.", "ok")
            return True
        self._status("Couldn't put that picture on the clipboard: upload it from Explorer.", "error")
        subprocess.Popen(["explorer", "/select,", str(p)])
        return False

    def _paste_pictures(self) -> bool:
        """Paste the turn's pictures into the focused message box, then put the results back on the
        clipboard. True if any went in."""
        n = 0
        for p in self._pictures:
            data = picture_data(p)
            if data and self._clip.set_picture(*data):
                self._focus.keys((0x11, 0x56))
                time.sleep(0.8)                    # the page reads the clipboard before it changes again
                n += 1
        if self._pictures:
            self._clip.set(self._out)
            self._last_clip = _hash(self._out)
        return n > 0

    def reject(self, feedback: str):
        with self._lock:
            if not self._pending or self._busy:
                return
            plan = any(a.kind == "PLAN" for a in self._pending)
            self._pending = None
        self._copy(core.rejection_message(feedback or "", plan), "Plan sent back" if plan else "Rejected", "reject")
        self._status("Rejected: the note for the AI is on the clipboard.", "ok")
        if self._return_to:
            self._hand_back()

    def discard(self):
        with self._lock:
            if not self._busy:
                self._pending = None
                self._return_to = 0
                self._via_chat = False

    def undo(self):
        if not self._need_ws() or self._busy:
            return None
        res = core.undo_last(self._ws)
        if not res:
            self._status("Nothing to undo.", "idle")
            return False
        turn, restored, removed = res
        self._copy(core.undo_message(turn, restored, removed), f"Undid turn {turn}", "undo")
        self._status(f"Undid turn {turn}. A note for the AI is on the clipboard (paste it so it knows).", "ok")
        return True

    # ---- context helpers
    def copy_instructions(self):
        """The fixed part, to save once as the web AI's agent/project instructions."""
        text, version = core.build_instructions(TEMPLATE)
        self._cfg["agent_version"] = version
        self._save_cfg()
        self._copy(text, f"Agent instructions {version}", "instructions")
        self._status("Agent instructions copied. Paste them into your AI agent's instructions and save it.", "ok")
        return version

    def copy_session(self):
        """The per-chat part, for a chat with an agent that already has the instructions."""
        if not self._need_ws():
            return
        self._status("Building the session message…", "busy")
        _, version = core.build_instructions(TEMPLATE)
        self._copy(core.build_session_header(self._ws, version, self._settings), "Session", "prompt")
        self._ws.mark_chat_start()
        if self._cfg.get("agent_version") != version:
            self._status("Session copied, but your agent's instructions are out of date (Shotgun's prompt or "
                         "skills changed): copy the agent instructions again and update the agent.", "error")
        else:
            self._status("Session copied. Start a new chat with your agent, paste it, then add your task.", "ok")
        return version

    def copy_handoff(self):
        """A session message for a new chat that carries on this chat's task (its context is full)."""
        if not self._need_ws():
            return
        self._status("Building the hand-off…", "busy")
        _, version = core.build_instructions(TEMPLATE)
        self._copy(core.build_handoff(self._ws, version, self._settings), "Continue in new chat", "handoff")
        self._ws.mark_chat_start()
        self._status("Hand-off copied. Start a new chat with your agent and paste it: it carries on from here.", "ok")
        return version

    def copy_map(self):
        if self._need_ws():
            self._copy(f"{core.MARKER} CONTEXT: workspace map\n{core.workspace_map(self._ws, depth=3)}",
                       "Workspace map", "context")
            self._status("Workspace map copied.", "ok")

    def copy_text(self, text: str):
        """Copy again: only Shotgun's own output, which starts with the marker."""
        if text and text.lstrip().startswith(core.OWN_MARKERS):
            self._clip.set(text)
            self._last_clip = _hash(text)
            self._status("Copied again.", "ok")

    def pick_files(self):
        """Step 1 of sharing: pick files, and say which are outside the workspace."""
        if not self._need_ws():
            return None
        import webview
        res = self._window.create_file_dialog(webview.FileDialog.OPEN, directory=str(self._ws.root),
                                              allow_multiple=True)
        if not res:
            return None
        out = []
        for f in res:
            p = Path(f).resolve()
            inside = self._ws.root in p.parents
            out.append({"path": str(p), "name": p.name, "inside": inside,
                        "exists": (not inside) and (self._ws.root / p.name).exists()})
        return out

    def share_files(self, files: list):
        """Step 2: files inside are used as they are; outside ones listed here are copied in first."""
        if not self._need_ws():
            return
        use = []
        for f in files:
            p = Path(f).resolve()
            if self._ws.root in p.parents:
                use.append(p)
            elif p.is_file():
                dest = self._ws.root / p.name
                shutil.copy2(p, dest)
                use.append(dest)
        if use:
            n = len(use)
            self._copy(core.build_context(self._ws, use), f"Context for {n} file{'s' if n != 1 else ''}", "context")
            self._status(f"Context for {n} file(s) copied. Paste it into the chat "
                         "(or attach the files there directly).", "ok")

    # ---- clipboard watcher (runs in its own thread)
    def _watch(self):
        self._last_clip = _hash(self._clip.get() or "")   # don't act on whatever was copied before
        seq = self._clip.seq()
        tick = 0
        while True:
            time.sleep(0.5)
            tick += 1
            if tick % 4 == 0 and self._ready.is_set():
                try:
                    self._send_procs()          # a background process may have ended
                except Exception:
                    pass
            try:
                now = self._clip.seq()
                if now != seq and self._cfg.get("watch", True) and self._ready.is_set():
                    seq = now
                    self._check_clipboard()
                elif now != seq:
                    seq = now
            except Exception:
                pass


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


def main():
    try:
        import webview
    except ImportError:
        print("pywebview is not installed (python -m pip install pywebview): using the basic Tkinter window.")
        import shotgun_app_tk
        shotgun_app_tk.main()
        return
    own_taskbar_entry()
    api = Api()
    theme = api._theme()
    w, h, x, y = window_geometry()
    window = webview.create_window("Shotgun", str(UI), js_api=api, width=w, height=h, x=x, y=y,
                                   min_size=(min(960, w), min(600, h)),
                                   background_color=BG[theme], text_select=True)
    api._window = window
    api._webview = webview

    def closing():
        api._exiting = True     # the chat window closes with Shotgun: reopen it next time

    def closed():               # pywebview only exits once every window is closed
        chat = api._chat
        if chat is not None:
            try:
                chat.destroy()
            except Exception:
                pass

    def shown():
        titlebar(window, api._theme())
        try:
            api._hwnd = window.native.Handle.ToInt64()
        except Exception:
            pass
        else:
            set_icon(api._hwnd)
    window.events.shown += shown
    window.events.closing += closing
    window.events.closed += closed
    if api._cfg.get("chat_open") and api._cfg.get("chat_url"):
        window.events.loaded += lambda: api._chat is None and api.open_chat()
    threading.Thread(target=api._watch, daemon=True).start()
    atexit.register(core.BACKGROUND.stop_all)      # background processes end with Shotgun
    # Not private, so the chat window keeps its login. (Private mode was there because the web cache
    # kept showing the previous page after ui/ was rebuilt; pywebview 6 serves local files with no-store.)
    WEBVIEW_DATA.mkdir(parents=True, exist_ok=True)
    webview.start(gui="edgechromium", debug="--debug" in sys.argv, private_mode=False,
                  storage_path=str(WEBVIEW_DATA), http_port=free_port())


if __name__ == "__main__":
    main()
