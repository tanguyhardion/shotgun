"""What the user sees before approving an action, and the notes Shotgun sends the AI when nothing ran."""
from __future__ import annotations

from pathlib import Path

from .constants import MARKER, PICTURE_EXT
from .errors import ActionError
from .protocol import Action
from .runner import Runner
from .runner.changes import apply_edits
from .text import read_text_file, truthy, unified_diff
from .todo import TODO_MARK, parse_todo
from .workspace import Workspace


def preview(ws: Workspace, a: Action) -> str:
    """What the user sees before approving an action."""
    try:
        if a.kind == "WRITE":
            full = ws.resolve(a.path)
            content = a.body + ("\n" if a.body and not a.body.endswith("\n") else "")
            if full.exists():
                try:
                    old, _, _ = read_text_file(full)
                    return f"OVERWRITE {ws.rel(full)}\n\n" + (unified_diff(old, content, ws.rel(full), 400) or "(no changes)")
                except ActionError:
                    return f"OVERWRITE binary file {ws.rel(full)}"
            return f"CREATE {ws.rel(full)}\n\n{content}"
        if a.kind == "EDIT":
            full = ws.resolve(a.path, must_exist=True)
            text, _, _ = read_text_file(full)
            new, count = apply_edits(text, a.edits, truthy(a.attrs.get("all", "false")))
            return f"EDIT {ws.rel(full)}: {count} replacement(s)\n\n{unified_diff(text, new, ws.rel(full), 400)}"
        if a.kind in ("PS", "PY"):
            lang = "PowerShell" if a.kind == "PS" else "Python"
            if truthy(a.attrs.get("background", "false")):
                return f"RUN {lang} in the background (until stopped or Shotgun closes)\n\n{a.body}"
            t = a.attrs.get("timeout", "default")
            return f"RUN {lang} in the workspace (timeout {t})\n\n{a.body}"
        if a.kind == "ASK":
            multi = " (several answers allowed)" if truthy(a.attrs.get("multi", "false")) else ""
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
        if a.kind == "DRAFT":
            from .outlook import Ids
            names = Ids(ws.meta).map
            at, rows = a.attrs, []
            for k, label in (("reply_to", "reply to"), ("reply_all", "reply all"), ("forward", "forward")):
                if at.get(k):
                    subject = (names.get(at[k].lower()) or {}).get("subject", "")
                    rows.append(f"{label} = {at[k]}" + (f"  ({subject})" if subject else ""))
            rows += [f"{k} = {at[k]}" for k in ("to", "cc", "subject", "attach") if at.get(k)]
            return "DRAFT saved to Outlook's Drafts, never sent\n\n" + "\n".join(rows) + "\n\n" + a.body.strip()
        if a.kind == "MAIL" and a.attrs.get("save"):
            full = ws.resolve(a.attrs["save"])
            if full.exists() and not full.is_dir():
                raise ActionError(f"{a.attrs['save']} is a file")
            return (f"MAIL {a.attrs['id']}: read it and save its attachments into {ws.rel(full)}\n\n"
                    + "\n".join(f"{k} = {v}" for k, v in a.attrs.items()))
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


def undo_message(turn, restored, removed, blocked=()) -> str:
    text = (f"{MARKER} NOTE: the user undid turn {turn}. Restored: {', '.join(restored) or 'nothing'}. "
            f"Removed (created in that turn): {', '.join(removed) or 'nothing'}. Other files were left as they are. ")
    if blocked:
        text += ("NOT restored, because another program (probably Office) has them open: "
                 + ", ".join(path for path, _ in blocked) + ". Their earlier versions are saved apart for the user, "
                 "who will close the files and copy them back; until then those files still hold turn "
                 f"{turn}'s changes. ")
    return text + "Re-read any file before editing it."
