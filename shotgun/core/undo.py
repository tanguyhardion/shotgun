"""Backups of what each turn changes (.shotgun/snapshots/turnNNNN), and undo."""
from __future__ import annotations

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

    def save(self, full: Path):
        rel = self.ws.rel(full)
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
            self.save(self.ws.root / rel)
        self.full_snapshot = True
        return ""

    def has_changes(self) -> bool:
        return bool(self.saved) or self.prescan is not None

    def persist(self):
        if not self.has_changes():
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "record.json").write_text(json.dumps(
            {"turn": self.turn, "saved": self.saved, "prescan": list(self.prescan or []),
             "had_prescan": self.prescan is not None, "full_snapshot": self.full_snapshot}), "utf-8")

    @staticmethod
    def load(ws: Workspace, d: Path) -> "TurnRecord":
        data = json.loads((d / "record.json").read_text("utf-8"))
        r = TurnRecord(ws, data["turn"])
        # backups always sit under the record's own folder, which may have moved since
        r.saved = {rel: str(d / "files" / rel) if bak else None for rel, bak in data["saved"].items()}
        r.prescan = {k: None for k in data["prescan"]} if data["had_prescan"] else None
        r.full_snapshot = data["full_snapshot"]
        return r

    def undo(self):
        trash = self.ws.meta / "trash" / f"undo-turn{self.turn:04d}"
        restored, removed = [], []

        def to_trash(full: Path, rel: str):
            dest = trash / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(full), str(dest))
            removed.append(rel)

        if self.prescan is not None and self.full_snapshot:
            for rel in self.ws.scan():
                if rel not in self.prescan and rel not in self.saved:
                    to_trash(self.ws.root / rel, rel)
        for rel, bak in self.saved.items():
            full = self.ws.root / rel
            if bak is None:
                if full.exists():
                    to_trash(full, rel)
                continue
            if full.is_dir():
                shutil.rmtree(full)
            elif full.exists():
                full.unlink()
            full.parent.mkdir(parents=True, exist_ok=True)
            if Path(bak).is_dir():
                shutil.copytree(bak, full)
            else:
                shutil.copy2(bak, full)
            restored.append(rel)
        shutil.rmtree(self.dir, ignore_errors=True)
        return restored, removed


def undo_last(ws: Workspace):
    snaps = ws.meta / "snapshots"
    dirs = sorted(d for d in snaps.glob("turn*") if (d / "record.json").exists()) if snaps.exists() else []
    if not dirs:
        return None
    rec = TurnRecord.load(ws, dirs[-1])
    restored, removed = rec.undo()
    return rec.turn, restored, removed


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
