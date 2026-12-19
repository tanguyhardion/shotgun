"""Where the app's files are, its fixed choices, and the settings file (~/.shotgun_app.json)."""
from __future__ import annotations

import json
import os
from pathlib import Path

from ..core.constants import PACKAGE_DIR, ROOT_DIR, TEMPLATE

UI = ROOT_DIR / "ui" / "index.html"     # the page, built from web/ (committed: no Node.js needed to run)
ICON = ROOT_DIR / "ui" / "shotgun.ico"
CHAT_JS = PACKAGE_DIR / "resources" / "chat_watch.js"     # runs in the chat window's page
WEBVIEW_DATA = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Shotgun" / "WebView"   # the chat's login
CONFIG = Path.home() / ".shotgun_app.json"
OLD_CONFIG = Path.home() / ".sidecar_app.json"      # read until the first save
MODES = ["Ask every turn", "Auto-run read-only turns", "Auto-run everything"]   # stored in the config
BACK = ["copy", "paste", "send"]    # what happens to results in the chat: nothing, Ctrl+V, Ctrl+V then Enter
BG = {"dark": "#08090A", "light": "#FBFBFC"}    # window background before the page paints
PICTURES_PER_TURN = 10     # the chat site accepts at most 10 attachments per message
MALFORMED_MAX = 3         # malformed blocks in a row before their error stops going back on its own
PICTURE_MAX = 15_000_000   # bytes: bigger pictures are left for the user to upload
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
__all__ = ["UI", "ICON", "CHAT_JS", "TEMPLATE", "WEBVIEW_DATA", "CONFIG", "OLD_CONFIG", "MODES", "BACK", "BG",
           "MALFORMED_MAX", "PICTURE_MAX", "PICTURES_PER_TURN", "MIME", "load_config", "save_config"]


def load_config() -> dict:
    try:
        return json.loads((CONFIG if CONFIG.exists() else OLD_CONFIG).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict):
    try:
        CONFIG.write_text(json.dumps(cfg, indent=2), "utf-8")
    except OSError:
        pass
