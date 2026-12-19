"""The chat window: the chat site in a second pywebview window. Its page offers finished blocks
(chat_watch.js), and the answer goes back into its message box."""
from __future__ import annotations

import base64
import json
import re
import time
import urllib.parse
from typing import TYPE_CHECKING

from .. import core
from .clipboard import digest
from .config import BACK, BG, CHAT_JS, MIME, TEMPLATE
from .window import set_icon, titlebar, track_placement, valid_placement, window_geometry

if TYPE_CHECKING:
    from .api import Api


class ChatBridge:
    """All the chat window's page can call (window.pywebview.api.* there): offer a block, which goes
    through the same review as a copied one, and get the session message for a new chat's first
    message. The page can't run anything itself."""

    def __init__(self, api: "Api"):
        self._api = api

    def offer(self, text: str):
        self._api._from_chat(text)

    def session(self, first: str = "") -> str:
        return self._api._chat_session(first)


class ChatWindow:
    """Api mixin: the chat window."""

    def _chat_info(self):
        return {"url": self._cfg.get("chat_url", ""), "open": self._chat is not None}

    def _take_chat_url(self, url: str):
        """Saves the chat's address (adding https:// when it has no scheme) and points an open chat
        window at it. Returns the error to show, or None."""
        url = url.strip()
        if not re.match(r"https?://", url, re.I):
            url = "https://" + url
        if not re.match(r"https?://[^/\s]+", url, re.I):
            return "That isn't a web address."
        changed = url != self._cfg.get("chat_url")
        self._cfg["chat_url"] = url
        self._save_cfg()
        if self._chat is not None and changed:
            self._chat.load_url(url)
        return None

    def set_chat_url(self, url: str):
        """The Settings dialog changes the chat's address. Answers the chat's state, with an
        "error" when the address isn't one."""
        error = self._take_chat_url(url) if (url or "").strip() else "Enter the chat's address."
        info = self._chat_info()
        self._emit("chat", info)
        return {"error": error, **info} if error else info

    def set_chat_restore(self, on: bool):
        """Whether the chat window opens again at startup when it was open when Shotgun closed."""
        self._set_cfg("chat_restore", bool(on))

    def set_chat_forward(self, on: bool):
        """Whether the chat window comes forward when results go back to it on their own (Results = Send).
        With Copy or Paste it always does: the user has something to do there."""
        self._set_cfg("chat_forward", bool(on))

    def set_sound(self, on: bool):
        """Whether Shotgun beeps when something needs the user or results go back."""
        self._set_cfg("sound", bool(on))

    def open_chat(self, url: str = ""):
        """Open the chat site in Shotgun's own window (or bring it forward). Without an address
        saved or given, answers {"need_url": True}."""
        url = (url or "").strip()
        if url:
            error = self._take_chat_url(url)
            if error:
                return {"error": error, **self._chat_info()}
        url = self._cfg.get("chat_url")
        if not url:
            return {"need_url": True, **self._chat_info()}
        if self._chat is not None:
            self._show_chat()
            return self._chat_info()
        if self._webview is None:
            return {"error": "The chat window needs pywebview.", **self._chat_info()}
        w, h, x, y = window_geometry(1000, 900)
        saved = valid_placement(self._cfg.get("chat_window"))
        win = self._webview.create_window("Shotgun chat", url, js_api=ChatBridge(self), width=w, height=h,
                                          x=x, y=y, maximized=bool(saved and saved["max"]),
                                          background_color=BG[self._theme()], text_select=True)
        self._chat = win
        track_placement(win, saved, lambda p: self._set_cfg("chat_window", p))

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
                self._status("Chat window closed: copy the session and the AI's blocks from your browser.", "idle")

        win.events.shown += shown
        win.events.loaded += loaded
        win.events.closed += closed
        self._cfg["chat_open"] = True
        self._save_cfg()
        self._emit("chat", self._chat_info())
        self._status("Chat window open: start a new chat there and write your task. Nothing to copy.", "ready")
        return self._chat_info()

    def _show_chat(self) -> bool:
        if not (self._chat_hwnd and self._focus.activate(self._chat_hwnd)):
            try:
                self._chat.restore()
                self._chat.show()
            except Exception:
                return False
        return True

    def _on_chat_site(self) -> bool:
        """The chat window shows the chat site's own pages (not a sign-in page or anything else)."""
        try:
            here = urllib.parse.urlsplit(self._chat.get_current_url() or "").hostname
        except Exception:
            return False
        return here == urllib.parse.urlsplit(self._cfg.get("chat_url", "")).hostname

    def _chat_session(self, first: str = "") -> str:
        """The session message, for the first message of a new chat in the chat window, whatever
        the Results setting: in that window, nothing needs copying. Empty when it doesn't apply
        (no workspace, not the chat site): the page then sends the message as it is."""
        if self._chat is None or not self._ws or not self._on_chat_site():
            return ""
        try:
            _, version = core.build_instructions(TEMPLATE)
            text = core.build_session_header(self._ws, version, self._settings)
        except Exception:
            return ""
        self._new_chat(core.short_name(first), "message")      # named after the user's first message
        self._copy(text, "Session", "session", clip=False)     # into the message, not the clipboard
        self._status("New chat: the session message went in front of your first message.", "ok")
        return text

    def _from_chat(self, text: str, check: bool = True):
        """A block from the chat window. `check`: only from the chat site's own pages."""
        if self._chat is None or not text or not text.strip():
            return
        if check and not self._on_chat_site():
            return
        if self._busy or self._repeat(text, offered=check):
            return
        self._last_clip = digest(text)
        self._return_to = 0
        self._via_chat = True
        self._load_block(text)
        self._block_offered = check

    def _chat_reply(self) -> bool:
        """Shotgun's answer, into the chat window's message box (pasted, or pasted and sent, as the
        Results setting says). False if the window is gone, so the answer goes the usual way."""
        win, back = self._chat, self._back()
        if win is None:
            return False
        self._block = (self._block[0], time.monotonic())
        forward = back != "send" or self._cfg.get("chat_forward", True)
        if forward and self._focus.wait_idle():
            self._show_chat()
        elif forward and back == BACK[0]:
            self._status("Results are on the clipboard. You were typing, so the chat window stayed where it was: "
                         "click it and press Ctrl+V.", "idle")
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
