"""Scripts: PS and PY, in the foreground (with a timeout) or the background, and OUTPUT and STOP for
background processes. Scripts aren't confined to the workspace: the user's approval is the safeguard."""
from __future__ import annotations

import base64
import codecs
import filecmp
import os
import re
from pathlib import Path

from .. import outside
from ..constants import OFFICE_EXT, OUT_DIR, SHOTGUN_DIR
from ..errors import ActionError
from ..process import python_exe, run_process
from ..risk import script_outside
from ..text import truthy, unified_diff
from .base import int_attr


class ScriptActions:
    def _script(self, a, rec, cmd, ext):
        known = set(rec.outside)
        note = "\n".join(filter(None, [rec.before_script(self.s.snapshot_limit_mb), self._backup_outside(a, rec)]))
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        if truthy(a.attrs.get("background", "false")):
            return self._start_background(a, cmd, env, note)
        timeout = int_attr(a, "timeout", self.s.default_timeout, lo=1, hi=self.s.max_timeout)
        before = self.ws.scan()
        code, out, err, secs, timed_out = run_process(cmd, self.ws.root, timeout, env)
        after = self.ws.scan()
        created = [r for r in after if r not in before]
        deleted = [r for r in before if r not in after]
        modified = [r for r in after if r in before and after[r] != before[r]]
        parts = [f"exit code {code} in {secs:.1f}s" + (f" (KILLED after {timeout}s timeout)" if timed_out else "")]
        if note:
            parts.append(note)
        if out.strip():
            parts.append("stdout:\n" + self._spill(out.rstrip(), self.s.max_output_chars, "stdout"))
        if err.strip():
            parts.append("stderr:\n" + self._spill(err.rstrip(), self.s.max_output_chars // 2, "stderr"))
        if not out.strip() and not err.strip():
            parts.append("(no output)")
        diffs = self._script_diffs(rec, modified, created)
        if diffs:
            parts.append(diffs)
        self._changed += created + modified + deleted
        changes = [f"{k}: {', '.join(v[:30])}" + (f" (+{len(v) - 30} more)" if len(v) > 30 else "")
                   for k, v in (("created", created), ("modified", modified), ("deleted", deleted)) if v]
        parts.append("workspace changes: " + ("; ".join(changes) if changes else "none"))
        out_changed = self._outside_changes(rec, known)
        if out_changed:
            parts.append("outside the workspace: " + "; ".join(out_changed) + " (backed up: Undo last turn restores them)")
        return code == 0 and not timed_out, "\n".join(parts)

    @staticmethod
    def _outside_changes(rec, known) -> list[str]:
        """The files outside the workspace backed up for this script that it changed or deleted
        (TurnRecord.save_outside), so the results don't read as if nothing changed there."""
        found = []
        for key, bak in rec.outside.items():
            if key in known:
                continue
            if not Path(key).exists():
                found.append(f"deleted {key}")
            else:
                try:
                    same = filecmp.cmp(key, bak, shallow=False)
                except OSError:
                    same = False
                if not same:
                    found.append(f"changed {key}")
        return found[:20]

    ACTIVE_DOC = re.compile(r"(?i)\bActive(Workbook|Document|Presentation|Sheet|Window)\b")

    def _backup_outside(self, a, rec) -> str:
        """Before a script runs, back up the files outside the workspace it names (and the Office
        documents it works on), so Undo can restore them. Answers notes for the AI about what couldn't be."""
        notes, limit = [], self.s.snapshot_limit_mb
        try:
            for name in script_outside(self.ws.root, a, self.s.powershell):
                p = outside.resolve(self.ws.root, name)
                if p and not outside.inside(self.ws.root, p):
                    notes.append(rec.save_outside(p, limit))
            if outside.mentions_office(a.body):
                body = a.body.lower()
                docs = outside.open_documents()
                named = [d for d in docs if re.split(r"[\\/]", d)[-1].lower() in body]
                for doc in (named or (docs[:5] if self.ACTIVE_DOC.search(a.body) else [])):
                    p = outside.local_copy(doc)
                    if p is None:
                        notes.append(f"note: {doc} is open in Office but has no copy on this computer, so it isn't backed "
                                     "up and Undo can't restore it (SharePoint keeps its version history; before a big "
                                     "change, SaveCopyAs a copy into the workspace)")
                    elif not outside.inside(self.ws.root, p):
                        notes.append(rec.save_outside(p, limit))
        except Exception as e:      # a backup that fails must never stop the script
            notes.append(f"note: files outside the workspace couldn't be backed up ({type(e).__name__}); Undo can't restore them")
        return "\n".join(n for n in notes if n)

    def _script_diffs(self, rec, modified, created, max_files=10, max_lines=60) -> str:
        """What a script changed in text, Word, Excel, PowerPoint and PDF files, as diffs. The 'before'
        is the file as the turn's last change left it, else its backup from the start of the turn."""
        for rel in created:
            self._shadow[rel] = self._text_of(self.ws.root / rel)
        out, none, binary = [], [], 0
        for rel in modified:
            full = self.ws.root / rel
            new = self._text_of(full)
            if rel in self._shadow:
                old = self._shadow[rel]
            else:
                bak = rec.saved.get(rel)
                old = self._text_of(Path(bak)) if bak else None
            self._shadow[rel] = new
            if new is None:
                binary += 1
            elif old is None:
                none.append(rel)
            elif old != new and len(out) < max_files:
                d = unified_diff(old, new, rel, max_lines)
                out.append(("(text extract) " if full.suffix.lower() in OFFICE_EXT else "") + d)
            elif old != new:
                none.append(rel)
        if not out and not none:
            return ""
        parts = ["changes in modified files:"] + out if out else []
        if none:
            parts.append(f"not shown (no copy from before, or over {max_files} files): {', '.join(none[:20])}"
                         + (" ..." if len(none) > 20 else ""))
        return "\n".join(parts)

    def _until(self, a):
        if not a.attrs.get("until"):
            return None
        try:
            return re.compile(a.attrs["until"])
        except re.error as e:
            raise ActionError(f"bad until regex: {e}")

    def _bg_report(self, e, matched: bool | None, until) -> str:
        out = self.bg.take(e)
        log = f"{SHOTGUN_DIR}/{OUT_DIR}/{e['log'].name}"
        parts = [f'{e["id"]}: {self.bg.status(e)}']
        if until is not None:
            parts.append(f"until={until.pattern!r}: " + ("matched" if matched else "no match yet"))
        parts.append(("new output:\n" + self._spill(out.rstrip(), self.s.max_output_chars, "bg"))
                     if out.strip() else "(no new output)")
        parts.append(f'full log: READ path="{log}"')
        return "\n".join(parts)

    def _start_background(self, a, cmd, env, note):
        env["PYTHONUNBUFFERED"] = "1"       # print() shows up in the log as it happens
        pid = self.bg.new_id(self.ws, a.attrs.get("name"))
        e = self.bg.start(self.ws, pid, cmd, a.label(), env)
        until = self._until(a)
        matched = self.bg.wait(e, int_attr(a, "wait", 3, lo=0, hi=120), until)
        running = e["proc"].poll() is None
        head = (f'started in the background as id="{pid}"; '
                + ('it is still running: @@OUTPUT id="%s" for more output, @@STOP id="%s" to end it' % (pid, pid)
                   if running else "it has already ended"))
        parts = [head] + ([note] if note else []) + [self._bg_report(e, matched, until)]
        ok = running or e["proc"].returncode == 0
        return ok, "\n".join(parts)

    def do_output(self, a, rec):
        if not a.attrs.get("id"):
            es = sorted(self.bg.entries(self.ws), key=lambda e: e["start"])
            if not es:
                return True, "no background processes (they end when Shotgun closes)"
            return True, "\n".join(f'{e["id"]}: {self.bg.status(e)}  ({e["label"]})' for e in es)
        e = self.bg.get(self.ws, a.attrs["id"])
        if not e:
            known = ", ".join(x["id"] for x in self.bg.entries(self.ws)) or "none"
            raise ActionError(f'no background process "{a.attrs["id"]}" (known: {known}; they end when '
                              "Shotgun closes)")
        until = self._until(a)
        matched = self.bg.wait(e, int_attr(a, "wait", 0, lo=0, hi=120), until)
        return True, self._bg_report(e, matched, until)

    def do_stop(self, a, rec):
        e = self.bg.get(self.ws, a.attrs["id"])
        if not e:
            raise ActionError(f'no background process "{a.attrs["id"]}"')
        was = e["proc"].poll() is None
        if was:
            self.bg.kill(e, "the AI")
        return True, ("stopped. " if was else "it had already ended. ") + self._bg_report(e, None, None)

    def do_py(self, a, rec):
        tmp = self.ws.meta / "tmp"
        tmp.mkdir(exist_ok=True)
        f = tmp / f"turn{rec.turn:04d}_line{a.line}.py"   # kept: a background script still reads it
        f.write_text(a.body + "\n", "utf-8")
        return self._script(a, rec, [python_exe(), "-X", "utf8", str(f)], ".py")

    def do_ps(self, a, rec):
        prelude = ("$ProgressPreference='SilentlyContinue'\n"
                   "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8\n"
                   "$OutputEncoding=[System.Text.Encoding]::UTF8\n")
        script = prelude + a.body
        exe = self.s.powershell
        base = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
        if len(script) < 7000:
            enc = base64.b64encode(script.encode("utf-16-le")).decode()
            cmd = base + ["-EncodedCommand", enc]
        else:
            tmp = self.ws.meta / "tmp"
            tmp.mkdir(exist_ok=True)
            f = tmp / f"turn{rec.turn:04d}_line{a.line}.ps1"
            f.write_bytes(codecs.BOM_UTF8 + script.encode("utf-8"))
            cmd = base + ["-File", str(f)]
        return self._script(a, rec, cmd, ".ps1")
