// The frame around the views: top bar, sidebar, status bar.
import { useLayoutEffect, useRef, useState } from 'react'

import { GlassButton, GlassTabs } from '@/components/liquid-glass'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import {
  GlassDropdownMenu, GlassDropdownMenuContent, GlassDropdownMenuItem, GlassDropdownMenuTrigger,
} from '@/components/liquid-glass/glass-dropdown-menu'

import { Icon, Mark, type IconName } from './icons'
import { parseResults, plural, when } from '@/state/results'
import { TodoList } from './Todo'
import { cmd, useStore } from '@/state/store'

const tip = (label: string, title: string) => <span className="seg-label" title={title}>{label}</span>
const MODES = [
  { value: '0', label: tip('Ask', 'Review every turn before it runs') },
  { value: '1', label: tip('Auto read-only', 'Turns that only read run on their own; anything else waits for you') },
  { value: '2', label: tip('Auto all', 'Every turn runs as soon as it arrives, scripts included') },
]
const MODES_SHORT = [
  { ...MODES[0], label: tip('Ask', MODES[0].label.props.title) },
  { value: '1', label: tip('Auto read', 'Turns that only read run on their own; anything else waits for you') },
  { value: '2', label: tip('Auto all', 'Every turn runs as soon as it arrives, scripts included') },
]
const BACK = [
  { value: '0', label: tip('Copy', 'Results go on the clipboard and Shotgun switches back to the chat; you paste them') },
  { value: '1', label: tip('Paste', "Shotgun also pastes them into the chat's message box; you press Enter") },
  { value: '2', label: tip('Send', 'Shotgun pastes and sends them, so the AI carries on by itself. With Auto all, the loop runs hands-free') },
]
const FLAGGED = [
  { value: '0', label: tip('All', 'Ask all: every finding of the script check waits for you, even opening a document') },
  { value: '1', label: tip('Risky', 'Ask risky: opening documents and deleting inside the workspace run; anything else the check flags waits for you') },
  { value: '2', label: tip('Never', 'Never ask: scripts run whatever the check finds, except ones that write, edit or delete outside the workspace (reading outside it is fine) or send mail through Outlook. The review still lists it, and Undo last turn restores the workspace') },
]
const BACK_HINT = [
  'Results go on the clipboard. You paste them.',
  'Shotgun pastes the results. You press Enter.',
  'Shotgun pastes and sends the results.',
]
const risky = 'bg-rose-100 dark:bg-rose-950'
const host = (url: string) => { try { return new URL(url).host } catch { return url } }

const FOOT_NAMES = [['Ask', 'Auto read', 'Auto all'], ['Copy', 'Paste', 'Send'], ['All', 'Risky', 'Never']]
const MODE_NAME = ['Ask', 'Auto read-only', 'Auto all']

export function TopBar() {
  const s = useStore()
  const state = !s.ws ? 'No workspace'
    : s.running ? 'Running'
    : s.pending ? 'Needs review'
    : s.chat.open ? 'Waiting for the chat'
    : s.watch ? 'Watching clipboard' : 'Clipboard watch off'
  return (
    <header className="topbar">
      <div className="brand"><Mark /><span>Shotgun</span>{s.version && <span className="brand-version" title="Version">{s.version}</span>}</div>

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

      <div className="topbar-end">
        {s.ws && (
          <span className={`state-pill${s.mode === 2 ? ' risky' : ''}`} role="status"
            title="What Shotgun is doing, and the Approval setting (change it at the bottom of the sidebar)">
            <span className={`status-dot ${s.running ? 'busy' : s.pending ? 'ready' : 'ok'}`} />
            {state}<span className="pill-sep">·</span>{MODE_NAME[s.mode]}
          </span>
        )}
        <button type="button" className="help-btn" aria-label="Help" title="How Shotgun works" onClick={() => cmd.setHelp(true)}>
          <Icon name="help" />
        </button>
        <button type="button" className="help-btn" aria-label="Settings" title="Settings" onClick={() => cmd.setSettings(true)}>
          <Icon name="gear" />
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
  const [tab, setTab] = useState<'session' | 'live'>('session')
  // The settings at the bottom fold away. Folded for good when the user folded them (remembered by the
  // page); otherwise open, unless the window is too short to show everything above them (Tools included),
  // and then they fold by themselves. Opening them by hand holds until the page reloads.
  const asideRef = useRef<HTMLElement>(null)
  const [tight, setTight] = useState(false)
  const [manual, setManual] = useState<boolean | null>(null)
  const footOpen = localStorage.getItem('shotgun.footOpen') === '0' ? false : (manual ?? !tight)
  const toggleFoot = () => {
    if (footOpen) localStorage.setItem('shotgun.footOpen', '0')
    else localStorage.removeItem('shotgun.footOpen')
    setManual(!footOpen)
  }
  // tight: what the Session tab lists is taller than the room left with the settings open. Both sides
  // leave the fold's own animation out, so the answer doesn't flip while it plays.
  useLayoutEffect(() => {
    const aside = asideRef.current
    if (!aside || tab !== 'session') return
    const body = aside.querySelector<HTMLElement>('.side-body')
    const foot = aside.querySelector<HTMLElement>('.side-foot')
    const footBody = aside.querySelector<HTMLElement>('.foot-body')
    const inner = aside.querySelector<HTMLElement>('.foot-body > div')
    const tabs = aside.querySelector<HTMLElement>('.side-tabs')
    const first = body?.firstElementChild, last = body?.lastElementChild
    if (!(body && foot && footBody && inner && tabs && first && last)) return
    const measure = () => {
      const needed = last.getBoundingClientRect().bottom - first.getBoundingClientRect().top + 8
      const room = aside.clientHeight - tabs.offsetHeight - (foot.offsetHeight - footBody.offsetHeight) - inner.scrollHeight
      setTight(needed > room)
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(aside)
    for (const el of Array.from(body.children)) watch.observe(el)
    return () => watch.disconnect()
  }, [tab, s.ws, s.chatNow, s.chat.open])
  const off = !s.ws
  const openTodo = s.todo.items.filter((i) => i.state !== 'done').length
  const running = s.procs.filter((p) => p.running).length
  const live = openTodo + running
  return (
    <aside className="sidebar" ref={asideRef}>
      <div className="side-tabs">
        <GlassTabs
          key={s.theme}
          aria-label="Sidebar"
          value={tab}
          onValueChange={(v) => setTab(v as 'session' | 'live')}
          options={[
            { value: 'session', label: <span className="seg-label">Session</span> },
            { value: 'live', label: <span className="seg-label">Live{live > 0 && <span className="side-badge">{live}</span>}</span> },
          ]}
        />
      </div>

      <div className="side-body">
        {tab === 'session' ? (
          <>
            <section className="side-section">
              <GlassButton material="tinted" size="lg" disabled={off} onClick={() => void cmd.newChat()}
                className="w-full bg-(--fill) text-white disabled:bg-(--muted)! disabled:text-(--ink-3)! disabled:opacity-100!"
                title={s.chat.url
                  ? 'Opens your AI chat on its start page in a Shotgun window, and the next turns count as a new chat. Write your task there: Shotgun adds the session to your first message'
                  : 'Starts a new chat: with your chat\'s address it opens in a Shotgun window; otherwise the session is copied, to paste into a new chat with your agent'}
                icon={<Icon name="plus" />} iconPosition="start">
                New chat
              </GlassButton>
              <div className="reveal" data-open={s.chat.open} inert={!s.chat.open}>
                <div>
                  <div>
                    <GlassButton size="md" className="w-full" disabled={off} onClick={() => void cmd.openChat()}
                      title="Bring the chat window forward" icon={<Icon name="open" />} iconPosition="start">
                      Show chat
                    </GlassButton>
                  </div>
                </div>
              </div>
            </section>

            <section className="side-section">
              <h2 className="side-title">This chat</h2>
              {s.chatNow ? (
                <div className="chat-now">
                  <p className="chat-now-name" title={s.chatNow.title}>{s.chatNow.title}</p>
                  <p className="side-hint !mt-0">
                    {s.chatNow.turns
                      ? `${plural(s.chatNow.turns, 'turn')} so far, started ${when(s.chatNow.started)}`
                      : s.chat.open ? 'No turns yet: write your task in the chat window.' : 'No turns yet: paste the session into a new chat with your agent.'}
                  </p>
                </div>
              ) : <p className="side-hint !mt-0">Choose a workspace to start a chat.</p>}
              <nav className="side-nav">
                <button disabled={off || !s.chatNow?.turns} onClick={cmd.handoff} title="When this chat's context is full: a session message for a new chat that carries on the task (goal, task list, files changed, the turns so far)">
                  <Icon name="next" />Continue in new chat
                </button>
                <button disabled={off} onClick={() => void cmd.showHistory()} aria-current={s.view === 'history' || undefined}
                  title="Past chats in this workspace: what each turn did, and picking one up again">
                  <Icon name="book" />Chat history
                </button>
              </nav>
            </section>

            <section className="side-section">
              <h2 className="side-title">Tools</h2>
              <nav className="side-nav !mt-0">
                <button disabled={off} onClick={() => void cmd.undo()}><Icon name="undo" />Undo last turn</button>
                <button disabled={off} onClick={() => void cmd.share()}><Icon name="files" />Share files…</button>
                <button disabled={off} onClick={cmd.prompt}
                  title="For a chat in your own browser: paste it into a new chat with your agent, then add your task. Not needed in the chat window">
                  <Icon name="copy" />Copy session
                </button>
                <button disabled={off} onClick={cmd.map}><Icon name="map" />Copy workspace map</button>
                <button onClick={cmd.instructions}
                  title="Paste them into your AI agent's instructions once, and again when the AI says they're out of date">
                  <Icon name="chat" />Copy agent instructions
                </button>
              </nav>
            </section>
          </>
        ) : (
          <>
            {live === 0 && s.todo.items.length === 0 && s.procs.length === 0 && s.history.length === 0 && (
              <p className="side-hint side-empty">The AI's task list, background processes and the turns so far show up here.</p>
            )}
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
                <h2 className="side-title">Background<span className="side-count">{running} running</span></h2>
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
            {s.history.length > 0 && (
              <section className="side-section grow">
                <h2 className="side-title">Activity</h2>
        <ol className="history">
          {s.history.flatMap((o, i) => {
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
            const n = s.history.length - i
            const item = (
              <li key={n}>
                <button className={o === s.shown && s.view === 'output' ? 'active' : ''} onClick={() => cmd.showOutput(o)}>
                  <Icon name={icon} className={tone} />
                  <span className="h-title">{o.title}</span>
                  <span className="h-time">{o.time}</span>
                  <span className="h-sub">{sub}</span>
                </button>
              </li>
            )
            // a new chat started between this one and the one above it
            return i > 0 && o.chat !== s.history[i - 1].chat
              ? [<li key={`chat-${n}`} className="chat-div" aria-hidden>earlier chat</li>, item]
              : [item]
          })}
        </ol>
              </section>
            )}
          </>
        )}
      </div>

      <div className="side-foot">
        <button type="button" className="settings-fold foot-fold" aria-expanded={footOpen} onClick={toggleFoot}
          title={footOpen ? 'Hide these settings' : 'Show Approval, Results, Flagged scripts and Watch clipboard'}>
          <Icon name="chev" className={footOpen ? '' : 'turned'} />Quick settings
          <span className="foot-summary" data-open={!footOpen}><span>{[FOOT_NAMES[0][s.mode], FOOT_NAMES[1][s.back], FOOT_NAMES[2][s.flagged], s.watch ? '' : 'watch off'].filter(Boolean).join(' · ')}</span></span>
        </button>
        <div className="foot-body" data-open={footOpen} inert={!footOpen}><div>
        <div className="setting-group">
          <span className="setting-label">Approval</span>
          <GlassTabs key={s.theme} aria-label="Approval mode" value={String(s.mode)} onValueChange={(v) => cmd.setMode(Number(v))}
            options={MODES_SHORT} highlightClassName={s.mode === 2 ? risky : undefined} />
        </div>
        <div className="setting-group">
          <span className="setting-label">Results</span>
          <GlassTabs key={s.theme} aria-label="What Shotgun does with results" value={String(s.back)} onValueChange={(v) => cmd.setBack(Number(v))}
            options={BACK} highlightClassName={s.back === 2 ? risky : undefined} />
        </div>
        <div className="setting-group">
          <span className="setting-label">Flagged scripts</span>
          <GlassTabs key={s.theme} aria-label="Which findings of the script check wait for you" value={String(s.flagged)} onValueChange={(v) => cmd.setFlagged(Number(v))}
            options={FLAGGED} highlightClassName={s.flagged === 2 ? risky : undefined} />
        </div>
        <div className="setting-row watch" title="Pick up @@ACTIONS blocks from the clipboard">
          {/* the switch draws on a canvas, so it takes a literal color, not var(--fill) */}
          <Switch key={s.theme} size="sm" label="Watch clipboard" labelSide="left" checked={s.watch} onChange={cmd.setWatch}
            color={s.theme === 'dark' ? '#5566c4' : '#232c5c'} />
        </div></div></div>
      </div>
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
