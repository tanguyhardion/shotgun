"""Actions between the AI and the user rather than on files: ATTACH, SKILL, TODO, ASK, PLAN."""
from __future__ import annotations

import json

from .. import skills
from ..constants import TODO_MAX
from ..errors import ActionError
from ..text import read_text_file
from ..todo import format_todo, load_todo, parse_todo


class ConversationActions:
    def do_attach(self, a, rec):
        full = self.ws.resolve(a.path, must_exist=True)
        if full.is_dir():
            raise ActionError(f"{a.path} is a folder: ATTACH one file")
        msg = self.attach_cb(full) if self.attach_cb else None
        return True, msg if isinstance(msg, str) else \
            f"showed {self.ws.rel(full)} to the user to attach to the chat; wait for the upload"

    def do_skill(self, a, rec):
        d, f, files = skills.read_skill(a.attrs["name"], a.attrs.get("file"))
        text, _, _ = read_text_file(f)
        head = (f"skill '{d.name}', file {f.relative_to(d).as_posix()}\n"
                f"skill folder (absolute; run its scripts from PY/PS with this path): {d}\n"
                f"files: {skills.file_summary(files)}\n"
                f"{skills.WINDOWS_NOTE}\n"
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
        if a.skipped:
            return True, ("The user skipped this question and gave no answer. Go on without it: make a "
                          "sensible choice and say what you assumed. Don't ask it again unless you can't go on.")
        if a.answer is None or not a.answer.strip():
            return False, ("the user didn't answer (this Shotgun window can't show questions): "
                           "ask it in your reply instead")
        return True, f"The user answered: {a.answer.strip()}"

    def do_plan(self, a, rec):
        # it runs only once the user approved it: rejecting the block sends rejection_message(plan=True)
        note = (a.answer or "").strip()
        return True, ("The user APPROVED the plan." + (f"\nUser's note: {note}" if note else "")
                      + "\nCarry it out now, starting in your next block; keep the task list current.")
