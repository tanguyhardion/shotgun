"""The workspace folder: the path guard, file scans, and the turn counter and history in .shotgun/."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .constants import HISTORY_DIR, HISTORY_KEEP, OLD_DIR, OUT_DIR, SHOTGUN_DIR, SKIP_DIRS
from .errors import ActionError


NAME_MAX = 60
NAME_RANK = {"message": 1, "ai": 2, "user": 3}     # who named a chat: the user's first message, the AI, the user


def short_name(text: str, limit: int = NAME_MAX) -> str:
    """A chat's name from some text: its first line, on one line, cut at a word."""
    line = " ".join(next((l for l in str(text or "").splitlines() if l.strip()), "").split())
    if len(line) <= limit:
        return line
    cut = line[:limit - 1]
    return (cut[:cut.rfind(" ")] if cut.rfind(" ") >= limit // 2 else cut).rstrip(" ,;:.-") + "\u2026"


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

    def mark_chat_start(self) -> int:
        """A new chat starts (Copy session, Continue in new chat): turns after this one belong to it.
        Starting again before any turn ran restarts the same chat, so a name given to it goes."""
        st = self._state()
        st["chat_start"] = chat = st.get("turn", 0)
        (self.meta / "state.json").write_text(json.dumps(st), "utf-8")
        if not self.chat_turns(chat):
            names = self._names()
            if names.pop(str(chat), None) is not None:
                self._save_names(names)
        return chat

    def _names(self) -> dict:
        """Chat names, in their own file: the turn counter in state.json is written from the worker and the
        page's threads, and a torn write there would reset it."""
        try:
            d = json.loads((self.meta / "chats.json").read_text("utf-8"))
            return d if isinstance(d, dict) else {}
        except (ValueError, OSError):
            return {}

    def _save_names(self, names: dict):
        tmp = self.meta / "chats.json.tmp"
        tmp.write_text(json.dumps(names), "utf-8")
        os.replace(tmp, self.meta / "chats.json")

    def chat_name(self, chat: int) -> tuple[str, str]:
        """(name, who gave it: "user", "ai" or "message"); ("", "") when it has none."""
        n = self._names().get(str(chat))
        return (n["name"], n["by"]) if n else ("", "")

    def name_chat(self, chat: int, name: str, by: str) -> bool:
        """Names a chat. The user's name replaces any; the AI's replaces the user's first message; otherwise
        the first name stays. An empty name from the user takes the name away. True if it changed."""
        names = self._names()
        name = short_name(name)
        cur = names.get(str(chat))
        if by == "user" and not name:
            changed = names.pop(str(chat), None) is not None
        else:
            rank = NAME_RANK[by]
            if not name or (cur and (NAME_RANK[cur["by"]] > rank or (NAME_RANK[cur["by"]] == rank and by != "user"))):
                return False
            names[str(chat)] = {"name": name, "by": by}
            changed = not cur or cur["name"] != name or cur["by"] != by
        self._save_names(names)
        return changed

    def _prune_names(self):
        """Names of chats whose turns have all left the history go too (the current chat keeps its own)."""
        names = self._names()
        if not names:
            return
        current = self.chat_id()
        keep = {str(self._chat_of(t, current)) for t in self.history()} | {str(current)}
        if any(k not in keep for k in names):
            self._save_names({k: v for k, v in names.items() if k in keep})

    @staticmethod
    def _chat_of(t: dict, current: int) -> int:
        """The chat a turn belongs to; turns recorded before chats were: the current chat's, or 0 ("earlier")."""
        return t.get("chat", current if t.get("turn", 0) > current else 0)

    def chat_id(self) -> int:
        """A chat is named after the turn counter when it started."""
        return self._state().get("chat_start", 0)

    def chat_turns(self, chat: int | None = None) -> list[dict]:
        """A chat's turns (this one's by default), oldest first, from .shotgun/history.json."""
        current = self.chat_id()
        chat = current if chat is None else chat
        return [t for t in self.history() if self._chat_of(t, current) == chat]

    def chats(self) -> list[dict]:
        """The chats that have turns, the latest first; the current chat leads even before its first turn
        once one was started on purpose."""
        st = self._state()
        current = self.chat_id()
        groups: dict[int, list] = {}
        for t in self.history():
            groups.setdefault(self._chat_of(t, current), []).append(t)
        out = []
        for chat, turns in sorted(groups.items(), key=lambda g: g[1][-1].get("turn", 0), reverse=True):
            out.append(self._chat_entry(chat, turns, current))
        if current not in groups and "chat_start" in st:
            out.insert(0, self._chat_entry(current, [], current))
        return out

    def _chat_entry(self, chat: int, turns: list, current: int) -> dict:
        name, by = self.chat_name(chat)
        goal = next((t["goal"] for t in reversed(turns) if t.get("goal")), "")
        first = next((a[0] for a in turns[0].get("actions", [])), "") if turns else ""
        return {"id": chat, "current": chat == current, "title": name or short_name(goal) or first or "New chat",
                "named": by, "started": turns[0].get("time", "") if turns else "",
                "ended": turns[-1].get("time", "") if turns else "",
                "changed": list(dict.fromkeys(f for t in turns for f in t.get("changed", []))),
                "turns": [{"turn": t["turn"], "time": t.get("time", ""), "summary": t.get("summary", ""),
                           "actions": t.get("actions", []), "changed": t.get("changed", [])} for t in turns]}

    @staticmethod
    def _own_text(d: dict) -> str:
        """A saved turn's text without what Shotgun adds to every one (the results' header and closing
        line, the block's @@ACTIONS and @@DONE), so searching for "task" doesn't match every turn."""
        keep = [l for l in (d.get("block") or "").splitlines()
                if l.strip().upper() != "@@DONE" and not l.strip().upper().startswith("@@ACTIONS")]
        keep += [l for l in (d.get("results") or "").splitlines()
                 if not l.startswith(("### SHOTGUN RESULTS", "### END RESULTS"))]
        return "\n".join(keep)

    def current_chat(self) -> dict:
        """The chat now going on: {"id", "title", "named", "started", "turns"}. A chat with no turns yet is "New chat"."""
        chat = self.chat_id()
        turns = self.chat_turns(chat)
        e = self._chat_entry(chat, turns, chat)
        return {"id": chat, "title": e["title"], "named": e["named"], "started": e["started"], "turns": len(turns)}

    def search_turns(self, query: str) -> list[int]:
        """Turn numbers whose block or results contain the text (case ignored): what the History view's
        search adds to what it already has on the page (names, actions, files, dates)."""
        q = (query or "").strip().lower()
        out = []
        if q:
            for t in self.history():
                d = self.turn_detail(t["turn"])
                if d and q in self._own_text(d).lower():
                    out.append(t["turn"])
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
        self._prune_names()

    def drop_history(self, turn: int):
        """An undone turn leaves the history, so the hand-off doesn't report it."""
        h = self.history()
        if any(t.get("turn") == turn for t in h):
            (self.meta / "history.json").write_text(json.dumps([t for t in h if t.get("turn") != turn]), "utf-8")
            self._detail_file(turn).unlink(missing_ok=True)
            self._prune_names()
