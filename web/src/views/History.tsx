// The workspace's past chats: their turns, blocks and results, and picking one up in a new chat.
import { useEffect, useState } from 'react'

import { GlassButton } from '@/components/liquid-glass'

import { Icon } from '@/components/icons'
import { daysAgo, parseResults, plural, when } from '@/state/results'
import { cmd, useStore } from '@/state/store'
import type { PastChat, PastTurn, TurnDetail } from '@/state/types'
import { Block } from './Results'

const GROUPS = ['Today', 'Yesterday', 'Last 7 days', 'Earlier']
function groupOf(c: PastChat, now = new Date()): string {
  const d = daysAgo(c.ended || c.started, now)
  return c.current || d === null || d <= 0 ? GROUPS[0] : d === 1 ? GROUPS[1] : d <= 7 ? GROUPS[2] : GROUPS[3]
}

/** What a search finds: the chat (everything in it when its name, its dates or the chat itself match),
 * or only the turns whose actions, files or saved text match. */
function filterChats(chats: PastChat[], q: string, inText: Set<number>): { chat: PastChat; turns: PastTurn[] }[] {
  const needle = q.trim().toLowerCase()
  if (!needle) return chats.map((chat) => ({ chat, turns: chat.turns }))
  const has = (...texts: string[]) => texts.some((t) => t.toLowerCase().includes(needle))
  return chats.flatMap((chat) => {
    if (has(chat.title, chat.started, chat.ended)) return [{ chat, turns: chat.turns }]
    const turns = chat.turns.filter((t) =>
      inText.has(t.turn) || has(t.time, t.summary, ...t.actions.map(([label]) => label), ...t.changed))
    return turns.length ? [{ chat, turns }] : []
  })
}

export function History() {
  const { chats } = useStore()
  const [query, setQuery] = useState('')
  const [inText, setInText] = useState<Set<number>>(new Set())
  // what the saved blocks and results hold: asked of Python, a moment after typing stops
  useEffect(() => {
    const q = query.trim()
    if (q.length < 2) { setInText(new Set()); return }
    let stale = false
    const t = setTimeout(() => void cmd.searchHistory(q).then((turns) => { if (!stale) setInText(new Set(turns)) }), 250)
    return () => { stale = true; clearTimeout(t) }
  }, [query])
  const shown = chats ? filterChats(chats, query, inText) : []
  const searching = query.trim().length > 0
  return (
    <section className="view">
      <header className="view-head">
        <div>
          <h1>Chat history</h1>
          <p className="view-sub">This workspace's past chats, by name and date. Resume one to carry on its task in a new chat.</p>
        </div>
        <div className="head-actions">
          <GlassButton className="w-10 !px-0" aria-label="Close history" title="Close history" onClick={cmd.closeOutput}>
            <Icon name="x" />
          </GlassButton>
        </div>
      </header>
      <div className="hist-tools">
        <label className="hist-search">
          <Icon name="search" />
          <input type="search" value={query} spellCheck={false} aria-label="Search the chats"
            placeholder="Search names, dates (2026-12), files, actions and what was said"
            onChange={(e) => setQuery(e.target.value)} />
        </label>
      </div>
      <div className="output">
        {chats === null ? <p className="res-foot">Loading…</p>
          : chats.length === 0 ? <p className="res-foot">No turns have run in this workspace yet.</p>
          : shown.length === 0 ? <p className="res-foot">No chat matches “{query.trim()}”.</p>
          : GROUPS.flatMap((g) => {
            const here = shown.filter(({ chat }) => groupOf(chat) === g)
            return here.length ? [
              <h2 key={g} className="hist-group">{g}</h2>,
              ...here.map(({ chat, turns }) => <ChatEntry key={chat.id} chat={chat} turns={turns} searching={searching} />),
            ] : []
          })}
      </div>
    </section>
  )
}

const failedIn = (t: PastTurn) => t.actions.some(([, status]) => status === 'FAILED')

const NAMED_BY = { user: 'named by you', ai: 'named by the AI', message: 'named from your first message', '': 'named after its task list or first action' }

function ChatEntry({ chat: c, turns, searching }: { chat: PastChat; turns: PastTurn[]; searching: boolean }) {
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  useEffect(() => { if (searching) setOpen(true) }, [searching])
  const save = () => {
    if (editing !== null && editing.trim() !== (c.named === 'user' ? c.title : '')) void cmd.rename(c.id, editing)
    setEditing(null)
  }
  return (
    <details className="res chat" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span className="st"><Icon name="chat" /></span>
        <span className="lbl" title={`${c.title} (${NAMED_BY[c.named]})`}>{c.title}</span>
        <span className="meta" title={c.started ? `${c.started} to ${c.ended}` : undefined}>
          {c.current ? 'this chat · ' : ''}{c.started ? when(c.started) + ' · ' : ''}{plural(c.turns.length, 'turn')}
        </span>
        <Icon name="chev" className="chev" />
      </summary>
      {open && (
        <div className="chat-body">
          {editing !== null ? (
            <div className="chat-rename">
              <input autoFocus value={editing} maxLength={60} spellCheck={false} aria-label="Chat name"
                placeholder="Name this chat (empty: back to the automatic name)"
                onChange={(e) => setEditing(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') save(); else if (e.key === 'Escape') setEditing(null) }} />
              <GlassButton onClick={save}>Save</GlassButton>
            </div>
          ) : null}
          <div className="chat-bar">
            <span>
              {c.changed.length
                ? <>{plural(c.changed.length, 'file')} changed: {c.changed.slice(0, 8).join(', ')}{c.changed.length > 8 ? '…' : ''}</>
                : c.turns.length ? 'No files changed.' : 'No turns yet.'}
            </span>
            <span className="flex gap-2 flex-none">
              {c.turns.length > 0 && (
                <GlassButton icon={<Icon name="edit" />} iconPosition="start" onClick={() => setEditing(c.named === 'user' ? c.title : '')}
                  title="Rename this chat">
                  Rename
                </GlassButton>
              )}
              {c.turns.length > 0 && (
                <GlassButton icon={<Icon name="next" />} iconPosition="start" onClick={() => cmd.resume(c.id)}
                  title="Copies a session message for a new chat that carries on this one: its task list, files changed and turns">
                  Resume in new chat
                </GlassButton>
              )}
            </span>
          </div>
          {searching && turns.length < c.turns.length && (
            <p className="res-foot !mt-0 mb-2">Showing the {plural(turns.length, 'turn')} that match.</p>
          )}
          {turns.map((t) => <TurnEntry key={t.turn} t={t} />)}
        </div>
      )}
    </details>
  )
}

function TurnEntry({ t }: { t: PastTurn }) {
  // undefined: not read yet; null: not kept (a turn from before the history kept them)
  const [detail, setDetail] = useState<TurnDetail | null | undefined>(undefined)
  const failed = failedIn(t)
  return (
    <details className={`res ${failed ? 'failed' : 'ok'}`}
      onToggle={(e) => {
        if (e.currentTarget.open && detail === undefined) void cmd.historyTurn(t.turn).then(setDetail)
      }}>
      <summary>
        <span className="st"><Icon name={failed ? 'x' : 'check'} /></span>
        <span className="lbl" title={t.actions.map(([label]) => label).join('\n')}>
          {`Turn ${t.turn}  ${t.actions.map(([label]) => label).join('; ')}`}
        </span>
        <span className="meta" title={t.time}>{when(t.time)}</span>
        <Icon name="chev" className="chev" />
      </summary>
      {detail !== undefined && (
        <div className="chat-body">
          {detail ? (
            <>
              {detail.block && (
                <details className="res">
                  <summary>
                    <span className="st"><Icon name="clip" /></span>
                    <span className="lbl">The AI's block</span>
                    <span className="meta">{plural(detail.block.split('\n').length, 'line')}</span>
                    <Icon name="chev" className="chev" />
                  </summary>
                  <pre>{detail.block}</pre>
                </details>
              )}
              {parseResults(detail.results).blocks.map((b) => <Block key={b.n} b={b} open={false} />)}
            </>
          ) : (
            <p className="res-foot">Only the summary was kept for this turn: {t.summary}</p>
          )}
        </div>
      )}
    </details>
  )
}
