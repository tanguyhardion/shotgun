"""Names, folders, limits and settings shared by the whole core."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent.parent      # shotgun/
ROOT_DIR = PACKAGE_DIR.parent                              # the checkout: ui/, skills/, setup.cmd
RESOURCES_DIR = PACKAGE_DIR / "resources"
TEMPLATE = RESOURCES_DIR / "prompt_template.md"

MARKER = "### SHOTGUN"            # clipboard text starting with this is ours: never parsed
# the app was called Sidecar: its clipboard text is still ours, and its folder is migrated
OWN_MARKERS = (MARKER, "### SIDECAR")
SHOTGUN_DIR = ".shotgun"
OUT_DIR = "out"                   # .shotgun/out: full text of results cut short; the one part READ may open
MEMORY_FILE = "SHOTGUN.md"        # project memory: added to the session message, kept up to date by the AI
OLD_DIR = ".sidecar"
SKIP_DIRS = {SHOTGUN_DIR, OLD_DIR, ".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode"}
# change nothing in the workspace
READ_ONLY = {"READ", "LIST", "GLOB", "GREP", "SKILL", "TODO", "ASK", "PLAN", "OUTPUT", "DIFF", "MAIL", "CALENDAR"}
BLOCK_ACTIONS = {"WRITE", "EDIT", "PS", "PY", "TODO", "ASK", "PLAN", "DRAFT"}
LINE_ACTIONS = {"READ", "LIST", "GLOB", "GREP", "DELETE", "ATTACH", "SKILL", "OUTPUT", "STOP",
                "MOVE", "COPY", "MKDIR", "DIFF", "MAIL", "CALENDAR"}
ALL_ACTIONS = BLOCK_ACTIONS | LINE_ACTIONS
INTERACTIVE = {"ASK", "PLAN"}     # need the user: a block with one never runs on its own
REQUIRED = {"READ": "path", "WRITE": "path", "EDIT": "path", "DELETE": "path",
            "ATTACH": "path", "GLOB": "pattern", "GREP": "pattern", "SKILL": "name", "ASK": "question",
            "STOP": "id", "MOVE": "path", "COPY": "path", "MKDIR": "path"}
OFFICE_EXT = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm", ".pdf"}
LEGACY_EXT = {".doc", ".xls", ".ppt"}
PICTURE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}     # ATTACH pastes these into the chat
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"}
TODO_MAX = 30                     # items in the task list
ASK_MAX = 8                       # options in a question
BG_MAX = 5                        # background processes running at once, per workspace
HISTORY_KEEP = 200                # turns kept for the chat history (history.json, and history/ for each turn's text)
HISTORY_DIR = "history"           # .shotgun/history: each turn's block and results


# What Settings, Advanced lets the user change, and within what: Settings field -> (lowest, highest).
LIMITS = {
    "max_output_chars": (1_000, 100_000),
    "max_total_chars": (5_000, 400_000),
    "memory_chars": (500, 50_000),
    "default_timeout": (5, 3_600),
    "max_timeout": (30, 14_400),
    "snapshot_limit_mb": (10, 5_000),
    "read_limit": (50, 5_000),
}


@dataclass
class Settings:
    max_output_chars: int = 12000      # per action, before head/tail truncation
    max_total_chars: int = 60000       # whole results message
    memory_chars: int = 8000           # SHOTGUN.md shown in the session message
    default_timeout: int = 120         # seconds, PS and PY
    max_timeout: int = 1800
    snapshot_limit_mb: int = 200       # full-workspace snapshot before scripts, if smaller
    read_limit: int = 400              # default lines per READ
    powershell: str = "powershell"     # or "pwsh"
    outlook: bool = False              # MAIL, CALENDAR and DRAFT reach Outlook (Settings > Outlook)
