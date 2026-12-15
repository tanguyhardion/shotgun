"""The messages the user copies to start or feed a chat: agent instructions, session, hand-off,
workspace map, and files shared as context."""
from __future__ import annotations

import shutil
from pathlib import Path

from .. import core
from .clipboard import digest
from .config import TEMPLATE


class ContextCopies:
    """Api mixin: the Copy buttons."""

    def _instructions_stale(self) -> bool:
        """Whether the instructions the user saved in their agent have changed since (never copied: no)."""
        saved = self._cfg.get("agent_version")
        return bool(saved) and saved != core.build_instructions(TEMPLATE)[1]

    def copy_instructions(self):
        """The fixed part, to save once as the web AI's agent/project instructions."""
        text, version = core.build_instructions(TEMPLATE)
        self._cfg["agent_version"] = version
        self._save_cfg()
        self._emit("stale", False)
        self._copy(text, f"Agent instructions {version}", "instructions")
        self._status("Agent instructions copied. Paste them into your AI agent's instructions and save it.", "ok")
        return version

    def copy_session(self):
        """The per-chat part, for a chat with an agent that already has the instructions."""
        if not self._need_ws():
            return
        self._status("Building the session message…", "busy")
        _, version = core.build_instructions(TEMPLATE)
        self._copy(core.build_session_header(self._ws, version, self._settings), "Session", "prompt")
        self._ws.mark_chat_start()
        if self._cfg.get("agent_version") != version:
            self._status("Session copied, but your agent's instructions are out of date (Shotgun's prompt or "
                         "skills changed): copy the agent instructions again and update the agent.", "error")
        else:
            self._status("Session copied. Start a new chat with your agent, paste it, then add your task.", "ok")
        return version

    def copy_handoff(self):
        """A session message for a new chat that carries on this chat's task (its context is full)."""
        if not self._need_ws():
            return
        self._status("Building the hand-off…", "busy")
        _, version = core.build_instructions(TEMPLATE)
        self._copy(core.build_handoff(self._ws, version, self._settings), "Continue in new chat", "handoff")
        self._ws.mark_chat_start()
        self._status("Hand-off copied. Start a new chat with your agent and paste it: it carries on from here.", "ok")
        return version

    def copy_map(self):
        if self._need_ws():
            self._copy(f"{core.MARKER} CONTEXT: workspace map\n{core.workspace_map(self._ws, depth=3)}",
                       "Workspace map", "context")
            self._status("Workspace map copied.", "ok")

    def copy_text(self, text: str):
        """Copy again: only Shotgun's own output, which starts with the marker."""
        if text and text.lstrip().startswith(core.OWN_MARKERS):
            self._clip.set(text)
            self._last_clip = digest(text)
            self._status("Copied again.", "ok")

    def pick_files(self):
        """Step 1 of sharing: pick files, and say which are outside the workspace."""
        if not self._need_ws():
            return None
        import webview
        res = self._window.create_file_dialog(webview.FileDialog.OPEN, directory=str(self._ws.root),
                                              allow_multiple=True)
        if not res:
            return None
        out = []
        for f in res:
            p = Path(f).resolve()
            inside = self._ws.root in p.parents
            out.append({"path": str(p), "name": p.name, "inside": inside,
                        "exists": (not inside) and (self._ws.root / p.name).exists()})
        return out

    def share_files(self, files: list):
        """Step 2: files inside are used as they are; outside ones listed here are copied in first."""
        if not self._need_ws():
            return
        use = []
        for f in files:
            p = Path(f).resolve()
            if self._ws.root in p.parents:
                use.append(p)
            elif p.is_file():
                dest = self._ws.root / p.name
                shutil.copy2(p, dest)
                use.append(dest)
        if use:
            n = len(use)
            self._copy(core.build_context(self._ws, use), f"Context for {n} file{'s' if n != 1 else ''}", "context")
            self._status(f"Context for {n} file(s) copied. Paste it into the chat "
                         "(or attach the files there directly).", "ok")
