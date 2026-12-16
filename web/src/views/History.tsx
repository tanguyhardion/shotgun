// The workspace's past chats: their turns, blocks and results, and picking one up in a new chat.
import { useState } from 'react'

import { GlassButton } from '@/components/liquid-glass'

import { Icon } from '@/components/icons'
import { parseResults, plural } from '@/state/results'
import { cmd, useStore } from '@/state/store'
import type { PastChat, PastTurn, TurnDetail } from '@/state/types'
import { Block } from './Results'

export function History() {
  const { chats } = useStore()
  return (
    <section className="view">
      <header className="view-head">
        <div>
          <h1>Chat history</h1>
          <p className="view-sub">This workspace's past chats. Resume one to carry on its task in a new chat.</p>
        </div>
        <div className="head-actions">
          <GlassButton className="w-10 !px-0" aria-label="Close history" title="Close history" onClick={cmd.closeOutput}>
            <Icon name="x" />
          </GlassButton>
        </div>
      </header>
      <div className="output">
        {chats === null ? <p className="res-foot">Loading…</p>
          : chats.length === 0 ? <p className="res-foot">No turns have run in this workspace yet.</p>
          : chats.map((c) => <ChatEntry key={c.id} chat={c} />)}
      </div>
    </section>
  )
}

const failedIn = (t: PastTurn) => t.actions.some(([, status]) => status === 'FAILED')

function ChatEntry({ chat: c }: { chat: PastChat }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="res chat" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <span className="st"><Icon name="chat" /></span>
        <span className="lbl" title={c.title}>{c.title}</span>
        <span className="meta">{c.current ? 'this chat · ' : ''}{c.ended} · {plural(c.turns.length, 'turn')}</span>
        <Icon name="chev" className="chev" />
      </summary>
      {open && (
        <div className="chat-body">
          <div className="chat-bar">
            <span>
              {c.changed.length
                ? <>{plural(c.changed.length, 'file')} changed: {c.changed.slice(0, 8).join(', ')}{c.changed.length > 8 ? '…' : ''}</>
                : 'No files changed.'}
            </span>
            <GlassButton icon={<Icon name="next" />} iconPosition="start" onClick={() => cmd.resume(c.id)}
              title="Copies a session message for a new chat that carries on this one: its task list, files changed and turns">
              Resume in new chat
            </GlassButton>
          </div>
          {c.turns.map((t) => <TurnEntry key={t.turn} t={t} />)}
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
        <span className="meta">{t.time}</span>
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
