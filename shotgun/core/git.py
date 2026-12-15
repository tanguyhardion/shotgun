"""Git, when the workspace is in a repository: its state for the session message, and DIFF."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .text import truncate

EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"     # git's empty tree: the base before a first commit


def git(ws, *args, timeout=20, text=True):
    """Run git in the workspace. Returns (code, stdout, stderr), or None when git isn't installed.
    stdout is bytes with text=False."""
    exe = shutil.which("git")
    if not exe:
        return None
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        p = subprocess.run([exe, "-c", "core.quotepath=off", *args], cwd=str(ws.root), env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=flags)
    except (OSError, subprocess.SubprocessError):
        return None
    dec = lambda b: b.decode("utf-8", "replace").replace("\r\n", "\n")
    return p.returncode, dec(p.stdout) if text else p.stdout, dec(p.stderr)


def in_git_repo(ws) -> bool:
    """A .git folder (or file, for worktrees) in the workspace or above it."""
    return any((d / ".git").exists() for d in (ws.root, *ws.root.parents))


def git_section(ws) -> str:
    """The session message's Git section: branch, uncommitted changes, last commits. Empty when the
    workspace isn't in a Git repository."""
    if not in_git_repo(ws):
        return ""
    r = git(ws, "status", "--short", "--branch", "--", ".")
    if r is None:
        return "The workspace is in a Git repository, but git isn't installed: Shotgun can't show its state."
    code, out, err = r
    if code != 0:
        return f"The workspace looks like a Git repository, but git status failed: {truncate(err.strip(), 300)}"
    lines = out.rstrip("\n").split("\n")
    branch = lines[0][3:] if lines and lines[0].startswith("## ") else "?"
    changes = [l for l in lines[1:] if l.strip()]
    top = git(ws, "rev-parse", "--show-toplevel", "--show-prefix")
    parts = []
    if top and top[0] == 0:
        root, _, prefix = top[1].partition("\n")
        if prefix.strip():
            parts.append(f"Repository: {Path(root.strip())} (the workspace is its folder {prefix.strip().rstrip('/')})")
    parts.append(f"Branch: {branch.replace('...', ', tracking ')}")
    if changes:
        more = f"\n... {len(changes) - 30} more" if len(changes) > 30 else ""
        parts.append(f"Uncommitted changes ({len(changes)}; git status --short):\n" + "\n".join(changes[:30]) + more)
    else:
        parts.append("No uncommitted changes.")
    log = git(ws, "log", "-5", "--format=%h %s (%cr)", "--", ".")
    if log and log[0] == 0 and log[1].strip():
        parts.append("Last commits:\n" + log[1].rstrip())
    return "\n".join(parts)
