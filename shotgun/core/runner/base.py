"""What every action handler shares: the workspace, the settings, and cutting output for the chat."""
from __future__ import annotations

from pathlib import Path

from ..background import BACKGROUND, Background
from ..constants import OFFICE_EXT, IMAGE_EXT, LEGACY_EXT, OUT_DIR, SHOTGUN_DIR, Settings
from ..errors import ActionError
from ..extract import extract_lines
from ..protocol import Action
from ..text import read_text_file, truncate
from ..workspace import Workspace


def int_attr(a: Action, key, default, lo=None, hi=None):
    try:
        v = int(a.attrs.get(key, default))
    except ValueError:
        raise ActionError(f"{key} must be a number")
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


class RunnerBase:
    """State shared by the action mixins. Each do_<kind> method returns (ok, output) or raises
    ActionError, whose message goes back to the AI."""

    def __init__(self, ws: Workspace, settings: Settings | None = None, attach_cb=None,
                 background: Background | None = None):
        self.ws, self.s, self.attach_cb = ws, settings or Settings(), attach_cb
        self.bg = background or BACKGROUND
        self._where = None          # (turn, action number) while a turn runs: names saved outputs
        self._changed: list[str] = []   # files the turn's actions changed, for the history
        self._shadow: dict = {}

    def _spill(self, text: str, limit: int, part: str = "") -> str:
        """Truncate text for the chat; when it's cut, keep all of it in .shotgun/out so the AI can READ it."""
        if len(text) <= limit:
            return text
        saved = None
        if self._where:
            turn, i = self._where
            name = f"turn{turn:04d}_" + (f"a{i}" if i else "all") + (f"_{part}" if part else "") + ".txt"
            try:
                d = self.ws.meta / OUT_DIR
                d.mkdir(exist_ok=True)
                (d / name).write_text(text, "utf-8")
                saved = f"{SHOTGUN_DIR}/{OUT_DIR}/{name}"
            except OSError:
                pass
        return truncate(text, limit, saved)

    def _text_of(self, full: Path):
        """A file's text for a diff: text files as they are, Office and PDF files as READ's extract.
        None for anything else (images, binaries, very big files)."""
        try:
            ext, size = full.suffix.lower(), full.stat().st_size
            if ext in OFFICE_EXT:
                return "\n".join(extract_lines(full)[0]) if size <= 20_000_000 else None
            if ext in IMAGE_EXT | LEGACY_EXT or size > 2_000_000:
                return None
            return read_text_file(full)[0]
        except Exception:
            return None
