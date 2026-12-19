"""Backups of what each turn changes (.shotgun/snapshots/turnNNNN), and undo."""
from __future__ import annotations

import filecmp
import json
import shutil
from pathlib import Path

from .constants import OUT_DIR
from .workspace import Workspace


class TurnRecord:
    """Backups of everything a turn changes, so the user can undo it."""

    def __init__(self, ws: Workspace, turn: int):
        self.ws, self.turn = ws, turn
        self.dir = ws.meta / "snapshots" / f"turn{turn:04d}"
        self.saved: dict[str, str | None] = {}     # rel -> backup path, or None if it didn't exist
        self.prescan: dict | None = None
        self.full_snapshot = False
        self.explicit: set[str] = set()      # saved by a file action, not just by the script snapshot
        self.settled = False                  # the script snapshot was cut down to what the turn changed
        self.outside: dict[str, str] = {}     # a file outside the workspace -> its backup (see save_outside)
        self.drafts: list[dict] = []          # Outlook drafts DRAFT saved ({entry, store, subject}): undo deletes them

    def save(self, full: Path, _snapshot=False):
        rel = self.ws.rel(full)
        if not _snapshot:
            self.explicit.add(rel)
        if rel in self.saved:
            return
        if full.exists():
            dest = self.dir / "files" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if full.is_dir():
                shutil.copytree(full, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(full, dest)
            self.saved[rel] = str(dest)
        else:
            self.saved[rel] = None

    def save_outside(self, full: Path, limit_mb: int) -> str:
        """Back up a file outside the workspace (one a script is about to change) so undo can restore it.
        Answers a note for the AI when it can't be, else ''."""
        key = str(full)
        if key in self.outside:
            return ""
        try:
            if full.stat().st_size > limit_mb * 1024 * 1024:
                return f"note: {full} is over the {limit_mb} MB snapshot limit, so it isn't backed up and can't be undone"
            dest = self.dir / "outside" / f"{len(self.outside) + 1}_{full.name}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(full, dest)
        except OSError as e:
            return f"note: {full} couldn't be backed up ({e.strerror or type(e).__name__}), so it can't be undone"
        self.outside[key] = str(dest)
        return ""

    def _settle_outside(self):
        """Keep the backups of the outside files the turn really changed."""
        for key, bak in list(self.outside.items()):
            try:
                same = filecmp.cmp(key, bak, shallow=False)
            except OSError:
                same = False
            if same:
                Path(bak).unlink(missing_ok=True)
                del self.outside[key]

    def before_script(self, limit_mb: int) -> str:
        """Snapshot the whole workspace before the first script of the turn, if small enough."""
        if self.prescan is not None:
            return ""
        self.prescan = self.ws.scan()
        total = sum(size for _, size in self.prescan.values())
        if total > limit_mb * 1024 * 1024:
            return (f"note: workspace is {total / 1e6:.0f} MB, over the {limit_mb} MB snapshot limit; "
                    "changes made by scripts in this turn can't be undone")
        for rel in self.prescan:
            self.save(self.ws.root / rel, _snapshot=True)
        self.full_snapshot = True
        return ""

    def has_changes(self) -> bool:
        return bool(self.saved) or self.prescan is not None or bool(self.outside) or bool(self.drafts)

    def settle(self):
        """End of the turn: keep only the backups of files that changed, and record the files the
        turn's scripts created, so undo touches nothing else (not even files changed after the turn)."""
        if self.settled or self.prescan is None or not self.full_snapshot:
            return
        post = self.ws.scan()
        for rel, stat in self.prescan.items():
            if rel not in self.explicit and post.get(rel) == stat and self.saved.get(rel):
                Path(self.saved.pop(rel)).unlink(missing_ok=True)
        for rel in post:
            if rel not in self.prescan and rel not in self.saved:
                self.saved[rel] = None
        self.settled = True

    def persist(self):
        if not self.has_changes():
            return
        self.settle()
        self._settle_outside()
        if not self.has_changes():
            shutil.rmtree(self.dir, ignore_errors=True)
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "record.json").write_text(json.dumps(
            {"turn": self.turn, "saved": self.saved, "prescan": list(self.prescan or []),
             "had_prescan": self.prescan is not None, "full_snapshot": self.full_snapshot,
             "settled": self.settled, "outside": {k: Path(v).name for k, v in self.outside.items()},
             "drafts": self.drafts}), "utf-8")

    @staticmethod
    def load(ws: Workspace, d: Path) -> "TurnRecord":
        data = json.loads((d / "record.json").read_text("utf-8"))
        r = TurnRecord(ws, data["turn"])
        # backups always sit under the record's own folder, which may have moved since
        r.saved = {rel: str(d / "files" / rel) if bak else None for rel, bak in data["saved"].items()}
        r.prescan = {k: None for k in data["prescan"]} if data["had_prescan"] else None
        r.full_snapshot = data["full_snapshot"]
        r.settled = data.get("settled", False)
        r.outside = {k: str(d / "outside" / name) for k, name in (data.get("outside") or {}).items()}
        r.drafts = data.get("drafts") or []
        return r

    def undo(self):
        """Put back what the turn changed. Whatever undo replaces or removes goes to the trash
        (.shotgun/trash/undo-turnNNNN), so edits made after the turn are never lost."""
        trash = self.ws.meta / "trash" / f"undo-turn{self.turn:04d}"
        restored, removed, blocked = [], [], []

        def to_trash(full: Path, rel: str, created=True):
            dest = trash / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_dir():
                shutil.rmtree(dest)
            elif dest.exists():
                dest.unlink()
            shutil.move(str(full), str(dest))
            if created:
                removed.append(rel)

        if self.prescan is not None and self.full_snapshot and not self.settled:   # records from older versions
            for rel in self.ws.scan():
                if rel not in self.prescan and rel not in self.saved:
                    to_trash(self.ws.root / rel, rel)
        for rel, bak in self.saved.items():
            full = self.ws.root / rel
            if bak is None:
                if full.exists():
                    to_trash(full, rel)
                continue
            b = Path(bak)
            if full.is_file() and b.is_file() and filecmp.cmp(full, b, shallow=False):
                on_disk = full.resolve()
                if on_disk.name != full.name:   # renamed in letter case only (Windows): rename it back
                    on_disk.rename(full)
                    restored.append(rel)
                continue                       # already as it was
            if full.exists():
                to_trash(full, rel, created=False)
            full.parent.mkdir(parents=True, exist_ok=True)
            if b.is_dir():
                shutil.copytree(bak, full)
            else:
                shutil.copy2(bak, full)
            restored.append(rel)
        for n, (key, bak) in enumerate(self.outside.items(), 1):
            full, b = Path(key), Path(bak)
            if not b.is_file():
                continue
            try:
                if full.is_file() and filecmp.cmp(full, b, shallow=False):
                    continue
            except OSError:
                pass
            try:
                if full.exists():
                    (trash / "outside").mkdir(parents=True, exist_ok=True)
                    shutil.copy2(full, trash / "outside" / f"{n}_{full.name}")
                shutil.copy2(b, full)
                restored.append(key)
            except OSError:                 # in use, most likely open in Office: keep the earlier version for the user
                kept = trash / "outside" / f"earlier_{n}_{full.name}"
                kept.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(b, kept)
                blocked.append((key, str(kept)))
        removed += self._undo_drafts()
        shutil.rmtree(self.dir, ignore_errors=True)
        return restored, removed, blocked

    def _undo_drafts(self) -> list[str]:
        """Deletes the turn's Outlook drafts (to Deleted Items), unless they were sent."""
        if not self.drafts:
            return []
        from . import outlook
        from .errors import ActionError
        try:
            done = outlook.call({"op": "delete", "ids": self.drafts}).get("done") or []
        except ActionError as e:
            return [f'Outlook draft "{d.get("subject", "")}" (left: {e})' for d in self.drafts]
        if isinstance(done, dict):
            done = [done]
        return [f'Outlook draft "{x.get("subject", "")}"' + (f" (left: {x['error']})" if x.get("error") else
                                                             " (moved to Deleted Items)") for x in done]


def undo_last(ws: Workspace):
    snaps = ws.meta / "snapshots"
    dirs = sorted(d for d in snaps.glob("turn*") if (d / "record.json").exists()) if snaps.exists() else []
    if not dirs:
        return None
    rec = TurnRecord.load(ws, dirs[-1])
    restored, removed, blocked = rec.undo()
    ws.drop_history(rec.turn)
    return rec.turn, restored, removed, blocked


def prune_snapshots(ws: Workspace, keep=20):
    snaps = ws.meta / "snapshots"
    if snaps.exists():
        for d in sorted(snaps.glob("turn*"))[:-keep]:
            shutil.rmtree(d, ignore_errors=True)
    out = ws.meta / OUT_DIR
    if out.exists():        # saved outputs of the last `keep` turns
        turns = sorted({f.name[:8] for f in out.glob("turn*.txt")})
        for f in out.glob("turn*.txt"):
            if f.name[:8] in turns[:-keep]:
                f.unlink(missing_ok=True)
