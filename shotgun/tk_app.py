"""Shotgun's basic Tkinter window: the fallback `python -m shotgun` runs when pywebview isn't
installed. Standard library only. The main window is ui/ + shotgun/app. Kept working, not extended.

Flow: copy the session prompt into the AI chat -> copy the AI's @@ACTIONS block ->
Shotgun shows it, you approve, it runs -> results land on your clipboard -> paste
them back into the chat. Run it directly with:  python -m shotgun.tk_app
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from types import SimpleNamespace

from . import core
from .app.config import ICON

TEMPLATE = core.TEMPLATE
CONFIG = Path.home() / ".shotgun_app.json"
OLD_CONFIG = Path.home() / ".sidecar_app.json"      # read until the first save
MODES = ["Ask every turn", "Auto-run read-only turns", "Auto-run everything"]   # stored in the config
MODE_LABELS = ["Ask every turn", "Auto read-only", "Auto everything"]           # shown on the buttons
CHANGE_KINDS = {"WRITE", "EDIT", "ATTACH"}      # everything else that isn't read-only runs code or deletes

PALETTES = {
    "dark": dict(
        bg="#09090b", surface="#111113", raised="#1b1b1f", hover="#27272a", border="#232327",
        text="#ededef", muted="#a1a1aa", faint="#6b6b74", accent="#3b82f6", accent_hover="#60a5fa",
        accent_press="#2563eb", on_accent="#ffffff", sel="#1c2740", success="#3fb950", warn="#e3b341",
        danger="#f85149", danger_bg="#2a1415", add_bg="#0f2a1a", add_fg="#7ee2a0", del_bg="#2e1416",
        del_fg="#ffa198", hdr="#93c5fd", seg_sel="#2a2a2f", ring="#3b82f6"),
    "light": dict(
        bg="#f7f7f8", surface="#ffffff", raised="#f1f1f3", hover="#e7e7ea", border="#e4e4e7",
        text="#09090b", muted="#52525b", faint="#8e8e97", accent="#2563eb", accent_hover="#1d4ed8",
        accent_press="#1e40af", on_accent="#ffffff", sel="#e8effd", success="#1a7f37", warn="#9a6700",
        danger="#cf222e", danger_bg="#fdecec", add_bg="#e7f6eb", add_fg="#116329", del_bg="#fdecec",
        del_fg="#a40e26", hdr="#1d4ed8", seg_sel="#ffffff", ring="#2563eb"),
}
STATUS_COLORS = {"idle": "faint", "ready": "accent", "busy": "warn", "ok": "success", "error": "danger"}


def _hash(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", "replace")).hexdigest()


def system_theme() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
    except OSError:
        return "dark"


class AutoScrollbar(ttk.Scrollbar):
    """A scrollbar that hides itself when everything fits (must be gridded)."""
    def set(self, lo, hi):
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
        super().set(lo, hi)


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Shotgun")
        try:
            root.iconbitmap(default=str(ICON))
        except tk.TclError:
            pass
        self.cfg = self._load_cfg()
        self.settings = core.Settings()
        self.ws: core.Workspace | None = None
        self.pending: list[core.Action] | None = None
        self.busy = False
        self.q: queue.Queue = queue.Queue()
        self.last_clip = None
        self.cards: list[tk.Frame] = []
        self.dividers: list[tk.Frame] = []
        self.texts: list[tk.Text] = []
        self.chips: list[tk.Label] = []
        self.status_kind = "idle"

        self.scale = root.winfo_fpixels("1i") / 96.0
        root.geometry(f"{self.px(1180)}x{self.px(800)}")
        root.minsize(self.px(920), self.px(600))
        self._fonts()
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        theme = self.cfg.get("theme", "system")
        self.theme = theme if theme in PALETTES else system_theme()
        self.p = SimpleNamespace(**PALETTES[self.theme])

        self.ws_var = tk.StringVar(value="No workspace yet: choose a folder")
        mode = self.cfg.get("mode", MODES[0])
        self.mode_var = tk.StringVar(value=mode if mode in MODES else MODES[0])
        self.watch_var = tk.BooleanVar(value=self.cfg.get("watch", True))
        self.status_var = tk.StringVar(value="")
        self.summary_var = tk.StringVar(value="")
        self._apply_style()
        self._build()
        self._paint()

        ws = self.cfg.get("workspace")
        if ws and Path(ws).is_dir():
            self._set_workspace(ws)
        else:
            self._status("Choose a workspace folder to start.", "ready")
        self.last_clip = _hash(self._clip_get() or "")   # don't act on whatever was copied before
        root.after(700, self._poll_clipboard)
        root.after(100, self._drain)
        root.protocol("WM_DELETE_WINDOW", self._close)

    # ------------------------------------------------------------------ look
    def px(self, n: float) -> int:
        return int(round(n * self.scale))

    def _fonts(self):
        fam = set(tkfont.families(self.root))
        ui = next((f for f in ("Segoe UI Variable Text", "Segoe UI") if f in fam), "TkDefaultFont")
        semi = next((f for f in ("Segoe UI Variable Text Semibold", "Segoe UI Semibold") if f in fam), None)
        disp = next((f for f in ("Segoe UI Variable Display Semib", "Segoe UI Semibold") if f in fam), None)
        mono = next((f for f in ("Cascadia Mono", "Cascadia Code", "Consolas") if f in fam), "TkFixedFont")
        # Named fonts: ttk styles and Tk widgets resolve these reliably, whatever the family name.
        self._font_objs = []

        def font(family, size, weight="normal"):
            if family is None:
                family, weight = ui, "bold"
            f = tkfont.Font(root=self.root, family=family, size=size, weight=weight)
            self._font_objs.append(f)
            return f.name
        self.f_ui = font(ui, 10)
        self.f_small = font(ui, 9)
        self.f_semi = font(semi, 10)
        self.f_head = font(semi, 11)
        self.f_title = font(disp, 14)
        self.f_badge = font(semi, 8)
        self.f_mono = font(mono, 10)
        self.f_mono_b = font(mono, 10, "bold")
        self.f_mono_s = font(mono, 8)
        icon = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in fam), None)
        # Sun / moon: Fluent glyphs when available, plain symbols otherwise.
        self.icons = ("\ue706", "\ue708") if icon else ("☀", "☾")
        self.f_icon = font(icon or ui, 11 if icon else 13)
        # Only classic Tk widgets: a "*Font" option would also override every ttk style's font.
        for cls in ("Text", "Label", "Entry", "Listbox", "Button"):
            self.root.option_add(f"*{cls}.Font", self.f_ui)

    def _apply_style(self):
        p, s, px = self.p, self.style, self.px
        s.configure(".", background=p.bg, foreground=p.text, font=self.f_ui, bordercolor=p.border,
                    lightcolor=p.bg, darkcolor=p.bg, troughcolor=p.raised, focuscolor=p.bg,
                    selectbackground=p.sel, selectforeground=p.text, insertcolor=p.text,
                    fieldbackground=p.surface)
        s.configure("TFrame", background=p.bg)
        s.configure("Card.TFrame", background=p.surface)
        s.configure("TLabel", background=p.bg, foreground=p.text)
        s.configure("Muted.TLabel", background=p.bg, foreground=p.muted)
        s.configure("Title.TLabel", background=p.bg, foreground=p.text, font=self.f_title)
        s.configure("DialogTitle.TLabel", background=p.bg, foreground=p.text, font=self.f_head)
        s.configure("Card.TLabel", background=p.surface, foreground=p.text)
        s.configure("CardMuted.TLabel", background=p.surface, foreground=p.muted)
        s.configure("CardFaint.TLabel", background=p.surface, foreground=p.faint, font=self.f_small)
        s.configure("CardTitle.TLabel", background=p.surface, foreground=p.text, font=self.f_head)
        s.configure("Caption.TLabel", background=p.surface, foreground=p.muted, font=self.f_badge)
        s.configure("Step.TLabel", background=p.surface, foreground=p.faint, font=self.f_mono)
        s.configure("Path.TLabel", background=p.raised, foreground=p.text, font=self.f_mono,
                    padding=(px(10), px(6)))
        s.configure("Status.TLabel", background=p.bg, foreground=p.muted)
        s.configure("Dot.TLabel", background=p.bg, font=self.f_small)

        def button(name, bg, fg, hover, press, border=None, pad=(14, 7), font=None):
            border = border or bg
            s.configure(name, background=bg, foreground=fg, bordercolor=border, lightcolor=bg, darkcolor=bg,
                        focuscolor=bg, focusthickness=0, padding=(px(pad[0]), px(pad[1])), relief="solid",
                        font=font or self.f_ui, anchor="center", width=0)   # clam's default min width is 11 chars
            states = [("disabled", p.raised if bg != p.surface else p.surface), ("pressed", press),
                      ("active", hover)]
            ring = p.text if bg == p.accent else p.ring
            s.map(name, background=states, lightcolor=states, darkcolor=states,
                  bordercolor=[("disabled", p.raised if bg != p.surface else p.surface), ("focus", ring),
                               ("pressed", press), ("active", hover if border == bg else border)],
                  foreground=[("disabled", p.faint)])

        button("TButton", p.raised, p.text, p.hover, p.border, border=p.border, pad=(14, 6))
        button("Accent.TButton", p.accent, p.on_accent, p.accent_hover, p.accent_press, font=self.f_semi,
               pad=(16, 6))
        button("Ghost.TButton", p.surface, p.muted, p.raised, p.hover, pad=(10, 6))
        s.map("Ghost.TButton", foreground=[("disabled", p.faint), ("active", p.text)])
        button("Danger.TButton", p.surface, p.danger, p.danger_bg, p.danger_bg, border=p.border, pad=(14, 6))
        button("Icon.TButton", p.bg, p.muted, p.raised, p.hover, pad=(9, 7), font=self.f_icon)
        s.map("Icon.TButton", foreground=[("active", p.text)])

        def toolbutton(name, bg, sel_bg, fg, sel_fg, hover_fg):
            s.configure(name, background=bg, foreground=fg, bordercolor=bg, lightcolor=bg, darkcolor=bg,
                        focuscolor=bg, focusthickness=0, padding=(px(12), px(4)), relief="solid",
                        font=self.f_ui, anchor="center", width=0)
            bgs = [("selected", sel_bg), ("active", bg)]
            s.map(name, background=bgs, lightcolor=bgs, darkcolor=bgs,
                  bordercolor=[("focus", p.ring), ("selected", p.border if sel_bg != bg else bg), ("active", bg)],
                  foreground=[("selected", sel_fg), ("active", hover_fg)])

        s.configure("Seg.TFrame", background=p.raised)
        toolbutton("Seg.Toolbutton", p.raised, p.seg_sel, p.muted, p.text, p.text)
        toolbutton("Toggle.Toolbutton", p.bg, p.bg, p.faint, p.success, p.muted)

        s.configure("TPanedwindow", background=p.bg)
        s.configure("Sash", sashthickness=px(12), gripcount=0, background=p.bg, lightcolor=p.bg,
                    darkcolor=p.bg, bordercolor=p.bg)

        rowh = tkfont.Font(root=self.root, font=self.f_mono).metrics("linespace") + px(12)
        s.layout("Actions.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Actions.Treeview", background=p.surface, fieldbackground=p.surface, foreground=p.text,
                    bordercolor=p.surface, lightcolor=p.surface, darkcolor=p.surface, rowheight=rowh,
                    font=self.f_mono, borderwidth=0, relief="flat")
        s.map("Actions.Treeview", background=[("selected", p.sel)], foreground=[("selected", p.text)])

        for orient, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
            name = f"{orient}.TScrollbar"
            s.layout(name, [(f"{orient}.Scrollbar.trough", {"sticky": sticky, "children": [
                (f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
            s.configure(name, troughcolor=p.surface, background=p.border, bordercolor=p.surface,
                        lightcolor=p.border, darkcolor=p.border, arrowsize=px(9), gripcount=0, relief="flat")
            thumb = [("pressed", p.faint), ("active", p.faint)]
            s.map(name, background=thumb, lightcolor=thumb, darkcolor=thumb)

        s.configure("Thin.Horizontal.TProgressbar", troughcolor=p.raised, background=p.accent,
                    bordercolor=p.raised, lightcolor=p.accent, darkcolor=p.accent, thickness=px(4))

    def _paint(self):
        """Colour the classic Tk widgets, which ttk styles don't reach."""
        p = self.p
        self.root.configure(bg=p.bg)
        for c in self.cards:
            c.configure(bg=p.surface, highlightbackground=p.border, highlightcolor=p.border)
        for d in self.dividers:
            d.configure(bg=p.border)
        self.inner.configure(bg=p.border)
        for chip in self.chips:
            chip.configure(bg=p.raised, fg=p.muted, highlightbackground=p.border, highlightcolor=p.border)
        for t in self.texts:
            self._paint_text(t)
        self.tree.tag_configure("read", foreground=p.text)
        self.tree.tag_configure("change", foreground=p.warn)
        self.tree.tag_configure("risky", foreground=p.danger)
        self.dot.configure(foreground=getattr(p, STATUS_COLORS[self.status_kind]))
        self.theme_btn.configure(text=self.icons[0] if self.theme == "dark" else self.icons[1])
        self._titlebar(self.root)

    def _paint_text(self, t: tk.Text):
        p = self.p
        t.configure(bg=p.surface, fg=p.text, insertbackground=p.text, selectbackground=p.sel,
                    selectforeground=p.text, inactiveselectbackground=p.sel, font=self.f_mono)
        t.tag_configure("add", background=p.add_bg, foreground=p.add_fg)
        t.tag_configure("del", background=p.del_bg, foreground=p.del_fg)
        t.tag_configure("hdr", foreground=p.hdr, font=self.f_mono_b)
        t.tag_configure("ok", foreground=p.success, font=self.f_mono_b)
        t.tag_configure("fail", foreground=p.danger, font=self.f_mono_b)
        t.tag_configure("skip", foreground=p.faint)
        t.tag_configure("ph_title", foreground=p.muted, font=self.f_head, justify="center",
                        spacing1=self.px(70), spacing3=self.px(6))
        t.tag_configure("ph", foreground=p.faint, font=self.f_ui, justify="center", spacing3=self.px(2))

    def _titlebar(self, win):
        """Match the Windows title bar to the theme (Windows 10 20H1+ / 11; ignored elsewhere)."""
        try:
            from ctypes import byref, c_int, sizeof, windll
            win.update_idletasks()
            hwnd = windll.user32.GetParent(win.winfo_id())
            dark = c_int(1 if self.theme == "dark" else 0)
            windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, byref(dark), sizeof(dark))
            r, g, b = (int(self.p.bg[i:i + 2], 16) for i in (1, 3, 5))
            color = c_int(b << 16 | g << 8 | r)
            windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, byref(color), sizeof(color))
        except Exception:
            pass

    def _toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.p = SimpleNamespace(**PALETTES[self.theme])
        self.cfg["theme"] = self.theme
        self._apply_style()
        self._paint()
        self._save_cfg()

    # ------------------------------------------------------------------ layout
    def _card(self, parent) -> tk.Frame:
        c = tk.Frame(parent, bd=0, highlightthickness=1)
        self.cards.append(c)
        return c

    def _text(self, parent, register=True):
        box = ttk.Frame(parent, style="Card.TFrame")
        t = tk.Text(box, wrap="none", undo=False, relief="flat", bd=0, highlightthickness=0,
                    padx=self.px(14), pady=self.px(10), cursor="arrow")
        ys = AutoScrollbar(box, orient="vertical", command=t.yview)
        xs = AutoScrollbar(box, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        t.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns", padx=(0, self.px(3)), pady=self.px(3))
        xs.grid(row=1, column=0, sticky="ew", padx=self.px(3), pady=(0, self.px(3)))
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self._paint_text(t)
        if register:
            self.texts.append(t)
        return box, t

    def _chip(self, parent, text):
        """A keyboard-shortcut chip, like <kbd> on the web."""
        chip = tk.Label(parent, text=text, font=self.f_mono_s, bd=0, highlightthickness=1,
                        padx=self.px(5), pady=self.px(1))
        self.chips.append(chip)
        return chip

    def _fit_path(self, _=None):
        """Show as much of the workspace path as fits, eliding the middle (the folder name stays)."""
        full, lbl = self.ws_var.get(), self.path_lbl
        avail = lbl.winfo_width() - self.px(22)
        f = tkfont.nametofont(self.f_mono)
        text = full
        if avail > 0 and f.measure(full) > avail:
            head, sep, tail = full.rpartition("\\")
            tail = sep + tail
            keep = len(head)
            while keep > 3 and f.measure(head[:keep] + "…" + tail) > avail:
                keep -= 1
            text = head[:keep] + "…" + tail
        if lbl.cget("text") != text:
            lbl.configure(text=text)

    def _card_header(self, card, step, title, hint):
        px = self.px
        head = ttk.Frame(card, style="Card.TFrame", padding=(px(16), px(10), px(12), px(10)))
        head.pack(fill="x")
        ttk.Label(head, text=step, style="Step.TLabel").pack(side="left")
        ttk.Label(head, text=title, style="CardTitle.TLabel").pack(side="left", padx=(px(8), px(10)))
        ttk.Label(head, text=hint, style="CardMuted.TLabel").pack(side="left")
        tk.Frame(card, height=1, bd=0, highlightthickness=0, bg=self.p.border).pack(fill="x")
        self.dividers.append(card.winfo_children()[-1])
        return head

    def _build(self):
        px = self.px
        outer = ttk.Frame(self.root, padding=(px(20), px(16), px(20), px(10)))
        outer.pack(fill="both", expand=True)

        # Header: name on the left, run settings on the right.
        head = ttk.Frame(outer)
        head.pack(fill="x", pady=(0, px(14)))
        ttk.Label(head, text="Shotgun", style="Title.TLabel").pack(side="left")
        self.theme_btn = ttk.Button(head, style="Icon.TButton", command=self._toggle_theme, width=2)
        self.theme_btn.pack(side="right", padx=(px(8), 0))
        self.watch_btn = ttk.Checkbutton(head, variable=self.watch_var, style="Toggle.Toolbutton",
                                         command=self._watch_changed)
        self.watch_btn.pack(side="right", padx=(px(12), 0))
        seg = ttk.Frame(head, style="Seg.TFrame", padding=px(3))
        seg.pack(side="right")
        for value, label in zip(MODES, MODE_LABELS):
            ttk.Radiobutton(seg, text=label, value=value, variable=self.mode_var, style="Seg.Toolbutton",
                            command=self._save_cfg).pack(side="left")
        ttk.Label(head, text="Approval", style="Muted.TLabel").pack(side="right", padx=(0, px(10)))
        tagline = "Your web AI, working on local files"
        tag = ttk.Label(head, text=tagline, style="Muted.TLabel", width=1)
        tag.pack(side="left", fill="x", expand=True, padx=(px(12), px(12)), pady=(px(5), 0))
        need = tkfont.nametofont(self.f_ui).measure(tagline)
        tag.bind("<Configure>", lambda e: tag.configure(text=tagline if e.width >= need else ""))   # hide, don't clip
        self._watch_changed(save=False)

        # Workspace bar.
        bar = self._card(outer)
        bar.pack(fill="x")
        inner = ttk.Frame(bar, style="Card.TFrame", padding=(px(16), px(10), px(10), px(10)))
        inner.pack(fill="x")
        ttk.Label(inner, text="01", style="Step.TLabel").pack(side="left")
        ttk.Label(inner, text="Workspace", style="CardTitle.TLabel").pack(side="left", padx=(px(8), px(12)))
        # Right-hand buttons are packed first so they keep their size; the path takes what's left.
        ttk.Button(inner, text="Undo last turn", style="Ghost.TButton", command=self._undo).pack(side="right")
        ttk.Button(inner, text="Copy map", style="Ghost.TButton", command=self._copy_map).pack(side="right")
        ttk.Button(inner, text="Share files…", style="Ghost.TButton", command=self._share_files).pack(side="right")
        ttk.Button(inner, text="Copy session prompt", style="Accent.TButton", command=self._copy_prompt).pack(
            side="right", padx=(0, px(6)))
        tk.Frame(inner, width=1, bg=self.p.border).pack(side="right", fill="y", padx=px(10), pady=px(4))
        self.dividers.append(inner.winfo_children()[-1])
        ttk.Button(inner, text="Open", style="Ghost.TButton", command=self._open_ws).pack(side="right")
        ttk.Button(inner, text="Change…", style="Ghost.TButton", command=self._choose_ws).pack(
            side="right", padx=(px(6), 0))
        self.path_lbl = ttk.Label(inner, style="Path.TLabel", width=1, anchor="w")
        self.path_lbl.pack(side="left", fill="x", expand=True)
        self.path_lbl.bind("<Configure>", self._fit_path)
        self.ws_var.trace_add("write", lambda *_: self._fit_path())

        # Status bar (packed before the panes so it keeps its space when the window shrinks).
        status = ttk.Frame(outer)
        status.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.dot = ttk.Label(status, text="●", style="Dot.TLabel")
        self.dot.pack(side="left")
        ttk.Label(status, textvariable=self.status_var, style="Status.TLabel").pack(side="left", padx=(px(6), 0))
        self.progress = ttk.Progressbar(status, mode="indeterminate", style="Thin.Horizontal.TProgressbar",
                                        length=px(140))

        panes = ttk.PanedWindow(outer, orient="vertical")
        panes.pack(fill="both", expand=True, pady=(px(12), 0))

        # Pending actions.
        card = self._card(panes)
        panes.add(card, weight=3)
        head = self._card_header(card, "02", "Pending actions", "Copy an @@ACTIONS block in the chat")
        ttk.Label(head, textvariable=self.summary_var, style="CardMuted.TLabel").pack(side="right", padx=(0, px(4)))

        foot = ttk.Frame(card, style="Card.TFrame", padding=(px(12), px(10)))
        foot.pack(side="bottom", fill="x")
        tk.Frame(card, height=1, bg=self.p.border).pack(side="bottom", fill="x")
        self.dividers.append(card.winfo_children()[-1])
        self.run_btn = ttk.Button(foot, text="Run turn", style="Accent.TButton", command=self._run, state="disabled")
        self.run_btn.pack(side="left")
        self.reject_btn = ttk.Button(foot, text="Reject…", style="Danger.TButton", command=self._reject,
                                     state="disabled")
        self.reject_btn.pack(side="left", padx=(px(8), 0))
        self._chip(foot, "Ctrl+Enter").pack(side="left", padx=(px(14), px(6)))
        ttk.Label(foot, text="to run", style="CardFaint.TLabel").pack(side="left")
        ttk.Button(foot, text="Paste block…", style="Ghost.TButton", command=self._manual_paste).pack(side="right")
        ttk.Button(foot, text="Read clipboard now", style="Ghost.TButton",
                   command=lambda: self._check_clipboard(force=True)).pack(side="right")

        self.inner = tk.PanedWindow(card, orient="horizontal", bd=0, sashwidth=1, sashrelief="flat",
                                    opaqueresize=True, showhandle=False)
        self.inner.pack(fill="both", expand=True)
        left = ttk.Frame(self.inner, style="Card.TFrame", padding=(0, px(6)))
        self.tree = ttk.Treeview(left, columns=("n", "kind", "target"), show="", style="Actions.Treeview",
                                 selectmode="browse", takefocus=True)
        self.tree.column("n", width=px(40), minwidth=px(40), anchor="e", stretch=False)
        self.tree.column("kind", width=px(76), minwidth=px(60), anchor="w", stretch=False)
        self.tree.column("target", width=px(240), minwidth=px(80), anchor="w", stretch=True)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_preview())
        self.empty_lbl = ttk.Label(left, text="Nothing pending", style="CardFaint.TLabel")
        self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
        self.inner.add(left, minsize=px(220), width=px(380), stretch="never")
        box, self.preview = self._text(self.inner)
        self.inner.add(box, minsize=px(300), stretch="always")

        # Results.
        card = self._card(panes)
        panes.add(card, weight=2)
        head = self._card_header(card, "03", "Results", "Paste them back into the chat")
        ttk.Button(head, text="Copy again", style="Ghost.TButton", command=self._copy_again).pack(side="right")
        box, self.results = self._text(card)
        box.pack(fill="both", expand=True)

        self._placeholders()
        self.root.bind("<Control-Return>", lambda e: self._run())

    def _placeholders(self):
        self._set_text(self.preview, "")
        if not self.results.get("1.0", "end-1c").strip():
            self._set_text(self.results, "")

    # ------------------------------------------------------------------ text helpers
    def _set_text(self, widget: tk.Text, text: str, diff=False):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        if not text:
            if widget is self.preview:
                self._placeholder(widget, "Nothing to review yet",
                                  "Copy an @@ACTIONS block in your AI chat.",
                                  "Shotgun picks it up from the clipboard and shows each action here.")
            else:
                self._placeholder(widget, "No results yet",
                                  "Whatever Shotgun copies for the chat (results, prompts, notes)",
                                  "also appears here.")
        elif diff:
            for i, line in enumerate(text.split("\n")):
                tag = ("hdr" if i == 0 or line.startswith("@@") else
                       "add" if line.startswith("+") and not line.startswith("+++") else
                       "del" if line.startswith("-") and not line.startswith("---") else None)
                widget.insert("end", line + "\n", tag or ())
        else:
            for line in text.split("\n"):
                widget.insert("end", line + "\n", self._result_tag(line) or ())
        widget.configure(state="disabled")

    @staticmethod
    def _result_tag(line: str):
        if line.startswith("###"):
            return "hdr"
        if re.match(r"\[\d+\] .*->\s*ok\s*$", line):
            return "ok"
        if re.match(r"\[\d+\] .*->\s*FAILED\s*$", line):
            return "fail"
        if re.match(r"\[\d+\] .*->\s*SKIPPED", line):
            return "skip"
        return None

    def _placeholder(self, widget: tk.Text, title: str, *lines: str):
        widget.insert("end", title + "\n", "ph_title")
        for line in lines:
            widget.insert("end", line + "\n", "ph")

    def _status(self, msg: str, kind: str = "idle"):
        self.status_var.set(msg)
        self.status_kind = kind
        self.dot.configure(foreground=getattr(self.p, STATUS_COLORS[kind]))

    def _set_busy(self, busy: bool):
        self.busy = busy
        if busy:
            self.progress.pack(side="right")
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.pack_forget()

    # ------------------------------------------------------------------ config / workspace
    def _load_cfg(self) -> dict:
        try:
            return json.loads((CONFIG if CONFIG.exists() else OLD_CONFIG).read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_cfg(self):
        self.cfg.update(mode=self.mode_var.get(), watch=self.watch_var.get(),
                        workspace=str(self.ws.root) if self.ws else None)
        try:
            CONFIG.write_text(json.dumps(self.cfg, indent=2), "utf-8")
        except OSError:
            pass

    def _watch_changed(self, save=True):
        self.watch_btn.configure(text="●  Watching clipboard" if self.watch_var.get() else "○  Not watching")
        if save:
            self._save_cfg()

    def _choose_ws(self):
        d = filedialog.askdirectory(title="Choose the workspace folder (the AI can only touch files inside it)")
        if d:
            self._set_workspace(d)

    def _set_workspace(self, d):
        try:
            self.ws = core.Workspace(d)
        except OSError as e:
            messagebox.showerror("Shotgun", f"Can't use that folder: {e}")
            return
        self.ws_var.set(str(self.ws.root))
        self._save_cfg()
        self._status("Workspace set. Next: Copy session prompt, and paste it into the AI chat.", "ready")

    def _open_ws(self):
        if self.ws:
            os.startfile(self.ws.root)

    def _need_ws(self) -> bool:
        if not self.ws:
            messagebox.showinfo("Shotgun", "Choose a workspace folder first.")
            return False
        return True

    # ------------------------------------------------------------------ dialogs
    def _ask_text(self, title: str, prompt: str, ok_text: str, big=False):
        """A themed text dialog. Returns the text, or None if cancelled."""
        p, px = self.p, self.px
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.title(title)
        win.configure(bg=p.bg)
        win.transient(self.root)
        frm = ttk.Frame(win, padding=px(20))
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=title, style="DialogTitle.TLabel").pack(anchor="w")
        ttk.Label(frm, text=prompt, style="Muted.TLabel").pack(anchor="w", pady=(px(4), px(12)))
        btns = ttk.Frame(frm)
        btns.pack(side="bottom", fill="x", pady=(px(14), 0))
        card = tk.Frame(frm, bd=0, highlightthickness=1, bg=p.surface, highlightbackground=p.border,
                        highlightcolor=p.accent)
        card.pack(fill="both", expand=True)
        box, t = self._text(card, register=False)
        t.configure(state="normal", cursor="xterm", wrap="none" if big else "word",
                    width=96 if big else 60, height=20 if big else 5)
        box.pack(fill="both", expand=True)
        result = {"text": None}

        def ok(_=None):
            result["text"] = t.get("1.0", "end-1c")
            win.destroy()
            return "break"
        ttk.Button(btns, text=ok_text, style="Accent.TButton", command=ok).pack(side="right")
        ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="right", padx=(0, px(8)))
        ttk.Label(btns, text="Ctrl+Enter to confirm · Esc to cancel", style="Muted.TLabel").pack(side="left")
        win.bind("<Escape>", lambda e: win.destroy())
        t.bind("<Control-Return>", ok)

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.resizable(big, big)
        self._titlebar(win)
        win.deiconify()
        win.grab_set()
        t.focus_set()
        self.root.wait_window(win)
        return result["text"]

    # ------------------------------------------------------------------ clipboard
    def _clip_get(self):
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return None

    def _copy(self, text: str, show=True):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self.last_clip = _hash(text)
        if show:
            self._set_text(self.results, text)

    def _copy_again(self):
        text = self.results.get("1.0", "end-1c")
        if text.strip() and core.MARKER in text:
            self._copy(text.rstrip("\n"), show=False)
            self._status("Copied again.", "ok")

    def _poll_clipboard(self):
        try:
            if self.watch_var.get():
                self._check_clipboard()
        finally:
            self.root.after(700, self._poll_clipboard)

    def _check_clipboard(self, force=False):
        if self.busy:
            return
        text = self._clip_get()
        if text is None:
            return
        h = _hash(text)
        if h == self.last_clip and not force:
            return
        self.last_clip = h
        if not core.looks_like_block(text):
            if force:
                self._status("No @@ACTIONS block on the clipboard.", "idle")
            return
        self._load_block(text)

    def _manual_paste(self):
        text = self._ask_text("Paste an action block", "Paste the AI's whole reply or just its @@ACTIONS block.",
                              "Load block", big=True)
        if text and text.strip():
            self._load_block(text)

    # ------------------------------------------------------------------ turns
    def _clear_pending(self):
        self.pending = None
        self.tree.delete(*self.tree.get_children())
        self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
        self.summary_var.set("")
        self._set_text(self.preview, "")
        self.run_btn.configure(state="disabled")
        self.reject_btn.configure(state="disabled")

    def _load_block(self, text: str):
        if not self._need_ws():
            return
        try:
            actions = core.parse(text)
        except core.ParseError as e:
            self._copy(core.parse_error_message(e))
            self._status("The block was malformed: an error message for the AI is on the clipboard. "
                         "Paste it into the chat.", "error")
            self._attention()
            return
        if actions is None:
            return
        self._clear_pending()
        self.pending = actions
        self.empty_lbl.place_forget()
        counts = {"read": 0, "change": 0, "risky": 0}
        for i, a in enumerate(actions):
            group = "read" if a.kind in core.READ_ONLY else "change" if a.kind in CHANGE_KINDS else "risky"
            counts[group] += 1
            target = a.label()[len(a.kind):].strip()
            self.tree.insert("", "end", iid=str(i), values=(f"{i + 1}  ", a.kind, target), tags=(group,))
        parts = [f"{len(actions)} action{'s' if len(actions) != 1 else ''}"]
        for key, word in (("read", "read-only"), ("change", "file change"), ("risky", "script/delete")):
            if counts[key]:
                parts.append(f"{counts[key]} {word}{'s' if counts[key] != 1 and key == 'change' else ''}")
        self.summary_var.set("  ·  ".join(parts))
        self.tree.selection_set("0")
        self.tree.focus("0")
        self._show_preview()
        self.run_btn.configure(state="normal")
        self.reject_btn.configure(state="normal")
        mode = self.mode_var.get()
        read_only = all(a.kind in core.READ_ONLY for a in actions)
        flagged = mode == MODES[2] and any(core.script_risks(self.ws.root, a, policy=self.cfg.get("flagged", "risky")) for a in actions)
        if not core.needs_user(actions) and not flagged and (mode == MODES[2] or (mode == MODES[1] and read_only)):
            self._run()
        else:
            self._status(f"{len(actions)} action(s) loaded. Review them, then Run (Ctrl+Enter) or Reject.", "ready")
            self._attention()

    def _show_preview(self):
        sel = self.tree.selection()
        if not sel or not self.pending:
            return
        a = self.pending[int(sel[0])]
        flags = "".join(f"CHECK BEFORE RUNNING, {f}\n" for f in core.script_risks(self.ws.root, a, policy=self.cfg.get("flagged", "risky")))
        text = (flags + "\n" if flags else "") + (core.preview(self.ws, a) or " ")
        self._set_text(self.preview, text, diff=a.kind in ("EDIT", "WRITE"))

    def _attention(self):
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))
        self.root.bell()

    def _run(self):
        if not self.pending or self.busy or not self._need_ws():
            return
        for a in self.pending:      # questions: asked now, one dialog each; Run approves a plan
            if a.kind == "ASK" and a.answer is None:
                opts = "\n".join(f"- {o}" for o in a.options)
                ans = self._ask_text("The AI asks", a.attrs["question"] + (f"\n\nOptions:\n{opts}" if opts else ""),
                                     "Answer")
                if ans is None or not ans.strip():
                    return
                a.answer = ans
        actions, self.pending = self.pending, None
        self._set_busy(True)
        self.run_btn.configure(state="disabled")
        self.reject_btn.configure(state="disabled")
        self._status("Running…", "busy")
        turn = self.ws.next_turn()
        runner = core.Runner(self.ws, self.settings, attach_cb=lambda p: self.q.put(("attach", p)))

        def work():
            try:
                text, rec, ok = runner.run_turn(actions, turn, progress=lambda m: self.q.put(("status", m)))
                self.q.put(("done", (text, ok)))
            except Exception as e:      # last-resort guard so the UI never stays busy
                self.q.put(("done", (core.MARKER + f" RESULTS (Shotgun crashed: {type(e).__name__}: {e})", False)))
        threading.Thread(target=work, daemon=True).start()

    def _drain(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "status":
                    self._status(data, "busy")
                elif kind == "attach":
                    subprocess.Popen(["explorer", "/select,", str(data)])
                elif kind == "done":
                    text, ok = data
                    self._set_busy(False)
                    self._clear_pending()
                    self._copy(text)
                    self._status(("Done" if ok else "Done, with a failure") +
                                 ": results are on the clipboard. Paste them into the AI chat.",
                                 "ok" if ok else "error")
                    self._attention()
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _reject(self):
        if not self.pending:
            return
        fb = self._ask_text("Reject this block", "Tell the AI why, so it can try something else (optional).",
                            "Reject")
        if fb is None:
            return
        plan = any(a.kind == "PLAN" for a in self.pending)
        self._clear_pending()
        self._copy(core.rejection_message(fb, plan))
        self._status("Rejected: the note for the AI is on the clipboard.", "ok")

    def _undo(self):
        if not self._need_ws() or self.busy:
            return
        if not messagebox.askyesno("Undo", "Restore the files changed by the last turn that changed files?\n"
                                           "Files that turn created are moved to .shotgun/trash."):
            return
        res = core.undo_last(self.ws)
        if not res:
            messagebox.showinfo("Undo", "Nothing to undo.")
            return
        turn, restored, removed, blocked = res
        self._copy(core.undo_message(turn, restored, removed, blocked))
        self._status(f"Undid turn {turn}. A note for the AI is on the clipboard (paste it so it knows).", "ok")

    # ------------------------------------------------------------------ context helpers
    def _copy_prompt(self):
        if not self._need_ws():
            return
        self._status("Building the session prompt…", "busy")
        self.root.update_idletasks()
        self._copy(core.build_session_prompt(self.ws, TEMPLATE, self.settings))
        self.ws.mark_chat_start()
        self._status("Session prompt copied. Paste it into a new AI chat, then add your task.", "ok")

    def _copy_map(self):
        if self._need_ws():
            self._copy(f"{core.MARKER} CONTEXT: workspace map\n{core.workspace_map(self.ws, depth=3)}")
            self._status("Workspace map copied.", "ok")

    def _share_files(self):
        if not self._need_ws():
            return
        files = filedialog.askopenfilenames(title="Files to share with the AI", initialdir=self.ws.root)
        if not files:
            return
        inside = []
        for f in files:
            p = Path(f).resolve()
            if self.ws.root in p.parents:
                inside.append(p)
                continue
            if messagebox.askyesno("Outside the workspace",
                                   f"{p.name} is outside the workspace. Copy it into the workspace "
                                   "so the AI can work on it?"):
                dest = self.ws.root / p.name
                if dest.exists() and not messagebox.askyesno("Overwrite?", f"{dest.name} already exists. Overwrite?"):
                    continue
                shutil.copy2(p, dest)
                inside.append(dest)
        if inside:
            self._copy(core.build_context(self.ws, inside))
            self._status(f"Context for {len(inside)} file(s) copied. Paste it into the chat "
                         "(or attach the files there directly).", "ok")

    def _close(self):
        self._save_cfg()
        self.root.destroy()


def main():
    try:    # before the window exists, so Tk renders crisply on scaled displays
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()
    core.BACKGROUND.stop_all()      # background processes end with Shotgun


if __name__ == "__main__":
    main()
