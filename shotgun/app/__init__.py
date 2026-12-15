"""The window: the page in ui/ shown by pywebview (WebView2), and the Python side of it.

    api.py        Api, the bridge the page calls; mixins: chat.py, delivery.py, context.py
    describe.py   actions as the review shows them
    clipboard.py, focus.py, window.py    Win32 through ctypes (and UI Automation for the chat's box)
    config.py     paths, fixed choices, the settings file
    main.py       main(): creates the windows and starts pywebview
"""
from .api import Api
from .describe import describe
from .main import main

__all__ = ["Api", "describe", "main"]
