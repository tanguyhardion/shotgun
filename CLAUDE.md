# Shotgun

A Windows desktop app (formerly Sidecar) that lets a **web-only AI** (no API, no desktop client) work on local files in a Claude Code-like loop. The AI writes an `@@ACTIONS` block. The user copies it, and Shotgun picks it up from the clipboard, previews it, runs it after approval, and puts the results on the clipboard to paste back into the chat.

## Layout
```
shotgun/                 the Python package; run it with `python -m shotgun`
  core/                  all logic, no GUI, standard library only
  app/                   the pywebview window and its bridge to the page
  tk_app.py              the old Tkinter window
  resources/             prompt_template.md, chat_watch.js
web/                     the page's source (React + TypeScript + Tailwind, Vite)
ui/                      the page's build output, committed
tests/                   unittest suites
tools/make_icon.py       the app icon
skills/                  fetched by get_skills.ps1, not in git
```
- `shotgun/core/`: modules from the bottom up. `constants` (names, folders, limits, `Settings`, the package and checkout paths), `errors` (`ParseError`, `ActionError`), `text` (text files with their encoding and line endings, `truncate`, `unified_diff`, `human_size`), `todo` (the task list), `protocol` (`Action`, `parse`, `looks_like_block`, `needs_user`), `workspace` (`Workspace`: path guard, scans, turn counter, history), `undo` (`TurnRecord`, `undo_last`, `prune_snapshots`), `extract` (`extract_lines`: Office and PDF text for READ), `process` (`run_process`, `python_exe`), `background` (`BACKGROUND`), `git`, `skills` (`SKILLS_DIR`, `read_skill`, and the Windows note SKILL adds), `environment` (`detect_environment`, `find_office`), `messages` (`preview` and the notes for the AI), `risk` (`script_risks`), `session` (instructions, session header, hand-off, context). `core/__init__.py` re-exports everything callers use, so code outside the core writes `from shotgun import core; core.parse(...)`. Tests that patch a name patch the module that owns it (`skills.SKILLS_DIR`, `git.in_git_repo`).
- `shotgun/core/runner/`: `Runner` is assembled from one mixin per family of actions: `files` (READ, LIST, GLOB, GREP), `changes` (WRITE, EDIT, DELETE, MOVE, COPY, MKDIR, plus `apply_edits`), `diff` (DIFF), `scripts` (PS, PY, OUTPUT, STOP), `conversation` (ATTACH, SKILL, TODO, ASK, PLAN). `base.RunnerBase` holds the shared state, `_spill` and `_text_of`; `__init__` holds `run_turn`, which calls `do_<kind>` by name (a test checks every action kind has one).
- `shotgun/app/`: the window, via pywebview (WebView2). `api.Api` holds the state and is the bridge: its public methods, inherited ones included, are callable from JS (`window.pywebview.api.*`); Python pushes events to the page with `Api._emit(event, data)` → `window.shotgun.receive`. `Api` keeps the settings, the workspace, the clipboard watcher thread (polls `GetClipboardSequenceNumber`, and sends the background process list to the page when it changes), loading blocks and the worker thread that runs turns; its mixins hold the rest: `chat.ChatWindow` (the chat window: `open_chat` opens the chat site in a second pywebview window whose only bridge is `ChatBridge.offer` and `ChatBridge.session`, accepted only from the configured chat host; the block's answer goes back through `_chat_reply` into the page), `delivery.Delivery` (handing the answer back: once it's on the clipboard, focus goes back to the window the block was copied from, and the Results setting `back` can paste it there with Ctrl+V, or paste and send with Enter; pictures for ATTACH via `_attach`, pasted into the chat before the results, or Copy picture in the results), `context.ContextCopies` (the Copy buttons), `history.ChatHistory` (past chats and resuming one). Also: `clipboard` (Win32 clipboard through ctypes: `Clipboard`, `picture_data`, `digest`), `focus` (`Focus`: a copied block that needs review takes the keyboard; `Composer`: clicking the chat's copy button takes the keyboard from its message box, so before pasting, Shotgun finds the box through UI Automation, via the pythonnet that pywebview loads, and focuses it; if it can't, it types nothing. An identical block copied again within 30 s of its answer, or while it's pending, is ignored; the chat window's watch offers each AI message once, by element, so the same block in a new message after one it offered runs again), `describe` (`describe()`: an action as the page shows it), `window` (title bar, geometry, icon, theme; `track_placement` saves each window's size, position and maximized state as it closes and restores them before it's shown), `config` (paths, fixed choices, `load_config`/`save_config`), `main` (`main()`).
- `shotgun/resources/chat_watch.js`: injected into the chat window's page (any site; known selectors for LibreChat, ChatGPT, Claude, Gemini, generic fallbacks). It offers the last `@@ACTIONS` block once its answer is finished (ends with `@@DONE`, text still, no Stop button) and only if the page is "armed" (a message was sent, or the block was seen streaming), so blocks already in the chat are never offered; `window.__shotgun.reply(text, mode)` types results into the message box, after `window.__shotgun.picture(b64, name, type)` for ATTACH pictures. Whatever the Results setting, the user's first message in a new chat (no user or AI message on the page) is held, `ChatBridge.session` returns the session header (and marks the chat start), and it goes in front of the message before it's sent. Plain JS, no build; test it in Chromium against a fake page.
- `web/`: the page's source, in React + TypeScript + Tailwind, built by Vite. It follows https://liquidglass.onemorethink.dev. `src/state/`: `types.ts` (the bridge's `Api`, mirroring `shotgun/app`'s public methods, and the state's types), `store.ts` (state, the events from Python, the commands back), `results.ts` (`parseResults`). `src/views/` (setup and waiting, review, results, history). `src/components/`: `Chrome.tsx` (top bar, sidebar, status bar), `Dialogs.tsx`, `Help.tsx` (the ? dialog: a user guide; keep it in step with the README when features change), `Todo.tsx` (the task list), `icons.tsx`. `src/app.css` (color tokens for light and dark at the top). `src/mock/`: a fake api for designing in a browser (`index.html?mock`). Import across folders with the `@/` alias.
- `web/src/components/liquid-glass/`: the Liquid Glass UI components (MIT), copied verbatim from the registry. Don't edit them; re-fetch them. Glass is for controls only; panels are plain elements.
- `tools/make_icon.py`: the app icon (a glass window and pill). It writes `web/public/shotgun.svg` (top bar, favicon) and `web/public/shotgun.ico` (window and taskbar, set through `set_icon` from the build's copy in `ui/`); rebuild the page after running it.
- `ui/`: **build output** of `web/`, committed so the app needs no Node.js. Never edit it by hand: change `web/` and rebuild. The build writes `ui/build.json`, a hash of the page's sources, and `tests/test_ui_build.py` fails when `web/` changed without a rebuild.
- `shotgun/tk_app.py`: the old Tkinter window, run when pywebview is missing. Kept working but not extended.
- `shotgun/resources/prompt_template.md` (`core.TEMPLATE`): the AI's instructions, with nothing specific to a workspace or a machine, so users can save them once as a web AI's agent/project instructions (`build_instructions`). Placeholders: `{{SKILLS}}`, `{{VERSION}}` (a hash of the rendered text, so it changes with the template or skills). The per-chat part (workspace path, `detect_environment`, `workspace_map`, `git_section`) is the session header built in code (`build_session_header`). The window only offers the agent flow (Copy agent instructions once, Copy session per chat); `build_session_prompt` (both in one message) is left for the Tk fallback only. Anything that depends on the workspace or the machine goes in the header, never the template. The session header carries the current version, and the template tells the AI to say once when it differs from its own: that's the only out-of-date check (the app keeps no record of what was copied, since one person may maintain an agent shared by many).
- `skills/`: Anthropic's document skills (docx, xlsx, pptx, pdf; Apache 2.0), fetched by `get_skills.ps1`. Third-party content: don't edit it, re-fetch it.
- `tests/`: `test_core.py` (the core), `test_risk.py` (the script check), `test_app.py` (`describe()`, the chat window's bridge, resource paths), `test_ui_build.py` (`ui/` is up to date).

## Commands
```powershell
cd web; npm ci; npm run build              # type-check the page and rebuild ui/ (needs Node.js)
.\setup.cmd                                # create .venv if missing or broken, install both requirements, fetch skills if missing, launch
.\shotgun.cmd                              # just launch, from .venv (runs setup.cmd if there's no working .venv)
python -m pip install -r requirements.txt  # pywebview, for the window
python -m shotgun                          # run the app (--debug opens the WebView devtools)
python -m unittest discover tests -v       # tests (stdlib only), from the repository root
python -m pip install -r requirements-optional.txt   # Office/PDF libs used by READ and the AI's scripts
powershell -ExecutionPolicy Bypass -File .\get_skills.ps1   # (re)download skills
```
Run the tests both with and without the optional libraries installed. Code paths differ: READ falls back to raw-XML extraction when python-docx or python-pptx is missing or can't open a file.

## Git
- Repository: https://github.com/tanguyhardion/shotgun (private), branch `main`.
- **Commit and push as soon as a change is ready, without asking:** tests pass with and without the optional libraries and, for UI changes, `ui/` is rebuilt and the page checks out. Only hold off when the user explicitly asks you to wait. Commit straight to `main`: no feature branches or pull requests.

## Rules
- **The core uses only the standard library; running the window adds only pywebview.** `shotgun/app/main.py` imports `webview` lazily in `main()` and falls back to `shotgun/tk_app.py`, so the rest of the app stays importable and testable without it. The page must work offline: bundle fonts and libraries, no CDNs. Node.js is a build tool only, never needed to run the app. Keep `@ui-sdk/*` pinned (it's beta). Office and PDF libraries are optional: import them lazily behind `importlib.util.find_spec`, with a fallback or a clear "pip install X" error.
- **A protocol change touches three places together:** the parser (`core/protocol.py`) and a `do_<kind>` handler in the right `core/runner/` mixin, the action docs in `prompt_template.md`, and tests. The AI only knows what the prompt says.
- **Action failures go back to the AI as text,** never as crashes. Handlers raise `ActionError` with a helpful message (hints for EDIT mismatches, "did you mean" for missing paths). `run_turn` turns any exception into a FAILED block and skips the remaining actions.
- **Results must stay compact,** because they're pasted into a chat with limited context. Inside the `Runner`, cut long text with `_spill()`, which also saves the full text to `.shotgun/out/` and tells the AI how to READ it; plain `truncate()` elsewhere. Keep any new output small.
- **The glass lens reads label colors when it mounts or settles,** so a theme change would paint its next slide in the old theme's colors: `GlassTabs` are keyed by `s.theme`, and the store's initial theme is `light` to match the page's CSS before `boot()`. Keep both if you add glass tabs.
- **Page CSS goes inside `@layer`**, and the layer order is fixed by the `<style>` in `web/index.html`: unlayered rules would override the glass components' classes.
- **Anything Shotgun puts on the clipboard starts with `MARKER` (`### SHOTGUN`).** The clipboard watcher ignores text starting with it, which is what stops Shotgun from re-parsing its own results or the instructions, since both contain `@@ACTIONS` examples. Keep that prefix on any new clipboard output. `OWN_MARKERS` also ignores the old `### SIDECAR`.
- **File actions are confined to the workspace** and can't touch `.shotgun/` (`Workspace.resolve`). PS and PY scripts are NOT confined; approval is the safeguard. Don't weaken the path guard.
- **Flagged scripts never auto-run** (`core.script_risks`, `core/risk.py`): it reads the script (Python's `ast`; PowerShell's own parser, in a `powershell` process) and flags whatever isn't on its lists of harmless modules, commands and types. Add to those lists only what can't leave the workspace, reach the network or run other code. Don't tell the AI about it in the template.
- **Anything that changes files must be undoable:** call `rec.save(path)` before modifying, or `rec.before_script()` before running a script.
- **pywebview runs outside private mode** (`storage_path` = `%LOCALAPPDATA%\Shotgun\WebView`, a free `http_port`) so the chat window keeps its login; private mode is global to all windows. pywebview 6 serves `ui/` with no-store, so rebuilt pages aren't cached.
- **The GUI never blocks:** turns run in a worker thread; pywebview runs each JS→Python call in its own thread. The page updates only through `_emit` events, and `Api` attributes that aren't for the page must start with `_` (pywebview exposes public attributes to JS).
- **Questions and plans need the user:** a block with `ASK` or `PLAN` (`core.needs_user`) never auto-runs. The page collects the answers and the plan note and passes them to `Api.run(answers)`, which sets `Action.answer` before the turn runs. A `PLAN` block may hold read-only actions only (the parser refuses others), and rejecting it sends `rejection_message(plan=True)`.
- **Background processes** (`PS`/`PY background=true`) live in `core.BACKGROUND`, one per app, keyed by workspace: they outlive the turn's `Runner` but not Shotgun (`stop_all` at exit). Their output goes to `.shotgun/out/bg_<id>.log`.
- **A new action kind or result format also touches the page:** `describe()` and `KIND_ICON` (`web/src/views/Review.tsx`) for previews, and `parseResults()` (`web/src/state/results.ts`), which reads the `[n] LABEL  -> ok|FAILED|SKIPPED` lines of the results message.

## Target machine
A locked-down work laptop: Microsoft Office is installed, only pip packages can be installed (no installers, winget, npm or Node.js), and the network may block downloads. The prompt steers the AI to the Python libraries for editing closed Office files and to Office through COM (win32com or PowerShell) for recalculating, exporting to PDF, converting legacy formats and editing files open in Office. LibreOffice is only a fallback when it's present and Office isn't. `find_office()` reports the Office apps in the session header.

## Windows gotchas
- PowerShell runs as `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand <base64 UTF-16LE>`. Scripts over about 7000 characters go to a temporary `.ps1` file because of the command-line length limit. A UTF-8 output prelude is prepended. Errors may arrive as CLIXML on stderr; `_clean_clixml` decodes them.
- Python scripts run as `python -X utf8 <tmpfile>` with the workspace as the current folder. `python_exe()` picks a global Python (PATH, or the venv's base interpreter), falling back to the interpreter Shotgun runs in (the `.venv`); it avoids `pythonw.exe`, which has no console. `detect_environment` asks that same interpreter which libraries it has. READ's own extraction still runs in-process, so it uses the `.venv` libraries.
- Timeouts kill the whole process tree with `taskkill /T /F`.
- Text files keep their encoding (BOM, cp1252 fallback) and their line endings (CRLF or LF) through EDIT and WRITE.
- Skill folders contain paths over 260 characters, so copy them with `robocopy`, not `Copy-Item`.
- The skills were written for Linux. `scripts/office/soffice.py` and `xlsx/scripts/recalc.py` fail on Windows (`AF_UNIX`). Their other Python helpers work. The prompt and the SKILL action's output both tell the AI about this; keep them in sync.

## Runtime files (per workspace, in `.shotgun/`)
- `state.json`: turn counter, and `chat_start`: the turn before the current chat (set by Copy session and Continue in new chat).
- `history.json`: each turn's chat, action labels, statuses and changed files (last 200), for the hand-off (`build_handoff`) and the History view. A chat is named by its `chat_start`.
- `history/turnNNNN.json`: that turn's block, results and task list, for the History view and resuming a chat; pruned with `history.json`, removed by undo.
- `todo.json`: the AI's task list (`@@TODO`), sent to the page as the `todo` event and added to results while items are open.
- `snapshots/turnNNNN/`: backups plus `record.json`. The last 20 are kept. A script's whole-workspace snapshot is cut down at the end of the turn (`TurnRecord.settle`) to the files that changed plus the files it created, so undo touches nothing else; whatever undo replaces goes to `trash/undo-turnNNNN/`, and the undone turn leaves `history.json`.
- `trash/`: files removed by DELETE and by undo.
- `tmp/`: script files.
- `out/`: the full text of outputs cut short in the results (`turnNNNN_aN[_stdout|_stderr|_bg].txt`, `turnNNNN_all.txt` for the whole message), pruned with the snapshots, and background process logs (`bg_<id>.log`, replaced when the id is reused). The one place `Workspace.resolve` lets READ in (`allow_out`); everything else in `.shotgun/` stays off limits.
- `log.md`: every turn's actions and results.

The workspace's `SHOTGUN.md` is the AI's project memory: `build_session_header` includes it (capped at `Settings.memory_chars`). It's an ordinary workspace file, changed with EDIT/WRITE.

App settings are stored in `~\.shotgun_app.json`, including where each window was left (`window`, `chat_window`: restored rectangle in real pixels and `max`; ignored when its title bar is off every screen).

From before the rename: a workspace's `.sidecar/` is renamed to `.shotgun/` when opened (and stays off limits to file actions if it can't be), and `~\.sidecar_app.json` is read until the new settings file exists.
