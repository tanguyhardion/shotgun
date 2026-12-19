"""Runner: runs a turn's actions in order and formats the results message for the chat.

The handlers live in mixins, one per family of actions; run_turn finds the one for an action by
name (do_<kind>), so a new action is a do_ method in the right mixin plus the parser and prompt."""
from __future__ import annotations

import time

from ..constants import MARKER
from ..protocol import is_read_only
from ..errors import ActionError
from ..todo import format_todo, load_todo, todo_open
from ..undo import TurnRecord, prune_snapshots
from .base import RunnerBase
from .changes import ChangeActions
from .conversation import ConversationActions
from .diff import DiffActions
from .files import FileActions
from .outlook import OutlookActions
from .scripts import ScriptActions


class Runner(FileActions, ChangeActions, DiffActions, ScriptActions, ConversationActions, OutlookActions,
             RunnerBase):
    def run_turn(self, actions, turn: int, progress=None):
        rec = TurnRecord(self.ws, turn)
        self._changed = []
        self._shadow = {}           # rel -> text after this turn's last change to it, for script diffs
        done = []                   # (label, status) for the history
        keep_going = getattr(actions, "keep_going", False)
        blocks, failed = [], []
        for i, a in enumerate(actions, 1):
            # after a failure, read-only actions still run (they can't depend on a change that didn't
            # happen); changes and scripts are skipped unless the block says keep_going=true
            if failed and not keep_going and not is_read_only(a):
                blocks.append(f"[{i}] {a.label()}  -> SKIPPED (action {failed[0]} failed)")
                done.append((a.label(), "SKIPPED"))
                continue
            if progress:
                progress(f"Running {i}/{len(actions)}: {a.label()}")
            self._where = (turn, i)
            n_changed = len(self._changed)
            try:
                ok, out = getattr(self, "do_" + a.kind.lower())(a, rec)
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
        text = (f"{MARKER} RESULTS (turn {turn}: {summary})\n\n" + "\n\n".join(blocks)
                + "\n\n### END RESULTS: continue with the next @@ACTIONS block, or, if the task is done, "
                  "reply to the user with a summary and no block.")
        self._where = (turn, 0)
        text = self._spill(text, self.s.max_total_chars)
        self._where = None
        self._log(turn, actions, text)
        todo = load_todo(self.ws)
        # the goal names the chat in the history, unless it's a finished list an earlier chat left behind
        goal = todo["goal"] if todo_open(todo) or any(a.kind == "TODO" for a in actions) else ""
        try:
            if getattr(actions, "title", ""):
                self.ws.name_chat(self.ws.chat_id(), actions.title, "ai")
            self.ws.add_history({"turn": turn, "chat": self.ws.chat_id(), "time": time.strftime("%Y-%m-%d %H:%M"),
                                 "summary": summary, "goal": goal, "actions": done, "changed": changed[:200]},
                                {"block": getattr(actions, "source", ""), "results": text, "todo": todo})
        except OSError:
            pass
        return text, rec, not failed

    def _log(self, turn, actions, results):
        with open(self.ws.meta / "log.md", "a", encoding="utf-8") as f:
            f.write(f"\n\n## Turn {turn}  {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    + "\n".join(f"- {a.label()}" for a in actions) + f"\n\n```\n{results}\n```\n")
