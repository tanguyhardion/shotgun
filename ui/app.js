/* Sidecar page. Talks to Python through window.pywebview.api; Python pushes events
   through window.sidecar.receive({event, data}). Open index.html?mock in a browser
   to work on the design without Python (a fake api with sample data). */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const h = (tag, props = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
};
const icon = (name, cls = "ico") => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("class", cls);
  const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  u.setAttribute("href", "#i-" + name);
  s.append(u);
  return s;
};
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
function replay(el, cls) {     // restart a CSS animation on an element that stays in the page
  el.classList.remove(cls);
  void el.offsetWidth;
  el.classList.add(cls);
}
const stagger = i => `--i:${Math.min(i, 12)}`;

const KIND_ICON = { READ: "eye", LIST: "map", GLOB: "search", GREP: "search", SKILL: "book", WRITE: "plus",
                    EDIT: "edit", ATTACH: "pin", DELETE: "trash", PS: "term", PY: "term" };

const S = {
  api: null,
  ws: null,
  view: null,
  pending: null,     // {actions, turn}
  sel: 0,
  running: false,
  runTurn: null,
  history: [],       // outputs, newest first
  shown: null,       // output on screen
  watch: true,
  mode: 0,
  back: 0,           // results: 0 copy, 1 paste into the chat, 2 paste and send
  theme: "dark",
};

/* ------------------------------------------------------------------ views */
function show(view) {
  S.view = view;
  for (const v of ["Setup", "Idle", "Review", "Output"]) $("#view" + v).hidden = v.toLowerCase() !== view;
  if (view === "review") $("#actionList").focus({ preventScroll: true });
}
function home() {
  if (!S.ws) return show("setup");
  if (S.pending) return show("review");
  show("idle");
}

/* ------------------------------------------------------------------ status, toast */
function status(msg, kind = "idle") {
  const text = $("#statusMsg");
  if (text.textContent !== msg) { text.textContent = msg; replay(text, "swap"); }
  $("#statusDot").className = "status-dot " + kind;
  $("#statusProgress").hidden = kind !== "busy";
}
let toastTimer;
function toast(msg) {
  const t = $("#toast");
  t.replaceChildren(icon("check"), msg);
  t.classList.remove("out");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    t.classList.add("out");
    toastTimer = setTimeout(() => (t.hidden = true), 200);
  }, 2200);
}

/* ------------------------------------------------------------------ top bar */
function renderWs() {
  const chip = $("#wsChip");
  chip.classList.toggle("empty", !S.ws);
  $("#wsName").textContent = S.ws ? S.ws.name : "Choose a workspace";
  $("#wsPath").textContent = S.ws ? S.ws.path : "";
  chip.title = S.ws ? `Workspace: ${S.ws.path}\nThe AI can only touch files inside it.` : "Choose the folder the AI works in";
  for (const id of ["#promptBtn", "#shareBtn", "#mapBtn", "#undoBtn"]) $(id).disabled = !S.ws;
}
function renderSeg(id, key, value) {
  $$(`#${id} button`).forEach(b => b.setAttribute("aria-checked", String(+b.dataset[key] === value)));
  const on = $(`#${id} [aria-checked="true"]`);
  if (on) {                   // slide the highlight under the chosen option
    $("#" + id).style.setProperty("--x", on.offsetLeft + "px");
    $("#" + id).style.setProperty("--w", on.offsetWidth + "px");
  }
}
function renderMode() { renderSeg("modeSeg", "mode", S.mode); renderSeg("backSeg", "back", S.back); }
function renderWatch() {
  const b = $("#watchBtn");
  b.setAttribute("aria-checked", String(S.watch));
  $("#watchLabel").textContent = S.watch ? "Watching clipboard" : "Not watching";
  $("#listening").classList.toggle("paused", !S.watch);
  $("#idleTitle").textContent = S.watch ? "Waiting for an action block" : "Clipboard watching is off";
  $("#idleSub").innerHTML = S.watch
    ? "Copy an <code>@@ACTIONS</code> block in your AI chat. Sidecar picks it up and shows it here for review."
    : "Turn it back on at the top right, or use <b>Read clipboard now</b> after copying a block.";
}
function applyTheme(t) {
  S.theme = t;
  document.documentElement.dataset.theme = t;
  $("#themeBtn use").setAttribute("href", t === "dark" ? "#i-sun" : "#i-moon");
}
function switchTheme(t) {     // the new theme spreads out from the button
  if (!document.startViewTransition || reducedMotion.matches) return applyTheme(t);
  const r = $("#themeBtn").getBoundingClientRect();
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.body.classList.add("booting");     // no per-element transitions underneath
  const vt = document.startViewTransition(() => applyTheme(t));
  vt.ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
    { duration: 450, easing: "cubic-bezier(.4, 0, .2, 1)", pseudoElement: "::view-transition-new(root)" }
  )).catch(() => {});
  vt.finished.finally(() => document.body.classList.remove("booting"));
}

/* ------------------------------------------------------------------ review */
function counts(actions) {
  const c = { read: 0, change: 0, risky: 0, fail: 0 };
  for (const a of actions) { c[a.group]++; if (a.fails) c.fail++; }
  return c;
}
function statsNode(stats) {
  const span = h("span");
  const m = /^\+(\d+)(?: −(\d+))?$/.exec(stats || "");
  if (m) {
    span.append(h("span", { class: "a", text: "+" + m[1] }));
    if (m[2] != null) span.append(" ", h("span", { class: "d", text: "−" + m[2] }));
  } else span.textContent = stats || "";
  return span;
}

function renderPending(enter = false) {
  const { actions, turn } = S.pending;
  const c = counts(actions);
  $("#reviewEyebrow").textContent = (turn ? `Turn ${turn} · ` : "") + (S.running ? "Running" : "Review");
  $("#reviewTitle").textContent = S.running ? `Running ${plural(actions.length, "action")}…`
                                            : `${plural(actions.length, "action")} to review`;
  const sum = $("#reviewSummary");
  sum.replaceChildren();
  if (c.read) sum.append(h("span", { class: "pill read" }, h("i"), `${c.read} read-only`));
  if (c.change) sum.append(h("span", { class: "pill change" }, h("i"), plural(c.change, "file change")));
  if (c.risky) sum.append(h("span", { class: "pill risky" }, h("i"), `${c.risky} script/delete`));
  if (c.fail) sum.append(h("span", { class: "pill fail" }, icon("alert"), `${c.fail} will fail`));

  const list = $("#actionList");
  list.replaceChildren(...actions.map((a, i) => h("li", {
      class: "act" + (i === S.sel ? " sel" : "") + (enter ? " enter" : ""), style: stagger(i),
      "data-i": i, onclick: () => select(i) },
    h("span", { class: "act-n", text: i + 1 }),
    h("span", { class: "state" }),
    h("div", { class: "act-top" },
      h("span", { class: "kind " + a.group, text: a.kind }),
      h("span", { class: "act-target", title: a.label, text: a.target || "." })),
    h("span", { class: "act-stats" }, statsNode(a.stats)),
    a.fails ? h("div", { class: "act-warn" }, icon("alert"), "Will fail as written") : null,
  )));
  $("#runBtn").disabled = S.running;
  $("#rejectBtn").disabled = S.running;
  $("#runBtn").classList.toggle("loading", S.running);
  $("#runBtn span").textContent = S.running ? "Running…" : "Run turn";
  $("#reviewHint").textContent = S.running ? "Results go to your clipboard when it's done" : "↑ ↓ to step through actions";
  renderPreview();
}

function select(i) {
  if (!S.pending) return;
  S.sel = Math.max(0, Math.min(i, S.pending.actions.length - 1));
  $$("#actionList .act").forEach((el, j) => el.classList.toggle("sel", j === S.sel));
  $(`#actionList .act[data-i="${S.sel}"]`)?.scrollIntoView({ block: "nearest" });
  renderPreview();
}

function renderPreview() {
  const a = S.pending.actions[S.sel];
  const kind = $("#pvKind");
  kind.className = "kind " + a.group;
  kind.textContent = a.kind;
  const title = a.mode === "info" ? (a.target || ".")
    : a.head.startsWith(a.kind + " ") ? a.head.slice(a.kind.length + 1) : a.head;
  $("#pvTitle").textContent = title;
  $("#pvTitle").title = a.label;
  $("#pvStats").replaceChildren(statsNode(a.stats));
  const body = $("#pvBody");
  body.scrollTop = 0;
  body.replaceChildren(previewNode(a));
}

function previewNode(a) {
  if (a.mode === "diff") return diffNode(a.body);
  if (a.mode === "create") return codeNode(a.body.replace(/\n$/, ""), "add");
  if (a.mode === "code") return codeNode(a.body);
  if (a.mode === "fail") {
    return h("div", {}, h("div", { class: "notice bad" }, icon("alert"),
      h("div", {}, h("b", { text: "This action will fail as written. " }), a.body.replace(/^WILL FAIL:\s*/, ""),
        h("div", { style: "margin-top:6px;color:var(--ink-2)", text: "You can still run the turn: the AI gets the error and can fix it." }))));
  }
  // info: read-only actions and one-liners
  const wrap = h("div");
  const notes = {
    read: "Read-only: nothing in the workspace changes.",
    change: a.kind === "ATTACH" ? "Explorer opens with the file selected, so you can upload it to the chat."
                                : "Changes files in the workspace. Undo last turn restores them.",
    risky: "Moves the file to .sidecar\\trash. Undo last turn brings it back.",
  };
  wrap.append(h("div", { class: "notice" }, icon(KIND_ICON[a.kind] || "eye"), h("div", { text: notes[a.group] })));
  const kv = a.body.split("\n").map(l => /^(\w+) = (.*)$/.exec(l)).filter(Boolean);
  if (kv.length) wrap.append(h("dl", { class: "kv" }, kv.map(m => [h("dt", { text: m[1] }), h("dd", { text: m[2] })])));
  return wrap;
}

function codeNode(text, cls = "") {
  const box = h("div", { class: "code single" });
  const lines = text.split("\n");
  lines.forEach((l, i) => box.append(h("div", { class: "ln " + cls },
    h("span", { class: "g", text: i + 1 }), h("span", { class: "t", text: l || " " }))));
  return box;
}

function diffNode(text) {
  const box = h("div", { class: "code" });
  let o = 0, n = 0;
  for (const l of text.split("\n")) {
    let cls = "ctx", go = "", gn = "", sign = "", t = l;
    const hm = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(l);
    if (l.startsWith("---") || l.startsWith("+++")) { cls = "meta"; }
    else if (hm) { cls = "hunk"; o = +hm[1]; n = +hm[2]; }
    else if (l.startsWith("+")) { cls = "add"; sign = "+"; t = l.slice(1); gn = n++; }
    else if (l.startsWith("-")) { cls = "del"; sign = "−"; t = l.slice(1); go = o++; }
    else if (l.startsWith(" ")) { t = l.slice(1); go = o++; gn = n++; }
    else { cls = "meta"; }
    if (cls === "meta" && !t.trim()) continue;
    box.append(h("div", { class: "ln " + cls },
      h("span", { class: "g", text: go }), h("span", { class: "g", text: gn }),
      h("span", { class: "s", text: sign }), h("span", { class: "t", text: t || " " })));
  }
  return box;
}

function setRunState(i) {      // i = index now running; everything before is done
  $$("#actionList .act").forEach((el, j) => {
    const state = j < i ? "ok" : j === i ? "running" : "queued";
    if (el.dataset.state === state) return;    // don't replay the check of finished rows
    el.dataset.state = state;
    $(".state", el).replaceChildren(j < i ? icon("check") : "");
  });
  if (i != null && i >= 0) select(i);
}

/* ------------------------------------------------------------------ output */
const KIND_META = {
  turn:    { eyebrow: "Results", icon: "check" },
  reject:  { eyebrow: "Rejected", icon: "x" },
  undo:    { eyebrow: "Undo", icon: "undo" },
  prompt:  { eyebrow: "Session", icon: "copy" },
  instructions: { eyebrow: "Agent instructions", icon: "copy" },
  context: { eyebrow: "Context", icon: "files" },
  error:   { eyebrow: "Malformed block", icon: "alert" },
  note:    { eyebrow: "Note", icon: "copy" },
};

function parseResults(text) {
  const lines = text.split("\n");
  const head = lines[0] || "";
  const blocks = [];
  let cur = null, foot = "";
  const re = /^\[(\d+)\] (.*?)\s+-> (ok|FAILED|SKIPPED.*)$/;
  for (const l of lines.slice(1)) {
    const m = re.exec(l);
    if (m) { cur = { n: +m[1], label: m[2], status: m[3], out: [] }; blocks.push(cur); continue; }
    if (l.startsWith("### END RESULTS")) { foot = l.replace(/^### END RESULTS:?\s*/, ""); cur = null; continue; }
    if (cur) cur.out.push(l);
  }
  for (const b of blocks) b.out = b.out.join("\n").replace(/\n+$/, "");
  return { head, blocks, foot };
}

function renderOutput(o) {
  S.shown = o;
  const meta = KIND_META[o.kind] || KIND_META.note;
  $("#outEyebrow").textContent = meta.eyebrow + " · " + o.time;
  const callout = $("#outCallout");
  const body = $("#outBody");
  body.replaceChildren();
  replay(callout, "enter");

  if (o.kind === "turn") {
    const r = parseResults(o.text);
    const nfail = r.blocks.filter(b => b.status === "FAILED").length;
    const stopped = r.blocks.some(b => b.status.startsWith("SKIPPED"));
    $("#outTitle").textContent = `Turn ${o.turn} ` + (o.ok ? "ran cleanly" : stopped ? "stopped at a failure" : "had a failure");
    callout.className = "callout enter" + (o.ok ? "" : " bad");
    $("#calloutTitle").textContent = "Results are on your clipboard.";
    $("#calloutText").textContent = o.ok ? "Paste them into the AI chat to continue."
      : `Paste them into the chat: the AI sees why ${nfail === 1 ? "it" : "they"} failed and can fix it.`;
    const m = /\((turn \d+: .*)\)\s*$/.exec(r.head);
    if (m) body.append(h("div", { class: "res-head", text: m[1] }));
    r.blocks.forEach((b, i) => {
      const st = b.status === "ok" ? "ok" : b.status === "FAILED" ? "failed" : "skipped";
      const kind = b.label.split(/\s+/)[0];
      const nlines = b.out ? b.out.split("\n").length : 0;
      const d = h("details", { class: "res enter " + st, style: stagger(i), open: st === "failed" || r.blocks.length <= 3 ? true : null },
        h("summary", {},
          h("span", { class: "st" }, icon(st === "ok" ? "check" : st === "failed" ? "x" : "skip")),
          h("span", { class: "lbl", title: b.label, text: `${b.n}  ${b.label}` }),
          h("span", { class: "meta", text: st === "skipped" ? "skipped" : nlines ? plural(nlines, "line") : "no output" }),
          icon("chev", "ico chev")),
        b.out ? outNode(b.out, /^(EDIT|WRITE)\b/.test(b.label)) : null);
      body.append(d);
    });
    if (r.foot) body.append(h("div", { class: "res-foot", text: r.foot }));
  } else {
    const titles = { reject: "Rejected: nothing ran", error: "The AI's block was malformed" };
    $("#outTitle").textContent = titles[o.kind] || o.title;
    callout.className = "callout enter" + (o.kind === "error" ? " bad" : " neutral");
    $("#calloutTitle").textContent = "On your clipboard.";
    $("#calloutText").textContent = {
      prompt: "Paste it into a new chat with your agent, then add your task.",
      instructions: "Paste them into your AI agent's instructions and save the agent.",
      reject: "Paste it so the AI can change its plan.",
      undo: "Paste it so the AI knows the files changed back.",
      error: "Paste it: it tells the AI what to fix.",
      context: "Paste it into the chat (or attach the files there directly).",
    }[o.kind] || "Paste it into the AI chat.";
    body.append(h("pre", { class: "raw", text: o.text }));
  }
  $$("#history li").forEach(li => li.classList.toggle("active", li._o === o));
  show("output");
  $("#outBody").scrollTop = 0;
}

function outNode(text, diff) {
  if (!diff) return h("pre", { text });
  return h("pre", {}, text.split("\n").map(l => {
    const cls = /^\+(?!\+\+)/.test(l) ? "o-add" : /^-(?!--)/.test(l) ? "o-del" : /^@@/.test(l) ? "o-hunk" : "";
    return cls ? h("span", { class: cls, text: l + "\n" }) : l + "\n";
  }));
}

function renderHistory(added = false) {
  const ol = $("#history");
  ol.replaceChildren(...S.history.map(o => {
    let ic = KIND_META[o.kind]?.icon || "copy", cls = "muted", sub = "";
    if (o.kind === "turn") {
      const r = parseResults(o.text);
      ic = o.ok ? "check" : "x"; cls = o.ok ? "ok" : "bad";
      const fail = r.blocks.find(b => b.status === "FAILED");
      sub = fail ? `Failed at ${fail.n}: ${fail.label}` : plural(r.blocks.length, "action") + " ran";
    } else if (o.kind === "error") { cls = "bad"; sub = "Error message for the AI"; }
    else if (o.kind === "reject") sub = "Note for the AI";
    else if (o.kind === "undo") sub = "Files restored";
    else sub = "Copied";
    const li = h("li", { class: o === S.shown && S.view === "output" ? "active" : "", onclick: () => renderOutput(o) },
      icon(ic, "ico h-icon " + cls), h("span", { class: "h-title", text: o.title }),
      h("span", { class: "h-time", text: o.time }), h("span", { class: "h-sub", text: sub }));
    li._o = o;
    if (added && o === S.history[0]) li.classList.add("enter");
    return li;
  }));
  $("#historyEmpty").hidden = S.history.length > 0;
  $("#histCount").textContent = S.history.length ? S.history.length : "";
}

/* ------------------------------------------------------------------ modal */
function modal({ title, text = "", body = null, ok = "OK", danger = false, cancel = "Cancel", hint = "", wide = false, value }) {
  return new Promise(resolve => {
    const scrim = $("#scrim");
    $("#modalTitle").textContent = title;
    $("#modalText").textContent = text;
    $("#modalText").hidden = !text;
    $("#modalBody").replaceChildren(...(body ? [body] : []));
    $("#modalHint").textContent = hint;
    $(".modal").classList.toggle("wide", wide);
    const okBtn = $("#modalOk"), cancelBtn = $("#modalCancel");
    okBtn.textContent = ok;
    okBtn.classList.toggle("danger", danger);
    cancelBtn.textContent = cancel;
    scrim.hidden = false;
    const done = v => {
      scrim.hidden = true;
      document.removeEventListener("keydown", onKey, true);
      okBtn.onclick = cancelBtn.onclick = scrim.onclick = null;
      resolve(v);
    };
    const confirm = () => done(value ? value() : true);
    const onKey = e => {
      if (e.key === "Escape") { e.preventDefault(); done(null); }
      else if (e.key === "Enter" && (e.ctrlKey || !$("textarea", scrim))) { e.preventDefault(); confirm(); }
      e.stopPropagation();
    };
    document.addEventListener("keydown", onKey, true);
    okBtn.onclick = confirm;
    cancelBtn.onclick = () => done(null);
    scrim.onclick = e => { if (e.target === scrim) done(null); };
    setTimeout(() => ($("textarea", scrim) || okBtn).focus(), 30);
  });
}
function askText(opts) {
  const ta = h("textarea", { placeholder: opts.placeholder || "", spellcheck: "false" });
  return modal({ ...opts, body: ta, hint: "Ctrl+Enter to confirm · Esc to cancel", value: () => ta.value });
}

/* ------------------------------------------------------------------ commands */
const cmd = {
  async chooseWs() {
    const ws = await S.api.choose_workspace();
    if (ws) { S.ws = ws; renderWs(); home(); }
  },
  async prompt() { await S.api.copy_session(); },
  async instructions() { await S.api.copy_instructions(); },
  async map() { await S.api.copy_map(); },
  async undo() {
    const ok = await modal({ title: "Undo the last turn?",
      text: "Sidecar restores the files that turn changed. Files it created move to .sidecar\\trash. " +
            "A note for the AI goes on your clipboard.", ok: "Undo turn", danger: true });
    if (ok) await S.api.undo();
  },
  async share() {
    const files = await S.api.pick_files();
    if (!files || !files.length) return;
    const outside = files.filter(f => !f.inside);
    let chosen = files.filter(f => f.inside).map(f => f.path);
    if (outside.length) {
      const boxes = outside.map(f => h("input", { type: "checkbox", checked: true, "data-path": f.path }));
      const list = h("ul", { class: "filelist" }, outside.map((f, i) => h("li", {},
        boxes[i], h("span", { class: "fname", title: f.path, text: f.name }),
        h("span", { class: "tag" + (f.exists ? " warn" : ""), text: f.exists ? "replaces the workspace copy" : "copied in" }))));
      const ok = await modal({ title: outside.length === 1 ? "This file is outside the workspace" : "These files are outside the workspace",
        text: "The AI can only work on files inside the workspace. Copy the checked ones in first?",
        body: list, ok: "Copy in and share" });
      if (ok === null) return;
      chosen = chosen.concat(boxes.filter(b => b.checked).map(b => b.dataset.path));
    }
    if (chosen.length) await S.api.share_files(chosen);
  },
  async paste() {
    const text = await askText({ title: "Paste an action block", wide: true,
      text: "Paste the AI's whole reply or just its @@ACTIONS block.", ok: "Load block",
      placeholder: '@@ACTIONS\n@@READ path="notes.md"\n@@DONE' });
    if (text && text.trim()) await S.api.load_text(text);
  },
  async run() {
    if (!S.pending || S.running || S.view !== "review") return;
    await S.api.run();
  },
  async reject() {
    if (!S.pending || S.running) return;
    const fb = await askText({ title: "Reject this block",
      text: "Tell the AI why, so it can try something else. Optional.", ok: "Reject",
      placeholder: "e.g. Don't touch the original file; write a copy instead." });
    if (fb === null) return;
    await S.api.reject(fb);
    S.pending = null;
  },
  async copyAgain() {
    if (S.shown) { await S.api.copy_text(S.shown.text); toast("Copied to clipboard"); }
  },
};

/* ------------------------------------------------------------------ events from Python */
const handlers = {
  status: d => status(d.msg, d.kind),
  need_workspace: () => { if (!S.ws) show("setup"); },
  pending(d) {
    S.pending = d; S.sel = 0; S.running = false;
    renderPending(true);
    show("review");
    replay($(".brand-mark"), "dock");
  },
  running(d) {
    S.running = true;
    if (S.pending) { S.pending.turn = d.turn; renderPending(); setRunState(0); }
  },
  progress(d) { if (S.pending && d.i != null) setRunState(d.i); },
  output(o) {
    const setup = { instructions: "Agent instructions copied", prompt: "Session copied" };
    if (o.kind in setup || o.kind === "context") {   // setup copies aren't part of the chat's activity
      toast(setup[o.kind] || o.title + " copied");
      return;
    }
    if (o.kind === "turn" || o.kind === "reject") { S.pending = null; S.running = false; }
    S.history.unshift(o);
    S.history.length = Math.min(S.history.length, 60);
    renderOutput(o);
    renderHistory(true);
    toast(o.kind === "turn" ? "Results copied to clipboard" : "Copied to clipboard");
  },
};
window.sidecar = { receive: ({ event, data }) => handlers[event]?.(data) };

/* ------------------------------------------------------------------ wiring */
function wire() {
  const menu = $("#wsMenu");
  $("#wsChip").onclick = e => {
    e.stopPropagation();
    if (!S.ws) return cmd.chooseWs();
    const r = $("#wsChip").getBoundingClientRect();
    menu.style.left = r.left + "px";
    menu.style.top = r.bottom + 6 + "px";
    menu.hidden = !menu.hidden;
  };
  document.addEventListener("click", () => (menu.hidden = true));
  menu.onclick = e => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.cmd === "choose") cmd.chooseWs();
    else S.api.open_workspace();
  };
  $("#setupBtn").onclick = cmd.chooseWs;
  $("#modeSeg").onclick = e => {
    const b = e.target.closest("button");
    if (!b) return;
    S.mode = +b.dataset.mode; renderMode(); S.api.set_mode(S.mode);
  };
  $("#backSeg").onclick = e => {
    const b = e.target.closest("button");
    if (!b) return;
    S.back = +b.dataset.back; renderMode(); S.api.set_back(S.back);
  };
  new ResizeObserver(renderMode).observe($("#backSeg"));
  $("#instrBtn").onclick = cmd.instructions;
  $("#watchBtn").onclick = () => { S.watch = !S.watch; renderWatch(); S.api.set_watch(S.watch); };
  $("#themeBtn").onclick = async () => switchTheme(await S.api.set_theme(S.theme === "dark" ? "light" : "dark"));
  new ResizeObserver(renderMode).observe($("#modeSeg"));
  $("#promptBtn").onclick = cmd.prompt;
  $("#shareBtn").onclick = cmd.share;
  $("#mapBtn").onclick = cmd.map;
  $("#undoBtn").onclick = cmd.undo;
  $("#readClipBtn").onclick = () => S.api.read_clipboard();
  $("#pasteBtn").onclick = cmd.paste;
  $("#runBtn").onclick = cmd.run;
  $("#rejectBtn").onclick = cmd.reject;
  $("#copyAgainBtn").onclick = cmd.copyAgain;
  $("#outCloseBtn").onclick = () => { $$("#history li").forEach(li => li.classList.remove("active")); home(); };

  document.addEventListener("keydown", e => {
    if (!$("#scrim").hidden) return;
    if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); cmd.run(); return; }
    if (e.key === "Escape") { menu.hidden = true; return; }
    if (S.view === "review" && S.pending && !e.ctrlKey && !e.altKey) {
      if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); select(S.sel + 1); }
      else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); select(S.sel - 1); }
      else if (e.key === "Home") { e.preventDefault(); select(0); }
      else if (e.key === "End") { e.preventDefault(); select(S.pending.actions.length - 1); }
    }
  });
}

async function boot(api) {
  S.api = api;
  const st = await api.init();
  S.ws = st.workspace; S.mode = st.mode; S.back = st.back || 0; S.watch = st.watch;
  applyTheme(st.theme);
  renderWs(); renderMode(); renderWatch(); renderHistory();
  home();
  status(S.ws ? "Ready. Copy the session to start a chat, or copy an @@ACTIONS block."
              : "Choose a workspace folder to start.",
         "ready");
  requestAnimationFrame(() => document.body.classList.remove("booting"));
}

wire();
if (window.pywebview?.api?.init) boot(window.pywebview.api);
else if (location.search.includes("mock")) import("./mock.js").then(m => boot(m.api));
else window.addEventListener("pywebviewready", () => boot(window.pywebview.api));
