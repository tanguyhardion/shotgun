// The page's state, the events Python pushes into it, and the commands it sends back.
import { useSyncExternalStore } from 'react'

import { toast } from '@/components/liquid-glass/glass-toast'

export type Workspace = { name: string; path: string }
export type Action = {
  kind: string
  target: string
  label: string
  head: string
  group: 'read' | 'change' | 'risky'
  mode: string
  body: string
  stats?: string
  fails?: boolean
  /** ASK only. */
  question?: string
  options?: string[]
  multi?: boolean
}
/** The user's side of an ASK (options picked, own answer) or a PLAN (a note on approving). */
export type Answer = { picked: string[]; other: string }
export type Proc = { id: string; label: string; running: boolean; status: string }
export type Picture = { name: string; path: string }
export type Output = { title: string; kind: string; ok: boolean; turn?: number; text: string; time: string; pictures?: Picture[] }
export type PickedFile = { path: string; name: string; inside: boolean; exists: boolean }
export type Theme = 'light' | 'dark'
export type TodoItem = { text: string; state: 'todo' | 'doing' | 'done' }
export type Todo = { goal: string; items: TodoItem[] }
/** The chat window: the chat site's address, and whether the window is open. */
export type Chat = { url: string; open: boolean }

export type Api = {
  init(): Promise<{ workspace: Workspace | null; mode: number; back?: number; watch: boolean; theme: Theme; todo?: Todo; procs?: Proc[]; chat?: Chat }>
  set_mode(mode: number): Promise<unknown>
  set_back(back: number): Promise<unknown>
  set_watch(watch: boolean): Promise<unknown>
  set_theme(theme: Theme): Promise<Theme>
  choose_workspace(): Promise<Workspace | null>
  open_workspace(): Promise<unknown>
  read_clipboard(): Promise<unknown>
  load_text(text: string): Promise<unknown>
  run(answers?: Record<number, string>): Promise<unknown>
  stop_process(id: string): Promise<unknown>
  reject(feedback: string): Promise<unknown>
  undo(): Promise<unknown>
  copy_instructions(): Promise<unknown>
  copy_session(): Promise<unknown>
  copy_handoff(): Promise<unknown>
  copy_map(): Promise<unknown>
  copy_text(text: string): Promise<unknown>
  copy_picture(path: string): Promise<boolean>
  pick_files(): Promise<PickedFile[] | null>
  share_files(paths: string[]): Promise<unknown>
  open_chat(url?: string): Promise<Chat & { need_url?: boolean; error?: string }>
}

export type ModalRequest = {
  title: string
  text?: string
  ok: string
  danger?: boolean
  wide?: boolean
  /** A text box; the dialog resolves to its contents. */
  input?: { placeholder: string }
  /** Checkboxes, all ticked; the dialog resolves to the ticked paths. */
  files?: PickedFile[]
  resolve: (value: string | string[] | true | null) => void
}

export type State = {
  ready: boolean
  ws: Workspace | null
  view: 'setup' | 'idle' | 'review' | 'output'
  pending: { actions: Action[]; turn?: number } | null
  /** Changes with every new block, so lists and the run control start over. */
  block: number
  sel: number
  running: boolean
  /** Index of the action now running; null before a turn starts. */
  at: number | null
  history: Output[]
  shown: Output | null
  watch: boolean
  mode: number
  back: number
  theme: Theme
  /** The AI's task list (@@TODO), kept per workspace. */
  todo: Todo
  /** Answers to the pending block's ASKs and the note on its PLAN, by action index. */
  answers: Record<number, Answer>
  /** Background processes the AI started (PS/PY background=true). */
  procs: Proc[]
  chat: Chat
  status: { msg: string; kind: string }
  modal: ModalRequest | null
  /** The help dialog (the ? in the top bar). */
  help: boolean
}

let state: State = {
  ready: false, ws: null, view: 'idle', pending: null, block: 0, sel: 0, running: false, at: null,
  history: [], shown: null, todo: { goal: '', items: [] }, answers: {}, procs: [], chat: { url: '', open: false }, watch: true, mode: 0, back: 0, theme: 'light',   // as the page's CSS starts, until boot() applies the saved theme
  status: { msg: 'Starting…', kind: 'idle' }, modal: null, help: false,
}
const listeners = new Set<() => void>()
const set = (patch: Partial<State>) => {
  state = { ...state, ...patch }
  listeners.forEach((l) => l())
}
const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}
export const useStore = () => useSyncExternalStore(subscribe, () => state)
export const getState = () => state

let api: Api

/** Changes the theme with a cross-fade from the old colors to the new ones. */
function switchTheme(theme: Theme) {
  // Windows "Animation effects" off: change at once
  if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return applyTheme(theme)
  const root = document.documentElement
  root.classList.add('switching')     // no per-element transitions underneath
  const transition = document.startViewTransition(() => applyTheme(theme))
  void transition.finished.finally(() => root.classList.remove('switching'))
}

/** Goes to whichever view the state calls for. */
const home = (patch: Partial<State> = {}) => {
  const next = { ...state, ...patch }
  set({ ...patch, view: !next.ws ? 'setup' : next.pending ? 'review' : 'idle' })
}

function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme
  set({ theme })
}

export async function boot(bridge: Api) {
  api = bridge
  const st = await api.init()
  applyTheme(st.theme)
  home({
    ready: true, ws: st.workspace, mode: st.mode, back: st.back ?? 0, watch: st.watch, todo: st.todo ?? state.todo, procs: st.procs ?? [], chat: st.chat ?? state.chat,
    status: {
      msg: st.workspace ? 'Ready. Copy the session to start a chat, or copy an @@ACTIONS block.'
                        : 'Choose a workspace folder to start.',
      kind: 'ready',
    },
  })
}

/* ------------------------------------------------------------------ events from Python */
const handlers: Record<string, (d: never) => void> = {
  status: (d: { msg: string; kind: string }) => set({ status: d }),
  todo: (d: Todo) => set({ todo: d }),
  procs: (d: Proc[]) => set({ procs: d }),
  chat: (d: Chat) => set({ chat: d }),
  need_workspace: () => { if (!state.ws) set({ view: 'setup' }) },
  // a question or a plan is what the user has to deal with first: show it
  pending: (d: { actions: Action[]; turn?: number }) =>
    set({ pending: d, block: state.block + 1, sel: Math.max(0, d.actions.findIndex(isInteractive)), answers: {},
          running: false, at: null, view: 'review' }),
  running: (d: { turn: number }) => {
    if (state.pending) set({ running: true, at: 0, sel: 0, pending: { ...state.pending, turn: d.turn } })
  },
  progress: (d: { i?: number | null }) => {
    if (state.pending && d.i != null && d.i >= 0) set({ at: d.i, sel: Math.min(d.i, state.pending.actions.length - 1) })
  },
  output: (o: Output) => {
    const setup: Record<string, string> = { instructions: 'Agent instructions copied', prompt: 'Session copied', handoff: 'Hand-off copied' }
    if (o.kind in setup || o.kind === 'context') {   // setup copies aren't part of the chat's activity
      toast(setup[o.kind] || o.title + ' copied')
      return
    }
    const done = o.kind === 'turn' || o.kind === 'reject'
    set({
      ...(done ? { pending: null, running: false, at: null } : {}),
      history: [o, ...state.history].slice(0, 60),
      shown: o,
      view: 'output',
    })
    toast(o.kind === 'turn' ? 'Results copied to clipboard' : 'Copied to clipboard')
  },
}
export const receive = ({ event, data }: { event: string; data: unknown }) => handlers[event]?.(data as never)

/* ------------------------------------------------------------------ questions and plans */
export const isInteractive = (a: Action) => a.kind === 'ASK' || a.kind === 'PLAN'

/** The answer as the AI reads it: the options picked, then the user's own words. */
export function answerText(a: Action, ans?: Answer) {
  if (!ans) return ''
  const other = ans.other.trim()
  if (a.kind === 'PLAN') return other
  return a.multi ? [...ans.picked, ...(other ? [other] : [])].join('; ') : other || ans.picked[0] || ''
}

/** Indexes of the pending block's questions that have no answer yet. */
export const unanswered = (s: State = state) =>
  (s.pending?.actions ?? []).flatMap((a, i) => (a.kind === 'ASK' && !answerText(a, s.answers[i]) ? [i] : []))

/* ------------------------------------------------------------------ commands */
const ask = (request: Omit<ModalRequest, 'resolve'>) =>
  new Promise<string | string[] | true | null>((resolve) => {
    set({
      modal: {
        ...request,
        resolve: (value) => {
          set({ modal: null })
          resolve(value)
        },
      },
    })
  })

export const cmd = {
  async chooseWs() {
    const ws = await api.choose_workspace()
    if (ws) home({ ws })
  },
  setHelp: (help: boolean) => set({ help }),
  openWs: () => void api.open_workspace(),
  prompt: () => void api.copy_session(),
  handoff: () => void api.copy_handoff(),
  instructions: () => void api.copy_instructions(),
  map: () => void api.copy_map(),
  readClipboard: () => void api.read_clipboard(),
  async undo() {
    const ok = await ask({
      title: 'Undo the last turn?',
      text: 'Shotgun restores the files that turn changed. Files it created move to .shotgun\\trash. A note for the AI goes on your clipboard.',
      ok: 'Undo turn', danger: true,
    })
    if (ok) await api.undo()
  },
  async share() {
    const files = await api.pick_files()
    if (!files?.length) return
    const outside = files.filter((f) => !f.inside)
    let chosen = files.filter((f) => f.inside).map((f) => f.path)
    if (outside.length) {
      const picked = await ask({
        title: outside.length === 1 ? 'This file is outside the workspace' : 'These files are outside the workspace',
        text: 'The AI can only work on files inside the workspace. Copy the checked ones in first?',
        files: outside, ok: 'Copy in and share',
      })
      if (picked === null) return
      chosen = chosen.concat(picked as string[])
    }
    if (chosen.length) await api.share_files(chosen)
  },
  async paste() {
    const text = await ask({
      title: 'Paste an action block', text: "Paste the AI's whole reply or just its @@ACTIONS block.",
      ok: 'Load block', wide: true,
      input: { placeholder: '@@ACTIONS\n@@READ path="notes.md"\n@@DONE' },
    })
    if (typeof text === 'string' && text.trim()) await api.load_text(text)
  },
  async run() {
    if (!state.pending || state.running || state.view !== 'review') return
    const missing = unanswered()
    if (missing.length) {
      set({ sel: missing[0] })
      toast(missing.length === 1 ? 'Answer the question first' : 'Answer the questions first')
      return
    }
    const answers: Record<number, string> = {}
    state.pending.actions.forEach((a, i) => { if (isInteractive(a)) answers[i] = answerText(a, state.answers[i]) })
    await api.run(answers)
  },
  answer(i: number, patch: Partial<Answer>) {
    const cur = state.answers[i] ?? { picked: [], other: '' }
    set({ answers: { ...state.answers, [i]: { ...cur, ...patch } } })
  },
  /** ASK: picks an option (single choice) or ticks it on and off (multi=true). */
  pick(i: number, option: string) {
    const a = state.pending?.actions[i]
    if (!a || a.kind !== 'ASK') return
    const cur = state.answers[i] ?? { picked: [], other: '' }
    if (!a.multi) return cmd.answer(i, { picked: [option], other: '' })
    const on = cur.picked.includes(option)
    cmd.answer(i, { picked: on ? cur.picked.filter((p) => p !== option) : [...cur.picked, option] })
  },
  stopProcess: (id: string) => void api.stop_process(id),
  /** Opens the chat window (asking for the chat's address the first time), or brings it forward. */
  async openChat(change = false) {
    let url: string | undefined
    if (change || !state.chat.url) {
      const got = await ask({
        title: 'Your chat site',
        text: "The address of the AI chat you use, e.g. your company's LibreChat. It opens in a Shotgun window: sign in once, then Shotgun picks up the AI's action blocks as its answers finish, and puts the results in the message box.",
        ok: change ? 'Save' : 'Open chat',
        input: { placeholder: state.chat.url || 'https://chat.example.com' },
      })
      if (typeof got !== 'string' || !got.trim()) return
      url = got.trim()
    }
    const res = await api.open_chat(url)
    set({ chat: { url: res.url, open: res.open } })
    if (res.error) toast(res.error)
  },
  async reject() {
    if (!state.pending || state.running) return
    const plan = state.pending.actions.some((a) => a.kind === 'PLAN')
    const feedback = await ask(plan ? {
      title: 'Send the plan back', text: 'Tell the AI what to change. It revises the plan and sends it again.', ok: 'Send back',
      input: { placeholder: 'e.g. Keep the old file names; do the charts first.' },
    } : {
      title: 'Reject this block', text: 'Tell the AI why, so it can try something else. Optional.', ok: 'Reject',
      input: { placeholder: "e.g. Don't touch the original file; write a copy instead." },
    })
    if (typeof feedback !== 'string') return
    await api.reject(feedback)
    set({ pending: null })
  },
  async copyAgain() {
    if (!state.shown) return
    await api.copy_text(state.shown.text)
    toast('Copied to clipboard')
  },
  async copyPicture(path: string) {
    if (await api.copy_picture(path)) toast('Picture copied to clipboard')
  },
  select(i: number) {
    if (state.pending) set({ sel: Math.max(0, Math.min(i, state.pending.actions.length - 1)) })
  },
  showOutput: (o: Output) => set({ shown: o, view: 'output' }),
  closeOutput: () => home(),
  setMode(mode: number) { set({ mode }); void api.set_mode(mode) },
  setBack(back: number) { set({ back }); void api.set_back(back) },
  setWatch(watch: boolean) { set({ watch }); void api.set_watch(watch) },
  async toggleTheme() { switchTheme(await api.set_theme(state.theme === 'dark' ? 'light' : 'dark')) },
}
