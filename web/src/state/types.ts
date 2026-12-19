// The page's types: what Python sends (the bridge's Api and its events' data) and the page's own state.
// Api mirrors the public methods of shotgun/app/api.py and its mixins.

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
  /** PS and PY: why it waits for the user even in "Auto all", as "line N: reason". */
  flags?: string[]
  /** What the check found that doesn't stop it: opening a document, deleting inside the workspace. */
  notes?: string[]
  /** ASK only. */
  question?: string
  options?: string[]
  multi?: boolean
}
/** The user's side of an ASK (options picked, own answer) or a PLAN (a note on approving). */
/** skipped: the user chose not to answer an ASK (picking or typing an answer undoes it). */
export type Answer = { picked: string[]; other: string; skipped?: boolean }
export type Proc = { id: string; label: string; running: boolean; status: string }
export type Picture = { name: string; path: string }
export type Output = { chat?: number; title: string; kind: string; ok: boolean; turn?: number; text: string; time: string; pictures?: Picture[] }
export type PickedFile = { path: string; name: string; inside: boolean; exists: boolean }
export type Theme = 'light' | 'dark'
/** What the user picks: a theme, or whatever Windows is set to (read at startup). */
export type ThemePref = Theme | 'system'
/** Settings, Advanced: the Pythons or PowerShells found (a Python by `path`, a PowerShell by the `value` Shotgun runs). */
export type ScriptTool = { chosen: string; using: string; found: { path?: string; value?: string; version: string }[] }
/** Settings, Advanced: one limit, its default and the range it may take. */
export type Limit = { value: number; default: number; min: number; max: number }
export type Limits = Record<string, Limit>
/** Settings, Data: bytes used in the workspace's .shotgun/ folder, by kind. */
export type DataKind = 'history' | 'snapshots' | 'out' | 'trash'
export type DataUsage = Record<DataKind, number>
/** A past turn in the chat history. actions: [label, status] pairs. */
export type PastTurn = { turn: number; time: string; summary: string; actions: [string, string][]; changed: string[] }
/** named: who gave the chat its name; empty when its title is made up from its task list or first action. */
export type PastChat = { id: number; current: boolean; title: string; named: '' | 'user' | 'ai' | 'message'; started: string; ended: string; changed: string[]; turns: PastTurn[] }
export type TurnDetail = { block: string; results: string }
export type TodoItem = { text: string; state: 'todo' | 'doing' | 'done' }
export type Todo = { goal: string; items: TodoItem[] }
/** The chat window: the chat site's address, and whether the window is open. */
export type Chat = { url: string; open: boolean }
/** The chat now going on, for the sidebar. */
export type ChatNow = { id: number; title: string; named: string; started: string; turns: number }

export type Api = {
  init(): Promise<{ version?: string; workspace: Workspace | null; mode: number; back?: number; flagged?: number; watch: boolean; theme: Theme; themePref?: ThemePref; chatRestore?: boolean; chatForward?: boolean; sound?: boolean; outlook?: boolean; todo?: Todo; procs?: Proc[]; chat?: Chat; chatNow?: ChatNow | null }>
  set_mode(mode: number): Promise<unknown>
  set_back(back: number): Promise<unknown>
  set_flagged(flagged: number): Promise<unknown>
  set_watch(watch: boolean): Promise<unknown>
  set_theme(theme: ThemePref): Promise<Theme>
  set_chat_url(url: string): Promise<Chat & { error?: string }>
  set_chat_restore(on: boolean): Promise<unknown>
  set_chat_forward(on: boolean): Promise<unknown>
  set_sound(on: boolean): Promise<unknown>
  set_outlook(on: boolean): Promise<unknown>
  script_tools(): Promise<{ python: ScriptTool; powershell: ScriptTool }>
  set_python(path: string): Promise<{ path?: string; version?: string; error?: string }>
  set_powershell(exe: string): Promise<{ value?: string; version?: string; error?: string }>
  pick_program(): Promise<string | null>
  limits(): Promise<Limits>
  set_limit(name: string, value: string | number): Promise<Limits | { error: string }>
  reset_limits(): Promise<Limits>
  data_usage(): Promise<DataUsage | null>
  clear_data(kind: DataKind): Promise<DataUsage | { error: string }>
  choose_workspace(): Promise<Workspace | null>
  open_workspace(): Promise<unknown>
  read_clipboard(): Promise<unknown>
  load_text(text: string): Promise<unknown>
  /** null for a question the user skipped. */
  run(answers?: Record<number, string | null>): Promise<unknown>
  stop_process(id: string): Promise<unknown>
  reject(feedback: string): Promise<unknown>
  undo(): Promise<unknown>
  copy_instructions(): Promise<unknown>
  copy_session(): Promise<unknown>
  copy_handoff(): Promise<unknown>
  chat_history(): Promise<PastChat[]>
  current_chat(): Promise<ChatNow | null>
  new_chat(): Promise<unknown>
  rename_chat(chat: number, name: string): Promise<PastChat[]>
  search_history(query: string): Promise<number[]>
  history_turn(turn: number): Promise<TurnDetail | null>
  resume_chat(chat: number): Promise<unknown>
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
  /** A text box; the dialog resolves to its contents. `line`: one line (Enter confirms), `value`: what it starts with. */
  input?: { placeholder: string; line?: boolean; value?: string }
  /** Checkboxes, all ticked; the dialog resolves to the ticked paths. */
  files?: PickedFile[]
  resolve: (value: string | string[] | true | null) => void
}

export type State = {
  ready: boolean
  ws: Workspace | null
  view: 'setup' | 'idle' | 'review' | 'output' | 'history'
  pending: { actions: Action[]; turn?: number } | null
  /** Changes with every new block, so lists and the run control start over. */
  block: number
  sel: number
  running: boolean
  /** Index of the action now running; null before a turn starts. */
  at: number | null
  history: Output[]
  /** The workspace's past chats, for the History view; null while loading. */
  chats: PastChat[] | null
  shown: Output | null
  watch: boolean
  mode: number
  back: number
  /** Flagged scripts: 0 ask about every finding, 1 about risky ones, 2 never. */
  flagged: number
  theme: Theme
  themePref: ThemePref
  /** Open the chat window again at startup, when it was open at the end. */
  chatRestore: boolean
  chatForward: boolean
  outlook: boolean
  sound: boolean
  /** Shotgun's version, shown next to the title. */
  version: string
  /** The AI's task list (@@TODO), kept per workspace. */
  todo: Todo
  /** Answers to the pending block's ASKs and the note on its PLAN, by action index. */
  answers: Record<number, Answer>
  /** Background processes the AI started (PS/PY background=true). */
  procs: Proc[]
  chat: Chat
  /** The chat now going on; null without a workspace. */
  chatNow: ChatNow | null
  status: { msg: string; kind: string }
  modal: ModalRequest | null
  /** The help dialog (the ? in the top bar). */
  help: boolean
  /** The settings dialog (the gear in the top bar). */
  settings: boolean
}
