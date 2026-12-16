"""The workspace folder: the path guard, file scans, and the turn counter and history in .shotgun/."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .constants import HISTORY_DIR, HISTORY_KEEP, OLD_DIR, OUT_DIR, SHOTGUN_DIR, SKIP_DIRS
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

    def chat_id(self) -> int:
        """A chat is named after the turn counter when it started."""
        return self._state().get("chat_start", 0)

    def chat_turns(self, chat: int | None = None) -> list[dict]:
        """A chat's turns (this one's by default), oldest first, from .shotgun/history.json."""
        current = self.chat_id()
        chat = current if chat is None else chat

        def of(t):      # turns recorded before chats were: the current chat's, or "earlier"
            return t.get("chat", current if t.get("turn", 0) > current else 0)
        return [t for t in self.history() if of(t) == chat]

    def chats(self) -> list[dict]:
        """The chats that have turns, the latest first."""
        current = self.chat_id()
        groups: dict[int, list] = {}
        for t in self.history():
            chat = t.get("chat", current if t.get("turn", 0) > current else 0)
            groups.setdefault(chat, []).append(t)
        out = []
        for chat, turns in sorted(groups.items(), key=lambda g: g[1][-1].get("turn", 0), reverse=True):
            goal = next((t["goal"] for t in reversed(turns) if t.get("goal")), "")
            first = next((a[0] for a in turns[0].get("actions", [])), "")
            out.append({"id": chat, "current": chat == current, "title": goal or first or "Chat",
                        "started": turns[0].get("time", ""), "ended": turns[-1].get("time", ""),
                        "changed": list(dict.fromkeys(f for t in turns for f in t.get("changed", []))),
                        "turns": [{"turn": t["turn"], "time": t.get("time", ""), "summary": t.get("summary", ""),
                                   "actions": t.get("actions", []), "changed": t.get("changed", [])}
                                  for t in turns]})
        return out

    def history(self) -> list[dict]:
        try:
            return json.loads((self.meta / "history.json").read_text("utf-8"))
        except (ValueError, OSError):
            return []

    def _detail_file(self, turn: int) -> Path:
        return self.meta / HISTORY_DIR / f"turn{turn:04d}.json"

    def turn_detail(self, turn: int) -> dict | None:
        """A past turn's {"block", "results", "todo"}; None when it wasn't kept."""
        try:
            return json.loads(self._detail_file(turn).read_text("utf-8"))
        except (ValueError, OSError):
            return None

    def add_history(self, entry: dict, detail: dict | None = None):
        h = [t for t in self.history() if t.get("turn") != entry["turn"]] + [entry]
        (self.meta / "history.json").write_text(json.dumps(h[-HISTORY_KEEP:]), "utf-8")
        if detail is not None:
            f = self._detail_file(entry["turn"])
            f.parent.mkdir(exist_ok=True)
            f.write_text(json.dumps(detail), "utf-8")
        for t in h[:-HISTORY_KEEP]:
            self._detail_file(t["turn"]).unlink(missing_ok=True)

    def drop_history(self, turn: int):
        """An undone turn leaves the history, so the hand-off doesn't report it."""
        h = self.history()
        if any(t.get("turn") == turn for t in h):
            (self.meta / "history.json").write_text(json.dumps([t for t in h if t.get("turn") != turn]), "utf-8")
            self._detail_file(turn).unlink(missing_ok=True)
