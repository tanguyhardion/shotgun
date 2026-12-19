# Shotgun

Shotgun lets a web-only AI (ChatGPT, Claude, or anything else on a web platform) work on files on your Windows PC, step by step. The AI writes an **action block**; Shotgun shows it to you, runs it after you approve, and hands the results back to the chat.

```
AI chat ──@@ACTIONS block──▶ (copied, or taken  ──▶ Shotgun: preview → approve → run in workspace
   ▲                          by the chat window)                                  │
   └──── results: on the clipboard (Copy), pasted (Paste), or pasted and sent (Send) ◀┘
```

There are two ways to use it, and the **Results** setting (Copy, Paste or Send) works with both:
- **The chat window (recommended):** your AI chat opens in a Shotgun window, and you copy nothing. You write your task in a new chat and Shotgun puts the session message in front of it; it takes each block by itself as soon as the AI's answer finishes.
- **Your usual browser:** you paste the session message into a new chat yourself, and click each block's copy button; Shotgun picks the block up from the clipboard.

## Setup
**Quick way:** install Python 3.10 or newer, then double-click `setup.cmd`. It creates a virtual environment in `.venv` (if there isn't a working one, for example after a Python upgrade), installs both requirements files into it, downloads the skills if they're missing, and starts Shotgun. The first run takes several minutes, mostly for pandas and PyMuPDF. Later runs skip the install unless a requirements file changed, so `setup.cmd` also works as the everyday launcher. To just start Shotgun, without the checks, double-click `shotgun.cmd` (it runs `setup.cmd` if there's no working `.venv`).

**Single exe:** run `build_exe.cmd` to build `dist\Shotgun.exe` (PyInstaller, one file with the page, resources and skills bundled; needs the `.venv` from `setup.cmd`).

**By hand:**
1. Python 3.10 or newer, and the window library:
   ```
   python -m pip install -r requirements.txt
   ```
   That installs pywebview, which shows Shotgun's window with Windows' built-in WebView2 (Edge). Without it, Shotgun opens a basic Tkinter window instead.
2. Recommended: the Office and PDF libraries the AI's scripts will use:
   ```
   python -m pip install -r requirements-optional.txt
   ```
3. Optional: Anthropic's document skills, which give the AI expert guides and helper scripts:
   ```
   powershell -ExecutionPolicy Bypass -File .\get_skills.ps1
   ```
   You can also copy the `docx`, `xlsx`, `pptx` and `pdf` folders from https://github.com/anthropics/skills into `skills\` yourself.
4. Microsoft Office (Word, Excel, PowerPoint), if installed, is what the AI uses to recalculate formulas, export to PDF, convert legacy files and edit files you have open, by driving it through COM. Nothing else needs installing: LibreOffice is only a fallback for machines without Office.

## Use
Double-click `shotgun.cmd`, or from the Shotgun folder:
```
python -m shotgun
```
1. Click **Choose folder…** (or the workspace chip at the top) and pick a folder. The AI can only touch files inside it.
2. Once: click **Copy agent instructions** in the sidebar and paste them into a saved agent's instructions in your AI (an "agent", "project" or "gem": reusable instructions every chat with it gets). They teach the AI the protocol, the rules and the available skills, and hold nothing specific to a folder or a machine.
3. For each chat: click **New chat** (see the chat window below), pick the agent and write your task; Shotgun puts the session message in front of it. In your usual browser, click **Copy session** (under Tools), paste it into a new chat with the agent, and add your task. The session message holds what changes: the workspace path, your machine's setup (Windows, PowerShell, Python, which libraries and tools are installed), the folder layout and the project memory.

   **Project memory:** `SHOTGUN.md` at the top of the workspace is the AI's notes between chats (what the project is, conventions, what worked, your preferences). Every session message includes it (up to 8000 characters), and the AI keeps it up to date with `EDIT`. You can edit it yourself, or ask the AI to "remember" something.

   The instructions carry a version (`v1a2b3c`). Each session message carries the current one too, so when the two differ (Shotgun's prompt or skills changed), the AI says so at the start of the chat: whoever set up the agent copies the instructions again and updates it. That works the same when one person maintains an agent shared with others.
4. When the AI answers with an action block, the chat window hands it to Shotgun as soon as the answer finishes; in your usual browser, click the code block's **copy** button and Shotgun picks it up from the clipboard. Shotgun comes to the front and lists each action for review. Step through them with ↑/↓: edits and overwrites show as a diff with line numbers, scripts show the full code, and actions that will fail as written are flagged before you run anything.
5. Click **Run turn** (Ctrl+Enter), or **Reject…** with a reason for the AI. When the AI asks you something (`@@ASK`), click an option (or press 1–8) or type your own answer, then **Send answer**. Don't want to answer? **Skip question** (or S): the AI goes on without it and says what it assumed. When it proposes a plan (`@@PLAN`), **Approve plan**, with an optional note, or **Send back…** with what to change. Questions and plans always wait for you, whatever the approval mode.
6. The results are copied for you and shown action by action. Paste them into the chat, or set **Results** (sidebar) to Paste or Send to have Shotgun do it (clicking the chat's copy button takes the cursor out of its message box, so Shotgun puts it back first; if it can't find the box, it types nothing and asks you to click it and press Ctrl+V). In your own browser Shotgun also types nothing if you were typing elsewhere (it waits until you've paused, up to about 8 seconds) or if the browser is on another tab than the chat's, and it waits longer before Enter for a big result. Repeat until the AI says it's done.

**Chat window (nothing to copy):** click **New chat** in the sidebar and give your chat's address (leave it empty to copy the session instead) (your company's LibreChat, ChatGPT, Claude…). It opens in a Shotgun window; sign in once and the login is kept. Start a new chat there and just write your task: Shotgun puts the session message in front of your first message as it's sent (if you paste the session yourself, it isn't added twice). From then on, Shotgun picks up the AI's block by itself as soon as its answer finishes, and hands the results back in that window as the **Results** setting says (Copy, Paste, or Send for a hands-free loop with Auto all). Only blocks from answers that finish while the window is open are picked up, never ones already in the chat; to run an old block again, copy it. The chat can only offer blocks to Shotgun: they go through the same review as copied ones. Some sign-ins (Google's, notably) refuse windows like this one; email/password and Microsoft sign-ins work. The login is stored in `%LOCALAPPDATA%\Shotgun\WebView`. If a block isn't picked up, check that it ends with a `@@DONE` line (ask the AI to resend it if not); copying it still works either way.

**Long tasks:** the AI keeps a task list (`@@TODO`) that shows in the sidebar. When a chat's context fills up, click **Continue in new chat**: it copies a session message with the goal, the task list, the files changed and what each turn did, so a new chat with the agent picks up where the old one stopped. (Shotgun counts a chat from your last **New chat**, **Copy session**, **Continue in new chat**, or new chat started in the chat window; the sidebar's **This chat** shows its name, start and turns, and Activity marks where an earlier chat ends.)

**Chat names:** the AI names each chat in its first block (`@@ACTIONS title="..."`); in the chat window, the first message names it until then. Rename one in the history (**Rename**; an empty name goes back to the automatic one).

**Chat history** (sidebar) lists the workspace's past chats, grouped by date, with a search box (names, dates like `2026-12`, files, actions, and the text of blocks and results): each turn's actions, the AI's block, the results and the files changed. **Resume in new chat** copies the same kind of session message for one of them, and brings back its task list. The last 200 turns are kept in `.shotgun\history\`; undone turns leave it.

**Background processes:** the AI can start a server or a long script with `background=true` and check on it later. Running ones are listed under **Background** in the sidebar, where **Stop** ends one. They all end when Shotgun closes.

Everything Shotgun copied for the chat this session (turns, rejections, undo notes, prompts) is listed under **Activity** in the sidebar; click one to see it again or **Copy again**.

The **?** at the top right opens a short in-app guide to all of this.

The window follows the Windows light/dark setting; the sun/moon button at the top right switches it and remembers your choice.

**Settings** (the gear at the top right): the chat site's address (an open chat window goes to the new one at once), whether the chat window opens again at startup, whether it comes forward when results are sent to it on their own (Results = Send; with Copy or Paste it always does), a Sound switch for the beeps, an **Outlook** switch (off by default; see below), and the theme: Light, Dark, or System (the Windows setting, read when Shotgun starts). **Data** (with a workspace open) shows the space Shotgun's records take in its `.shotgun` folder (chat history, undo backups, saved outputs, trash) and clears each kind after a confirmation; your own files are never touched, clearing backups means Undo can no longer restore, and the turn counter keeps counting. Approval, Results and Flagged scripts stay at the bottom of the sidebar, under **Quick settings** with Watch clipboard (fold it away with its chevron and it shows the current choices in small text; the page remembers whether it was folded); each workspace remembers its own (a workspace you haven't set yet starts with the last ones you chose). **Advanced** (folded) picks the Python and the PowerShell that run the AI's scripts: Automatic or one of those found on the PC (Windows PowerShell, PowerShell 7), or any program you point at. A program is run once to check it before it's saved, and the session message names the one in use. It also holds the **limits**: output per action and per results message, how much of SHOTGUN.md goes in the session message (a Tokens / Characters toggle picks the unit for these three; tokens is the default, about 4 characters each), the script time limits, the size above which scripts aren't backed up for undo (200 MB), and the lines per READ. Each is checked against a sensible range, applies from the next turn, and **Back to the defaults** undoes them all.

To give the AI files, you can:
- attach them to the chat directly (the AI then edits the workspace copy through actions), or
- use **Share files…** to paste a text extract with line numbers. Files from outside the workspace can be copied in first.

## Actions the AI can use
| Action | What it does |
|---|---|
| `READ path offset limit` | Text with line numbers; Word, Excel, PowerPoint and PDF as a read-only text extract |
| `LIST path depth` / `GLOB pattern` / `GREP pattern glob i context` | Explore and search; GREP also searches the text of Word, Excel, PowerPoint and PDF files |
| `WRITE path` … `@@END` | Create or replace a text file |
| `EDIT path` `@@OLD`/`@@NEW` … `@@END` | Exact find-and-replace (must match exactly once, or `all=true`) |
| `PS timeout` … `@@END` | Run Windows PowerShell in the workspace |
| `PY timeout` … `@@END` | Run Python in the workspace; reports created, modified and deleted files, with a diff of what changed in text and Office files (PS too) |
| `PS`/`PY background=true name wait until` … `@@END` | Start a script that keeps running (a server, a long job); returns its first output |
| `OUTPUT id wait until` / `STOP id` | A background process's state and new output / end it |
| `ASK question multi` … `@@END` | Ask you something, one button per line; your answer (or that you skipped it) is the result |
| `PLAN title` … `@@END` | A plan for you to approve (with a note) or send back, before anything changes |
| `DELETE path` | Move to Shotgun's trash |
| `MOVE path to` / `COPY path to` / `MKDIR path` | Move or rename, copy, create folders, inside the workspace (undo-able; `overwrite=true` to replace) |
| `DIFF path since` | What changed: uncommitted changes in a Git repository, otherwise (or with `since="chat"` or a turn number) the changes made in this chat, from Shotgun's backups |
| `ATTACH path` | A picture (.png, .jpg, .gif, .webp) goes into the chat with the results; any other file opens in Explorer for you to upload |
| `SKILL name file` | Load a skill guide from `skills\` |
| `MAIL folder unread since from search limit` | Outlook: list mail, newest first, one line each (short id, date, unread mark, sender, subject) |
| `MAIL id full save` | Outlook: read one message or event without the quoted thread (`full=true` keeps it); `save="folder"` saves its attachments into the workspace (undo-able) |
| `CALENDAR from to` / `CALENDAR id` | Outlook: the events in a range (recurring ones included), or one event |
| `DRAFT reply_to\|reply_all\|forward to cc subject attach` … `@@END` | Outlook: save a mail in Drafts. Never sent: you send it from Outlook; Undo deletes it |
| `TODO goal` … `@@END` | The AI's task list (`[ ]`, `[>]`, `[x]` lines): shown in the sidebar and added to the results while items are open |

Actions run in order. When one fails, the changes and scripts after it are skipped (read-only actions still run), and the results tell the AI why.

**Pictures (ATTACH):** with **Paste** or **Send** (Results), Shotgun pastes the picture into the chat's message box, then the results, in one message. With **Copy**, or if the chat doesn't take it, use **Copy picture** in the results and paste it yourself. With an ordinary browser, Shotgun pastes PNG files (any picture once Pillow is installed); the chat window takes PNG, JPEG, GIF and WebP.

**Outlook:** with **Settings > Outlook** on, the AI reads mail and the calendar and writes drafts through classic Outlook (the new Outlook has no COM interface). Shotgun runs its own fixed PowerShell script for these, which has no way to send: drafts wait in Drafts until you send them, and Undo last turn moves them to Deleted Items. MAIL and CALENDAR are read-only (they run under *Auto read-only*, and reading doesn't mark mail as read); DRAFT and saving attachments wait for approval like any change. Everything read goes to the chat site, which is why the switch starts off. The session message tells the AI whether it's on. Outlook ids are cut to 8 characters for the chat; the map back is in `.shotgun\outlook_ids.json`.

**Git:** when the workspace is in a Git repository and Git is installed, the session message includes its branch, uncommitted changes and last commits. Elsewhere, `DIFF` uses Shotgun's own backups instead.

When an output is too long for the chat, the results keep its start and end, and the full text is saved in `.shotgun\out\` (for the last 20 turns). The results say which lines were cut, so the AI can `READ` them from there instead of running the action again. That folder is the only part of `.shotgun` the AI can read.

## Safety
- **Approval modes** (top right): *Ask* (default), *Auto read-only* (runs turns that only read), or *Auto all*. Keep "ask" until you trust the flow.
- **Flagged scripts:** Shotgun reads each PS or PY script without running it and lists what it finds, line by line, in the review. *Notes* (opening a document or an ordinary app with `Start-Process` or `os.startfile`, deleting files, reading environment variables or the temp folder) don't stop a script. *Risky* findings do, even with *Auto all*: a path outside the workspace, starting other programs, something that can't be checked, and, the most serious, the network, the registry, code built at run time, ending processes, macros. The **Flagged scripts** setting (sidebar) is *Ask all* (notes wait too), *Ask risky* (the default) or *Never ask*, which lets everything run except what writes outside the workspace or sends something (mail, for one): a script that only reads outside it (`open(path)`, `Get-Content`, `Copy-Item` from it, listing a folder) runs, and a path that isn't clearly only read counts as a write and waits. Undo restores the workspace in every case, not what a script did outside it. The check catches mistakes, not a script written to slip past it.
- **Workspace only:** paths outside the workspace and the `.shotgun` folder are refused for READ, WRITE, EDIT, DELETE, MOVE, COPY and the other file actions. **Scripts (PS/PY) are not confined**: they run with your permissions. That's what the approval step is for, so read them before you run them.
- **Undo:** Shotgun backs up every file it changes. Before the first script of a turn, it snapshots the whole workspace (if under 200 MB). **Undo last turn** restores the files that turn changed (scripts included) and moves files it created to `.shotgun\trash`; it leaves every other file alone, and if you edited one of its files since, your version goes to the trash too. Files outside the workspace are covered too: before a script runs, Shotgun backs up the files it names there (unless it only reads them) and the documents open in Word, Excel or PowerPoint that it works on, when they have a copy on the PC (a SharePoint or OneDrive library synced to the PC counts; its web address is matched to the synced folder). Undo restores them. A file still open in Office is locked, so it can't be overwritten: Shotgun says so, and keeps the earlier version in `.shotgun\trash\undo-turnNNNN\outside` to copy back once you close the file. A document that exists only online has no copy to back up: the results tell the AI (SharePoint's own version history is the way back). Undo again to go further back; the last 20 turns are kept.
- **Log:** every turn is recorded in `.shotgun\log.md`.
- **Untrusted content:** files the AI reads can contain text that tries to steer it. The approval step protects against that too.

## Files
- `shotgun/`: the Python package
  - `core/`: parser, actions, backups and undo, results and prompts. No GUI, standard library only.
  - `app/`: the window: pywebview plus the bridge between the page and the core
  - `tk_app.py`: the basic Tkinter window, used when pywebview isn't installed
  - `resources/prompt_template.md`: the AI's instructions. Edit it to change how the AI behaves.
- `web/`: the page's source (React, built with Vite), using [Liquid Glass UI](https://liquidglass.onemorethink.dev) components. To change the interface you need Node.js: `cd web`, `npm ci`, then `npm run build`, which rewrites `ui/`.
- `ui/`: the built page the app loads. Running Shotgun needs no Node.js. To see it in a browser with sample data, serve `ui/` (`python -m http.server -d ui`) and open `index.html?mock` (add `&pending`, `&results`, `&pictures`, `&theme=dark`).
- `tests/`: the tests. `tools/`: the icon generator.
- `setup.cmd`, `shotgun.cmd`, `get_skills.ps1`, `requirements-optional.txt`: setup and launching

Run the tests: `python -m unittest discover tests -v`

## License
Proprietary: all rights reserved. See [LICENSE](LICENSE), which also lists the third-party components and their licenses.
