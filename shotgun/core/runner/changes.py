"""Actions that change files: WRITE, EDIT, DELETE, MOVE, COPY, MKDIR. Each saves what it touches
first (rec.save), so the turn can be undone."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from ..constants import IMAGE_EXT, LEGACY_EXT, OFFICE_EXT, OLD_DIR, SHOTGUN_DIR
from ..errors import ActionError
from ..text import human_size, read_text_file, truthy, unified_diff, write_text_file


def apply_edits(text: str, edits, replace_all=False):
    count = 0
    for k, (old, new) in enumerate(edits, 1):
        n = text.count(old)
        if n == 0:
            raise ActionError(f"edit {k}: the @@OLD text was not found." + _edit_hint(text, old))
        if n > 1 and not replace_all:
            raise ActionError(f"edit {k}: the @@OLD text appears {n} times; include more surrounding "
                              "lines to make it unique, or add all=true")
        text = text.replace(old, new) if replace_all else text.replace(old, new, 1)
        count += n if replace_all else 1
    return text, count


def _edit_hint(text: str, old: str) -> str:
    norm = lambda s: "\n".join(l.strip() for l in s.split("\n"))
    if norm(old) in norm(text):
        return " The text exists with different indentation/whitespace; copy it exactly from READ output."
    first = next((l.strip() for l in old.split("\n") if l.strip()), "")
    for n, l in enumerate(text.split("\n"), 1):
        if first and first in l:
            return f" Its first line appears at line {n}; READ around there and copy the text exactly."
    if re.match(r"^\s*\d+\t", old):
        return " Don't include READ's line-number prefixes in @@OLD."
    return " READ the file again; it may have changed."


class ChangeActions:
    def do_write(self, a, rec):
        full = self.ws.resolve(a.path)
        if full.suffix.lower() in OFFICE_EXT | LEGACY_EXT | IMAGE_EXT:
            raise ActionError(f"WRITE is for text files; create {full.suffix} files with PY")
        if full.is_dir():
            raise ActionError(f"{a.path} is a folder")
        enc, nl, old, existed = a.attrs.get("encoding", "utf-8"), "\n", None, full.exists()
        if existed:
            try:
                old, enc0, nl = read_text_file(full)
                enc = a.attrs.get("encoding", "utf-8" if enc0 in ("cp1252", "latin-1") else enc0)
            except ActionError:
                pass
        if "newline" in a.attrs:
            nl = "\r\n" if a.attrs["newline"].lower() == "crlf" else "\n"
        content = a.body + ("\n" if a.body and not a.body.endswith("\n") else "")
        rec.save(full)
        try:
            write_text_file(full, content, enc, nl)
        except LookupError:
            raise ActionError(f"unknown encoding {enc}")
        n = content.count("\n")
        if not existed:
            return True, f"created {self.ws.rel(full)} ({n} lines)"
        diff = unified_diff(old, content, self.ws.rel(full)) if old is not None else ""
        return True, f"overwrote {self.ws.rel(full)} ({n} lines)" + (f"\n{diff}" if diff else "\n(no changes)")

    def do_edit(self, a, rec):
        full = self.ws.resolve(a.path, must_exist=True)
        if full.suffix.lower() in OFFICE_EXT:
            raise ActionError(f"EDIT works on text files; change {full.suffix} files with PY")
        text, enc, nl = read_text_file(full)
        new, count = apply_edits(text, a.edits, truthy(a.attrs.get("all", "false")))
        rec.save(full)
        write_text_file(full, new, enc, nl)
        return True, f"OK, {count} replacement(s) in {self.ws.rel(full)}\n{unified_diff(text, new, self.ws.rel(full))}"

    def do_delete(self, a, rec):
        full = self.ws.resolve(a.path, must_exist=True)
        if full == self.ws.root:
            raise ActionError("can't delete the workspace itself")
        rec.save(full)
        dest = self.ws.meta / "trash" / f"turn{rec.turn:04d}" / self.ws.rel(full)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(full), str(dest))
        return True, f"moved {self.ws.rel(full)} to Shotgun's trash (undo-able)"

    def _target(self, a):
        """MOVE and COPY: the source and where it ends up. A `to` that is an existing folder means
        into that folder, as on the command line."""
        src = self.ws.resolve(a.path, must_exist=True)
        if src == self.ws.root:
            raise ActionError(f"can't {a.kind.lower()} the workspace itself")
        dest = self.ws.resolve(a.attrs["to"])
        if dest.is_dir() and dest != src:
            dest = self.ws.resolve(self.ws.rel(dest / src.name))
        if dest == src and a.kind == "MOVE":
            # same file, other letter case: a rename on Windows. resolve() gives the name on disk, so
            # take the new spelling from what was asked
            name = Path(a.attrs["to"].strip().strip('"').replace("\\", "/").rstrip("/")).name
            if name and name != src.name and name.lower() == src.name.lower():
                return src, src.with_name(name)
        if dest == src:
            raise ActionError(f"{self.ws.rel(src)} is already there")
        if src in dest.parents:
            raise ActionError(f"can't {a.kind.lower()} a folder into itself")
        if dest.exists():
            if not truthy(a.attrs.get("overwrite", "false")):
                raise ActionError(f"{self.ws.rel(dest)} already exists; add overwrite=true to replace it")
            if dest.is_dir() != src.is_dir():
                raise ActionError(f"{self.ws.rel(dest)} is a {'folder' if dest.is_dir() else 'file'}; "
                                  f"can't replace it with a {'folder' if src.is_dir() else 'file'}")
        return src, dest

    def _make_parent(self, rec, full: Path):
        """Create full's missing parent folders, recording the topmost so undo removes them all."""
        top = next((d for d in reversed(full.parents) if self.ws.root in d.parents and not d.exists()), None)
        if top is not None:
            rec.save(top)
        full.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _remove(full: Path):
        if full.is_dir():
            shutil.rmtree(full)
        elif full.exists():
            full.unlink()

    def do_move(self, a, rec):
        src, dest = self._target(a)
        rs, rd = self.ws.rel(src), self.ws.rel(dest)
        rec.save(src)
        if dest != src:
            rec.save(dest)
            self._remove(dest)
            self._make_parent(rec, dest)
        shutil.move(str(src), str(dest))
        self._changed += [rs, rd]
        return True, f"moved {rs} to {rd}" + (" (undo-able)" if src.is_dir() else "")

    def do_copy(self, a, rec):
        src, dest = self._target(a)
        rd = self.ws.rel(dest)
        rec.save(dest)
        self._remove(dest)
        self._make_parent(rec, dest)
        if src.is_dir():
            shutil.copytree(src, dest, ignore=shutil.ignore_patterns(SHOTGUN_DIR, OLD_DIR))
            n = sum(1 for _ in dest.rglob("*") if _.is_file())
            what = f"folder, {n} file(s)"
        else:
            shutil.copy2(src, dest)
            what = human_size(dest.stat().st_size)
        self._changed.append(rd)
        return True, f"copied {self.ws.rel(src)} to {rd} ({what})"

    def do_mkdir(self, a, rec):
        full = self.ws.resolve(a.path)
        if full.is_dir():
            return True, f"{self.ws.rel(full)} already exists"
        if full.exists():
            raise ActionError(f"{self.ws.rel(full)} is a file")
        self._make_parent(rec, full / "x")
        self._changed.append(self.ws.rel(full))
        return True, f"created folder {self.ws.rel(full)}"
