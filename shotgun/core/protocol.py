"""The action block format: @@ACTIONS ... @@DONE, parsed into Actions.
A change here also goes in prompt_template.md (the AI only knows what the prompt says) and the tests."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .constants import (ALL_ACTIONS, ASK_MAX, BLOCK_ACTIONS, INTERACTIVE, OWN_MARKERS, READ_ONLY,
                        REQUIRED)
from .errors import ParseError
from .text import truthy
from .todo import parse_todo


@dataclass
class Action:
    kind: str
    attrs: dict
    body: str = ""
    edits: list = field(default_factory=list)   # [(old, new), ...]
    line: int = 0
    answer: str | None = None   # ASK: the user's answer; PLAN: the user's note on approving (set before the turn runs)
    skipped: bool = False       # ASK: the user chose not to answer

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
        if self.kind == "DRAFT":
            at = self.attrs
            ref = next((f"{k.replace('_', ' ')} {at[k]}" for k in ("reply_to", "reply_all", "forward") if at.get(k)), "")
            what = ref + (f" to {at['to']}" if at.get("to") else "") + (f": {at['subject']}" if at.get("subject") else "")
            return f"DRAFT  {what.strip()[:90]}"
        if self.kind in ("MAIL", "CALENDAR") and not self.attrs.get("id"):
            at = self.attrs
            if self.kind == "CALENDAR":
                main = f"{at.get('from', 'today')} to {at.get('to', '+7 days')}"
                extra = {k: v for k, v in at.items() if k not in ("from", "to")}
            else:
                main = at.get("folder", "inbox")
                extra = {k: v for k, v in at.items() if k != "folder"}
            more = " ".join(f"{k}={v}" for k, v in extra.items())
            return f"{self.kind}  {main}" + (f"  ({more})" if more else "")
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
    title = ""           # @@ACTIONS title="...": the AI's name for the chat
    source = ""          # the block as the AI wrote it, @@ACTIONS to @@DONE, for the chat history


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
    actions.keep_going = truthy(opts.get("keep_going", "false"))
    actions.title = " ".join(opts.get("title", "").split())
    while True:
        if i >= len(lines):
            raise ParseError("found @@ACTIONS but no @@DONE: the block looks cut off")
        s = lines[i].strip()
        if not s or s.startswith("#") or s.startswith("```") or s.startswith("~~~"):
            i += 1
            continue
        if s.upper() == "@@DONE":
            actions.source = "\n".join(lines[start:i + 1])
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
            if kind == "DRAFT" and not act.body.strip():
                raise ParseError(f"line {act.line}: @@DRAFT is empty: write the mail's text between @@DRAFT and @@END")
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
        if kind == "MAIL" and act.attrs.get("save") and not act.attrs.get("id"):
            raise ParseError(f'line {act.line}: @@MAIL save="folder" needs id="..." (the message whose attachments to save)')
        if kind in ("MOVE", "COPY") and not act.attrs.get("to"):
            raise ParseError(f'line {act.line}: @@{kind} needs to="..." (where the file or folder goes)')
        actions.append(act)
    if not actions:
        raise ParseError("the action block is empty")
    plans = [a for a in actions if a.kind == "PLAN"]
    if len(plans) > 1:
        raise ParseError(f"line {plans[1].line}: one @@PLAN per block")
    if plans:
        doing = next((a for a in actions if not is_read_only(a)), None)
        if doing:
            raise ParseError(f"line {doing.line}: @@{doing.kind} can't be in the same block as @@PLAN: a plan is "
                             "approved before anything changes. Send the plan (with read-only actions at most), "
                             "wait for the approval, then do the work in the next block")
    return actions


def is_read_only(a: Action) -> bool:
    """Whether an action only looks: MAIL is, unless it saves attachments into the workspace."""
    return a.kind in READ_ONLY and not (a.kind == "MAIL" and a.attrs.get("save"))


def needs_user(actions) -> bool:
    """A block with a question or a plan waits for the user whatever the approval mode."""
    return any(a.kind in INTERACTIVE for a in actions)
