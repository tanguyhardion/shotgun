"""The workspace folder: the path guard, file scans, and the turn counter and history in .shotgun/."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .constants import HISTORY_KEEP, OLD_DIR, OUT_DIR, SHOTGUN_DIR, SKIP_DIRS
from .errors import ActionError


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.meta = self.root / SHOTGUN_DIR
        old = self.root / OLD_DIR
        if old.is_dir() and not self.meta.exists():
            try:
                old.rename(self.meta)      # history, undo backups, trash and log
            except OSError:
                pass                        # in use: start fresh, leave the old folder alone
        self.meta.mkdir(exist_ok=True)

    def resolve(self, p: str, must_exist=False, allow_out=False) -> Path:
        if not p or not p.strip():
            raise ActionError("missing path")
        pp = Path(p.strip().strip('"'))
        full = (pp if pp.is_absolute() else self.root / pp).resolve()
        if full != self.root and self.root not in full.parents:
            raise ActionError(f"path is outside the workspace: {p}")
        rel = full.relative_to(self.root)
        if rel.parts and rel.parts[0].lower() in (SHOTGUN_DIR, OLD_DIR):
            # READ may open the full outputs Shotgun saved there, nothing else
            if not (allow_out and len(rel.parts) == 3 and rel.parts[0].lower() == SHOTGUN_DIR
                    and rel.parts[1].lower() == OUT_DIR):
                raise ActionError("the .shotgun folder is reserved for Shotgun"
                                  + (" (READ can open the saved outputs in .shotgun/out)" if allow_out else ""))
        if must_exist and not full.exists():
            raise ActionError(f"not found: {p}" + self._suggest(full.name))
        return full

    def _suggest(self, name: str) -> str:
        hits = [self.rel(f) for f in self.iter_files() if f.name.lower() == name.lower()][:5]
        return ("; files with that name: " + ", ".join(hits)) if hits else ""

    def rel(self, full: Path) -> str:
        r = full.relative_to(self.root).as_posix()
        return r if r != "." else "."

    def iter_files(self, base: Path | None = None):
        for dirpath, dirnames, filenames in os.walk(base or self.root):
            dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIP_DIRS)
            for f in sorted(filenames):
                yield Path(dirpath) / f

    def scan(self) -> dict:
        out = {}
        for f in self.iter_files():
            try:
                st = f.stat()
                out[self.rel(f)] = (st.st_mtime_ns, st.st_size)
            except OSError:
                pass
        return out

    def _state(self) -> dict:
        try:
            return json.loads((self.meta / "state.json").read_text("utf-8"))
        except (ValueError, OSError):
            return {}

    def next_turn(self) -> int:
        st = self._state()
        st["turn"] = n = st.get("turn", 0) + 1
        (self.meta / "state.json").write_text(json.dumps(st), "utf-8")
        return n

    def mark_chat_start(self):
        """A new chat starts (Copy session, Continue in new chat): turns after this one belong to it."""
        st = self._state()
        st["chat_start"] = st.get("turn", 0)
        (self.meta / "state.json").write_text(json.dumps(st), "utf-8")

    def chat_turns(self) -> list[dict]:
        """This chat's turns, oldest first, from .shotgun/history.json."""
        start = self._state().get("chat_start", 0)
        return [t for t in self.history() if t.get("turn", 0) > start]

    def history(self) -> list[dict]:
        try:
            return json.loads((self.meta / "history.json").read_text("utf-8"))
        except (ValueError, OSError):
            return []

    def add_history(self, entry: dict):
        h = [t for t in self.history() if t.get("turn") != entry["turn"]] + [entry]
        (self.meta / "history.json").write_text(json.dumps(h[-HISTORY_KEEP:]), "utf-8")

    def drop_history(self, turn: int):
        """An undone turn leaves the history, so the hand-off doesn't report it."""
        h = self.history()
        if any(t.get("turn") == turn for t in h):
            (self.meta / "history.json").write_text(json.dumps([t for t in h if t.get("turn") != turn]), "utf-8")
