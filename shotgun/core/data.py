"""What Shotgun keeps in a workspace's `.shotgun/` folder, how much space it takes, and clearing it."""
from __future__ import annotations

import shutil
from pathlib import Path

from .background import BACKGROUND
from .constants import HISTORY_DIR, OUT_DIR
from .workspace import Workspace

# kind -> the files and folders (in .shotgun/) it is made of
DATA_KINDS: dict[str, tuple[str, ...]] = {
    "history": ("history.json", HISTORY_DIR, "chats.json", "log.md"),
    "snapshots": ("snapshots",),
    "out": (OUT_DIR,),
    "trash": ("trash",),
}


def _size(path: Path) -> int:
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for f in path.rglob("*") if path.is_dir() else ():
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def _running_logs(ws: Workspace) -> set[str]:
    """Names of the logs of background processes that are still running: they have the file open."""
    return {e["log"].name.lower() for e in BACKGROUND.entries(ws) if e["proc"].poll() is None}


def data_usage(ws: Workspace) -> dict[str, int]:
    """Bytes used by each kind of data in the workspace's .shotgun/ folder."""
    return {kind: sum(_size(ws.meta / name) for name in names) for kind, names in DATA_KINDS.items()}


def clear_data(ws: Workspace, kind: str) -> int:
    """Deletes one kind of data and answers the bytes freed. The turn counter and the chat's start are
    kept (a turn number is never reused); output of background processes still running is kept."""
    if kind not in DATA_KINDS:
        raise ValueError(f"unknown kind of data: {kind}")
    before = data_usage(ws)[kind]
    keep = _running_logs(ws) if kind == "out" else set()
    for name in DATA_KINDS[kind]:
        path = ws.meta / name
        if path.is_dir():
            if keep:
                for f in path.iterdir():
                    if f.name.lower() not in keep:
                        shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
            else:
                shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    return max(0, before - data_usage(ws)[kind])
