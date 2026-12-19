"""An action as the page shows it in the review: its group, a list row and the full preview."""
from __future__ import annotations

from .. import core

CHANGE_KINDS = {"WRITE", "EDIT", "ATTACH", "STOP", "MOVE", "COPY", "MKDIR", "DRAFT", "MAIL"}  # everything else that isn't read-only runs code or deletes


def _group(a: core.Action) -> str:
    return "read" if core.is_read_only(a) else "change" if a.kind in CHANGE_KINDS else "risky"


def _lines(n: int) -> str:
    return f"{n} line" + ("" if n == 1 else "s")


def describe(ws: core.Workspace, a: core.Action, powershell: str = core.Settings.powershell,
             policy: str = "risky") -> dict:
    """One action as the page shows it: list row plus the full preview. "flags" says why a script
    waits for the user even in "Auto-run everything" (under the flagged-scripts policy); "notes" are
    what the check found that doesn't stop it."""
    text = core.preview(ws, a) or ""
    head, _, body = text.partition("\n\n")
    fails = body.startswith("WILL FAIL:")
    if fails:
        mode = "fail"
    elif a.kind == "TODO":
        mode = "todo"
    elif a.kind in ("ASK", "PLAN"):
        mode = a.kind.lower()
    elif a.kind in ("PS", "PY"):
        mode = "code"
    elif a.kind == "DRAFT":
        mode = "mail"
    elif head.startswith(("OVERWRITE", "EDIT")) and body.startswith("---"):
        mode = "diff"
    elif head.startswith("CREATE"):
        mode = "create"
    else:
        mode = "info"
    lines = body.split("\n")
    stats = ""
    if mode == "diff":
        add = sum(1 for l in lines if l.startswith("+") and not l.startswith("+++"))
        dele = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
        stats = f"+{add} −{dele}"
    elif mode == "create":
        stats = f"+{len(body.rstrip(chr(10)).split(chr(10))) if body.strip() else 0}"
    elif mode == "code":
        stats = _lines(len(a.body.strip().splitlines()))
        if core.truthy(a.attrs.get("background", "false")):
            stats += ", background"
    elif mode == "todo":
        stats = a.label()[len("TODO"):].strip()
    elif mode == "ask":
        stats = "several answers" if core.truthy(a.attrs.get("multi", "false")) else ""
    elif mode == "plan":
        stats = _lines(len(a.body.strip().splitlines()))
    label = a.label()
    target = a.attrs.get("goal") or "task list" if a.kind == "TODO" else label[len(a.kind):].strip()
    report = core.script_report(ws.root, a, powershell)
    d = {"kind": a.kind, "group": _group(a), "target": target,
         "label": label, "head": head, "body": body, "mode": mode, "stats": stats, "fails": fails,
         "lang": "powershell" if a.kind == "PS" else "python" if a.kind == "PY" else "",
         "flags": [t for l, t in report if core.waits(l, policy)],
         "notes": [t for l, t in report if not core.waits(l, policy)]}
    if a.kind == "ASK":
        d.update(question=a.attrs["question"], options=a.options,
                 multi=core.truthy(a.attrs.get("multi", "false")))
    return d
