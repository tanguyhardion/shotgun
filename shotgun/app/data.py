"""Settings, Data: the space Shotgun's records take in the workspace, and clearing them."""
from __future__ import annotations

from .. import core


class DataTools:
    """Api mixin: what `.shotgun/` holds for the open workspace, by kind (history, snapshots, saved outputs,
    trash), and clearing one kind. Never while a turn runs."""

    def data_usage(self):
        """Bytes used by each kind, or None with no workspace open."""
        return core.data_usage(self._ws) if self._ws else None

    def clear_data(self, kind: str):
        """Deletes one kind of data. Answers the usage afterwards, or {"error"}."""
        if not self._ws:
            return {"error": "Open a workspace first."}
        if self._busy or self._pending is not None:
            return {"error": "A turn is waiting or running. Finish it first."}
        if kind not in core.DATA_KINDS:
            return {"error": "Unknown kind of data."}
        core.clear_data(self._ws, kind)
        if kind == "history":
            self._emit("chatinfo", self._ws.current_chat())
        return core.data_usage(self._ws)
