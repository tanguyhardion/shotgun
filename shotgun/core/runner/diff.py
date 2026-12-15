"""DIFF: what changed, from git when the workspace is a repository, else from Shotgun's backups."""
from __future__ import annotations

import filecmp
from pathlib import Path

from .. import git
from ..constants import OFFICE_EXT, SHOTGUN_DIR
from ..errors import ActionError
from ..text import decode_text, human_size, truncate, unified_diff
from ..undo import TurnRecord


class DiffActions:
    def do_diff(self, a, rec):
        since = a.attrs.get("since")
        path = a.attrs.get("path", ".")
        base = self.ws.resolve(path, must_exist=False)
        if since is None and git.in_git_repo(self.ws):
            r = self._git_diff(base)
            if r is not None:
                return r
            note = "(git isn't installed, so this shows Shotgun's backups instead)\n"
        else:
            note = ""
        return True, note + self._backup_diff(base, since, rec)

    def _git_diff(self, base: Path):
        """Uncommitted changes against the last commit, plus new files git doesn't track yet."""
        rel = self.ws.rel(base)
        head = git.git(self.ws, "rev-parse", "--verify", "-q", "HEAD")
        if head is None:
            return None
        ref = "HEAD" if head[0] == 0 else git.EMPTY_TREE
        r = git.git(self.ws, "diff", ref, "--name-status", "--no-renames", "--relative", "--", rel)
        if r[0] != 0:
            raise ActionError(f"git diff failed: {truncate(r[2].strip(), 500)}")
        entries = []
        for l in r[1].splitlines():
            st, _, f = l.partition("\t")
            if f:
                entries.append((st[:1], f))
        un = git.git(self.ws, "ls-files", "--others", "--exclude-standard", "--", rel)
        entries += [("A", f) for f in (un[1].splitlines() if un and un[0] == 0 else []) if f.strip()]
        prefix = git.git(self.ws, "rev-parse", "--show-prefix")[1].strip()
        items = []
        for st, f in entries:
            old = None
            if st not in ("A", "?") and ref == "HEAD":
                g = git.git(self.ws, "show", f"HEAD:{prefix}{f}", text=False)
                old = g[1] if g and g[0] == 0 else None
            items.append((f, old, None if st == "D" else self.ws.root / f))
        what = "since the last commit" if ref == "HEAD" else "(no commits yet)"
        return True, self._diff_report(f"uncommitted changes in {rel} {what} (git)", items)

    def _backup_diff(self, base: Path, since, current=None) -> str:
        """Changes since the start of this chat (or turn `since`), from Shotgun's undo backups, this
        turn's (`current`, not saved yet) included."""
        if since in (None, "", "chat"):
            first = self.ws._state().get("chat_start", 0) + 1
            when = "this chat"
        else:
            try:
                first = int(str(since).lstrip("turn ").strip())
            except ValueError:
                raise ActionError('since must be "chat" or a turn number')
            when = f"turn {first}"
        snaps = self.ws.meta / "snapshots"
        dirs = sorted(d for d in snaps.glob("turn*") if (d / "record.json").exists()) if snaps.exists() else []
        baseline: dict[str, Path | None] = {}       # rel -> the file as it was, or None if it didn't exist
        gone: list[str] = []                         # folders (or files) that didn't exist then
        notes, oldest = [], None

        def records():
            for d in dirs:
                try:
                    yield TurnRecord.load(self.ws, d)
                except (OSError, ValueError, KeyError):
                    continue
            if current is not None and current.has_changes():
                yield current

        for r in records():
            if r.turn < first:
                continue
            oldest = r.turn if oldest is None else oldest
            if r.prescan is not None and not r.full_snapshot:
                notes.append(f"turn {r.turn} ran a script in a workspace too big to back up: its changes aren't shown")
            saved = dict(r.saved)
            if r is current and r.prescan is not None and r.full_snapshot:
                # files this turn's scripts created so far (persist records them at the end of the turn)
                saved.update({rel: None for rel in self.ws.scan() if rel not in r.prescan and rel not in saved})
            for rel, bak in saved.items():
                if bak is None:
                    if rel not in baseline and not any(rel == g or rel.startswith(g + "/") for g in gone):
                        gone.append(rel)
                    continue
                b = Path(bak)
                for f in (b.rglob("*") if b.is_dir() else [b]):
                    if f.is_file():
                        k = (Path(rel) / f.relative_to(b)).as_posix() if b.is_dir() else rel
                        if k not in baseline and not any(k == g or k.startswith(g + "/") for g in gone):
                            baseline[k] = f
        hist = [t["turn"] for t in self.ws.history() if t.get("turn", 0) >= first and t.get("changed")]
        if hist and (oldest is None or min(hist) < oldest):
            notes.append(f"backups before turn {oldest or 'now'} are gone (Shotgun keeps the last 20 turns): "
                         "earlier changes aren't shown")
        inside = lambda rel: base == self.ws.root or (self.ws.root / rel).resolve() == base or \
            base in (self.ws.root / rel).resolve().parents
        items = []
        for rel, old in sorted(baseline.items()):
            cur = self.ws.root / rel
            if not inside(rel):
                continue
            if not cur.is_file():
                items.append((rel, old, None))
            elif not filecmp.cmp(old, cur, shallow=False):
                items.append((rel, old, cur))
        for g in gone:
            cur = self.ws.root / g
            for f in ([cur] if cur.is_file() else sorted(cur.rglob("*")) if cur.is_dir() else []):
                rel = self.ws.rel(f)
                if f.is_file() and rel not in baseline and inside(rel) and SHOTGUN_DIR not in Path(rel).parts:
                    items.append((rel, None, f))
        head = f"changes in {self.ws.rel(base)} since the start of {when} (from Shotgun's backups)"
        return self._diff_report(head, items) + "".join(f"\nnote: {n}" for n in notes)

    def _diff_report(self, head: str, items, max_lines=300) -> str:
        """items: (rel, the old version (bytes, or the path of a copy) or None if new, the current path or
        None if deleted)."""
        if not items:
            return head + ": none"
        kinds = {"modified": [], "created": [], "deleted": []}
        for rel, old, new in items:
            kinds["created" if old is None and new else "deleted" if new is None else "modified"].append(rel)
        out = [head] + [f"{k}: {', '.join(v)}" for k, v in kinds.items() if v]
        tmp = self.ws.meta / "tmp"
        for rel, old, new in items:
            if new is None:
                continue
            if isinstance(old, Path):
                old = old.read_bytes()
            ext = Path(rel).suffix.lower()
            new_text = self._text_of(new)
            if new_text is None:
                if old is None or new.stat().st_size != len(old):
                    out.append(f"--- {rel}: binary, {human_size(len(old)) + ' -> ' if old is not None else ''}"
                               f"{human_size(new.stat().st_size)}")
                continue
            if old is None:
                lines = new_text.rstrip("\n").split("\n")
                n = len(lines)
                out.append(f"+++ {rel} (new, {n} lines)\n" + "\n".join("+" + l for l in lines[:40])
                           + (f"\n... {n - 40} more lines" if n > 40 else ""))
                continue
            if ext in OFFICE_EXT:
                tmp.mkdir(exist_ok=True)
                t = tmp / f"diff_old{ext}"
                t.write_bytes(old)
                old_text = self._text_of(t)
                t.unlink(missing_ok=True)
            else:
                try:
                    old_text = decode_text(old, rel)[0]
                except ActionError:
                    old_text = None
            if old_text is None:
                out.append(f"--- {rel}: changed (no text to compare)")
            elif old_text != new_text:
                out.append(("(text extract) " if ext in OFFICE_EXT else "") + unified_diff(old_text, new_text, rel, max_lines))
        return "\n".join(out)
