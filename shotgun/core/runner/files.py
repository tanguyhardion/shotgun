"""Read-only actions on files: READ, LIST, GLOB, GREP."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from ..constants import IMAGE_EXT, LEGACY_EXT, OFFICE_EXT, SKIP_DIRS
from ..errors import ActionError
from ..extract import extract_lines
from ..protocol import Action
from ..text import human_size, read_text_file, truthy
from .base import int_attr


class FileActions:
    def do_read(self, a, rec):
        if not a.path:
            return self._read_many(a)
        full = self.ws.resolve(a.path, must_exist=True, allow_out=True)
        if full.is_dir():
            return self.do_list(Action("LIST", {"path": a.path}), rec)
        lines, desc = extract_lines(full)
        off = int_attr(a, "offset", 1, lo=1)
        lim = int_attr(a, "limit", self.s.read_limit, lo=1, hi=5000)
        sel = lines[off - 1: off - 1 + lim]
        end = off + len(sel) - 1
        head = f"{desc}; {len(lines)} lines"
        if not lines or (len(lines) == 1 and not lines[0]):
            return True, head + "\n(empty file)"
        if not sel:
            return False, f"{head}; offset {off} is past the end"
        head += f"; showing {off}-{end}"
        body = "\n".join(f"{n:>6}\t{l[:2000]}" for n, l in enumerate(sel, off))
        more = f"\n... {len(lines) - end} more lines (READ with offset={end + 1})" if end < len(lines) else ""
        return True, f"{head}\n{body}{more}"

    def _read_many(self, a):
        """READ pattern="...": every matching file, a slice of each, in one action."""
        files = self._matches(a.attrs["pattern"])
        if not files:
            raise ActionError(f"no files match {a.attrs['pattern']}")
        cap = 20
        per = int_attr(a, "limit", 150, lo=1, hi=5000)
        parts = []
        for f in files[:cap]:
            rel = self.ws.rel(f)
            try:
                _, out = self.do_read(Action("READ", {"path": rel, "limit": str(per)}), None)
            except ActionError as e:
                out = f"(can't read: {e})"
            parts.append(f"=== {rel}: {out}")
        extra = f"\n=== ... {len(files) - cap} more files match; narrow the pattern" if len(files) > cap else ""
        return True, f"{len(files)} file(s) match, {per} lines each at most\n" + "\n\n".join(parts) + extra

    def _matches(self, pattern: str) -> list[Path]:
        """Workspace files matching a glob pattern, skipping tool folders; newest first."""
        hits = []
        for f in self.ws.root.glob(pattern.replace("\\", "/")):
            rel = f.relative_to(self.ws.root)
            if f.is_file() and not any(p.lower() in SKIP_DIRS for p in rel.parts):
                hits.append(f)
        hits.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return hits

    def do_list(self, a, rec):
        base = self.ws.resolve(a.attrs.get("path", "."), must_exist=True)
        depth = int_attr(a, "depth", 2, lo=1, hi=6)
        out, cap = [], 400
        for dirpath, dirnames, filenames in os.walk(base):
            d = Path(dirpath)
            lvl = len(d.relative_to(base).parts)
            dirnames[:] = sorted(x for x in dirnames if x.lower() not in SKIP_DIRS)
            if lvl >= depth:
                if dirnames:
                    out.append("  " * lvl + f"({len(dirnames)} more folders inside)")
                dirnames[:] = []
            if d != base:
                out.append("  " * (lvl - 1) + d.name + "/")
            for f in sorted(filenames):
                try:
                    size = (d / f).stat().st_size
                except OSError:
                    size = 0
                out.append("  " * lvl + f"{f}  ({human_size(size)})")
            if len(out) > cap:
                out = out[:cap] + ["... (listing cut; use GLOB to narrow down)"]
                break
        return True, f"{self.ws.rel(base)}/\n" + ("\n".join(out) or "(empty folder)")

    def do_glob(self, a, rec):
        hits = self._matches(a.attrs["pattern"])
        lines = [f"{self.ws.rel(f)}  ({human_size(f.stat().st_size)})" for f in hits[:200]]
        extra = f"\n... {len(hits) - 200} more" if len(hits) > 200 else ""
        return True, (f"{len(hits)} file(s), newest first\n" + "\n".join(lines) + extra) if hits else "no matches"

    def do_grep(self, a, rec):
        flags = re.I if truthy(a.attrs.get("i", "false")) else 0
        try:
            rx = re.compile(a.attrs["pattern"], flags)
        except re.error as e:
            raise ActionError(f"bad regex: {e}")
        pat = a.attrs.get("glob", "**/*").replace("\\", "/")
        ctx = int_attr(a, "context", 0, lo=0, hi=10)
        cap = 200
        out, nmatch, nfiles, office, unread, late = [], 0, 0, 0, [], 0
        budget = time.monotonic() + 20       # seconds spent extracting Office and PDF text, at most
        for f in self.ws.root.glob(pat):
            rel = f.relative_to(self.ws.root)
            ext = f.suffix.lower()
            if (not f.is_file() or any(p.lower() in SKIP_DIRS for p in rel.parts)
                    or ext in IMAGE_EXT | LEGACY_EXT or f.name.startswith("~$")):
                continue
            size = f.stat().st_size
            if ext in OFFICE_EXT:       # the lines of READ's text extract, so the numbers match READ's
                if size > 50_000_000:
                    continue
                if time.monotonic() > budget:
                    late += 1
                    continue
                try:
                    lines, _ = extract_lines(f)
                except Exception:
                    unread.append(rel.as_posix())
                    continue
            else:
                if size > 5_000_000:
                    continue
                try:
                    text, _, _ = read_text_file(f)
                except (ActionError, OSError):
                    continue
                lines = text.split("\n")
            hits = [n for n, l in enumerate(lines) if rx.search(l)][:cap - nmatch]
            if not hits:
                continue
            nfiles += 1
            nmatch += len(hits)
            office += ext in OFFICE_EXT
            name, shown = rel.as_posix(), -1
            for n in hits:      # like grep -n -C: "file:12: match", "file-11- context", "--" between groups
                lo, hi = max(n - ctx, shown + 1), min(n + ctx, len(lines) - 1)
                if ctx and out and (shown < 0 or lo > shown + 1):
                    out.append("--")
                for k in range(lo, hi + 1):
                    sep = ":" if k == n or rx.search(lines[k]) else "-"
                    out.append(f"{name}{sep}{k + 1}{sep} {lines[k].strip()[:300]}")
                shown = hi
            if nmatch >= cap:
                out.append(f"... (stopped at {cap} matches)")
                break
        notes = []
        if office:
            notes.append("(in Word, Excel, PowerPoint and PDF files, line numbers are those of READ's text extract)")
        if late:
            notes.append(f"(skipped {late} Office/PDF file(s): extracting text took too long; narrow it with glob=)")
        if unread:
            notes.append(f"(couldn't extract text from: {', '.join(unread[:10])}" + (" ..." if len(unread) > 10 else "")
                         + "; READ one to see why)")
        res = f"{nmatch} match(es) in {nfiles} file(s)\n" + "\n".join(out) if out else "no matches"
        return True, "\n".join([res] + notes)
