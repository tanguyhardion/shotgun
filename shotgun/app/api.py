"""Api: the bridge between Python and the page. Its public methods are callable from JavaScript
(window.pywebview.api.*), inherited ones included; Python pushes events to the page with _emit. Every
attribute that isn't for the page starts with _, because pywebview exposes public attributes too.

The chat window, handing results back, the Copy buttons and the chat history are mixins (chat.py,
delivery.py, context.py, history.py); this module holds the state, the settings, the clipboard watcher and the turns."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from .. import __version__, core
from .chat import ChatWindow
from .clipboard import Clipboard, digest
from .config import BACK, MALFORMED_MAX, MODES, load_config, save_config
from .context import ContextCopies
from .data import DataTools
from .delivery import Delivery
from .describe import describe
from .focus import Composer, Focus
from .history import ChatHistory
from .tools import ScriptTools
from .window import system_theme, titlebar


class Api(ScriptTools, DataTools, ChatWindow, Delivery, ContextCopies, ChatHistory):
    """Methods JavaScript calls (window.pywebview.api.*). Public attributes are exposed too, so
    everything that isn't a method for the page is private."""

    def __init__(self):
        self._cfg = self._load_cfg()
        self._settings = core.Settings()
        self._apply_script_tools()
        self._ws: core.Workspace | None = None
        self._pending: list[core.Action] | None = None
        self._busy = False
        self._lock = threading.RLock()
        self._window = None
        self._clip = Clipboard()
        self._focus = Focus()
        self._hwnd = 0              # Shotgun's own window, set once it's shown
        self._return_to = 0         # the window a block was copied from (the AI chat), to go back to
        self._return_title = ""     # its title then: the browser's tab, so results never go into another one
        self._composer = Composer()  # that chat's message box, to paste into
        self._block = (None, 0.0)   # the last block loaded, and when its answer went back
        self._block_offered = False # that block came from the chat window's watch (a message of its own)
        self._malformed = 0         # malformed blocks in a row: past MALFORMED_MAX, the error waits for the user
        self._webview = None        # the pywebview module, set by main()
        self._chat = None           # the chat window (open_chat), while it's open
        self._chat_hwnd = 0
        self._via_chat = False      # the pending block came from the chat window: answer there
        self._exiting = False
        self._out = ""              # the last text put on the clipboard
        self._last_clip = None
        self._procs = ""            # the background processes as last sent to the page
        self._pictures: list[Path] = []     # images the turn's ATTACH actions send to the chat
        self._ready = threading.Event()
        ws = self._cfg.get("workspace")
        if ws and Path(ws).is_dir():
            try:
                self._ws = core.Workspace(ws)
            except OSError:
                pass

    # ---- plumbing
    def _emit(self, event: str, data=None):
        if self._window is not None and self._ready.is_set():
            payload = json.dumps({"event": event, "data": data})
            try:
                self._window.evaluate_js(f"window.shotgun && window.shotgun.receive({payload})")
            except Exception:
                pass

    def _status(self, msg: str, kind: str = "idle"):
        self._emit("status", {"msg": msg, "kind": kind})

    def _load_cfg(self) -> dict:
        return load_config()

    def _set_cfg(self, key: str, value):
        self._cfg[key] = value
        self._save_cfg()

    def _save_cfg(self):
        self._cfg["workspace"] = str(self._ws.root) if self._ws else None
        save_config(self._cfg)

    def _theme(self) -> str:
        t = self._cfg.get("theme", "system")
        return t if t in ("dark", "light") else system_theme()

    def _ws_info(self):
        if not self._ws:
            return None
        root = self._ws.root
        return {"path": str(root), "name": root.name or str(root), "parent": str(root.parent)}

    def _copy(self, text: str, title: str, kind: str = "note", ok: bool = True, turn=None, pictures=None,
              clip: bool = True):
        """Put Shotgun output on the clipboard (unless `clip` is false: it went into the chat window
        already) and show it in the results view."""
        if clip:
            self._clip.set(text)
            self._last_clip = digest(text)
            self._out = text
            if kind != "turn":
                self._pictures = []
        self._emit("output", {"title": title, "kind": kind, "ok": ok, "turn": turn, "text": text,
                              "time": time.strftime("%H:%M"), "pictures": pictures or []})

    def _beep(self):
        if not self._cfg.get("sound", True):
            return
        try:
            import winsound
            winsound.MessageBeep()
        except Exception:
            pass

    def _need_ws(self) -> bool:
        if not self._ws:
            self._status("Choose a workspace folder first.", "error")
            self._emit("need_workspace")
            return False
        return True

    # ---- page lifecycle
    def init(self):
        self._ready.set()
        return {"version": __version__, "workspace": self._ws_info(), **self._prefs(),
                "watch": self._cfg.get("watch", True), "theme": self._theme(),
                "themePref": self._cfg.get("theme", "system"),
                "chatRestore": self._cfg.get("chat_restore", True), "chatForward": self._cfg.get("chat_forward", True),
                "sound": self._cfg.get("sound", True),
                "outlook": self._settings.outlook, "todo": self._todo(), "procs": self._proc_list(),
                "chat": self._chat_info(), "chatNow": self.current_chat()}

    def _todo(self):
        return core.load_todo(self._ws) if self._ws else {"goal": "", "items": []}

    def _proc_list(self):
        return core.BACKGROUND.summary(self._ws) if self._ws else []

    def _send_procs(self, force=False):
        """The background processes, to the page, when they changed (one started, ended or was stopped)."""
        procs = self._proc_list()
        key = json.dumps([(p["id"], p["running"]) for p in procs])
        if force or key != self._procs:
            self._procs = key
            self._emit("procs", procs)

    def stop_process(self, pid: str):
        """The user stops a background process from the sidebar. The AI sees it in its next @@OUTPUT."""
        if self._ws and core.BACKGROUND.stop(self._ws, pid, "the user"):
            self._status(f"Stopped {pid}. The AI sees it the next time it checks its output.", "ok")
        self._send_procs(force=True)

    # ---- settings
    # Approval, Results and Flagged scripts are remembered per workspace (config "workspaces"). A
    # workspace that has none of its own uses the last one chosen anywhere, so a new folder starts
    # as the previous one was left.
    def _ws_key(self) -> str:
        return os.path.normcase(str(self._ws.root)) if self._ws else ""

    def _pref(self, key: str, default: str) -> str:
        own = self._cfg.get("workspaces", {}).get(self._ws_key(), {})
        return own.get(key) or self._cfg.get(key, default)

    def _set_pref(self, key: str, value: str):
        self._cfg[key] = value
        if self._ws:
            self._cfg.setdefault("workspaces", {}).setdefault(self._ws_key(), {})[key] = value
        self._save_cfg()

    def _mode(self) -> str:
        m = self._pref("mode", MODES[0])
        return m if m in MODES else MODES[0]

    def _back(self) -> str:
        b = self._pref("back", BACK[0])
        return b if b in BACK else BACK[0]

    def _prefs(self) -> dict:
        """The three per-workspace choices as the page's indexes."""
        return {"mode": MODES.index(self._mode()), "back": BACK.index(self._back()),
                "flagged": core.POLICIES.index(self._policy())}

    def set_mode(self, i: int):
        self._set_pref("mode", MODES[max(0, min(int(i), 2))])

    def _policy(self) -> str:
        """What waits for the user among a script's findings: all of them, the ones worth asking about
        (default) or none (the setting "Flagged scripts")."""
        p = self._pref("flagged", "risky")
        return p if p in core.POLICIES else "risky"

    def set_flagged(self, i: int):
        self._set_pref("flagged", core.POLICIES[max(0, min(int(i), len(core.POLICIES) - 1))])

    def set_back(self, i: int):
        self._set_pref("back", BACK[max(0, min(int(i), 2))])

    def set_watch(self, on: bool):
        self._cfg["watch"] = bool(on)
        self._save_cfg()
        if on:   # don't pick up whatever was copied while not watching
            self._last_clip = digest(self._clip.get() or "")

    def set_theme(self, theme: str):
        """"light", "dark" or "system" (what Windows is set to, read at startup). Answers the one in use."""
        self._cfg["theme"] = theme if theme in ("light", "dark", "system") else "system"
        self._save_cfg()
        titlebar(self._window, self._theme())
        if self._chat is not None:
            titlebar(self._chat, self._theme())
        return self._theme()

    # ---- workspace
    def choose_workspace(self):
        import webview
        start = str(self._ws.root) if self._ws else str(Path.home())
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)
        if not res:
            return None
        try:
            self._ws = core.Workspace(res[0])
        except OSError as e:
            self._status(f"Can't use that folder: {e}", "error")
            return None
        self._save_cfg()
        self._emit("prefs", self._prefs())
        self._emit("todo", self._todo())
        self._emit("chatinfo", self.current_chat())
        self._send_procs(force=True)
        self._status("Workspace set. Next: " + ("start a new chat in the chat window and write your task."
                                                if self._chat is not None else
                                                "copy the session and paste it into a new chat with your agent."), "ready")
        return self._ws_info()

    def open_workspace(self):
        if self._ws:
            os.startfile(self._ws.root)

    # ---- clipboard / blocks
    def read_clipboard(self):
        self._check_clipboard(force=True)

    def _check_clipboard(self, force=False):
        if self._busy:
            return
        text = self._clip.get()
        if text is None:
            if force:
                self._status("The clipboard has no text.", "idle")
            return
        h = digest(text)
        if h == self._last_clip and not force:
            return
        self._last_clip = h
        if not core.looks_like_block(text):     # ordinary text: leave it alone, never touch the clipboard
            if force:
                self._status("No @@ACTIONS block on the clipboard.", "idle")
            return
        if self._repeat(text) and not force:
            return
        fg = self._focus.current()               # where it was copied: the AI chat, unless it's us
        if fg and fg == self._chat_hwnd and self._chat is not None:
            self._from_chat(text, check=False)   # copied in Shotgun's chat window: answer there
            return
        self._via_chat = False
        self._return_to = fg if fg and fg != self._hwnd else 0
        self._return_title = self._focus.title(self._return_to) if self._return_to else ""
        if self._return_to:
            self._composer.prefetch(self._return_to)
        self._load_block(text)

    def load_text(self, text: str):
        if text and text.strip():
            self._return_to = 0
            self._via_chat = False
            self._load_block(text)

    def _repeat(self, text: str, offered: bool = False) -> bool:
        """The block that's pending or running, or whose answer just went back, once more: the chat
        window offered it and it was also copied, or the chat's copy button was pressed again.
        `offered`: the chat window's watch offers it, and it offers each AI message once, so after a
        block it offered too, the same block again is a new message (the AI checking a background
        process with the same @@OUTPUT, say), not a repeat."""
        block, handed = self._block
        recent = time.monotonic() - handed < 30 and not (offered and self._block_offered)
        return (digest(text.strip()) == block
                and (self._pending is not None or self._busy or recent))

    def _load_block(self, text: str):
        if not self._need_ws():
            return
        try:
            actions = core.parse(text)
        except core.ParseError as e:
            self._copy(core.parse_error_message(e), "The block was malformed", "error", ok=False)
            self._malformed += 1
            if self._malformed >= MALFORMED_MAX:
                # an AI stuck on the same mistake would loop on its own (Send), a chat message each time
                self._via_chat, self._return_to, self._return_title = False, 0, ""
                self._status(f"The AI sent {self._malformed} malformed blocks in a row, so Shotgun stopped sending the "
                             "error back on its own: check the chat. The message for the AI is on the clipboard.", "error")
                self._attention()
                return
            self._status("The block was malformed: a message for the AI is on the clipboard. Paste it into the chat.",
                         "error")
            self._hand_back()
            return
        if actions is None:
            self._status("No actions found in that text.", "idle")
            return
        self._malformed = 0
        with self._lock:
            self._pending = actions
        self._block = (digest(text.strip()), 0.0)
        self._block_offered = False
        items = [describe(self._ws, a, self._settings.powershell, policy=self._policy()) for a in actions]
        self._emit("pending", {"actions": items, "turn": self._peek_turn()})
        mode = self._mode()
        read_only = all(core.is_read_only(a) for a in actions)
        if core.needs_user(actions):            # questions and plans always wait for the user
            if any(a.kind == "PLAN" for a in actions):
                self._status("The AI proposes a plan. Approve it with Ctrl+Enter, or ask for changes.", "ready")
            else:
                self._status("The AI asks you something. Answer, then send with Ctrl+Enter.", "ready")
            self._attention()
        elif mode == MODES[2] and any(d["flags"] for d in items):
            self._status("Not run automatically: a script needs your approval. Check what's flagged, then run "
                         "or reject.", "ready")
            self._attention()
        elif mode == MODES[2] or (mode == MODES[1] and read_only):
            self.run()
        else:
            n = len(actions)
            self._status(f"{n} action{'s' if n != 1 else ''} to review. Run with Ctrl+Enter, or reject.", "ready")
            self._attention()

    def _peek_turn(self):
        try:
            return json.loads((self._ws.meta / "state.json").read_text("utf-8")).get("turn", 0) + 1
        except FileNotFoundError:
            return 1
        except (OSError, ValueError, AttributeError):
            return None

    # ---- turns
    def run(self, answers: dict | None = None):
        """answers: {action index: text}, the user's answers to ASK and notes on a PLAN; None for a
        question the user skipped."""
        answers = {int(k): None if v is None else str(v) for k, v in (answers or {}).items()}
        skipped = {i for i, v in answers.items() if v is None}
        with self._lock:
            if not self._pending or self._busy or not self._need_ws():
                return False
            missing = [i + 1 for i, a in enumerate(self._pending)
                       if a.kind == "ASK" and i not in skipped and not (answers.get(i) or "").strip()]
            if missing:
                self._status(f"Answer question {', '.join(map(str, missing))} first.", "error")
                return False
            actions, self._pending = self._pending, None
            for i, a in enumerate(actions):
                if a.kind in core.INTERACTIVE:
                    a.answer = answers.get(i)
                    a.skipped = a.kind == "ASK" and i in skipped
            self._busy = True
        turn = self._ws.next_turn()
        self._emit("running", {"turn": turn})
        self._status("Running…", "busy")
        self._pictures = []
        runner = core.Runner(self._ws, self._settings, attach_cb=self._attach)

        def progress(msg):
            m = re.match(r"Running (\d+)/(\d+)", msg)
            self._emit("progress", {"i": int(m.group(1)) - 1 if m else None, "msg": msg})
            self._status(msg, "busy")

        def work():
            try:
                text, _rec, ok = runner.run_turn(actions, turn, progress=progress)
            except Exception as e:      # last-resort guard so the UI never stays busy
                text, ok = core.MARKER + f" RESULTS (Shotgun crashed: {type(e).__name__}: {e})", False
            with self._lock:
                self._busy = False
            self._emit("todo", self._todo())
            self._emit("chatinfo", self.current_chat())
            self._send_procs()
            self._copy(text, f"Turn {turn}", "turn", ok=ok, turn=turn,
                       pictures=[{"name": p.name, "path": str(p)} for p in self._pictures])
            back = self._back()
            then = {"paste": "Shotgun pastes them into the chat: press Enter there.",
                    "send": "Shotgun sends them to the AI."}.get(back, "Paste them into the AI chat.")
            pics = " Add the picture too (Copy picture)." if self._pictures and back == BACK[0] else ""
            self._status(("Done" if ok else "Done, with a failure") +
                         ": results are on the clipboard. " + then + pics, "ok" if ok else "error")
            self._hand_back()
        threading.Thread(target=work, daemon=True).start()
        return True

    def reject(self, feedback: str):
        with self._lock:
            if not self._pending or self._busy:
                return
            plan = any(a.kind == "PLAN" for a in self._pending)
            self._pending = None
        self._copy(core.rejection_message(feedback or "", plan), "Plan sent back" if plan else "Rejected", "reject")
        self._status("Rejected: the note for the AI is on the clipboard.", "ok")
        if self._return_to:
            self._hand_back()

    def discard(self):
        with self._lock:
            if not self._busy:
                self._pending = None
                self._return_to = 0
                self._via_chat = False

    def undo(self):
        if not self._need_ws() or self._busy:
            return None
        res = core.undo_last(self._ws)
        if not res:
            self._status("Nothing to undo.", "idle")
            return False
        turn, restored, removed, blocked = res
        self._copy(core.undo_message(turn, restored, removed, blocked), f"Undid turn {turn}", "undo")
        self._emit("chatinfo", self.current_chat())
        if blocked:
            names = ", ".join(Path(p).name for p, _ in blocked)
            self._status(f"Undid turn {turn}, but {names} {'is' if len(blocked) == 1 else 'are'} open in another program and "
                         f"couldn't be restored. Close {'it' if len(blocked) == 1 else 'them'} and copy the earlier version "
                         f"from .shotgun/trash/undo-turn{turn:04d}/outside. A note for the AI is on the clipboard.", "error")
        else:
            self._status(f"Undid turn {turn}. A note for the AI is on the clipboard (paste it so it knows).", "ok")
        return True

    # ---- clipboard watcher (runs in its own thread)
    def _watch(self):
        self._last_clip = digest(self._clip.get() or "")   # don't act on whatever was copied before
        seq = self._clip.seq()
        tick = 0
        while True:
            time.sleep(0.5)
            tick += 1
            if tick % 4 == 0 and self._ready.is_set():
                try:
                    self._send_procs()          # a background process may have ended
                except Exception:
                    pass
            try:
                now = self._clip.seq()
                if now != seq and self._cfg.get("watch", True) and self._ready.is_set():
                    seq = now
                    self._check_clipboard()
                elif now != seq:
                    seq = now
            except Exception:
                pass
