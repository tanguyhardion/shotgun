// What a turn returned, or the note that was put on the clipboard.
import { GlassButton } from '@/components/liquid-glass'

import { Icon } from '@/components/icons'
import { parseResults, plural, type ResultBlock } from '@/state/results'
import { cmd, useStore } from '@/state/store'

const NOTE: Record<string, string> = {
  prompt: 'Paste it into a new chat with your agent, then add your task.',
  instructions: "Paste them into your AI agent's instructions and save the agent.",
  reject: 'Paste it so the AI can change its plan.',
  undo: 'Paste it so the AI knows the files changed back.',
  error: 'Paste it: it tells the AI what to fix.',
  context: 'Paste it into the chat (or attach the files there directly).',
}
const TITLE: Record<string, string> = { reject: 'Rejected: nothing ran', error: "The AI's block was malformed" }

export function Results() {
  const { shown: o, back } = useStore()
  if (!o) return null
  const turn = o.kind === 'turn' ? parseResults(o.text) : null
  let title = (o.kind === 'reject' && o.title !== 'Rejected' ? o.title : TITLE[o.kind]) ?? o.title
  let lead = 'On your clipboard.'
  let text = NOTE[o.kind] ?? 'Paste it into the AI chat.'
  if (turn) {
    const failed = turn.blocks.filter((b) => b.status === 'FAILED').length
    const stopped = turn.blocks.some((b) => b.status.startsWith('SKIPPED'))
    title = `Turn ${o.turn} ` + (o.ok ? 'ran cleanly' : stopped ? 'stopped at a failure' : 'had a failure')
    lead = 'Results are on your clipboard.'
    // what happens next follows the Results setting (0 copy, 1 paste, 2 send), as the status bar says
    const why = `the AI sees why ${failed === 1 ? 'it' : 'they'} failed and can fix it`
    text = back === 2 ? (o.ok ? 'Shotgun sends them to the AI.' : `Shotgun sends them to the AI: ${why}.`)
      : back === 1 ? (o.ok ? 'Shotgun pastes them into the chat: press Enter there.' : `Shotgun pastes them into the chat: ${why}. Press Enter there.`)
      : o.ok ? 'Paste them into the AI chat to continue.' : `Paste them into the chat: ${why}.`
  }
  const tone = o.kind === 'error' || (turn && !o.ok) ? 'bad' : turn ? 'good' : 'neutral'
  const head = turn && /\(turn \d+: (.*)\)\s*$/.exec(turn.head)?.[1]

  return (
    <section className="view">
      <header className="view-head">
        <div>
          <h1>{title}</h1>
          <p className="view-sub">{o.time}{head ? `, ${head}` : ''}</p>
        </div>
        <div className="head-actions">
          <GlassButton icon={<Icon name="copy" />} iconPosition="start" onClick={() => void cmd.copyAgain()}>Copy again</GlassButton>
          <GlassButton className="w-10 !px-0" aria-label="Back to waiting" title="Back to waiting" onClick={cmd.closeOutput}>
            <Icon name="x" />
          </GlassButton>
        </div>
      </header>
      <div className={`callout ${tone}`}>
        <Icon name="chat" />
        <div><b>{lead}</b> <span>{text}</span></div>
      </div>
      {o.pictures && o.pictures.length > 0 && (
        <div className="pictures">
          <Icon name="pin" />
          <span>{o.pictures.length === 1 ? 'The AI asked to see a picture.' : `The AI asked to see ${o.pictures.length} pictures.`}
            {' '}If it isn't in the chat yet, copy it and paste it there.</span>
          {o.pictures.map((p) => (
            <GlassButton key={p.path} icon={<Icon name="copy" />} iconPosition="start" title={p.path}
              onClick={() => void cmd.copyPicture(p.path)}>{o.pictures!.length === 1 ? 'Copy picture' : p.name}</GlassButton>
          ))}
        </div>
      )}
      <div className="output" key={o.time + o.title + o.text.length}>
        {turn ? (
          <>
            {turn.blocks.map((b) => <Block key={b.n} b={b} open={turn.blocks.length <= 3} />)}
            {turn.foot && <p className="res-foot">{turn.foot}</p>}
          </>
        ) : <pre className="raw">{o.text}</pre>}
      </div>
    </section>
  )
}

export function Block({ b, open }: { b: ResultBlock; open: boolean }) {
  const state = b.status === 'ok' ? 'ok' : b.status === 'FAILED' ? 'failed' : 'skipped'
  const lines = b.out ? b.out.split('\n') : []
  // diff lines: all of an EDIT, WRITE or DIFF; in a script's output, only the part listing its changes
  const whole = /^(EDIT|WRITE|DIFF)\b/.test(b.label)
  const script = /^(PY|PS)\b/.test(b.label)
  let inDiff = false
  return (
    <details className={`res ${state}`} open={state === 'failed' || open}>
      <summary>
        <span className="st"><Icon name={state === 'ok' ? 'check' : state === 'failed' ? 'x' : 'skip'} /></span>
        <span className="lbl" title={b.label}>{`${b.n}  ${b.label}`}</span>
        <span className="meta">{state === 'skipped' ? 'skipped' : lines.length ? plural(lines.length, 'line') : 'no output'}</span>
        <Icon name="chev" className="chev" />
      </summary>
      {b.out && (
        <pre>
          {!whole && !script ? b.out : lines.map((l, i) => {
            if (script) inDiff = l === 'changes in modified files:' || (inDiff && !/^(workspace changes|not shown)/.test(l))
            const on = whole || inDiff
            const cls = !on ? '' : /^\+(?!\+\+)/.test(l) ? 'o-add' : /^-(?!--)/.test(l) ? 'o-del' : /^@@/.test(l) ? 'o-hunk' : ''
            return cls ? <span key={i} className={cls}>{l + '\n'}</span> : l + '\n'
          })}
        </pre>
      )}
    </details>
  )
}
