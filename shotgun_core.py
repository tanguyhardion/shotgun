"""Shotgun core: parse action blocks written by a web AI, run them in a workspace
folder, snapshot what they change, and format the results to paste back.

No GUI code here, so it can be tested on its own. Standard library only; Office
and PDF libraries are used when installed.
"""
from __future__ import annotations

import base64
import codecs
import difflib
import filecmp
import hashlib
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MARKER = "### SHOTGUN"            # clipboard text starting with this is ours: never parsed
# the app was called Sidecar: its clipboard text is still ours, and its folder is migrated
OWN_MARKERS = (MARKER, "### SIDECAR")
SHOTGUN_DIR = ".shotgun"
OUT_DIR = "out"                   # .shotgun/out: full text of results cut short; the one part READ may open
MEMORY_FILE = "SHOTGUN.md"        # project memory: added to the session message, kept up to date by the AI
OLD_DIR = ".sidecar"
SKIP_DIRS = {SHOTGUN_DIR, OLD_DIR, ".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode"}
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
# change nothing in the workspace
READ_ONLY = {"READ", "LIST", "GLOB", "GREP", "SKILL", "TODO", "ASK", "PLAN", "OUTPUT", "DIFF"}
BLOCK_ACTIONS = {"WRITE", "EDIT", "PS", "PY", "TODO", "ASK", "PLAN"}
LINE_ACTIONS = {"READ", "LIST", "GLOB", "GREP", "DELETE", "ATTACH", "SKILL", "OUTPUT", "STOP",
                "MOVE", "COPY", "MKDIR", "DIFF"}
ALL_ACTIONS = BLOCK_ACTIONS | LINE_ACTIONS
INTERACTIVE = {"ASK", "PLAN"}     # need the user: a block with one never runs on its own
REQUIRED = {"READ": "path", "WRITE": "path", "EDIT": "path", "DELETE": "path",
            "ATTACH": "path", "GLOB": "pattern", "GREP": "pattern", "SKILL": "name", "ASK": "question",
            "STOP": "id", "MOVE": "path", "COPY": "path", "MKDIR": "path"}
OFFICE_EXT = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm", ".pdf"}
LEGACY_EXT = {".doc", ".xls", ".ppt"}
PICTURE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}     # ATTACH pastes these into the chat
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
TODO_MAX = 30                     # items in the task list
ASK_MAX = 8                       # options in a question
BG_MAX = 5                        # background processes running at once, per workspace
HISTORY_KEEP = 100                # turns kept in .shotgun/history.json, for the hand-off


@dataclass
class Settings:
    max_output_chars: int = 12000      # per action, before head/tail truncation
    max_total_chars: int = 60000       # whole results message
    memory_chars: int = 8000           # SHOTGUN.md shown in the session message
    default_timeout: int = 120         # seconds, PS and PY
    max_timeout: int = 1800
    snapshot_limit_mb: int = 200       # full-workspace snapshot before scripts, if smaller
    read_limit: int = 400              # default lines per READ
    powershell: str = "powershell"     # or "pwsh"


class ParseError(Exception):
    pass


class ActionError(Exception):
    pass


@dataclass
class Action:
    kind: str
    attrs: dict
    body: str = ""
    edits: list = field(default_factory=list)   # [(old, new), ...]
    line: int = 0
    answer: str | None = None   # ASK: the user's answer; PLAN: the user's note on approving (set before the turn runs)

    @property
    def options(self) -> list[str]:
        """ASK: the choices, one per body line ("- " or "1. " in front is dropped)."""
        out = []
        for l in self.body.split("\n"):
            t = re.sub(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?", "", l).strip()
            if t:
                out.append(t[:200])
        return out

    @property
    def path(self):
        return self.attrs.get("path")

    def label(self) -> str:
        if self.kind == "TODO":
            items = parse_todo(self.body)
            done = sum(1 for i in items if i["state"] == "done")
            return f"TODO  {done}/{len(items)} done" if items else "TODO  (clear the list)"
        if self.kind == "ASK":
            return f"ASK  {self.attrs['question'][:80]}"
        if self.kind == "PLAN":
            first = next((l.strip().lstrip("#").strip() for l in self.body.splitlines() if l.strip()), "")
            return f"PLAN  {(self.attrs.get('title') or first)[:80]}"
        if self.kind == "OUTPUT" and not self.attrs.get("id"):
            return "OUTPUT  (all background processes)"
        if self.kind in ("PS", "PY"):
            first = next((l.strip() for l in self.body.splitlines() if l.strip()), "")
            return f"{self.kind}  {first[:70]}"
        main = (self.attrs.get("path") or self.attrs.get("pattern") or self.attrs.get("name")
                or self.attrs.get("id") or ".")
        extra = " ".join(f"{k}={v}" for k, v in self.attrs.items() if k not in ("path", "pattern", "name", "id"))
        return f"{self.kind}  {main}" + (f"  ({extra})" if extra else "")


class ActionList(list):
    """A parsed block: its actions, plus the options on its @@ACTIONS line."""
    keep_going = False


# --------------------------------------------------------------------------- parsing

ATTR_RE = re.compile(r'(\w+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|(\S+))')
ACTIONS_RE = re.compile(r"@@ACTIONS(?:\s+(\w+\s*=.*))?$", re.I)     # the block's first line, with options


def parse_attrs(s: str) -> dict:
    attrs = {}
    for m in ATTR_RE.finditer(s):
        val = next(g for g in (m.group(2), m.group(3), m.group(4)) if g is not None)
        attrs[m.group(1).lower()] = val
    return attrs


def _parse_edit_body(body: list[str], line: int) -> list:
    pairs, old, new, mode = [], None, None, None
    for l in body:
        tag = l.strip().upper()
        if tag == "@@OLD":
            if mode == "new":
                pairs.append(("\n".join(old), "\n".join(new)))
            old, new, mode = [], None, "old"
        elif tag == "@@NEW":
            if mode != "old":
                raise ParseError(f"line {line}: @@NEW without a preceding @@OLD in EDIT")
            new, mode = [], "new"
        elif mode == "old":
            old.append(l)
        elif mode == "new":
            new.append(l)
        elif l.strip():
            raise ParseError(f"line {line}: EDIT content must start with @@OLD")
    if mode == "old":
        raise ParseError(f"line {line}: EDIT has @@OLD but no @@NEW")
    if mode == "new":
        pairs.append(("\n".join(old), "\n".join(new)))
    if not pairs:
        raise ParseError(f"line {line}: EDIT needs at least one @@OLD / @@NEW pair")
    for old_text, _ in pairs:
        if not old_text.strip():
            raise ParseError(f"line {line}: an @@OLD section is empty (use WRITE to create files)")
    return pairs


def looks_like_block(text: str) -> bool:
    """True when the text holds what is meant as an action block: a line that is exactly @@ACTIONS whose
    next meaningful line is an @@ line (an action, or @@DONE). The clipboard watcher only reacts to that,
    so copying ordinary text, Shotgun's own output, or prose that mentions @@ACTIONS does nothing."""
    if not text or text.lstrip().startswith(OWN_MARKERS):
        return False
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for i, l in enumerate(lines):
        if not ACTIONS_RE.match(l.strip()):
            continue
        for nxt in lines[i + 1:]:
            s = nxt.strip()
            if not s or s.startswith(("#", "```", "~~~")):
                continue
            if re.match(r"@@[A-Za-z]+\b", s):
                return True
            break
    return False


def parse(text: str):
    """Return a list of Actions, or None when the text holds no action block.
    Raises ParseError for a malformed block."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start = next((i for i, l in enumerate(lines) if ACTIONS_RE.match(l.strip())), None)
    if start is None:
        return None
    actions, i = ActionList(), start + 1
    opts = parse_attrs(ACTIONS_RE.match(lines[start].strip()).group(1) or "")
    actions.keep_going = _truthy(opts.get("keep_going", "false"))
    while True:
        if i >= len(lines):
            raise ParseError("found @@ACTIONS but no @@DONE: the block looks cut off")
        s = lines[i].strip()
        if not s or s.startswith("#") or s.startswith("```") or s.startswith("~~~"):
            i += 1
            continue
        if s.upper() == "@@DONE":
            break
        m = re.match(r"@@([A-Za-z]+)\b(.*)$", s)
        if not m:
            raise ParseError(f"line {i + 1}: expected an @@ACTION line, got: {s[:80]}")
        kind = m.group(1).upper()
        if kind not in ALL_ACTIONS:
            raise ParseError(f"line {i + 1}: unknown action @@{kind} "
                             f"(valid: {', '.join(sorted(ALL_ACTIONS))})")
        act = Action(kind, parse_attrs(m.group(2)), line=i + 1)
        i += 1
        if kind in BLOCK_ACTIONS:
            body = []
            while True:
                if i >= len(lines):
                    raise ParseError(f"line {act.line}: @@{kind} has no closing @@END")
                if lines[i].strip() == "@@END":
                    i += 1
                    break
                body.append(lines[i])
                i += 1
            if kind == "EDIT":
                act.edits = _parse_edit_body(body, act.line)
            else:
                act.body = "\n".join(body)
            if kind in ("PS", "PY") and not act.body.strip():
                raise ParseError(f"line {act.line}: @@{kind} has an empty script")
            if kind == "PLAN" and not act.body.strip():
                raise ParseError(f"line {act.line}: @@PLAN is empty: write the plan between @@PLAN and @@END")
            if kind == "ASK" and len(act.options) > ASK_MAX:
                raise ParseError(f"line {act.line}: @@ASK has {len(act.options)} options; give at most {ASK_MAX}")
        need = REQUIRED.get(kind)
        if kind == "READ" and act.attrs.get("pattern"):
            need = None
        if need and not act.attrs.get(need):
            raise ParseError(f'line {act.line}: @@{kind} needs {need}="..."'
                             + (' (or pattern="..." to read several files)' if kind == "READ" else ""))
        if kind in ("MOVE", "COPY") and not act.attrs.get("to"):
            raise ParseError(f'line {act.line}: @@{kind} needs to="..." (where the file or folder goes)')
        actions.append(act)
    if not actions:
        raise ParseError("the action block is empty")
    plans = [a for a in actions if a.kind == "PLAN"]
    if len(plans) > 1:
        raise ParseError(f"line {plans[1].line}: one @@PLAN per block")
    if plans:
        doing = next((a for a in actions if a.kind not in READ_ONLY), None)
        if doing:
            raise ParseError(f"line {doing.line}: @@{doing.kind} can't be in the same block as @@PLAN: a plan is "
                             "approved before anything changes. Send the plan (with read-only actions at most), "
                             "wait for the approval, then do the work in the next block")
    return actions


def needs_user(actions) -> bool:
    """A block with a question or a plan waits for the user whatever the approval mode."""
    return any(a.kind in INTERACTIVE for a in actions)


# --------------------------------------------------------------------------- task list

TODO_RE = re.compile(r"^\s*(?:[-*]\s+|\d+[.)]\s+)?(?:\[([ xX>~-])\]\s*)?(.*?)\s*$")
TODO_MARK = {"todo": "[ ]", "doing": "[>]", "done": "[x]"}


def parse_todo(body: str) -> list[dict]:
    """The lines of a @@TODO block: "[ ] to do", "[>] in progress", "[x] done" (a bare line is to do)."""
    items = []
    for line in body.split("\n"):
        m = TODO_RE.match(line)
        if not m or not m.group(2):
            continue
        box = (m.group(1) or " ").lower()
        state = "done" if box == "x" else "doing" if box in ">~-" else "todo"
        items.append({"text": m.group(2)[:200], "state": state})
    return items


def format_todo(todo: dict) -> str:
    items = todo.get("items") or []
    done = sum(1 for i in items if i["state"] == "done")
    head = f"Task list ({done}/{len(items)} done)" + (f", goal: {todo['goal']}" if todo.get("goal") else "")
    return head + "\n" + "\n".join(f"{TODO_MARK[i['state']]} {i['text']}" for i in items)


def load_todo(ws) -> dict:
    """{"goal": str, "items": [{"text", "state"}]}; empty when there's no list."""
    try:
        d = json.loads((ws.meta / "todo.json").read_text("utf-8"))
        return {"goal": d.get("goal", ""), "items": list(d.get("items", []))}
    except (OSError, ValueError, AttributeError):
        return {"goal": "", "items": []}


def todo_open(todo: dict) -> bool:
    return any(i["state"] != "done" for i in todo.get("items") or [])


# --------------------------------------------------------------------------- workspace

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


# --------------------------------------------------------------------------- text files

def read_text_file(path: Path):
    """Return (text with \\n newlines, encoding, newline). Raises ActionError if binary."""
    return decode_text(path.read_bytes(), path.name)


def decode_text(data: bytes, name: str):
    """read_text_file for bytes already read (a backup, a file from git)."""
    if data.startswith(codecs.BOM_UTF8):
        enc = "utf-8-sig"
    elif data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
        enc = "utf-16"
    else:
        if b"\x00" in data[:8192]:
            raise ActionError(f"{name} is a binary file ({len(data):,} bytes); use PY to work with it")
        enc = "utf-8"
    try:
        text = data.decode(enc)
    except UnicodeDecodeError:
        enc = "cp1252"
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            enc, text = "latin-1", data.decode("latin-1")
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), enc, newline


def write_text_file(path: Path, text: str, enc="utf-8", newline="\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode(enc))


# --------------------------------------------------------------------------- extraction for READ

def _zip_xml_text(path: Path, member_re: str, para_tag: str, text_tag: str, label: str):
    lines = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(member_re, n)),
                       key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)])
        for n in names:
            xml = z.read(n).decode("utf-8", "replace")
            if label:
                lines.append(f"== {label} {re.search(r'(\d+)', n.split('/')[-1]).group(1)} ==")
            for chunk in re.split(rf"</{para_tag}>", xml):
                t = "".join(re.findall(rf"<{text_tag}(?:\s[^>]*)?>([^<]*)</{text_tag}>", chunk))
                if t.strip():
                    lines.append(_unescape(t))
    return lines


def _unescape(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
             .replace("&apos;", "'").replace("&amp;", "&"))


def _docx_lines(path):
    if importlib.util.find_spec("docx"):
        try:
            return _docx_lines_lib(path)
        except Exception as e:
            lines = _zip_xml_text(path, r"word/document\.xml", "w:p", "w:t", "")
            return lines, f"Word text extract from raw XML (python-docx couldn't open it: {e}; read-only view)"
    return (_zip_xml_text(path, r"word/document\.xml", "w:p", "w:t", ""),
            "Word text extract from raw XML (python-docx not installed; read-only view)")


def _docx_lines_lib(path):
    import docx
    d = docx.Document(str(path))
    lines = []
    for i, p in enumerate(d.paragraphs):
        if p.text.strip():
            lines.append(f"[p{i} {p.style.name}] {p.text}")
    for ti, t in enumerate(d.tables):
        lines.append(f"== table {ti} ({len(t.rows)}x{len(t.columns)}) ==")
        for ri, row in enumerate(t.rows):
            lines.append(f"[t{ti} r{ri}] " + " | ".join(c.text.replace("\n", " / ") for c in row.cells))
    return lines, "Word text extract via python-docx (read-only view; [pN] = doc.paragraphs[N])"


def _xlsx_lines(path):
    if not importlib.util.find_spec("openpyxl"):
        return (["(openpyxl is not installed: pip install openpyxl)"]
                + _zip_xml_text(path, r"xl/sharedStrings\.xml", "si", "t", ""),
                "Excel: shared strings only, openpyxl missing")
    import openpyxl
    wf = openpyxl.load_workbook(str(path), read_only=True)
    wv = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    lines = []
    for name in wf.sheetnames:
        sf, sv = wf[name], wv[name]
        lines.append(f"== sheet '{name}' (dims {sf.calculate_dimension()}) ==")
        for rf, rv in zip(sf.iter_rows(), sv.iter_rows()):
            cells = []
            for cf, cv in zip(rf, rv):
                if cf.value is None or not hasattr(cf, "coordinate"):
                    continue
                if isinstance(cf.value, str) and cf.value.startswith("="):
                    shown = "not calculated yet" if cv.value is None else f"={cv.value}"
                    cells.append(f"{cf.coordinate}: {cf.value} [{shown}]")
                else:
                    cells.append(f"{cf.coordinate}: {cf.value}")
            if cells:
                lines.append("  ".join(cells))
    wf.close()
    wv.close()
    return lines, "Excel extract via openpyxl (read-only view; formulas shown with [=cached value])"


def _pptx_lines(path):
    if importlib.util.find_spec("pptx"):
        try:
            return _pptx_lines_lib(path)
        except Exception as e:
            lines = _zip_xml_text(path, r"ppt/slides/slide\d+\.xml", "a:p", "a:t", "slide")
            return lines, f"PowerPoint text extract from raw XML (python-pptx couldn't open it: {e}; read-only view)"
    return (_zip_xml_text(path, r"ppt/slides/slide\d+\.xml", "a:p", "a:t", "slide"),
            "PowerPoint text extract from raw XML (python-pptx not installed; read-only view)")


def _pptx_lines_lib(path):
    import pptx
    prs = pptx.Presentation(str(path))
    lines = []
    for si, s in enumerate(prs.slides, 1):
        lines.append(f"== slide {si} (layout: {s.slide_layout.name}) ==")
        for sh in s.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                lines.append(f"[{sh.name}] " + sh.text_frame.text.replace("\n", " / "))
            elif getattr(sh, "has_table", False) and sh.has_table:
                for r in sh.table.rows:
                    lines.append(f"[{sh.name} table] " + " | ".join(c.text for c in r.cells))
            else:
                lines.append(f"[{sh.name}] ({sh.shape_type})")
        if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip():
            lines.append("notes: " + s.notes_slide.notes_text_frame.text.replace("\n", " / "))
    return lines, "PowerPoint extract via python-pptx (read-only view)"


def _pdf_lines(path):
    for mod in ("pdfplumber", "fitz", "pypdf"):
        if not importlib.util.find_spec(mod):
            continue
        lines = []
        if mod == "pdfplumber":
            import pdfplumber
            with pdfplumber.open(str(path)) as pdf:
                pages = [(p.extract_text() or "") for p in pdf.pages]
        elif mod == "fitz":
            import fitz
            with fitz.open(str(path)) as doc:
                pages = [p.get_text() for p in doc]
        else:
            import pypdf
            pages = [(p.extract_text() or "") for p in pypdf.PdfReader(str(path)).pages]
        for n, t in enumerate(pages, 1):
            lines.append(f"== page {n} ==")
            lines.extend(l for l in t.splitlines() if l.strip())
        return lines, f"PDF text extract via {mod} ({len(pages)} pages; read-only view)"
    raise ActionError("no PDF library installed (pip install pypdf or pdfplumber)")


def extract_lines(path: Path):
    """Return (lines, description) for READ."""
    ext = path.suffix.lower()
    if ext in (".docx", ".docm"):
        return _docx_lines(path)
    if ext in (".xlsx", ".xlsm"):
        return _xlsx_lines(path)
    if ext in (".pptx", ".pptm"):
        return _pptx_lines(path)
    if ext == ".pdf":
        return _pdf_lines(path)
    if ext in LEGACY_EXT:
        raise ActionError(f"{ext} is a legacy binary format; convert a copy first: open it in Office "
                          "through COM and SaveAs docx/xlsx/pptx (or LibreOffice: soffice --headless --convert-to)")
    if ext in IMAGE_EXT:
        size = path.stat().st_size
        desc = f"image, {size:,} bytes"
        if importlib.util.find_spec("PIL"):
            from PIL import Image
            with Image.open(path) as im:
                desc += f", {im.width}x{im.height} px, mode {im.mode}"
        raise ActionError(desc + " (Shotgun can't show images to you; ATTACH it to have the user upload it)")
    text, enc, nl = read_text_file(path)
    return text.split("\n"), f"text ({enc}, {'CRLF' if nl == chr(13) + chr(10) else 'LF'})"


# --------------------------------------------------------------------------- snapshots / undo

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


# --------------------------------------------------------------------------- processes

def python_exe() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def _clean_clixml(err: str) -> str:
    if not err.lstrip().startswith("#< CLIXML"):
        return err
    parts = re.findall(r'<S S="Error">(.*?)</S>', err, re.S)
    text = "".join(parts).replace("_x000D__x000A_", "\n").replace("_x000A_", "\n")
    return _unescape(text)


def run_process(cmd, cwd, timeout, env=None):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    t0 = time.time()
    p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=env, creationflags=flags)
    timed_out = False
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=flags)
        else:
            p.kill()
        out, err = p.communicate()
    dec = lambda b: b.decode("utf-8", "replace").replace("\r\n", "\n")
    return p.returncode, dec(out), _clean_clixml(dec(err)), time.time() - t0, timed_out


# --------------------------------------------------------------------------- git

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"     # git's empty tree: the base before a first commit


def git(ws, *args, timeout=20, text=True):
    """Run git in the workspace. Returns (code, stdout, stderr), or None when git isn't installed.
    stdout is bytes with text=False."""
    exe = shutil.which("git")
    if not exe:
        return None
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        p = subprocess.run([exe, "-c", "core.quotepath=off", *args], cwd=str(ws.root), env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.SubprocessError):
        return None
    dec = lambda b: b.decode("utf-8", "replace").replace("\r\n", "\n")
    return p.returncode, dec(p.stdout) if text else p.stdout, dec(p.stderr)


def in_git_repo(ws) -> bool:
    """A .git folder (or file, for worktrees) in the workspace or above it."""
    return any((d / ".git").exists() for d in (ws.root, *ws.root.parents))


def git_section(ws) -> str:
    """The session message's Git section: branch, uncommitted changes, last commits. Empty when the
    workspace isn't in a Git repository."""
    if not in_git_repo(ws):
        return ""
    r = git(ws, "status", "--short", "--branch", "--", ".")
    if r is None:
        return "The workspace is in a Git repository, but git isn't installed: Shotgun can't show its state."
    code, out, err = r
    if code != 0:
        return f"The workspace looks like a Git repository, but git status failed: {truncate(err.strip(), 300)}"
    lines = out.rstrip("\n").split("\n")
    branch = lines[0][3:] if lines and lines[0].startswith("## ") else "?"
    changes = [l for l in lines[1:] if l.strip()]
    top = git(ws, "rev-parse", "--show-toplevel", "--show-prefix")
    parts = []
    if top and top[0] == 0:
        root, _, prefix = top[1].partition("\n")
        if prefix.strip():
            parts.append(f"Repository: {Path(root.strip())} (the workspace is its folder {prefix.strip().rstrip('/')})")
    parts.append(f"Branch: {branch.replace('...', ', tracking ')}")
    if changes:
        more = f"\n... {len(changes) - 30} more" if len(changes) > 30 else ""
        parts.append(f"Uncommitted changes ({len(changes)}; git status --short):\n" + "\n".join(changes[:30]) + more)
    else:
        parts.append("No uncommitted changes.")
    log = git(ws, "log", "-5", "--format=%h %s (%cr)", "--", ".")
    if log and log[0] == 0 and log[1].strip():
        parts.append("Last commits:\n" + log[1].rstrip())
    return "\n".join(parts)


class Background:
    """Processes started by PS/PY background=true. They outlive the turn that starts them, not
    Shotgun: stop_all() runs when the app closes. Output goes to .shotgun/out/bg_<id>.log, which
    READ can open."""

    def __init__(self):
        self._procs: dict[tuple[str, str], dict] = {}   # (workspace root, id) -> entry

    def _key(self, ws, pid: str):
        return (str(ws.root).lower(), pid.lower())

    def entries(self, ws) -> list[dict]:
        root = str(ws.root).lower()
        return [e for (r, _), e in self._procs.items() if r == root]

    def get(self, ws, pid: str) -> dict | None:
        return self._procs.get(self._key(ws, pid))

    def new_id(self, ws, name: str | None) -> str:
        if name:
            pid = re.sub(r"[^\w.-]+", "-", name.strip())[:40].strip("-.") or "bg"
            e = self.get(ws, pid)
            if e and e["proc"].poll() is None:
                raise ActionError(f'a background process named "{pid}" is still running: '
                                  f'@@STOP id="{pid}" first, or pick another name')
            return pid
        n = 1
        while self.get(ws, f"bg{n}"):
            n += 1
        return f"bg{n}"

    def start(self, ws, pid: str, cmd, label: str, env=None) -> dict:
        running = [e for e in self.entries(ws) if e["proc"].poll() is None]
        if len(running) >= BG_MAX:
            raise ActionError(f"{len(running)} background processes are already running "
                              f"({', '.join(e['id'] for e in running)}); @@STOP one first")
        d = ws.meta / OUT_DIR
        d.mkdir(exist_ok=True)
        log = d / f"bg_{pid}.log"
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        with open(log, "wb") as f:      # the child keeps its own handle
            proc = subprocess.Popen(cmd, cwd=str(ws.root), stdin=subprocess.DEVNULL, stdout=f,
                                    stderr=subprocess.STDOUT, env=env, creationflags=flags)
        e = {"id": pid, "label": label, "proc": proc, "log": log, "start": time.time(), "end": None,
             "pos": 0, "stopped": ""}
        self._procs[self._key(ws, pid)] = e
        return e

    @staticmethod
    def status(e) -> str:
        code = e["proc"].poll()
        if code is None:
            return f"running for {_secs(time.time() - e['start'])} (pid {e['proc'].pid})"
        if e["end"] is None:
            e["end"] = time.time()
        how = f"stopped by {e['stopped']}" if e["stopped"] else f"exited with code {code}"
        return f"{how} after {_secs(e['end'] - e['start'])}"

    @staticmethod
    def wait(e, secs: float, until: re.Pattern | None = None) -> bool:
        """Wait until the process ends, `until` matches its new output, or secs pass. True if it matched."""
        t_end = time.time() + secs
        while True:
            if until and until.search(Background.peek(e)):
                return True
            if e["proc"].poll() is not None or time.time() >= t_end:
                return bool(until and until.search(Background.peek(e)))
            time.sleep(0.2)

    @staticmethod
    def peek(e) -> str:
        """The output since the last take(), without moving on."""
        try:
            with open(e["log"], "rb") as f:
                f.seek(e["pos"])
                return f.read().decode("utf-8", "replace").replace("\r\n", "\n")
        except OSError:
            return ""

    @staticmethod
    def take(e) -> str:
        """The output since the last take()."""
        try:
            with open(e["log"], "rb") as f:
                f.seek(e["pos"])
                data = f.read()
        except OSError:
            return ""
        e["pos"] += len(data)
        return data.decode("utf-8", "replace").replace("\r\n", "\n")

    @staticmethod
    def kill(e, by: str = "the AI"):
        p = e["proc"]
        if p.poll() is None:
            e["stopped"] = by
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                p.kill()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass

    def stop(self, ws, pid: str, by: str = "the user") -> bool:
        e = self.get(ws, pid)
        if not e or e["proc"].poll() is not None:
            return False
        self.kill(e, by)
        return True

    def stop_all(self):
        for e in list(self._procs.values()):
            self.kill(e, "Shotgun closing")

    def summary(self, ws) -> list[dict]:
        """For the page: [{id, label, running, status}], newest first."""
        out = []
        for e in sorted(self.entries(ws), key=lambda e: -e["start"]):
            out.append({"id": e["id"], "label": e["label"], "running": e["proc"].poll() is None,
                        "status": self.status(e)})
        return out


BACKGROUND = Background()       # one per app: processes outlive the Runner of the turn that started them


def _secs(s: float) -> str:
    s = int(s)
    return f"{s}s" if s < 60 else f"{s // 60}m {s % 60:02d}s" if s < 3600 else f"{s // 3600}h {s % 3600 // 60:02d}m"


# --------------------------------------------------------------------------- running actions

def truncate(s: str, limit: int, saved: str | None = None) -> str:
    """Keep the head and tail of s. With saved (the workspace-relative path of a file holding all of s),
    the cut says which lines are missing and how to READ them."""
    if len(s) <= limit:
        return s
    head, tail = s[: int(limit * 0.6)], s[-int(limit * 0.4):]
    cut = f"{len(s) - len(head) - len(tail):,} characters cut by Shotgun"
    if saved:
        total = s.count("\n") + 1
        first = head.count("\n") + 1                       # the line the cut starts in
        last = total - tail.count("\n")                     # the line the tail starts in
        missing = max(1, last - first + 1)
        fits = max(20, int(limit * 0.9 / (len(s) / total + 8)))    # lines one READ result can show
        cut += (f"; full output ({total} lines) saved: READ path=\"{saved}\" offset={first} "
                f"limit={min(missing, fits)}")
        if missing > fits:
            cut += f", then the next offset, up to line {last}"
    return f"{head}\n... [{cut}] ...\n{tail}"


def _diff(old: str, new: str, name: str, max_lines=80) -> str:
    d = list(difflib.unified_diff(old.split("\n"), new.split("\n"), f"a/{name}", f"b/{name}",
                                  lineterm="", n=2))
    if len(d) > max_lines:
        d = d[:max_lines] + [f"... ({len(d) - max_lines} more diff lines)"]
    return "\n".join(d)


def _int(a: Action, key, default, lo=None, hi=None):
    try:
        v = int(a.attrs.get(key, default))
    except ValueError:
        raise ActionError(f"{key} must be a number")
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _truthy(v) -> bool:
    return str(v).lower() in ("1", "true", "yes", "y")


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


class Runner:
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

    # ---- each action returns (ok, output)
    def do_read(self, a, rec):
        if not a.path:
            return self._read_many(a)
        full = self.ws.resolve(a.path, must_exist=True, allow_out=True)
        if full.is_dir():
            return self.do_list(Action("LIST", {"path": a.path}), rec)
        lines, desc = extract_lines(full)
        off = _int(a, "offset", 1, lo=1)
        lim = _int(a, "limit", self.s.read_limit, lo=1, hi=5000)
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
        per = _int(a, "limit", 150, lo=1, hi=5000)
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
        depth = _int(a, "depth", 2, lo=1, hi=6)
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
                out.append("  " * lvl + f"{f}  ({_human(size)})")
            if len(out) > cap:
                out = out[:cap] + ["... (listing cut; use GLOB to narrow down)"]
                break
        return True, f"{self.ws.rel(base)}/\n" + ("\n".join(out) or "(empty folder)")

    def do_glob(self, a, rec):
        hits = self._matches(a.attrs["pattern"])
        lines = [f"{self.ws.rel(f)}  ({_human(f.stat().st_size)})" for f in hits[:200]]
        extra = f"\n... {len(hits) - 200} more" if len(hits) > 200 else ""
        return True, (f"{len(hits)} file(s), newest first\n" + "\n".join(lines) + extra) if hits else "no matches"

    def do_grep(self, a, rec):
        flags = re.I if _truthy(a.attrs.get("i", "false")) else 0
        try:
            rx = re.compile(a.attrs["pattern"], flags)
        except re.error as e:
            raise ActionError(f"bad regex: {e}")
        pat = a.attrs.get("glob", "**/*").replace("\\", "/")
        ctx = _int(a, "context", 0, lo=0, hi=10)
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
        diff = _diff(old, content, self.ws.rel(full)) if old is not None else ""
        return True, f"overwrote {self.ws.rel(full)} ({n} lines)" + (f"\n{diff}" if diff else "\n(no changes)")

    def do_edit(self, a, rec):
        full = self.ws.resolve(a.path, must_exist=True)
        if full.suffix.lower() in OFFICE_EXT:
            raise ActionError(f"EDIT works on text files; change {full.suffix} files with PY")
        text, enc, nl = read_text_file(full)
        new, count = apply_edits(text, a.edits, _truthy(a.attrs.get("all", "false")))
        rec.save(full)
        write_text_file(full, new, enc, nl)
        return True, f"OK, {count} replacement(s) in {self.ws.rel(full)}\n{_diff(text, new, self.ws.rel(full))}"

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
        if dest == src and str(dest) != str(src) and a.kind == "MOVE":
            return src, dest                    # same file, other letter case: a rename on Windows
        if dest == src:
            raise ActionError(f"{self.ws.rel(src)} is already there")
        if src in dest.parents:
            raise ActionError(f"can't {a.kind.lower()} a folder into itself")
        if dest.exists():
            if not _truthy(a.attrs.get("overwrite", "false")):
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
            what = _human(dest.stat().st_size)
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

    def do_diff(self, a, rec):
        since = a.attrs.get("since")
        path = a.attrs.get("path", ".")
        base = self.ws.resolve(path, must_exist=False)
        if since is None and in_git_repo(self.ws):
            r = self._git_diff(base)
            if r is not None:
                return r
            note = "(git isn't installed, so this shows Shotgun's backups instead)\n"
        else:
            note = ""
        return True, note + self._backup_diff(base, since)

    def _git_diff(self, base: Path):
        """Uncommitted changes against the last commit, plus new files git doesn't track yet."""
        rel = self.ws.rel(base)
        head = git(self.ws, "rev-parse", "--verify", "-q", "HEAD")
        if head is None:
            return None
        ref = "HEAD" if head[0] == 0 else EMPTY_TREE
        r = git(self.ws, "diff", ref, "--name-status", "--no-renames", "--relative", "--", rel)
        if r[0] != 0:
            raise ActionError(f"git diff failed: {truncate(r[2].strip(), 500)}")
        entries = []
        for l in r[1].splitlines():
            st, _, f = l.partition("\t")
            if f:
                entries.append((st[:1], f))
        un = git(self.ws, "ls-files", "--others", "--exclude-standard", "--", rel)
        entries += [("A", f) for f in (un[1].splitlines() if un and un[0] == 0 else []) if f.strip()]
        prefix = git(self.ws, "rev-parse", "--show-prefix")[1].strip()
        items = []
        for st, f in entries:
            old = None
            if st not in ("A", "?") and ref == "HEAD":
                g = git(self.ws, "show", f"HEAD:{prefix}{f}", text=False)
                old = g[1] if g and g[0] == 0 else None
            items.append((f, old, None if st == "D" else self.ws.root / f))
        what = "since the last commit" if ref == "HEAD" else "(no commits yet)"
        return True, self._diff_report(f"uncommitted changes in {rel} {what} (git)", items)

    def _backup_diff(self, base: Path, since) -> str:
        """Changes since the start of this chat (or turn `since`), from Shotgun's undo backups."""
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
        for d in dirs:
            try:
                r = TurnRecord.load(self.ws, d)
            except (OSError, ValueError, KeyError):
                continue
            if r.turn < first:
                continue
            oldest = r.turn if oldest is None else oldest
            if r.prescan is not None and not r.full_snapshot:
                notes.append(f"turn {r.turn} ran a script in a workspace too big to back up: its changes aren't shown")
            for rel, bak in r.saved.items():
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
                    out.append(f"--- {rel}: binary, {_human(len(old)) + ' -> ' if old is not None else ''}"
                               f"{_human(new.stat().st_size)}")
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
                out.append(("(text extract) " if ext in OFFICE_EXT else "") + _diff(old_text, new_text, rel, max_lines))
        return "\n".join(out)

    def do_attach(self, a, rec):
        full = self.ws.resolve(a.path, must_exist=True)
        if full.is_dir():
            raise ActionError(f"{a.path} is a folder: ATTACH one file")
        msg = self.attach_cb(full) if self.attach_cb else None
        return True, msg if isinstance(msg, str) else \
            f"showed {self.ws.rel(full)} to the user to attach to the chat; wait for the upload"

    def do_skill(self, a, rec):
        names = list_skills()
        name = a.attrs["name"].strip().lower()
        d = (SKILLS_DIR / name).resolve()
        if name not in names or SKILLS_DIR.resolve() not in d.parents:
            raise ActionError(f"no skill named '{name}'. Available: {', '.join(names) or 'none installed'}")
        f = (d / a.attrs.get("file", "SKILL.md")).resolve()
        if d not in f.parents or not f.is_file():
            raise ActionError(f"no file {a.attrs.get('file')} in skill {name}")
        files = sorted(p.relative_to(d).as_posix() for p in d.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        text, _, _ = read_text_file(f)
        head = (f"skill '{name}', file {f.relative_to(d).as_posix()}\n"
                f"skill folder (absolute; run its scripts from PY/PS with this path): {d}\n"
                f"files: {', '.join(files[:80])}\n"
                "NOTE: skill guides were written for Linux. On this Windows machine: use `python` not `python3`; "
                "Python's zipfile instead of `zip`/`unzip` (repack Office files with the snippet from your Shotgun "
                "instructions, no folder entries); PowerShell instead of bash. scripts/office/soffice.py and "
                "xlsx/scripts/recalc.py do NOT work on Windows (they need Unix sockets): where the guide uses "
                "LibreOffice (recalculate, convert, render to PDF), use Microsoft Office through COM as your Shotgun "
                "instructions describe (LibreOffice only if it's listed under 'This computer' and Office isn't). "
                "Other Python helper scripts (validate.py, merge_runs.py, comment.py, slide_text.py, the pdf form "
                "scripts) work. docx-js / pptxgenjs need Node.js, which you can't install: if it's missing, use "
                "python-docx / python-pptx. Install nothing but pip packages.\n"
                "----\n")
        return True, head + text

    def do_todo(self, a, rec):
        items = parse_todo(a.body)
        if len(items) > TODO_MAX:
            raise ActionError(f"the task list has {len(items)} items; keep it to {TODO_MAX} (merge small steps)")
        old = load_todo(self.ws)
        goal = a.attrs.get("goal", old["goal"] if items else "").strip()[:300]
        if not items:
            (self.ws.meta / "todo.json").unlink(missing_ok=True)
            return True, "task list cleared"
        if sum(1 for i in items if i["state"] == "doing") > 1:
            note = "\n(note: keep one item in progress [>] at a time)"
        else:
            note = ""
        (self.ws.meta / "todo.json").write_text(json.dumps({"goal": goal, "items": items}), "utf-8")
        return True, "saved. " + format_todo({"goal": goal, "items": items}) + note

    def do_ask(self, a, rec):
        if a.answer is None or not a.answer.strip():
            return False, ("the user didn't answer (this Shotgun window can't show questions): "
                           "ask it in your reply instead")
        return True, f"The user answered: {a.answer.strip()}"

    def do_plan(self, a, rec):
        # it runs only once the user approved it: rejecting the block sends rejection_message(plan=True)
        note = (a.answer or "").strip()
        return True, ("The user APPROVED the plan." + (f"\nUser's note: {note}" if note else "")
                      + "\nCarry it out now, starting in your next block; keep the task list current.")

    def _script(self, a, rec, cmd, ext):
        note = rec.before_script(self.s.snapshot_limit_mb)
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        if _truthy(a.attrs.get("background", "false")):
            return self._start_background(a, cmd, env, note)
        timeout = _int(a, "timeout", self.s.default_timeout, lo=1, hi=self.s.max_timeout)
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
        return code == 0 and not timed_out, "\n".join(parts)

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
                d = _diff(old, new, rel, max_lines)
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
        matched = self.bg.wait(e, _int(a, "wait", 3, lo=0, hi=120), until)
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
        matched = self.bg.wait(e, _int(a, "wait", 0, lo=0, hi=120), until)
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

    # ---- turn
    def run_turn(self, actions, turn: int, progress=None):
        rec = TurnRecord(self.ws, turn)
        handlers = {"READ": self.do_read, "LIST": self.do_list, "GLOB": self.do_glob, "GREP": self.do_grep,
                    "WRITE": self.do_write, "EDIT": self.do_edit, "DELETE": self.do_delete,
                    "ATTACH": self.do_attach, "PS": self.do_ps, "PY": self.do_py, "SKILL": self.do_skill,
                    "TODO": self.do_todo, "ASK": self.do_ask, "PLAN": self.do_plan, "OUTPUT": self.do_output,
                    "STOP": self.do_stop, "MOVE": self.do_move, "COPY": self.do_copy, "MKDIR": self.do_mkdir,
                    "DIFF": self.do_diff}
        self._changed = []
        self._shadow = {}           # rel -> text after this turn's last change to it, for script diffs
        done = []                   # (label, status) for the history
        keep_going = getattr(actions, "keep_going", False)
        blocks, failed = [], []
        for i, a in enumerate(actions, 1):
            # after a failure, read-only actions still run (they can't depend on a change that didn't
            # happen); changes and scripts are skipped unless the block says keep_going=true
            if failed and not keep_going and a.kind not in READ_ONLY:
                blocks.append(f"[{i}] {a.label()}  -> SKIPPED (action {failed[0]} failed)")
                done.append((a.label(), "SKIPPED"))
                continue
            if progress:
                progress(f"Running {i}/{len(actions)}: {a.label()}")
            self._where = (turn, i)
            n_changed = len(self._changed)
            try:
                ok, out = handlers[a.kind](a, rec)
            except ActionError as e:
                ok, out = False, str(e)
            except Exception as e:  # unexpected: report it to the AI rather than crash
                ok, out = False, f"{type(e).__name__}: {e}"
            status = "ok" if ok else "FAILED"
            done.append((a.label(), status))
            if ok and a.kind in ("WRITE", "EDIT", "DELETE"):
                try:
                    self._changed.append(self.ws.rel(self.ws.resolve(a.path)))
                except ActionError:
                    pass
            if a.kind not in ("PS", "PY"):     # a later script's diff starts from what this action left
                for rel in self._changed[n_changed:]:
                    self._shadow[rel] = self._text_of(self.ws.root / rel)
            # scripts cut stdout and stderr themselves; leave room for both plus the summary lines
            limit = (45000 if a.kind == "SKILL" else 30000 if a.kind == "READ" and not a.path
                     else self.s.max_output_chars * 2 if a.kind in ("PS", "PY", "OUTPUT", "STOP", "DIFF")
                     else self.s.max_output_chars)
            blocks.append(f"[{i}] {a.label()}  -> {status}\n{self._spill(out, limit)}")
            if not ok:
                failed.append(i)
        rec.persist()
        prune_snapshots(self.ws)
        ran = len(actions) - sum(1 for b in blocks if "  -> SKIPPED (" in b)
        what = (f"action {failed[0]} failed" if len(failed) == 1
                else f"actions {', '.join(map(str, failed))} failed" if failed else "all ok")
        summary = f"{ran}/{len(actions)} actions ran, {what}"
        # the task list rides along with every result while it has open items, so long tasks stay on track
        todo = load_todo(self.ws)
        if todo_open(todo) and not any(a.kind == "TODO" for a in actions):
            blocks.append("### " + format_todo(todo) + "\n(update it with @@TODO as you go)")
        changed = list(dict.fromkeys(self._changed))
        try:
            self.ws.add_history({"turn": turn, "time": time.strftime("%Y-%m-%d %H:%M"), "summary": summary,
                                 "actions": done, "changed": changed[:200]})
        except OSError:
            pass
        text = (f"{MARKER} RESULTS (turn {turn}: {summary})\n\n" + "\n\n".join(blocks)
                + "\n\n### END RESULTS: continue with the next @@ACTIONS block, or, if the task is done, "
                  "reply to the user with a summary and no block.")
        self._where = (turn, 0)
        text = self._spill(text, self.s.max_total_chars)
        self._where = None
        self._log(turn, actions, text)
        return text, rec, not failed

    def _log(self, turn, actions, results):
        with open(self.ws.meta / "log.md", "a", encoding="utf-8") as f:
            f.write(f"\n\n## Turn {turn}  {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    + "\n".join(f"- {a.label()}" for a in actions) + f"\n\n```\n{results}\n```\n")


def _human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# --------------------------------------------------------------------------- previews and messages

def preview(ws: Workspace, a: Action) -> str:
    """What the user sees before approving an action."""
    try:
        if a.kind == "WRITE":
            full = ws.resolve(a.path)
            content = a.body + ("\n" if a.body and not a.body.endswith("\n") else "")
            if full.exists():
                try:
                    old, _, _ = read_text_file(full)
                    return f"OVERWRITE {ws.rel(full)}\n\n" + (_diff(old, content, ws.rel(full), 400) or "(no changes)")
                except ActionError:
                    return f"OVERWRITE binary file {ws.rel(full)}"
            return f"CREATE {ws.rel(full)}\n\n{content}"
        if a.kind == "EDIT":
            full = ws.resolve(a.path, must_exist=True)
            text, _, _ = read_text_file(full)
            new, count = apply_edits(text, a.edits, _truthy(a.attrs.get("all", "false")))
            return f"EDIT {ws.rel(full)}: {count} replacement(s)\n\n{_diff(text, new, ws.rel(full), 400)}"
        if a.kind in ("PS", "PY"):
            lang = "PowerShell" if a.kind == "PS" else "Python"
            if _truthy(a.attrs.get("background", "false")):
                return f"RUN {lang} in the background (until stopped or Shotgun closes)\n\n{a.body}"
            t = a.attrs.get("timeout", "default")
            return f"RUN {lang} in the workspace (timeout {t})\n\n{a.body}"
        if a.kind == "ASK":
            multi = " (several answers allowed)" if _truthy(a.attrs.get("multi", "false")) else ""
            return f"QUESTION{multi}: {a.attrs['question']}\n\n" + "\n".join(a.options)
        if a.kind == "PLAN":
            return f"PLAN: {a.label()[len('PLAN'):].strip()}\n\n{a.body.strip()}"
        if a.kind == "STOP":
            return f"STOP background process {a.attrs['id']}"
        if a.kind == "DELETE":
            return f"DELETE {a.path}  (moved to .shotgun/trash; undo-able)"
        if a.kind in ("MOVE", "COPY"):
            src, dest = Runner(ws)._target(a)          # the same checks as running it: WILL FAIL if refused
            what = "folder" if src.is_dir() else "file"
            over = "  (replaces the existing one; undo-able)" if dest.exists() and dest != src else "  (undo-able)"
            return f"{a.kind} {what} {ws.rel(src)}  to  {ws.rel(dest)}{over}"
        if a.kind == "MKDIR":
            full = ws.resolve(a.path)
            if full.exists() and not full.is_dir():
                raise ActionError(f"{a.path} is a file")
            return f"MKDIR {ws.rel(full)}" + ("  (already exists)" if full.is_dir() else "")
        if a.kind == "ATTACH":
            if Path(a.path).suffix.lower() in PICTURE_EXT:
                return (f"ATTACH {a.path}: the picture goes into the chat with the results (pasted before them, "
                        "or with Copy picture)")
            return f"ATTACH {a.path}: Explorer will open with the file selected, for you to upload to the chat"
        if a.kind == "TODO":
            items = parse_todo(a.body)
            goal = a.attrs.get("goal", "")
            return ("TASK LIST" + (f": {goal}" if goal else "") + "\n\n"
                    + "\n".join(f"{TODO_MARK[i['state']]} {i['text']}" for i in items))
        return f"{a.kind} (read-only)\n\n" + "\n".join(f"{k} = {v}" for k, v in a.attrs.items())
    except ActionError as e:
        return f"{a.kind} {a.path or ''}\n\nWILL FAIL: {e}"


def parse_error_message(e: Exception) -> str:
    return (f"{MARKER} RESULTS (nothing ran)\n\nShotgun could not read your action block: {e}\n"
            "Fix it and send the whole block again. Format reminder: a line @@ACTIONS, then actions, then a "
            "line @@DONE; WRITE/EDIT/PS/PY end with a line @@END; EDIT uses @@OLD / @@NEW sections.")


def rejection_message(feedback: str, plan: bool = False) -> str:
    fb = feedback.strip() or "(no reason given)"
    if plan:
        return (f"{MARKER} RESULTS (nothing ran)\n\nThe user did NOT approve your plan yet, so nothing was run.\n"
                f"User's feedback: {fb}\nRevise the plan and send it again as a new @@PLAN (or ask what's unclear).")
    return (f"{MARKER} RESULTS (nothing ran)\n\nThe user REJECTED this action block, so nothing was "
            f"run or changed.\nUser's feedback: {fb}\nAdjust your plan and send a new block.")


def undo_message(turn, restored, removed) -> str:
    return (f"{MARKER} NOTE: the user undid turn {turn}. Restored: {', '.join(restored) or 'nothing'}. "
            f"Removed (created in that turn): {', '.join(removed) or 'nothing'}. "
            "Re-read any file before editing it.")


# --------------------------------------------------------------------------- session prompt / context

def find_soffice():
    p = shutil.which("soffice")
    if p:
        return p
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        c = Path(base) / "LibreOffice" / "program" / "soffice.exe"
        if c.exists():
            return str(c)
    return None


OFFICE_APPS = (("Word", "Word.Application"), ("Excel", "Excel.Application"), ("PowerPoint", "PowerPoint.Application"))


def find_office() -> str | None:
    """The Microsoft Office apps registered for COM automation, e.g. "Word, Excel, PowerPoint (16)"."""
    try:
        import winreg
    except ImportError:
        return None
    found, ver = [], ""
    for name, progid in OFFICE_APPS:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\CLSID"))
        except OSError:
            continue
        found.append(name)
        try:
            ver = ver or winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, progid + r"\CurVer").rsplit(".", 1)[-1]
        except OSError:
            pass
    return f"{', '.join(found)}{f' ({ver})' if ver else ''}" if found else None


def list_skills() -> list[str]:
    if not SKILLS_DIR.is_dir():
        return []
    return sorted(d.name.lower() for d in SKILLS_DIR.iterdir() if (d / "SKILL.md").is_file())


def skills_summary() -> str:
    lines = []
    for name in list_skills():
        text = (SKILLS_DIR / name / "SKILL.md").read_text("utf-8", "replace")
        m = re.search(r"^description:\s*(.+)$", text, re.M)
        desc = (m.group(1).strip().strip('"') if m else "")[:220]
        lines.append(f"- {name}: {desc}")
    if not lines:
        return "- (no skills installed; work from the tips above)"
    return "\n".join(lines)


def detect_environment(settings: Settings | None = None) -> str:
    s = settings or Settings()
    libs = [("docx", "python-docx"), ("openpyxl", "openpyxl"), ("pptx", "python-pptx"),
            ("pdfplumber", "pdfplumber"), ("pypdf", "pypdf"), ("fitz", "PyMuPDF (fitz)"),
            ("pandas", "pandas"), ("PIL", "Pillow"), ("reportlab", "reportlab"),
            ("matplotlib", "matplotlib"), ("pdf2image", "pdf2image"), ("win32com", "pywin32 (win32com)")]
    have = [n for m, n in libs if importlib.util.find_spec(m)]
    missing = [n for m, n in libs if not importlib.util.find_spec(m)]
    ps_ver = "unknown"
    try:
        code, out, _, _, _ = run_process([s.powershell, "-NoProfile", "-NonInteractive", "-Command",
                                          "$PSVersionTable.PSVersion.ToString()"], Path.cwd(), 15)
        ps_ver = out.strip() or ps_ver
    except OSError:
        pass
    tools = {"Microsoft Office (COM)": find_office(), "LibreOffice (soffice)": find_soffice(), "pandoc": shutil.which("pandoc"),
             "pdftoppm (Poppler)": shutil.which("pdftoppm"), "tesseract (OCR)": shutil.which("tesseract"),
             "git": shutil.which("git"), "Node.js": shutil.which("node")}
    return "\n".join([
        f"- OS: Windows {platform.release()} (build {platform.version()}). No Linux tools, no WSL.",
        f"- PowerShell {ps_ver} ({s.powershell}.exe)",
        f"- Python {platform.python_version()} at {python_exe()}",
        f"- Python libraries installed: {', '.join(have) or 'none'}",
        f"- Not installed: {', '.join(missing) or 'none'}",
        "- Other tools: " + "; ".join(f"{k}: {v if v else 'not found'}" for k, v in tools.items()),
    ])


def workspace_map(ws: Workspace, depth=2) -> str:
    _, out = Runner(ws).do_list(Action("LIST", {"path": ".", "depth": str(depth)}), None)
    return truncate(out, 6000)


def project_memory(ws: Workspace, settings: Settings | None = None) -> str:
    """SHOTGUN.md at the workspace root, for the session message: what the AI should know about this
    project in every chat. Empty when there's none."""
    f = ws.root / MEMORY_FILE
    if not f.is_file():
        return ""
    try:
        text, _, _ = read_text_file(f)
    except (ActionError, OSError):
        return ""
    limit = (settings or Settings()).memory_chars
    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + (f"\n... [cut at {limit:,} characters: READ {MEMORY_FILE} for the rest, "
                                        "and make it shorter]")
    return text


def build_instructions(template_path: Path) -> tuple[str, str]:
    """The part of the session prompt that doesn't depend on the workspace or the machine: it can be
    saved once as a web AI's agent/project instructions. Returns (text, version). The version is a
    hash of the text, so it changes whenever the template or the installed skills do."""
    t = template_path.read_text("utf-8").replace("{{SKILLS}}", skills_summary())
    version = "v" + hashlib.sha1(t.encode("utf-8")).hexdigest()[:6]
    return t.replace("{{VERSION}}", version).rstrip() + "\n", version


def build_session_header(ws: Workspace, version: str, settings: Settings | None = None,
                         handoff: str = "") -> str:
    """What changes per chat: pasted at the start of each chat, before the task. With handoff (see
    build_handoff), the chat carries on a task from an earlier one."""
    end = handoff or ("If the user gave you a task together with this message, start on it. "
                      'Otherwise reply "Ready." and wait for the task.')
    return "\n".join([
        f"{MARKER} SESSION (instructions version {version})",
        f"Workspace folder: {ws.root}",
        "",
        "## This computer",
        detect_environment(settings),
        "",
        "## Workspace: top levels",
        workspace_map(ws),
        "",
        *(["## Git", g, ""] if (g := git_section(ws)) else []),
        f"## Project memory ({MEMORY_FILE})",
        project_memory(ws, settings) or f"(none yet: create {MEMORY_FILE} when you learn something "
                                          "worth keeping for the next chats)",
        "",
        end,
    ])


def build_handoff(ws: Workspace, version: str, settings: Settings | None = None, max_turns=15) -> str:
    """A session message for a new chat that carries on this chat's task: the goal and task list,
    the files changed, and what the last turns did. For when a chat's context fills up."""
    todo = load_todo(ws)
    turns = ws.chat_turns()
    changed = list(dict.fromkeys(f for t in turns for f in t.get("changed", [])))
    lines = ["## Continuing a task from an earlier chat",
             "This chat carries on a task from an earlier chat with Shotgun that ran out of room. You don't have "
             "its results: READ again what you need, and don't redo work that's done. Carry on with the next step "
             "in your first reply. If the task isn't clear from what's below, ask the user."]
    lines.append(format_todo(todo) if todo.get("items") else "Task list: none was kept.")
    if changed:
        more = f" (+{len(changed) - 40} more)" if len(changed) > 40 else ""
        lines.append(f"Files changed in that chat: {', '.join(changed[:40])}{more}")
    if turns:
        lines.append(f"Its last turns ({len(turns)} in all):" if len(turns) > max_turns else "Its turns:")
        for t in turns[-max_turns:]:
            acts = t.get("actions", [])
            shown = "; ".join(f"{label}{'' if st == 'ok' else ' ' + st.split(' ')[0]}" for label, st in acts[:6])
            more = f"; +{len(acts) - 6} more" if len(acts) > 6 else ""
            lines.append(f"- turn {t['turn']}: {truncate(shown, 400)}{more}")
    else:
        lines.append("No turns were run in that chat.")
    return build_session_header(ws, version, settings, handoff="\n".join(lines))


def build_session_prompt(ws: Workspace, template_path: Path, settings: Settings | None = None) -> str:
    """Instructions and session header in one message, for a chat with no saved instructions."""
    text, version = build_instructions(template_path)
    return text + "\n" + build_session_header(ws, version, settings)


def build_context(ws: Workspace, files, max_lines=3000) -> str:
    parts = [f"{MARKER} CONTEXT: files from the workspace, shared by the user (line numbers are not part "
             "of the files; paths are relative to the workspace)."]
    for f in files:
        full = Path(f).resolve()
        rel = ws.rel(full)
        try:
            lines, desc = extract_lines(full)
            shown = lines[:max_lines]
            body = "\n".join(f"{n:>6}\t{l[:2000]}" for n, l in enumerate(shown, 1))
            more = f"\n... {len(lines) - max_lines} more lines (READ with offset={max_lines + 1})" \
                if len(lines) > max_lines else ""
            parts.append(f"=== FILE: {rel}  [{desc}; {len(lines)} lines] ===\n{body}{more}")
        except (ActionError, OSError) as e:
            parts.append(f"=== FILE: {rel} ===\n(could not extract text: {e})")
    return "\n\n".join(parts) + "\n\n### END CONTEXT"
