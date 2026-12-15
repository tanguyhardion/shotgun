// A block waiting for approval, or running.
import { useEffect, useRef } from 'react'

import { GlassButton, GlassSlideToConfirm } from '@/components/liquid-glass'

import { Icon, type IconName } from '../icons'
import { TodoList, parseTodo } from '../Todo'
import { plural } from '../results'
import { cmd, useStore, type Action } from '../store'

const KIND_ICON: Record<string, IconName> = {
  READ: 'eye', LIST: 'map', GLOB: 'search', GREP: 'search', SKILL: 'book', WRITE: 'plus',
  EDIT: 'edit', ATTACH: 'pin', DELETE: 'trash', PS: 'term', PY: 'term', TODO: 'list',
}

function Stats({ stats = '' }: { stats?: string }) {
  const m = /^\+(\d+)(?: −(\d+))?$/.exec(stats)
  if (!m) return <span>{stats}</span>
  return <span><span className="a">+{m[1]}</span>{m[2] != null && <> <span className="d">−{m[2]}</span></>}</span>
}

export function Review() {
  const { pending, sel, running, at, block } = useStore()
  const list = useRef<HTMLOListElement>(null)
  useEffect(() => {
    list.current?.focus({ preventScroll: true })
  }, [block])
  // braces matter: scrollIntoView returns a Promise in newer Chromium, which React would call as a cleanup
  useEffect(() => {
    void list.current?.querySelector('.sel')?.scrollIntoView({ block: 'nearest' })
  }, [sel])
  if (!pending) return null
  const { actions, turn } = pending
  const count = (g: Action['group']) => actions.filter((a) => a.group === g).length
  const read = count('read'), change = count('change'), risky = count('risky')
  const fail = actions.filter((a) => a.fails).length
  const current = actions[sel]

  return (
    <section className="view">
      <header className="view-head">
        <div>
          <h1>{running ? `Running ${plural(actions.length, 'action')}…` : `${plural(actions.length, 'action')} to review`}</h1>
          {turn ? <p className="view-sub">Turn {turn}</p> : null}
        </div>
        <div className="summary">
          {read > 0 && <span className="pill read"><i />{read} read-only</span>}
          {change > 0 && <span className="pill change"><i />{plural(change, 'file change')}</span>}
          {risky > 0 && <span className="pill risky"><i />{risky} script/delete</span>}
          {fail > 0 && <span className="pill fail"><Icon name="alert" />{fail} will fail</span>}
        </div>
      </header>

      <div className="split">
        <ol className="actions" ref={list} tabIndex={0} aria-label="Actions">
          {actions.map((a, i) => {
            const state = at === null ? undefined : i < at ? 'ok' : i === at ? 'running' : 'queued'
            return (
              <li key={i} className={`act${i === sel ? ' sel' : ''}`} data-state={state} onClick={() => cmd.select(i)}>
                <span className="act-n">{state === 'ok' ? <Icon name="check" /> : state === 'running' ? <span className="spinner" /> : i + 1}</span>
                <span className={`kind ${a.group}`}>{a.kind}</span>
                <span className="act-target" title={a.label}>{a.target || '.'}</span>
                <span className="act-stats"><Stats stats={a.stats} /></span>
                {a.fails && <span className="act-warn"><Icon name="alert" />Will fail as written</span>}
              </li>
            )
          })}
        </ol>
        {current && <Preview a={current} key={`${block}:${sel}`} />}
      </div>

      <div className="actionbar">
        {running ? (
          <span className="running-note"><span className="spinner" />Running. Results go to your clipboard when it's done.</span>
        ) : risky > 0 ? (
          // scripts and deletes: a stray click must not run them
          <div className="run-slide">
            <GlassSlideToConfirm key={block} shimmer={false} onConfirm={cmd.run} successLabel="Running" fillClassName="bg-(--fill) text-white">Slide to run turn</GlassSlideToConfirm>
          </div>
        ) : (
          <GlassButton material="tinted" size="lg" className="bg-(--fill) text-white" icon={<Icon name="play" />} iconPosition="start" onClick={() => void cmd.run()}>
            Run turn
          </GlassButton>
        )}
        <GlassButton size="lg" disabled={running} icon={<Icon name="x" />} iconPosition="start" onClick={() => void cmd.reject()}>
          Reject…
        </GlassButton>
        <span className="actionbar-hint"><kbd>Ctrl</kbd> <kbd>Enter</kbd> runs. <kbd>↑</kbd> <kbd>↓</kbd> step through.</span>
      </div>
    </section>
  )
}

function Preview({ a }: { a: Action }) {
  const title = a.mode === 'todo' ? a.head.replace(/^TASK LIST:? ?/, '') || 'Task list' : a.mode === 'info' ? a.target || '.' : a.head.startsWith(a.kind + ' ') ? a.head.slice(a.kind.length + 1) : a.head
  return (
    <div className="preview">
      <div className="preview-head">
        <span className={`kind ${a.group}`}>{a.kind}</span>
        <span className="preview-title" title={a.label}>{title}</span>
        <span className="preview-stats"><Stats stats={a.stats} /></span>
      </div>
      <div className="preview-body">
        {a.mode === 'diff' ? <Diff text={a.body} />
          : a.mode === 'create' ? <Code text={a.body.replace(/\n$/, '')} cls="add" />
          : a.mode === 'code' ? <Code text={a.body} />
          : a.mode === 'fail' ? <Fail body={a.body} />
          : a.mode === 'todo' ? <TodoPreview body={a.body} />
          : <Info a={a} />}
      </div>
    </div>
  )
}

const TodoPreview = ({ body }: { body: string }) => (
  <>
    <div className="notice"><Icon name="list" /><div>The AI's task list. Shotgun keeps it, shows it in the sidebar and adds it to the results while items are open. Nothing in the workspace changes.</div></div>
    {body.trim() ? <TodoList items={parseTodo(body)} className="preview-todo" /> : <p className="todo-empty">An empty list: clears the task list.</p>}
  </>
)

const Fail = ({ body }: { body: string }) => (
  <div className="notice bad">
    <Icon name="alert" />
    <div>
      <b>This action will fail as written. </b>{body.replace(/^WILL FAIL:\s*/, '')}
      <div className="notice-more">You can still run the turn: the AI gets the error and can fix it.</div>
    </div>
  </div>
)

/** Read-only actions and one-liners. */
function Info({ a }: { a: Action }) {
  const note = {
    read: 'Read-only: nothing in the workspace changes.',
    change: a.kind === 'ATTACH' ? 'Explorer opens with the file selected, so you can upload it to the chat.'
                                : 'Changes files in the workspace. Undo last turn restores them.',
    risky: 'Moves the file to .shotgun\\trash. Undo last turn brings it back.',
  }[a.group]
  const kv = a.body.split('\n').map((l) => /^(\w+) = (.*)$/.exec(l)).filter((m) => m !== null)
  return (
    <>
      <div className="notice"><Icon name={KIND_ICON[a.kind] ?? 'eye'} /><div>{note}</div></div>
      {kv.length > 0 && (
        <dl className="kv">{kv.map((m) => [<dt key={m[1]}>{m[1]}</dt>, <dd key={m[1] + ' value'}>{m[2]}</dd>])}</dl>
      )}
    </>
  )
}

const Code = ({ text, cls = '' }: { text: string; cls?: string }) => (
  <div className="code single">
    {text.split('\n').map((l, i) => (
      <div key={i} className={`ln ${cls}`}><span className="g">{i + 1}</span><span className="t">{l || ' '}</span></div>
    ))}
  </div>
)

function Diff({ text }: { text: string }) {
  let o = 0, n = 0
  const rows = []
  for (const [i, l] of text.split('\n').entries()) {
    let cls = 'ctx', go: number | '' = '', gn: number | '' = '', sign = '', t = l
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(l)
    if (l.startsWith('---') || l.startsWith('+++')) cls = 'meta'
    else if (hunk) { cls = 'hunk'; o = +hunk[1]; n = +hunk[2] }
    else if (l.startsWith('+')) { cls = 'add'; sign = '+'; t = l.slice(1); gn = n++ }
    else if (l.startsWith('-')) { cls = 'del'; sign = '−'; t = l.slice(1); go = o++ }
    else if (l.startsWith(' ')) { t = l.slice(1); go = o++; gn = n++ }
    else cls = 'meta'
    if (cls === 'meta' && !t.trim()) continue
    rows.push(
      <div key={i} className={`ln ${cls}`}>
        <span className="g">{go}</span><span className="g">{gn}</span><span className="s">{sign}</span><span className="t">{t || ' '}</span>
      </div>,
    )
  }
  return <div className="code">{rows}</div>
}
