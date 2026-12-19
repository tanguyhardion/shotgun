# Roadmap

Goal: make working through Shotgun feel like Claude Code. The biggest gap isn't a missing action: it's that every step costs the user a copy and a paste. Claude Code loops on its own; Shotgun's agent stops every turn and waits. So the order is: remove round trips first, then add what Claude Code has that the agent lacks, then capability, then the safety that more automatic runs need.

Tick items here as they ship.

## 0. Quick wins (do these first)
- [x] **Less restrictive safety checks.** The script check now grades its findings: notes (opening a document or ordinary app with `Start-Process`/`os.startfile`, deletes, environment, temp folder) don't stop a script; risky ones (outside paths, unknown programs, can't be checked) and serious ones (network, registry, run-time code, ending processes, macros) do. A *Flagged scripts* setting (Ask all / Ask risky / Never ask) decides what waits, even with Auto all.
- [x] **Skills in the single-file executable.** `build_exe.cmd` only bundles `skills/` when the folder exists at build time, and the exe probably can't find it at runtime (`SKILLS_DIR` is `ROOT_DIR / "skills"`). `build_exe.cmd` now fetches and bundles them (the build fails without them). If a download at runtime is ever wanted instead, download them on first run (what `get_skills.ps1` does) into a per-user folder (`%LOCALAPPDATA%\Shotgun\skills`) and point `SKILLS_DIR` there; handle the network being blocked with a clear message.
- [x] **Make the AI load skills.** In testing the AI never loads them. Tell it in `prompt_template.md` to check the skills list when a task starts and, whenever the user's intent matches one (making or editing a PowerPoint, Word, Excel or PDF file, or code in a language a skill covers), `SKILL` that guide before doing the work, not after it goes wrong.
- [x] **Install missing Python libraries, with approval.** When Python is there but a library isn't, the AI should say which one it needs and run `pip install` (a PS/PY action the user approves) instead of working around it or giving up. Tell it in the template; check `detect_environment` reports what's missing, and that the risk check treats `pip install` as a normal approved step.
- [x] **Back up and undo edits to SharePoint files open in Office.** Done: before a script runs, the files outside the workspace it writes and the Office documents it works on are backed up (a SharePoint or OneDrive address is matched to its synced folder through the registry); Undo restores them, and a file locked by Office is kept apart and reported. A document with no local copy is noted for the AI. Not done: reading a file open in Office that has unsaved changes (the backup is what's on disk). Original note: A SharePoint or OneDrive file that's synced to the laptop has a local path, so it can be copied like any file: find that path (from the open document's `FullName`/`Path`, which may be a URL, mapped to the synced folder) and snapshot it before the edit. Work out what undo does for a file open in Office (restoring it under the app's feet, versions kept by SharePoint) and what to tell the AI when there's no local copy to back up.
- [x] **Flagged scripts: Never ask also allows reading outside the workspace.** Done: under *Never ask* only scripts that write (or might write, when the check can't tell) outside the workspace wait; a path shown to be only read is an *ask* finding, which waits under *Ask risky* and runs under *Never ask*. Original note: Under *Never ask*, a script that only reads paths outside the workspace runs without asking (if it isn't already so). Writing, editing or deleting outside the workspace stays flagged, whatever the setting. Needs `core/risk.py` to tell reads from writes for outside paths (Python's `ast`, PowerShell's parser), and the safe side when it can't tell.
- [x] **Make chats clearer.** Done: the sidebar's *This chat* (name, start, turns), one *New chat* action (chat window: the site's start page; otherwise the session is copied), *Continue in new chat* named the same everywhere, a divider in Activity where a chat ends, and the current chat leading the history. Not done: tying a chat to the chat site's conversation URL. Original note: brainstorm what a chat is in the window (where it starts and ends, what's in it), how to start a new one on purpose, and how it ties to Copy session, Continue in new chat and the History view.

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
- [x] **Settings.** First part done: a Settings dialog (the gear) with the chat's address, reopening the chat window at startup and the theme (Light, Dark, Windows). Advanced (folded) picks the Python and PowerShell for scripts and sets the limits (output, shown in tokens or characters, memory, timeouts, backup size, READ lines). Approval, Results and Flagged scripts are remembered per workspace (a new workspace starts with the last choice made). A Data section shows the space `.shotgun/` takes and clears history, undo backups, saved outputs and the trash. A place in the window to customize Shotgun. Brainstorm what's worth exposing: today the choices are scattered (Results, Flagged scripts, approval mode, theme, the chat site), so start by listing what exists and what users would want to change (limits, folders, defaults per workspace, the chat's behavior, window and startup).
- [x] **Chat names, dates and search.** Done: the AI names a chat with `@@ACTIONS title="..."` (the first message names it until then in the chat window), the user renames it in the history, the history is grouped by date and searches names, dates, files, actions and the text of blocks and results. Original note: name each chat after its first task, the way Claude does (the AI proposes the name, for example in its first block). Show each chat's date in the history, and search chats by name, content and date. The History view has no search today.

## 3. More capable
- [x] **`GREP` inside Word, Excel, PowerPoint and PDF files,** reusing READ's text extraction.
- [x] **`MOVE`, `COPY`, `MKDIR`,** confined to the workspace and undoable.
- [x] **Images straight to the chat.** `ATTACH` on a picture pastes it into the chat before the results (Paste/Send), or offers **Copy picture** (Copy).
- [x] **Show what a script changed.** After `PY`/`PS`, a short diff for the text files it touched, Office and PDF files included (by their text).
- [x] **Git awareness.** Branch and status in the session message, plus `@@DIFF`, which falls back to Shotgun's backups outside Git.
- [ ] **More skills.** Today only Anthropic's four document skills (docx, xlsx, pptx, pdf) ship. Browse and add others: Anthropic's own, community ones, and ones useful in a work context. Open questions: where the user picks them from (a list in the window, a folder they drop skills into), how they're fetched where the network is blocked, and how the skills list in the prompt stays short as it grows. Beyond Office files and Python, think about what else helps people work (see the ideas discussed in chat). Candidates:
  - **Outlook through COM, read and draft only.** Read mail and the calendar, and draft replies; Shotgun never sends. Maybe shorthands to skim the inbox quickly. Brainstorm the actions or skill shape and the approval rules.
  - **Meeting minutes.** Turn a transcript or notes into minutes, a task list and follow-up drafts. Maybe read Teams through COM too (to check whether Teams exposes anything useful).
  - **Data analysis and charts** (pandas, matplotlib, Excel charts), tied to the viewer below.
  - **Windows search,** read-only, across the machine rather than the workspace only.
  - PDF: the `pdf` skill already ships; check it covers OCR, forms and pulling tables into Excel, and add what's missing.
- [ ] **Viewer for images, charts and data (like artifacts).** The web AI can't make artifacts, so Shotgun shows what the AI creates: pictures, charts, tables, maybe diagrams and simple pages. Brainstorm what the AI writes (an image file, an HTML file, a new action) and where it shows (a pane in the window, a separate window).
- [ ] **Context and cost per chat.** Show how full the chat's context is and what the chat has cost, so Continue in new chat can be suggested in time. The data is on the chat page (context use, credits): find how to read it from the chat window. Cost is the credits at the start of the chat minus at the end, which only holds with no parallel chats.

- [ ] **Check how the switch between the chat and Shotgun behaves, and how to configure it.** Shotgun switches back and forth on its own: a copied block that needs review takes the keyboard, and after a run the focus goes back to the chat, where the Results setting (Copy, Paste, Send) can paste or paste and send. Test how this behaves today in the real window: in the chat window and with your own browser, with each Results setting, with Approval on Ask and on Auto all, and when the focus was somewhere else (another app, the message box, a second monitor). Write down what goes wrong or surprises (a paste into the wrong window, a lost focus, a send too early), and decide the best setup and the defaults to recommend, and whether anything needs to be configurable.
  - **Reviewed from the code (not yet in the real window); proposals waiting for a yes, nothing changed yet.**
    - Chat window: the page types the results itself (no keystrokes) and waits for the Send button, so it doesn't depend on focus; but `_show_chat()` brings the window forward every turn, even for Paste and Send.
    - Own browser: Shotgun remembers the *window* the block was copied from, not the tab, then activates it, puts the keyboard in the message box (UI Automation) and types Ctrl+V and Enter with fixed 0.25 s pauses.
    - Found: (1) a tab switched during the run gets the paste, and with Send the Enter; (2) a large paste may not be done 0.25 s later, so Enter sends it half done; (3) Shotgun takes the keyboard at once (blocks to review, results going back) even while you're typing elsewhere, so keystrokes land in the wrong window; (4) hands-free runs (Auto all + Send) have no cap or pause; (5) the beep can't be turned off; (6) if Windows refuses the focus, the loop just stops with the results on the clipboard.
    - **Built: A, B and C (0.3.1); D and F (0.3.2).** E (pause hands-free runs) was declined.
    - Proposed: A. check the browser window's title before typing into it and fall back to "press Ctrl+V" when it changed; B. wait longer before Enter in proportion to the size; C. wait until you've stopped typing (about 0.7 s, up to about 8 s) before taking focus or typing; D. a setting for whether the chat window comes forward after a run (Always, or Only when I need to act); E. pause hands-free runs after N turns in a row with nobody acting (N about 25) and show a Resume button; F. a Sound on/off setting.
    - Recommended setups: chat window + Auto read-only + Send (reads go by themselves, changes stop for review); own browser + Ask or Auto read-only + Paste (you press Enter); Auto all + Send only in the chat window, with Flagged scripts on Ask risky.
    - Still to test in the real window: the first turn of a chat (the title changes), a long result, tab switched mid-run, typing in another app when a block arrives, a second monitor, the browser minimised, Claude/ChatGPT/LibreChat each.

## 4. Safety and control (matters more as runs get more automatic)
- [x] **Risk flags on scripts.** Paths outside the workspace, deletes, network, registry, other programs and anything that can't be checked are flagged in the review, and never run on their own.

Dropped: approving single actions and allow rules (the three approval modes and Reject with a reason cover them).

## 5. Bigger bets (future)
- [ ] **Projects.** Today a workspace is one folder. A project is one or more folders worked on together, with the path guard, the session header, memory and history covering all of them.
- [ ] **Browser control.** Like Claude Code driving a browser: the AI opens and drives Shotgun's built-in browser in a separate window (one the user picks, or one the AI opens): click, type, navigate, read the page, take screenshots. A very big feature and a hard one: it needs a new family of actions, a way to see the page (text or screenshots through ATTACH), and approval rules for what the AI may click. For inspiration on how browser interaction is handled, look at open-source agents (OpenCode and similar open versions of Claude Code and Cowork).
- [ ] **Scheduled tasks.** Run a saved prompt at a set time or interval (a daily inbox summary, a weekly report). Probably hard: the AI lives in a web chat, so Shotgun would have to open a new chat at that time, send the prompt (with the session header) and let it loop, hands-free, with approvals set to Auto all. Open questions: the laptop has to be on and unlocked, the chat site may ask for a login or captcha, and what runs without anyone watching (read-only tasks first, results saved to a file or shown on return). It relates to "Fully unattended work" under Out of reach.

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
