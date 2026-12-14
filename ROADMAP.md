# Roadmap

Goal: make working through Sidecar feel like Claude Code. The biggest gap isn't a missing action: it's that every step costs the user a copy and a paste. Claude Code loops on its own; Sidecar's agent stops every turn and waits. So the order is: remove round trips first, then add what Claude Code has that the agent lacks, then capability, then the safety that more automatic runs need.

Tick items here as they ship.

## 1. Fewer round trips (biggest win)
- [ ] **Auto-paste back.** Sidecar already switches back to the chat after a run. Optionally also paste (Ctrl+V), and optionally send (Enter). With auto-run for read-only turns, exploration runs hands-free.
- [ ] **Keep going after a failure.** `@@ACTIONS keep_going=true` runs the remaining actions instead of skipping them, so one failed READ doesn't cost a turn.
- [ ] **Bigger read turns.** `READ` takes several paths at once; `GREP` shows context lines around each match (like `-C`).

## 2. What Claude Code has that the agent lacks
- [ ] **Project memory.** A `SIDECAR.md` in the workspace, added to the session message automatically; the agent updates it with `EDIT`. (CLAUDE.md)
- [ ] **Task list.** `@@TODO`: Sidecar keeps the list, shows it in the window and sends it back with each result, so long tasks stay on track. (TodoWrite)
- [ ] **Hand-off to a new chat.** A "Continue in new chat" button builds a summary from `log.md`, the task list and the files changed, for when the chat's context fills up. (/compact, resume)
- [ ] **Full output kept on disk.** When a result is cut short, the full text goes to `.sidecar/out/` and the result says where, so the AI can `READ` the rest instead of re-running.
- [ ] **Ask the user.** `@@ASK` with options: Sidecar shows buttons, the answer goes back as the result. (AskUserQuestion)
- [ ] **Plan approval.** `@@PLAN` shows a plan for the user to approve or comment on before anything runs. (Plan mode)
- [ ] **Long-running processes.** `PS`/`PY` with `background=true`, plus `@@OUTPUT id` and `@@STOP id`, for long scripts and servers.

## 3. More capable
- [ ] **`GREP` inside Word, Excel, PowerPoint and PDF files,** reusing READ's text extraction.
- [ ] **`MOVE`, `COPY`, `MKDIR`,** confined to the workspace and undoable (today they need PowerShell).
- [ ] **Images straight to the chat.** `ATTACH` puts the image on the clipboard: paste the picture, then the results.
- [ ] **Show what a script changed.** After `PY`/`PS`, a short diff for the text files it touched.
- [ ] **Git awareness.** Branch and status in the session message, plus `@@DIFF`.

## 4. Safety and control (matters more as runs get more automatic)
- [ ] **Approval by action.** Tick or skip single actions in the review screen.
- [ ] **Allow rules,** like Claude Code's permissions ("always run READ, LIST, GLOB, GREP, SKILL"), instead of three global modes.
- [ ] **Risk flags on scripts.** Highlight paths outside the workspace, `Remove-Item -Recurse`, network calls and registry writes.

## Out of reach
- **Parallel subagents.** One chat, one loop. Two chats on two workspaces work, with no coordination.
- **Fully unattended work.** Auto-paste gets close, but chat sites stall or ask for captchas: someone has to watch.
- **Web access through Sidecar.** The web AI has its own, and the work network may block it.

## Order
1. Auto-paste back, keep going after a failure.
2. Project memory, full output kept on disk.
3. Task list, hand-off to a new chat.
4. `GREP` in Office files, `MOVE`/`COPY`.
5. Approval by action, allow rules.
