"""Start the window. pywebview is imported here only, so the rest of the app stays importable (and
testable) without it; when it's missing, the Tkinter window runs instead."""
from __future__ import annotations

import atexit
import sys
import threading

from .. import core
from .api import Api
from .config import BG, UI, WEBVIEW_DATA
from .window import (free_port, own_taskbar_entry, set_icon, titlebar, track_placement, valid_placement,
                     window_geometry)


def main():
    try:
        import webview
    except ImportError:
        print("pywebview is not installed (python -m pip install pywebview): using the basic Tkinter window.")
        from .. import tk_app
        tk_app.main()
        return
    own_taskbar_entry()
    api = Api()
    theme = api._theme()
    w, h, x, y = window_geometry()
    saved = valid_placement(api._cfg.get("window"))
    window = webview.create_window("Shotgun", str(UI), js_api=api, width=w, height=h, x=x, y=y,
                                   min_size=(min(480, w), min(480, h)), maximized=bool(saved and saved["max"]),
                                   background_color=BG[theme], text_select=True)
    api._window = window
    track_placement(window, saved, lambda p: api._set_cfg("window", p))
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
    if api._cfg.get("chat_restore", True) and api._cfg.get("chat_open") and api._cfg.get("chat_url"):
        window.events.loaded += lambda: api._chat is None and api.open_chat()
    threading.Thread(target=api._watch, daemon=True).start()
    core.warm_environment(api._settings)           # the session message's machine check, ready before it's asked for
    atexit.register(core.BACKGROUND.stop_all)      # background processes end with Shotgun
    # Not private, so the chat window keeps its login. (Private mode was there because the web cache
    # kept showing the previous page after ui/ was rebuilt; pywebview 6 serves local files with no-store.)
    WEBVIEW_DATA.mkdir(parents=True, exist_ok=True)
    webview.start(gui="edgechromium", debug="--debug" in sys.argv, private_mode=False,
                  storage_path=str(WEBVIEW_DATA), http_port=free_port())
