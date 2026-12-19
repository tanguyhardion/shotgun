"""The messages that start a chat: the agent instructions (the same for every workspace), the session
header (this workspace and this computer), the hand-off to a new chat, and shared files."""
from __future__ import annotations

import hashlib
from pathlib import Path

from .constants import MARKER, MEMORY_FILE, Settings
from .environment import cached_environment
from .errors import ActionError
from .extract import extract_lines
from .git import git_section
from .protocol import Action
from .runner import Runner
from .skills import skills_summary
from .text import read_text_file, truncate
from .todo import format_todo, load_todo
from .workspace import Workspace


def workspace_map(ws: Workspace, depth=2) -> str:
    _, out = Runner(ws).do_list(Action("LIST", {"path": ".", "depth": str(depth)}), None)
    return truncate(out, 6000)


def project_memory(ws: Workspace, settings: Settings | None = None) -> str:
    """SHOTGUN.md at the workspace root, for the session message: what the AI should know about this
    project in every chat. Empty when there's none."""
    f = ws.root / MEMORY_FILE
    if not f.is_file():
        return ""
    try:
        text, _, _ = read_text_file(f)
    except (ActionError, OSError):
        return ""
    limit = (settings or Settings()).memory_chars
    text = text.strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + (f"\n... [cut at {limit:,} characters: READ {MEMORY_FILE} for the rest, "
                                        "and make it shorter]")
    return text


def build_instructions(template_path: Path) -> tuple[str, str]:
    """The part of the session prompt that doesn't depend on the workspace or the machine: it can be
    saved once as a web AI's agent/project instructions. Returns (text, version). The version is a
    hash of the text, so it changes whenever the template or the installed skills do."""
    t = template_path.read_text("utf-8").replace("{{SKILLS}}", skills_summary())
    version = "v" + hashlib.sha1(t.encode("utf-8")).hexdigest()[:6]
    return t.replace("{{VERSION}}", version).rstrip() + "\n", version


def outlook_line(settings: Settings | None) -> str:
    if settings and settings.outlook:
        return "Outlook: on (MAIL, CALENDAR and DRAFT work; drafts are never sent)"
    return ("Outlook: off (MAIL, CALENDAR and DRAFT fail; if the user wants mail or the calendar, tell them to "
            "turn on Settings > Outlook in Shotgun)")


def build_session_header(ws: Workspace, version: str, settings: Settings | None = None,
                         handoff: str = "") -> str:
    """What changes per chat: pasted at the start of each chat, before the task. With handoff (see
    build_handoff), the chat carries on a task from an earlier one."""
    end = handoff or ("If the user gave you a task together with this message, start on it. "
                      'Otherwise reply "Ready." and wait for the task.')
    return "\n".join([
        f"{MARKER} SESSION (instructions version {version})",
        f"Workspace folder: {ws.root}",
        "",
        "## This computer",
        cached_environment(settings),
        outlook_line(settings),
        "",
        "## Workspace: top levels",
        workspace_map(ws),
        "",
        *(["## Git", g, ""] if (g := git_section(ws)) else []),
        f"## Project memory ({MEMORY_FILE})",
        project_memory(ws, settings) or f"(none yet: create {MEMORY_FILE} when you learn something "
                                          "worth keeping for the next chats)",
        "",
        end,
    ])


def chat_todo(ws: Workspace, chat: int) -> dict | None:
    """The task list as a past chat left it; None when its turns weren't kept in full."""
    turns = ws.chat_turns(chat)
    detail = ws.turn_detail(turns[-1]["turn"]) if turns else None
    return detail.get("todo") if detail else None


def build_handoff(ws: Workspace, version: str, settings: Settings | None = None, max_turns=15,
                  chat: int | None = None) -> str:
    """A session message for a new chat that carries on this chat's task: the goal and task list,
    the files changed, and what the last turns did. For when a chat's context fills up, or, with
    `chat` (see Workspace.chats), to pick up a past one."""
    past = chat is not None and chat != ws.chat_id()
    turns = ws.chat_turns(chat)
    todo = (chat_todo(ws, chat) or {"items": []}) if past else load_todo(ws)
    changed = list(dict.fromkeys(f for t in turns for f in t.get("changed", [])))
    why = (f"picks up an earlier chat with Shotgun (last turn {turns[-1].get('time', '')}). Other chats may have "
           "changed the files since") if past and turns else "carries on a task from an earlier chat with Shotgun that ran out of room"
    lines = ["## Continuing a task from an earlier chat",
             f"This chat {why}. You don't have its results: READ again what you need, and don't redo work that's done. "
             "Carry on with the next step in your first reply. If the task isn't clear from what's below, ask the user."]
    lines.append(format_todo(todo) if todo.get("items") else "Task list: none was kept.")
    if changed:
        more = f" (+{len(changed) - 40} more)" if len(changed) > 40 else ""
        lines.append(f"Files changed in that chat: {', '.join(changed[:40])}{more}")
    if turns:
        lines.append(f"Its last turns ({len(turns)} in all):" if len(turns) > max_turns else "Its turns:")
        for t in turns[-max_turns:]:
            acts = t.get("actions", [])
            shown = "; ".join(f"{label}{'' if st == 'ok' else ' ' + st.split(' ')[0]}" for label, st in acts[:6])
            more = f"; +{len(acts) - 6} more" if len(acts) > 6 else ""
            lines.append(f"- turn {t['turn']}: {truncate(shown, 400)}{more}")
    else:
        lines.append("No turns were run in that chat.")
    return build_session_header(ws, version, settings, handoff="\n".join(lines))


def build_session_prompt(ws: Workspace, template_path: Path, settings: Settings | None = None) -> str:
    """Instructions and session header in one message, for a chat with no saved instructions."""
    text, version = build_instructions(template_path)
    return text + "\n" + build_session_header(ws, version, settings)


def build_context(ws: Workspace, files, max_lines=3000) -> str:
    parts = [f"{MARKER} CONTEXT: files from the workspace, shared by the user (line numbers are not part "
             "of the files; paths are relative to the workspace)."]
    for f in files:
        full = Path(f).resolve()
        rel = ws.rel(full)
        try:
            lines, desc = extract_lines(full)
            shown = lines[:max_lines]
            body = "\n".join(f"{n:>6}\t{l[:2000]}" for n, l in enumerate(shown, 1))
            more = f"\n... {len(lines) - max_lines} more lines (READ with offset={max_lines + 1})" \
                if len(lines) > max_lines else ""
            parts.append(f"=== FILE: {rel}  [{desc}; {len(lines)} lines] ===\n{body}{more}")
        except (ActionError, OSError) as e:
            parts.append(f"=== FILE: {rel} ===\n(could not extract text: {e})")
    return "\n\n".join(parts) + "\n\n### END CONTEXT"
