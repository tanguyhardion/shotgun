"""The chat window: the chat site in a second pywebview window. Its page offers finished blocks
(chat_watch.js), and the answer goes back into its message box."""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.parse
from typing import TYPE_CHECKING

from .clipboard import digest
from .config import BACK, BG, CHAT_JS, MIME
from .window import set_icon, titlebar, window_geometry

if TYPE_CHECKING:
    from .api import Api


class ChatBridge:
    """All the chat window's page can call (window.pywebview.api.* there): offer a block. It goes
    through the same review as a copied one; the page can't run anything itself."""

    def __init__(self, api: "Api"):
        self._api = api

    def offer(self, text: str):
        self._api._from_chat(text)


class ChatWindow:
    """Api mixin: the chat window."""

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
        self._last_clip = digest(text)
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
