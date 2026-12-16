"""The chat history: past chats in the History view, and picking one up in a new chat."""
from __future__ import annotations

from .. import core
from .config import TEMPLATE


class ChatHistory:
    """Api mixin: browsing and resuming past chats (kept per workspace in .shotgun/)."""

    def chat_history(self) -> list:
        """The workspace's chats that have turns, the latest first."""
        return self._ws.chats() if self._ws else []

    def history_turn(self, turn: int):
        """One past turn's block and results; None when they weren't kept."""
        return self._ws.turn_detail(int(turn)) if self._ws else None

    def resume_chat(self, chat: int):
        """A session message for a new chat that picks up a past one, with that chat's task list."""
        if not self._need_ws() or self._busy:
            return
        chat = int(chat)
        if not self._ws.chat_turns(chat):
            self._status("That chat is no longer in the history.", "error")
            return
        self._status("Building the hand-off\u2026", "busy")
        _, version = core.build_instructions(TEMPLATE)
        todo = core.chat_todo(self._ws, chat) if chat != self._ws.chat_id() else None
        self._copy(core.build_handoff(self._ws, version, self._settings, chat=chat), "Resume chat", "handoff")
        self._ws.mark_chat_start()
        if todo is not None:        # results carry the list along: make it that chat's again
            core.save_todo(self._ws, todo)
            self._emit("todo", self._todo())
        self._status("Hand-off copied. Start a new chat with your agent and paste it: it picks up that chat.", "ok")
        return version
