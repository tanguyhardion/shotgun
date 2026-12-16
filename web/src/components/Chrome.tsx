// The frame around the views: top bar, sidebar, status bar.
import { GlassButton, GlassTabs } from '@/components/liquid-glass'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import {
  GlassDropdownMenu, GlassDropdownMenuContent, GlassDropdownMenuItem, GlassDropdownMenuTrigger,
} from '@/components/liquid-glass/glass-dropdown-menu'

import { Icon, Mark, type IconName } from './icons'
import { parseResults, plural } from '@/state/results'
import { TodoList } from './Todo'
import { cmd, useStore } from '@/state/store'

const tip = (label: string, title: string) => <span className="seg-label" title={title}>{label}</span>
const MODES = [
  { value: '0', label: tip('Ask', 'Review every turn before it runs') },
  { value: '1', label: tip('Auto read-only', 'Turns that only read run on their own; anything else waits for you') },
  { value: '2', label: tip('Auto all', 'Every turn runs as soon as it arrives, scripts included') },
]
const BACK = [
  { value: '0', label: tip('Copy', 'Results go on the clipboard and Shotgun switches back to the chat; you paste them') },
  { value: '1', label: tip('Paste', "Shotgun also pastes them into the chat's message box; you press Enter") },
  { value: '2', label: tip('Send', 'Shotgun pastes and sends them, so the AI carries on by itself. With Auto all, the loop runs hands-free') },
]
const BACK_HINT = [
  'Results go on the clipboard. You paste them.',
  'Shotgun pastes the results. You press Enter.',
  'Shotgun pastes and sends the results.',
]
const risky = 'bg-rose-100 dark:bg-rose-950'
const host = (url: string) => { try { return new URL(url).host } catch { return url } }

export function TopBar() {
  const s = useStore()
  return (
    <header className="topbar">
      <div className="brand"><Mark /><span>Shotgun</span></div>

      {s.ws ? (
        <GlassDropdownMenu>
          <GlassDropdownMenuTrigger className="ws-trigger" title={`Workspace: ${s.ws.path}\nThe AI can only touch files inside it.`}>
            <Icon name="folder" />
            <span className="truncate">{s.ws.name}</span>
            <Icon name="chev" />
          </GlassDropdownMenuTrigger>
          <GlassDropdownMenuContent align="start">
            <GlassDropdownMenuItem onSelect={() => void cmd.chooseWs()}><Icon name="folder" />Change folder…</GlassDropdownMenuItem>
            <GlassDropdownMenuItem onSelect={cmd.openWs}><Icon name="open" />Open in Explorer</GlassDropdownMenuItem>
          </GlassDropdownMenuContent>
        </GlassDropdownMenu>
      ) : <span />}

      {/* keyed by theme: the glass lens reads the selected label's color when it mounts or settles,
          and would paint a theme change's first slide in the old theme's color */}
      <GlassTabs
        key={s.theme}
        aria-label="Approval mode"
        className="approval"
        value={String(s.mode)}
        onValueChange={(v) => cmd.setMode(Number(v))}
        options={MODES}
        highlightClassName={s.mode === 2 ? risky : undefined}
      />

      <div className="topbar-end">
        <span className="watch" title="Pick up @@ACTIONS blocks from the clipboard">
          {/* the switch draws on a canvas, so it takes a literal color, not var(--fill) */}
          <Switch key={s.theme} size="sm" label="Watch clipboard" labelSide="left" checked={s.watch} onChange={cmd.setWatch}
            color={s.theme === 'dark' ? '#5566c4' : '#232c5c'} />
        </span>
        <button type="button" className="help-btn" aria-label="Help" title="How Shotgun works" onClick={() => cmd.setHelp(true)}>
          <Icon name="help" />
        </button>
        <GlassButton className="w-10 !px-0" aria-label="Switch light or dark" title="Switch light / dark" onClick={() => void cmd.toggleTheme()}>
          <Icon name={s.theme === 'dark' ? 'sun' : 'moon'} />
        </GlassButton>
      </div>
    </header>
  )
}

const KIND_ICON: Record<string, IconName> = { reject: 'x', undo: 'undo', error: 'alert' }

export function Sidebar() {
  const s = useStore()
  const off = !s.ws
  return (
    <aside className="sidebar">
      <section className="side-section">
        {/* the main button, unless the chat window is open: that adds the session by itself */}
        {s.chat.open ? (
          <GlassButton size="lg" className="w-full" disabled={off} onClick={cmd.prompt}
            icon={<Icon name="copy" />} iconPosition="start">
            Copy session
          </GlassButton>
        ) : (
          <GlassButton material="tinted" size="lg" className="w-full bg-(--fill) text-white disabled:bg-(--muted)! disabled:text-(--ink-3)! disabled:opacity-100!" disabled={off} onClick={cmd.prompt}
            icon={<Icon name="copy" />} iconPosition="start">
            Copy session
          </GlassButton>
        )}
        <p className="side-hint">
          {s.chat.open
            ? 'Not needed in the chat window: just write your task in a new chat there.'
            : 'Paste it into a new chat with your agent, then add your task.'}
        </p>
        <nav className="side-nav">
          <button disabled={off} onClick={cmd.handoff} title="When this chat's context is full: a session message for a new chat that carries on the task (goal, task list, files changed, the turns so far)">
            <Icon name="next" />Continue in new chat
          </button>
          <button disabled={off} onClick={() => void cmd.showHistory()} aria-current={s.view === 'history' || undefined}
            title="Past chats in this workspace: what each turn did, and picking one up again">
            <Icon name="book" />Chat history
          </button>
          <button onClick={cmd.instructions}
            title="Paste them into your AI agent's instructions once, and again when the AI says they're out of date">
            <Icon name="chat" />Copy agent instructions
          </button>
          <button disabled={off} onClick={() => void cmd.share()}><Icon name="files" />Share files…</button>
          <button disabled={off} onClick={cmd.map}><Icon name="map" />Copy workspace map</button>
          <button disabled={off} onClick={() => void cmd.undo()}><Icon name="undo" />Undo last turn</button>
        </nav>
      </section>

      <section className="side-section">
        <h2 className="side-title">Chat window</h2>
        <nav className="side-nav !mt-0">
          <button onClick={() => void cmd.openChat()}
            title={s.chat.url ? s.chat.url : 'Open your AI chat in a Shotgun window: nothing to copy, neither the session nor the blocks'}>
            <Icon name="open" />{s.chat.open ? 'Show chat' : 'Open chat'}
          </button>
        </nav>
        <p className="side-hint">
          {s.chat.url ? <>{host(s.chat.url)} · <button type="button" className="side-link" onClick={() => void cmd.openChat(true)}>Change</button></>
                      : 'Your AI chat in a Shotgun window: nothing to copy. The easiest way to use Shotgun.'}
        </p>
      </section>

      <section className="side-section">
        <h2 className="side-title">Results</h2>
        <GlassTabs
          key={s.theme}
          aria-label="What Shotgun does with results"
          value={String(s.back)}
          onValueChange={(v) => cmd.setBack(Number(v))}
          options={BACK}
          highlightClassName={s.back === 2 ? risky : undefined}
        />
        <p className="side-hint">{BACK_HINT[s.back]}</p>
      </section>

      {s.todo.items.length > 0 && (
        <section className="side-section todo-section">
          <h2 className="side-title">
            Task list<span className="side-count">{s.todo.items.filter((i) => i.state === 'done').length}/{s.todo.items.length}</span>
          </h2>
          {s.todo.goal && <p className="todo-goal" title={s.todo.goal}>{s.todo.goal}</p>}
          <TodoList items={s.todo.items} className="side-todo" />
        </section>
      )}

      {s.procs.length > 0 && (
        <section className="side-section">
          <h2 className="side-title">
            Background<span className="side-count">{s.procs.filter((p) => p.running).length} running</span>
          </h2>
          <ul className="procs">
            {s.procs.map((p) => (
              <li key={p.id} data-running={p.running} title={p.label}>
                <span className={`proc-dot${p.running ? ' on' : ''}`} />
                <span className="proc-id">{p.id}</span>
                {p.running ? (
                  <button className="proc-stop" aria-label={`Stop ${p.id}`} title={`Stop ${p.id} (and its child processes)`}
                    onClick={() => cmd.stopProcess(p.id)}>
                    <Icon name="stop" />Stop
                  </button>
                ) : <span />}
                <span className="proc-status">{p.status}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="side-section grow">
        <h2 className="side-title">Activity</h2>
        {s.history.length === 0 ? (
          <p className="side-hint">Turns and notes for the AI will show up here.</p>
        ) : (
          <ol className="history">
            {s.history.map((o, i) => {
              let icon = KIND_ICON[o.kind] ?? 'copy', tone = 'muted', sub = 'Copied'
              if (o.kind === 'turn') {
                const { blocks } = parseResults(o.text)
                const fail = blocks.find((b) => b.status === 'FAILED')
                icon = o.ok ? 'check' : 'x'
                tone = o.ok ? 'ok' : 'bad'
                sub = fail ? `Failed at ${fail.n}: ${fail.label}` : plural(blocks.length, 'action') + ' ran'
              } else if (o.kind === 'error') {
                tone = 'bad'
                sub = 'Error message for the AI'
              } else if (o.kind === 'reject') sub = 'Note for the AI'
              else if (o.kind === 'undo') sub = 'Files restored'
              return (
                <li key={s.history.length - i}>
                  <button className={o === s.shown && s.view === 'output' ? 'active' : ''} onClick={() => cmd.showOutput(o)}>
                    <Icon name={icon} className={tone} />
                    <span className="h-title">{o.title}</span>
                    <span className="h-time">{o.time}</span>
                    <span className="h-sub">{sub}</span>
                  </button>
                </li>
              )
            })}
          </ol>
        )}
      </section>
    </aside>
  )
}

export function StatusBar() {
  const { status } = useStore()
  return (
    <footer className="statusbar">
      <span className={`status-dot ${status.kind}`} />
      <span className="status-msg" role="status">{status.msg}</span>
      {status.kind === 'busy' && <div className="status-progress"><span /></div>}
      <span className="status-credit">Made by Tanguy Hardion</span>
    </footer>
  )
}
