// The page's state, the events Python pushes into it, and the commands it sends back.
import { useSyncExternalStore } from 'react'

import { toast } from '@/components/liquid-glass/glass-toast'

import type { Action, Answer, Api, Chat, ChatNow, DataKind, ModalRequest, Output, PickedFile, TurnDetail, Picture, Proc, State, Theme, ThemePref, Todo, TodoItem, Workspace } from './types'

export type * from './types'

let state: State = {
  ready: false, ws: null, view: 'idle', pending: null, block: 0, sel: 0, running: false, at: null,
  history: [], chats: null, shown: null, todo: { goal: '', items: [] }, answers: {}, procs: [], chat: { url: '', open: false }, chatNow: null, version: '', watch: true, mode: 0, back: 0, flagged: 1, theme: 'light', themePref: 'system', chatRestore: true, chatForward: true, sound: true, outlook: false,   // as the page's CSS starts, until boot() applies the saved theme
  status: { msg: 'Starting…', kind: 'idle' }, modal: null, help: false, settings: false,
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
    ready: true, version: st.version ?? '', themePref: st.themePref ?? 'system', chatRestore: st.chatRestore ?? true, chatForward: st.chatForward ?? true, sound: st.sound ?? true, outlook: st.outlook ?? false, ws: st.workspace, mode: st.mode, back: st.back ?? 0, flagged: st.flagged ?? 1, watch: st.watch, todo: st.todo ?? state.todo, procs: st.procs ?? [], chat: st.chat ?? state.chat, chatNow: st.chatNow ?? null,
    status: {
      msg: !st.workspace ? 'Choose a workspace folder to start.'
         : st.chat?.open ? 'Ready. Start a new chat in the chat window and write your task.'
         : 'Ready. Copy the session to start a chat, or copy an @@ACTIONS block.',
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
  chatinfo: (d: ChatNow | null) => set({ chatNow: d }),
  // another workspace was chosen: its own Approval, Results and Flagged scripts
  prefs: (d: { mode: number; back: number; flagged: number }) => set(d),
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
    // session: the chat window put the session in front of the first message; nothing was copied
    const setup: Record<string, string> = { instructions: 'Agent instructions copied', prompt: 'Session copied', handoff: 'Hand-off copied', session: 'Session added to your first message' }
    if (o.kind in setup || o.kind === 'context') {   // setup copies aren't part of the chat's activity
      toast(setup[o.kind] || o.title + ' copied')
      return
    }
    const done = o.kind === 'turn' || o.kind === 'reject'
    set({
      ...(done ? { pending: null, running: false, at: null } : {}),
      history: [{ ...o, chat: state.chatNow?.id }, ...state.history].slice(0, 60),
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
  if (!ans || ans.skipped) return ''
  const other = ans.other.trim()
  if (a.kind === 'PLAN') return other
  return a.multi ? [...ans.picked, ...(other ? [other] : [])].join('; ') : other || ans.picked[0] || ''
}

/** Indexes of the pending block's questions that are neither answered nor skipped. */
export const unanswered = (s: State = state) =>
  (s.pending?.actions ?? []).flatMap((a, i) =>
    (a.kind === 'ASK' && !s.answers[i]?.skipped && !answerText(a, s.answers[i]) ? [i] : []))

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
  setSettings: (settings: boolean) => set({ settings }),
  async setThemePref(themePref: ThemePref) {
    set({ themePref })
    switchTheme(await api.set_theme(themePref))
  },
  scriptTools: () => api.script_tools(),
  setPython: (path: string) => api.set_python(path),
  setPowershell: (exe: string) => api.set_powershell(exe),
  pickProgram: () => api.pick_program(),
  limits: () => api.limits(),
  setLimit: (name: string, value: string) => api.set_limit(name, value),
  resetLimits: () => api.reset_limits(),
  dataUsage: () => api.data_usage(),
  /** Clears one kind of data; answers the usage afterwards, or the error. */
  async clearData(kind: DataKind) {
    const res = await api.clear_data(kind)
    if (kind === 'history' && !('error' in res)) set({ history: [], chats: null })
    return res
  },
  setChatRestore(chatRestore: boolean) { set({ chatRestore }); void api.set_chat_restore(chatRestore) },
  setChatForward(chatForward: boolean) { set({ chatForward }); void api.set_chat_forward(chatForward) },
  setSound(sound: boolean) { set({ sound }); void api.set_sound(sound) },
  setOutlook(outlook: boolean) { set({ outlook }); void api.set_outlook(outlook) },
  /** Saves the chat's address; returns what's wrong with it, or null. */
  async setChatUrl(url: string) {
    const res = await api.set_chat_url(url)
    set({ chat: { url: res.url, open: res.open } })
    return res.error ?? null
  },
  openWs: () => void api.open_workspace(),
  prompt: () => void api.copy_session(),
  handoff: () => void api.copy_handoff(),
  instructions: () => void api.copy_instructions(),
  map: () => void api.copy_map(),
  readClipboard: () => void api.read_clipboard(),
  async undo() {
    const ok = await ask({
      title: 'Undo the last turn?',
      text: 'Shotgun restores the files that turn changed and moves the files it created to .shotgun\\trash. If you changed any of those files since, your version goes to the trash too. A note for the AI goes on your clipboard.',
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
      toast(missing.length === 1 ? 'Answer or skip the question first' : 'Answer or skip the questions first')
      return
    }
    const answers: Record<number, string | null> = {}
    state.pending.actions.forEach((a, i) => {
      if (isInteractive(a)) answers[i] = a.kind === 'ASK' && state.answers[i]?.skipped ? null : answerText(a, state.answers[i])
    })
    await api.run(answers)
  },
  /** Changes an answer; answering a skipped question un-skips it. */
  answer(i: number, patch: Partial<Answer>) {
    const cur = state.answers[i] ?? { picked: [], other: '' }
    set({ answers: { ...state.answers, [i]: { ...cur, skipped: false, ...patch } } })
  },
  /** ASK: skips the question (the AI goes on without an answer), or takes the skip back. */
  skip(i: number) {
    const a = state.pending?.actions[i]
    if (!a || a.kind !== 'ASK' || state.running) return
    cmd.answer(i, { skipped: !state.answers[i]?.skipped })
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
        text: "The address of the AI chat you use, e.g. your company's LibreChat. It opens in a Shotgun window: sign in once, then Shotgun picks up the AI's action blocks as its answers finish, and hands the results back there as the Results setting says.",
        ok: change ? 'Save' : 'Open chat',
        input: { placeholder: 'https://chat.example.com', line: true, value: state.chat.url },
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
  /** Opens the History view, reading the chats afresh. */
  async showHistory() {
    set({ view: 'history', chats: null })
    set({ chats: await api.chat_history() })
  },
  historyTurn: (turn: number): Promise<TurnDetail | null> => api.history_turn(turn),
  /** A new chat on purpose: in the chat window the chat site's start page, otherwise the session copied. */
  /** The one way to start a chat: the chat window on its start page, or (no chat address, and none
   *  given when asked) the session copied. */
  async newChat() {
    if (!state.chat.url) {
      const got = await ask({
        title: 'Start a new chat',
        text: "The address of the AI chat you use, e.g. your company's LibreChat. It opens in a Shotgun window and Shotgun adds the session to your first message. Leave it empty to copy the session instead and paste it into a chat in your own browser.",
        ok: 'Start',
        input: { placeholder: 'https://chat.example.com', line: true, value: '' },
      })
      if (typeof got !== 'string') return
      if (got.trim()) {
        const res = await api.open_chat(got.trim())
        set({ chat: { url: res.url, open: res.open } })
        if (res.error) return void toast(res.error)
      }
    }
    void api.new_chat()
  },
  /** Names a chat (empty: back to the made-up title); the list updates in place. */
  async rename(chat: number, name: string) {
    set({ chats: await api.rename_chat(chat, name) })
  },
  searchHistory: (query: string): Promise<number[]> => api.search_history(query),
  resume: (chat: number) => void api.resume_chat(chat).then(async () => set({ chats: await api.chat_history() })),
  showOutput: (o: Output) => set({ shown: o, view: 'output' }),
  closeOutput: () => home(),
  setMode(mode: number) { set({ mode }); void api.set_mode(mode) },
  setBack(back: number) { set({ back }); void api.set_back(back) },
  setFlagged(flagged: number) { set({ flagged }); void api.set_flagged(flagged) },
  setWatch(watch: boolean) { set({ watch }); void api.set_watch(watch) },
  toggleTheme: () => cmd.setThemePref(state.theme === 'dark' ? 'light' : 'dark'),
}
