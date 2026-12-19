// Fake api for working on the design in a browser: open index.html?mock
// (add &pending, &pending=ask, &pending=plan, &pending=mail, &flags, &results, &pictures, &procs, &nows, &theme=dark). mock_data.json holds real core output.
import data from './mock_data.json'
import { receive, type Action, type Api, type DataUsage, type Limits, type Theme } from '@/state/store'

const emit = (event: string, d: unknown) => receive({ event, data: d })
const now = () => new Date().toTimeString().slice(0, 5)
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))
const params = new URLSearchParams(location.search)
const lim = (value: number, min: number, max: number) => ({ value, default: value, min, max })
let usage: DataUsage = { history: 184_320, snapshots: 12_582_912, out: 2_097_152, trash: 4_194_304 }
let limits: Limits = {
  max_output_chars: lim(12000, 1000, 100000), max_total_chars: lim(60000, 5000, 400000), memory_chars: lim(8000, 500, 50000),
  default_timeout: lim(120, 5, 3600), max_timeout: lim(1800, 30, 14400), snapshot_limit_mb: lim(200, 10, 5000), read_limit: lim(400, 50, 5000),
}
const ws = { name: 'quarterly-report', path: 'C:\\Users\\me\\Documents\\quarterly-report' }
const which = params.get('pending')
const base = (which === 'ask' ? data.ask : which === 'plan' ? data.plan : which === 'mail' ? data.mail : data.actions) as Action[]
const actions = params.has('flags')
  ? base.map((a) => a.mode === 'code' ? { ...a, flags: ['line 2: a path outside the workspace: C:\\Users\\me\\Desktop', 'line 5: deletes files (Remove-Item)'] } : a)
  : base
const procs = [
  { id: 'server', label: 'PY  import http.server', running: true, status: 'running for 4m 12s (pid 8812)' },
  { id: 'bg1', label: 'PS  Get-ChildItem -Recurse', running: false, status: 'exited with code 0 after 38s' },
]
const pictures = params.has('pictures') ? [{ name: 'page1.png', path: 'C:\\Users\\me\\Documents\\quarterly-report\\out\\page1.png' }] : []
const turn = () => ({ title: 'Turn 8', kind: 'turn', ok: true, turn: 8, text: data.result, time: now(), pictures })
const note = (title: string, kind: string, text: string) => emit('output', { title, kind, ok: true, text, time: now() })

const pastTurn = (n: number, time: string, actions: [string, string][], changed: string[] = []) =>
  ({ turn: n, time, summary: `${actions.length}/${actions.length} actions ran, all ok`, actions, changed })
const day = (back: number, hm: string) => { const d = new Date(Date.now() - back * 86400000); return `${d.toLocaleDateString('sv-SE')} ${hm}` }
let chats = [
  { id: 6, current: true, title: 'Write the Q3 summary and export it to PDF', named: 'ai' as const, started: day(0, '09:12'), ended: day(0, '09:40'), changed: ['summary.md'],
    turns: [pastTurn(7, day(0, '09:12'), [['READ  notes.md', 'ok'], ['LIST  .', 'ok']]), pastTurn(8, day(0, '09:40'), [['WRITE  summary.md', 'ok']], ['summary.md'])] },
  { id: 3, current: false, title: 'Clean up the exports folder', named: 'message' as const, started: day(1, '14:20'), ended: day(1, '14:35'), changed: ['exports/old.csv'],
    turns: [pastTurn(4, day(1, '14:20'), [['DELETE  exports/old.csv', 'ok']], ['exports/old.csv'])] },
  { id: 0, current: false, title: 'Fix the revenue formula', named: '' as const, started: day(9, '16:02'), ended: day(9, '16:30'), changed: ['build.py', 'sales.xlsx'],
    turns: [pastTurn(5, day(9, '16:02'), [['EDIT  build.py', 'FAILED'], ['PY  import openpyxl', 'SKIPPED']]), pastTurn(6, day(9, '16:30'), [['PY  import openpyxl', 'ok']], ['build.py', 'sales.xlsx'])] },
] as import('@/state/types').PastChat[]
const chatNow = () => { const c = chats[0]; return { id: c.id, title: c.title, named: c.named, started: c.started, turns: c.turns.length } }

export const api: Api = {
  async init() {
    if (params.has('pending')) setTimeout(() => api.load_text('x'), 50)
    if (params.has('results')) setTimeout(() => emit('output', turn()), 50)
    const todo = params.has('nows') ? undefined : { goal: 'Write the Q3 summary and export it to PDF', items: [
      { text: 'Read notes.md and the sales workbook', state: 'done' as const },
      { text: 'Write summary.md', state: 'doing' as const },
      { text: 'Fix the revenue formula in build.py', state: 'todo' as const },
      { text: 'Export the report to PDF through Word', state: 'todo' as const },
    ] }
    return { version: '0.4.0', workspace: params.has('nows') ? null : ws, mode: 0, back: 0, flagged: 1, watch: true, todo, procs: params.has('procs') ? procs : [],
             theme: (params.get('theme') || localStorage.getItem('mock-theme') || 'light') as Theme, themePref: 'system' as const, chatRestore: true, chatForward: true, sound: true, outlook: false, chat: { url: '', open: false }, chatNow: chatNow() }
  },
  async set_mode() {},
  async set_back() {},
  async set_flagged() {},
  async set_watch() {},
  // remembered in the browser, as the app remembers it in its settings file (an explicit ?theme= still wins)
  async set_theme(t) { const r = t === 'system' ? 'light' : t; localStorage.setItem('mock-theme', r); return r },
  async set_chat_url(url) { return /\./.test(url) ? { url, open: false } : { url: '', open: false, error: "That isn't a web address." } },
  async set_chat_restore() {},
  async set_chat_forward() {},
  async set_sound() {},
  async set_outlook() {},
  async script_tools() {
    await new Promise((r) => setTimeout(r, 600))
    return {
      python: { chosen: '', using: 'C:\\Python312\\python.exe', found: [{ path: 'C:\\Python312\\python.exe', version: '3.12.4' }, { path: 'C:\\Program Files\\Python313\\python.exe', version: '3.13.1' }] },
      powershell: { chosen: '', using: 'powershell', found: [{ value: 'powershell', version: '5.1.22621.4391' }, { value: 'pwsh', version: '7.4.6' }] },
    }
  },
  async set_python(path) { return path.endsWith('.exe') || !path ? { path, version: '3.12.4' } : { error: "That isn't a Python 3 that runs." } },
  async set_powershell(exe) { return !exe || /pwsh|powershell/.test(exe) ? { value: exe || 'powershell', version: '7.4.6' } : { error: "That isn't a PowerShell that runs." } },
  async limits() { return limits },
  async set_limit(name, value) {
    const l = limits[name]
    const n = Number(String(value).replace(/[ ,]/g, ''))
    if (!Number.isInteger(n)) return { error: 'Enter a whole number.' }
    if (n < l.min || n > l.max) return { error: `Between ${l.min.toLocaleString()} and ${l.max.toLocaleString()}.` }
    limits = { ...limits, [name]: { ...l, value: n } }
    return limits
  },
  async data_usage() { return usage },
  async clear_data(kind) { usage = { ...usage, [kind]: 0 }; return usage },
  async reset_limits() { limits = Object.fromEntries(Object.entries(limits).map(([k, l]) => [k, { ...l, value: l.default }])); return limits },
  async pick_program() { return 'D:\\tools\\python\\python.exe' },
  async choose_workspace() { return ws },
  async open_workspace() {},
  async read_clipboard() { emit('status', { msg: 'No @@ACTIONS block on the clipboard.', kind: 'idle' }) },
  async load_text() {
    emit('pending', { actions, turn: 8 })
    emit('status', { msg: `${actions.length} actions to review. Run with Ctrl+Enter, or reject.`, kind: 'ready' })
  },
  async stop_process(id) {
    emit('procs', procs.map((p) => p.id === id ? { ...p, running: false, status: 'stopped by the user after 4m 30s' } : p))
  },
  async run() {
    emit('running', { turn: 8 })
    for (let i = 0; i < actions.length; i++) {
      emit('progress', { i })
      emit('status', { msg: `Running ${i + 1}/${actions.length}`, kind: 'busy' })
      await wait(600)
    }
    emit('output', turn())
    emit('status', { msg: 'Done: results are on the clipboard. Paste them into the AI chat.', kind: 'ok' })
  },
  async reject(fb) { note('Rejected', 'reject', "### SHOTGUN RESULTS (nothing ran)\n\nThe user REJECTED this action block.\nUser's feedback: " + fb) },
  async undo() { note('Undid turn 7', 'undo', '### SHOTGUN NOTE: the user undid turn 7.') },
  async copy_instructions() { note('Agent instructions v1a2b3c', 'instructions', '### SHOTGUN INSTRUCTIONS (v1a2b3c)') },
  async copy_session() { note('Session', 'prompt', '### SHOTGUN SESSION') },
  async copy_handoff() { note('Continue in new chat', 'handoff', '### SHOTGUN SESSION') },
  async chat_history() { return chats },
  async current_chat() { return chatNow() },
  async new_chat() { note('Session', 'prompt', '### SHOTGUN SESSION') },
  async rename_chat(id, name) {
    chats = chats.map((c) => c.id !== id ? c : { ...c, title: name.trim() || 'Made-up title', named: name.trim() ? 'user' as const : '' as const })
    emit('chatinfo', chatNow())
    return chats
  },
  async search_history(q) { return q.toLowerCase().includes('revenue') ? [5, 6] : [] },
  async history_turn(n) { return n === 5 ? null : { block: '@@ACTIONS\n@@READ path="notes.md"\n@@DONE', results: data.result } },
  async resume_chat() { note('Resume chat', 'handoff', '### SHOTGUN SESSION') },
  async copy_map() { note('Workspace map', 'context', '### SHOTGUN CONTEXT: workspace map') },
  async copy_text() {},
  async copy_picture() { return true },
  async pick_files() { return [{ path: 'C:\\Users\\me\\Downloads\\sales.xlsx', name: 'sales.xlsx', inside: false, exists: true }] },
  async share_files() {},
  async open_chat(url) { return { url: url || 'https://chat.example.com', open: true } },
}
