# Roadmap

Goal: make working through Shotgun feel like Claude Code. The biggest gap isn't a missing action: it's that every step costs the user a copy and a paste. Claude Code loops on its own; Shotgun's agent stops every turn and waits. So the order is: remove round trips first, then add what Claude Code has that the agent lacks, then capability, then the safety that more automatic runs need.

Tick items here as they ship.

## 0. Quick wins (do these first)
- [ ] **Less restrictive safety checks.** Today any script with a delete, or a harmless launch like `Start-Process` to open a PowerPoint, is flagged and never runs on its own, even in Auto all. Brainstorm first, then loosen: e.g. allow-list opening files and apps (`Start-Process`, `os.startfile`) on workspace files, let deletes inside the workspace through (they're undoable), and let Auto all run flagged scripts after one explicit opt-in (a setting, not a per-script prompt). Keep the hard stops for what can't be undone or leaves the machine (network, paths outside the workspace, registry). Revisit `core/risk.py` and what the review asks for.
- [ ] **Skills in the single-file executable.** `build_exe.cmd` only bundles `skills/` when the folder exists at build time, and the exe probably can't find it at runtime (`SKILLS_DIR` is `ROOT_DIR / "skills"`). Check. If bundling is awkward, download them on first run (what `get_skills.ps1` does) into a per-user folder (`%LOCALAPPDATA%\Shotgun\skills`) and point `SKILLS_DIR` there; handle the network being blocked with a clear message.
- [ ] **Make the AI load skills.** In testing the AI never loads them. Tell it in `prompt_template.md` to check the skills list when a task starts and, whenever the user's intent matches one (making or editing a PowerPoint, Word, Excel or PDF file, or code in a language a skill covers), `SKILL` that guide before doing the work, not after it goes wrong.
- [ ] **Install missing Python libraries, with approval.** When Python is there but a library isn't, the AI should say which one it needs and run `pip install` (a PS/PY action the user approves) instead of working around it or giving up. Tell it in the template; check `detect_environment` reports what's missing, and that the risk check treats `pip install` as a normal approved step.

## 1. Fewer round trips (biggest win)
- [x] **Auto-paste back.** Shotgun switches back to the chat after a run; the Results setting (Copy / Paste / Paste + send) also pastes, or pastes and sends. With Auto all, the loop runs hands-free.
- [x] **Keep going after a failure.** After a failure, read-only actions still run; `@@ACTIONS keep_going=true` runs everything else too, so one failed READ doesn't cost a turn.
- [x] **Bigger read turns.** `READ pattern="..."` reads every matching file in one action (several READ lines already worked); `GREP context=N` shows lines around each match.

## 2. What Claude Code has that the agent lacks
- [x] **Project memory.** A `SHOTGUN.md` in the workspace, added to the session message automatically; the agent updates it with `EDIT`. (CLAUDE.md)
- [x] **Task list.** `@@TODO`: Shotgun keeps the list, shows it in the window and sends it back with each result, so long tasks stay on track. (TodoWrite)
- [x] **Hand-off to a new chat.** A "Continue in new chat" button builds a summary from `log.md`, the task list and the files changed, for when the chat's context fills up. (/compact, resume)
- [x] **Full output kept on disk.** When a result is cut short, the full text goes to `.shotgun/out/` and the result says where, so the AI can `READ` the rest instead of re-running.
- [x] **Ask the user.** `@@ASK` with options: Shotgun shows buttons, the answer goes back as the result. (AskUserQuestion)
- [x] **Plan approval.** `@@PLAN` shows a plan for the user to approve or comment on before anything runs. (Plan mode)
- [x] **Long-running processes.** `PS`/`PY` with `background=true`, plus `@@OUTPUT id` and `@@STOP id`, for long scripts and servers.
- [x] **Chat history.** Each chat's turns (blocks, results, files changed) kept per workspace and browsable in the window, so a past chat can be reviewed or picked up again. (/resume)

## 3. More capable
- [x] **`GREP` inside Word, Excel, PowerPoint and PDF files,** reusing READ's text extraction.
- [x] **`MOVE`, `COPY`, `MKDIR`,** confined to the workspace and undoable.
- [x] **Images straight to the chat.** `ATTACH` on a picture pastes it into the chat before the results (Paste/Send), or offers **Copy picture** (Copy).
- [x] **Show what a script changed.** After `PY`/`PS`, a short diff for the text files it touched, Office and PDF files included (by their text).
- [x] **Git awareness.** Branch and status in the session message, plus `@@DIFF`, which falls back to Shotgun's backups outside Git.

## 4. Safety and control (matters more as runs get more automatic)
- [x] **Risk flags on scripts.** Paths outside the workspace, deletes, network, registry, other programs and anything that can't be checked are flagged in the review, and never run on their own.

Dropped: approving single actions and allow rules (the three approval modes and Reject with a reason cover them).

## 5. Bigger bets (future)
- [ ] **Projects.** Today a workspace is one folder. A project is one or more folders worked on together, with the path guard, the session header, memory and history covering all of them.
- [ ] **Browser control.** Like Claude Code driving a browser: the AI opens and drives Shotgun's built-in browser in a separate window (one the user picks, or one the AI opens): click, type, navigate, read the page, take screenshots. A very big feature and a hard one: it needs a new family of actions, a way to see the page (text or screenshots through ATTACH), and approval rules for what the AI may click.

## Out of reach
- **Parallel subagents.** One chat, one loop. Two chats on two workspaces work, with no coordination.
- **Fully unattended work.** Auto-paste gets close, but chat sites stall or ask for captchas: someone has to watch.
- **Web access through Shotgun.** The web AI has its own, and the work network may block it.

## Order
1. Auto-paste back, keep going after a failure.
2. Project memory, full output kept on disk.
3. Task list, hand-off to a new chat.
4. `GREP` in Office files, `MOVE`/`COPY`.
5. Risk flags on scripts.
