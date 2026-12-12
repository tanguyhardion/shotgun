// Fake api for working on the design in a browser: open index.html?mock.
// mock_data.json holds real core output (previews and a results message).
const data = await fetch("mock_data.json").then(r => r.json());
const emit = (event, d) => window.sidecar.receive({ event, data: d });
const now = () => new Date().toTimeString().slice(0, 5);
const wait = ms => new Promise(r => setTimeout(r, ms));
const params = new URLSearchParams(location.search);

export const api = {
  async init() {
    if (params.has("pending")) setTimeout(() => api.load_text("x"), 50);
    if (params.has("results")) setTimeout(() => emit("output", { title: "Turn 7", kind: "turn", ok: true, turn: 7, text: data.result, time: now() }), 50);
    return { workspace: params.has("nows") ? null : { name: "quarterly-report", path: "C:\\Users\\me\\Documents\\quarterly-report", parent: "" },
             mode: 0, watch: true, agent: params.has("agent"), theme: params.get("theme") || "light" };
  },
  async set_mode() {}, async set_watch() {}, async set_agent() {},
  async set_theme(t) { return t; },
  async choose_workspace() { return { name: "quarterly-report", path: "C:\\Users\\me\\Documents\\quarterly-report" }; },
  async open_workspace() {},
  async read_clipboard() { emit("status", { msg: "No @@ACTIONS block on the clipboard.", kind: "idle" }); },
  async load_text() {
    emit("pending", { actions: data.actions, turn: 8 });
    emit("status", { msg: `${data.actions.length} actions to review. Run with Ctrl+Enter, or reject.`, kind: "ready" });
  },
  async run() {
    emit("running", { turn: 8 });
    for (let i = 0; i < 3; i++) { emit("progress", { i }); emit("status", { msg: `Running ${i + 1}/3`, kind: "busy" }); await wait(600); }
    emit("output", { title: "Turn 8", kind: "turn", ok: true, turn: 8, text: data.result, time: now() });
    emit("status", { msg: "Done: results are on the clipboard. Paste them into the AI chat.", kind: "ok" });
  },
  async reject(fb) {
    emit("output", { title: "Rejected", kind: "reject", ok: true, text: "### SIDECAR RESULTS (nothing ran)\n\nThe user REJECTED this action block.\nUser's feedback: " + fb, time: now() });
  },
  async undo() { emit("output", { title: "Undid turn 7", kind: "undo", ok: true, text: "### SIDECAR NOTE: the user undid turn 7.", time: now() }); },
  async copy_prompt() { emit("output", { title: "Session prompt", kind: "prompt", ok: true, text: "### SIDECAR INSTRUCTIONS (v1a2b3c)\nYou are an agent working on files on the user's Windows computer…\n\n### SIDECAR SESSION (instructions version v1a2b3c)\nWorkspace folder: C:\\Users\\me\\Documents\\quarterly-report", time: now() }); },
  async copy_instructions() { emit("output", { title: "Agent instructions v1a2b3c", kind: "prompt", ok: true, text: "### SIDECAR INSTRUCTIONS (v1a2b3c)\nYou are an agent working on files on the user's Windows computer…", time: now() }); return "v1a2b3c"; },
  async copy_session() {
    emit("output", { title: "Session", kind: "prompt", ok: true, text: "### SIDECAR SESSION (instructions version v1a2b3c)\nWorkspace folder: C:\\Users\\me\\Documents\\quarterly-report\n\n## This computer\n- OS: Windows 11", time: now() });
    emit("status", { msg: "Session copied. Start a new chat with your agent, paste it, then add your task.", kind: "ok" });
    return "v1a2b3c";
  },
  async copy_map() { emit("output", { title: "Workspace map", kind: "context", ok: true, text: "### SIDECAR CONTEXT: workspace map\n./\nbuild.py  (133 B)\nnotes.md  (103 B)", time: now() }); },
  async copy_text() {},
  async pick_files() { return [{ path: "C:\\Users\\me\\Downloads\\sales.xlsx", name: "sales.xlsx", inside: false, exists: true }]; },
  async share_files() {},
};
