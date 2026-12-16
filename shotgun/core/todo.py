"""The AI's task list (@@TODO), kept in .shotgun/todo.json."""
from __future__ import annotations

import json
import re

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


def save_todo(ws, todo: dict):
    """Keep the list; an empty one removes the file."""
    f = ws.meta / "todo.json"
    if not todo.get("items"):
        f.unlink(missing_ok=True)
    else:
        f.write_text(json.dumps({"goal": todo.get("goal", ""), "items": todo["items"]}), "utf-8")


def todo_open(todo: dict) -> bool:
    return any(i["state"] != "done" for i in todo.get("items") or [])
