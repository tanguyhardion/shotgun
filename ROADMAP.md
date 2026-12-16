# Roadmap

Goal: make working through Shotgun feel like Claude Code. The biggest gap isn't a missing action: it's that every step costs the user a copy and a paste. Claude Code loops on its own; Shotgun's agent stops every turn and waits. So the order is: remove round trips first, then add what Claude Code has that the agent lacks, then capability, then the safety that more automatic runs need.

Tick items here as they ship.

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
- [ ] **Chat history.** Each chat's turns (blocks, results, files changed) kept per workspace and browsable in the window, so a past chat can be reviewed or picked up again. (/resume)

## 3. More capable
- [x] **`GREP` inside Word, Excel, PowerPoint and PDF files,** reusing READ's text extraction.
- [x] **`MOVE`, `COPY`, `MKDIR`,** confined to the workspace and undoable.
- [x] **Images straight to the chat.** `ATTACH` on a picture pastes it into the chat before the results (Paste/Send), or offers **Copy picture** (Copy).
- [x] **Show what a script changed.** After `PY`/`PS`, a short diff for the text files it touched, Office and PDF files included (by their text).
- [x] **Git awareness.** Branch and status in the session message, plus `@@DIFF`, which falls back to Shotgun's backups outside Git.

## 4. Safety and control (matters more as runs get more automatic)
- [ ] **Approval by action.** Tick or skip single actions in the review screen.
- [ ] **Allow rules,** like Claude Code's permissions ("always run READ, LIST, GLOB, GREP, SKILL"), instead of three global modes.
- [ ] **Risk flags on scripts.** Highlight paths outside the workspace, `Remove-Item -Recurse`, network calls and registry writes.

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
5. Approval by action, allow rules.
