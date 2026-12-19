// A block waiting for approval, or running.
import { useEffect, useRef, useState } from 'react'

import { GlassButton, GlassSlideToConfirm } from '@/components/liquid-glass'
import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'

import { Icon, type IconName } from '@/components/icons'
import { TodoList, parseTodo } from '@/components/Todo'
import { plural } from '@/state/results'
import { answerText, cmd, unanswered, useStore, type Action } from '@/state/store'

const KIND_ICON: Record<string, IconName> = {
  READ: 'eye', LIST: 'map', GLOB: 'search', GREP: 'search', SKILL: 'book', WRITE: 'plus',
  EDIT: 'edit', ATTACH: 'pin', DELETE: 'trash', PS: 'term', PY: 'term', TODO: 'list',
  ASK: 'help', PLAN: 'map', OUTPUT: 'term', STOP: 'stop', MOVE: 'next', COPY: 'copy', MKDIR: 'folder',
  DIFF: 'edit', MAIL: 'eye', CALENDAR: 'list', DRAFT: 'edit',
}

function Stats({ stats = '' }: { stats?: string }) {
  const m = /^\+(\d+)(?: −(\d+))?$/.exec(stats)
  if (!m) return <span>{stats}</span>
  return <span><span className="a">+{m[1]}</span>{m[2] != null && <> <span className="d">−{m[2]}</span></>}</span>
}

export function Review() {
  const s = useStore()
  const { pending, sel, running, at, block, answers } = s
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
  const flagged = actions.filter((a) => a.flags?.length).length
  const current = actions[sel]
  const plan = actions.some((a) => a.kind === 'PLAN')
  const asks = actions.filter((a) => a.kind === 'ASK').length
  const open = unanswered(s).length
  // a block of nothing but questions (and reads) is answered, not run
  const verb = plan ? 'Approve plan' : asks && !change && !risky ? (asks === 1 ? 'Send answer' : 'Send answers') : 'Run turn'
  const title = running ? `Running ${plural(actions.length, 'action')}…`
    : plan ? 'The AI proposes a plan'
    : asks && !change && !risky ? (asks === 1 ? 'The AI asks you' : `The AI asks you ${asks} things`)
    : `${plural(actions.length, 'action')} to review`

  return (
    <section className="view">
      <header className="view-head">
        <div>
          <h1>{title}</h1>
          {turn ? <p className="view-sub">Turn {turn}</p> : null}
        </div>
        <div className="summary">
          {read > 0 && <span className="pill read"><i />{read} read-only</span>}
          {change > 0 && <span className="pill change"><i />{plural(change, 'file change')}</span>}
          {risky > 0 && <span className="pill risky"><i />{risky} script/delete</span>}
          {flagged > 0 && <span className="pill fail"><Icon name="alert" />{flagged} to check</span>}
          {fail > 0 && <span className="pill fail"><Icon name="alert" />{fail} will fail</span>}
          {open > 0 && !running && <span className="pill answer"><Icon name="help" />{open} to answer</span>}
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
                <span className="act-stats">
                  {a.kind === 'ASK' ? (answers[i]?.skipped ? <span className="s">skipped</span>
                    : answerText(a, answers[i]) ? <span className="a">answered</span> : <span className="q">to answer</span>)
                    : <Stats stats={a.stats} />}
                </span>
                {a.fails && <span className="act-warn"><Icon name="alert" />Will fail as written</span>}
                {!!a.flags?.length && <span className="act-warn"><Icon name="alert" />Check before running</span>}
              </li>
            )
          })}
        </ol>
        {current && <Preview a={current} i={sel} key={`${block}:${sel}`} />}
      </div>

      <div className="actionbar">
        {running ? (
          <span className="running-note"><span className="spinner" />Running. Results go to your clipboard when it's done.</span>
        ) : open > 0 ? (
          <GlassButton size="lg" disabled icon={<Icon name="help" />} iconPosition="start">
            {open === 1 ? 'Answer or skip the question to go on' : `Answer or skip ${open} questions to go on`}
          </GlassButton>
        ) : risky > 0 ? (
          // scripts and deletes: a stray click must not run them
          <div className="run-slide">
            <GlassSlideToConfirm key={block} shimmer={false} onConfirm={cmd.run} successLabel="Running" fillClassName="bg-(--fill) text-white">Slide to run turn</GlassSlideToConfirm>
          </div>
        ) : (
          <GlassButton material="tinted" size="lg" className="bg-(--fill) text-white" icon={<Icon name="play" />} iconPosition="start" onClick={() => void cmd.run()}>
            {verb}
          </GlassButton>
        )}
        <GlassButton size="lg" disabled={running} icon={<Icon name="x" />} iconPosition="start" onClick={() => void cmd.reject()}>
          {plan ? 'Send back…' : 'Reject…'}
        </GlassButton>
        <span className="actionbar-hint">
          <kbd>Ctrl</kbd> <kbd>Enter</kbd> {plan ? 'approves' : asks ? 'sends' : 'runs'}.{' '}
          {current?.kind === 'ASK' && current.options?.length ? <><kbd>1</kbd>–<kbd>{Math.min(current.options.length, 8)}</kbd> pick. </> : null}
          {current?.kind === 'ASK' ? <><kbd>S</kbd> skips. </> : null}
          <kbd>↑</kbd> <kbd>↓</kbd> step through.
        </span>
      </div>
    </section>
  )
}

function Preview({ a, i }: { a: Action; i: number }) {
  const title = a.mode === 'todo' ? a.head.replace(/^TASK LIST:? ?/, '') || 'Task list'
    : a.mode === 'ask' ? 'Question' : a.mode === 'plan' ? a.target || 'Plan'
    : a.mode === 'info' ? a.target || '.' : a.mode === 'mail' ? a.target || 'Draft' : a.head.startsWith(a.kind + ' ') ? a.head.slice(a.kind.length + 1) : a.head
  return (
    <div className="preview">
      <div className="preview-head">
        <span className={`kind ${a.group}`}>{a.kind}</span>
        <span className="preview-title" title={a.label}>{title}</span>
        <span className="preview-stats"><Stats stats={a.stats} /></span>
      </div>
      <div className="preview-body">
        {!!a.flags?.length && <Flags flags={a.flags} />}
        {!!a.notes?.length && <Notes notes={a.notes} />}
        {a.mode === 'diff' ? <Diff text={a.body} />
          : a.mode === 'create' ? <Code text={a.body.replace(/\n$/, '')} cls="add" />
          : a.mode === 'code' ? <Code text={a.body} />
          : a.mode === 'mail' ? <Mail a={a} />
          : a.mode === 'fail' ? <Fail body={a.body} />
          : a.mode === 'todo' ? <TodoPreview body={a.body} />
          : a.mode === 'ask' ? <Ask a={a} i={i} />
          : a.mode === 'plan' ? <Plan a={a} i={i} />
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

/** A question from the AI: an option per button, and a box for the user's own answer. */
function Ask({ a, i }: { a: Action; i: number }) {
  const { answers, running, theme } = useStore()
  const ans = answers[i] ?? { picked: [], other: '' }
  const opts = a.options ?? []
  // The glass box keeps its own checked state. Clicking the picked option of a single-choice
  // question unticks the box but leaves the answer as it was, so the boxes are remounted to match.
  const [resync, setResync] = useState(0)
  return (
    <div className="ask" data-skipped={ans.skipped || undefined}>
      <p className="ask-q">{a.question}</p>
      {ans.skipped && (
        <div className="notice ask-skipped"><Icon name="skip" /><div>Skipped. The AI goes on without your answer and says what it assumed. Pick an option or type an answer to answer after all.</div></div>
      )}
      {opts.length > 0 && (
        <div className="ask-opts" role="group" aria-label={a.question}>
          {opts.map((o, k) => {
            const on = !ans.skipped && ans.picked.includes(o)
            // The row picks too; the glass box handles its own clicks and keys, so they stop there.
            return (
              <div key={k} className="ask-opt" data-on={on || undefined} aria-disabled={running || undefined}
                onClick={() => !running && cmd.pick(i, o)}>
                <span className="ask-key">{k + 1}</span>
                <span className="ask-box" onClick={(e) => e.stopPropagation()}>
                  <Checkbox key={`${theme}:${resync}`} label="" size="sm" checked={on} disabled={running}
                    shape={a.multi ? 'rounded' : 'circle'} color={theme === 'dark' ? '#6e80dc' : '#232c5c'}
                    onChange={(next) => {
                      if (next === on) return
                      if (!next && !a.multi) setResync((n) => n + 1)    // a single choice stays picked
                      else cmd.pick(i, o)
                    }} />
                </span>
                <span className="ask-text">{o}</span>
              </div>
            )
          })}
        </div>
      )}
      <label className="ask-other">
        <span>{opts.length ? (a.multi ? 'Anything to add' : 'Or answer in your own words') : 'Your answer'}</span>
        <textarea spellCheck={false} disabled={running} value={ans.other} autoFocus={!opts.length}
          placeholder={a.multi ? 'Optional' : 'Type an answer…'}
          onChange={(e) => cmd.answer(i, a.multi ? { other: e.target.value } : { other: e.target.value, picked: e.target.value.trim() ? [] : ans.picked })} />
      </label>
      <div className="ask-foot">
        {a.multi ? <p className="ask-hint">Pick as many as apply.</p> : <span />}
        <GlassButton size="sm" disabled={running} icon={<Icon name={ans.skipped ? 'undo' : 'skip'} />} iconPosition="start"
          onClick={() => cmd.skip(i)}>
          {ans.skipped ? 'Answer instead' : 'Skip question'}
        </GlassButton>
      </div>
    </div>
  )
}

/** The AI's plan, with a box for a note that goes with the approval. */
function Plan({ a, i }: { a: Action; i: number }) {
  const { answers, running } = useStore()
  return (
    <>
      <div className="notice"><Icon name="map" /><div>Nothing has changed yet. Approve the plan and the AI carries it out, or send it back with what to change.</div></div>
      <Markdown text={a.body} />
      <label className="ask-other plan-note">
        <span>Note with your approval (optional)</span>
        <textarea spellCheck={false} disabled={running} value={answers[i]?.other ?? ''}
          placeholder="e.g. Go ahead, but keep a copy of the original file."
          onChange={(e) => cmd.answer(i, { other: e.target.value })} />
      </label>
    </>
  )
}

/** Just enough markdown for a plan: headings, lists, `code` and **bold**. */
function Markdown({ text }: { text: string }) {
  const inline = (s: string) => s.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((p, k) =>
    p.startsWith('`') && p.endsWith('`') && p.length > 1 ? <code key={k}>{p.slice(1, -1)}</code>
      : p.startsWith('**') && p.endsWith('**') && p.length > 3 ? <b key={k}>{p.slice(2, -2)}</b> : p)
  return (
    <div className="md">
      {text.split('\n').map((l, k) => {
        const h = /^(#{1,6})\s+(.*)$/.exec(l)
        if (h) return <p key={k} className={`md-h md-h${Math.min(h[1].length, 3)}`}>{inline(h[2])}</p>
        const li = /^(\s*)([-*]|\d+[.)])\s+(.*)$/.exec(l)
        if (li) return (
          <p key={k} className="md-li" style={{ paddingLeft: 18 + Math.min(li[1].length, 8) * 6 }}>
            <span className="md-mark">{/\d/.test(li[2]) ? li[2] : '•'}</span>{inline(li[3])}
          </p>
        )
        return l.trim() ? <p key={k}>{inline(l)}</p> : <div key={k} className="md-gap" />
      })}
    </div>
  )
}

const Fail = ({ body }: { body: string }) => (
  <div className="notice bad">
    <Icon name="alert" />
    <div>
      <b>This action will fail as written. </b>{body.replace(/^WILL FAIL:\s*/, '')}
      <div className="notice-more">You can still run the turn: the AI gets the error and can fix it.</div>
    </div>
  </div>
)

/** Why a script doesn't run on its own. */
const Flags = ({ flags }: { flags: string[] }) => (
  <div className="notice bad">
    <Icon name="alert" />
    <div>
      <b>Check this script before you run it.</b>
      <ul className="flags">{flags.map((f) => <li key={f}>{f}</li>)}</ul>
      <div className="notice-more">It doesn't run on its own. The check reads the script and can miss things.</div>
    </div>
  </div>
)

/** What the check found that doesn't stop the script. */
const Notes = ({ notes }: { notes: string[] }) => (
  <div className="notice">
    <Icon name="alert" />
    <div>
      <b>The script check noted:</b>
      <ul className="flags">{notes.map((f) => <li key={f}>{f}</li>)}</ul>
    </div>
  </div>
)

/** DRAFT: who it's for, then the text, as the mail will read. */
function Mail({ a }: { a: Action }) {
  const cut = a.body.indexOf('\n\n')
  const head = cut < 0 ? a.body : a.body.slice(0, cut), text = cut < 0 ? '' : a.body.slice(cut + 2)
  const kv = head.split('\n').map((l) => /^([\w ]+?) = (.*)$/.exec(l)).filter((m) => m !== null)
  return (
    <>
      <div className="notice"><Icon name="edit" /><div>Saved to Outlook's Drafts, never sent: you check it and send it from Outlook. Undo last turn deletes it.</div></div>
      {kv.length > 0 && (
        <dl className="kv">{kv.map((m) => [<dt key={m[1]}>{m[1]}</dt>, <dd key={m[1] + ' value'}>{m[2]}</dd>])}</dl>
      )}
      <Markdown text={text} />
    </>
  )
}

/** Read-only actions and one-liners. */
function Info({ a }: { a: Action }) {
  let note = {
    read: 'Read-only: nothing in the workspace changes.',
    change: a.kind === 'ATTACH' ? 'Explorer opens with the file selected, so you can upload it to the chat.'
                                : 'Changes files in the workspace. Undo last turn restores them.',
    risky: 'Moves the file to .shotgun\\trash. Undo last turn brings it back.',
  }[a.group]
  if (a.kind === 'STOP') note = 'Ends a background process the AI started, and its child processes.'
  else if (a.kind === 'OUTPUT') note = "Read-only: shows a background process's state and its new output."
  else if (a.kind === 'MAIL' && a.group === 'change') note = "Reads a message in Outlook and saves its attachments into the workspace. Undo last turn removes them."
  else if (a.kind === 'MAIL' || a.kind === 'CALENDAR') note = 'Reads Outlook without changing it (mail stays unread). What it finds goes to the chat.'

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
