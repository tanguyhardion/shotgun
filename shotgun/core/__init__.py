"""Shotgun's core: parse action blocks written by a web AI, run them in a workspace folder, back up
what they change, and format the results to paste back into the chat.

No GUI code, so it can be tested on its own. Standard library only; the Office and PDF libraries are
used when installed. The modules, from the bottom up:

    constants, errors, text     names and limits, the two exceptions, text-file and output helpers
    protocol, todo              the @@ACTIONS format and the task list
    workspace, undo             the path guard and scans; backups and undo per turn
    data                        the space .shotgun/ takes, and clearing it
    extract                     text extracts of Office and PDF files
    process, background, git    running scripts, background processes, git
    outside                     files outside the workspace a script changes: backed up for undo
    runner/                     Runner: one mixin per family of actions, and run_turn
    messages                    previews for the user, notes for the AI
    risk                        what in a script needs the user's eyes before it runs
    skills, environment, session    what goes in the agent instructions and the session message

Everything callers need is re-exported here: `from shotgun import core; core.parse(text)`.
"""
from .background import BACKGROUND, Background
from .data import DATA_KINDS, clear_data, data_usage
from .constants import (ALL_ACTIONS, BG_MAX, INTERACTIVE, LIMITS, MARKER, MEMORY_FILE, OUT_DIR, OWN_MARKERS,
                        PICTURE_EXT, READ_ONLY, ROOT_DIR, SHOTGUN_DIR, TEMPLATE, Settings)
from .environment import cached_environment, detect_environment, find_office, find_soffice, warm_environment
from .errors import ActionError, ParseError
from .extract import extract_lines
from .git import git_section, in_git_repo
from .messages import parse_error_message, preview, rejection_message, undo_message
from .process import (auto_python, powershell_candidates, powershell_version, python_candidates, python_exe, python_version,
                      set_python)
from .protocol import Action, ActionList, is_read_only, looks_like_block, needs_user, parse
from .risk import POLICIES, script_notes, script_outside, script_report, script_risks, waits
from .runner import Runner
from .session import (build_context, build_handoff, build_instructions, build_session_header,
                      build_session_prompt, chat_todo, project_memory, workspace_map)
from .skills import list_skills, skills_summary
from .text import truncate, truthy
from .todo import format_todo, load_todo, parse_todo, save_todo, todo_open
from .undo import TurnRecord, prune_snapshots, undo_last
from .workspace import Workspace, short_name

__all__ = ["DATA_KINDS", "clear_data", "data_usage", "ALL_ACTIONS", "BACKGROUND", "BG_MAX", "INTERACTIVE", "LIMITS", "MARKER", "MEMORY_FILE",
           "OUT_DIR", "OWN_MARKERS", "PICTURE_EXT", "READ_ONLY", "ROOT_DIR", "SHOTGUN_DIR",
           "TEMPLATE", "Action", "ActionError", "ActionList", "Background", "build_context",
           "build_handoff", "build_instructions", "build_session_header", "build_session_prompt",
           "auto_python", "cached_environment", "chat_todo", "detect_environment", "warm_environment", "extract_lines", "find_office", "find_soffice", "format_todo",
           "git_section", "in_git_repo", "list_skills", "load_todo", "looks_like_block",
           "is_read_only", "needs_user", "parse", "parse_error_message", "parse_todo", "ParseError", "preview",
           "project_memory", "prune_snapshots", "powershell_candidates", "powershell_version", "python_candidates", "python_exe", "python_version", "set_python", "rejection_message", "Runner", "save_todo", "script_notes", "script_outside", "script_report", "script_risks", "waits", "POLICIES", "Settings",
           "skills_summary", "todo_open", "truncate", "truthy", "TurnRecord", "undo_last",
           "undo_message", "Workspace", "short_name", "workspace_map"]
