// The one dialog: confirm, a text box, or a list of files to tick.
import { useRef, useState } from 'react'

import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'
import {
  GlassDialog, GlassDialogContent, GlassDialogDescription, GlassDialogFooter, GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'

import { useStore, type ModalRequest } from '@/state/store'

export function Dialogs() {
  const { modal } = useStore()
  // the last request stays drawn while the dialog closes
  const last = useRef<{ m: ModalRequest; n: number } | null>(null)
  if (modal && modal !== last.current?.m) last.current = { m: modal, n: (last.current?.n ?? 0) + 1 }
  const shown = last.current
  return (
    <GlassDialog open={modal !== null} onOpenChange={(open: boolean) => { if (!open) modal?.resolve(null) }}>
      {shown && (
        <GlassDialogContent tint={0.82} className={shown.m.wide ? 'dialog-wide' : ''}>
          <Body key={shown.n} m={shown.m} />
        </GlassDialogContent>
      )}
    </GlassDialog>
  )
}

function Body({ m }: { m: ModalRequest }) {
  const [text, setText] = useState(m.input?.value ?? '')
  const [picked, setPicked] = useState(() => new Set(m.files?.map((f) => f.path)))
  const confirm = () => m.resolve(m.files ? [...picked] : m.input ? text : true)
  const toggle = (path: string, on: boolean) => {
    const next = new Set(picked)
    if (on) next.add(path)
    else next.delete(path)
    setPicked(next)
  }
  return (
    <div
      className="dialog-body"
      onKeyDown={(e) => {
        if (e.key === 'Enter' && e.ctrlKey) {
          e.preventDefault()
          confirm()
        }
      }}
    >
      <GlassDialogTitle>{m.title}</GlassDialogTitle>
      {m.text && <GlassDialogDescription>{m.text}</GlassDialogDescription>}
      {m.input?.line && (
        <input
          type="text"
          inputMode="url"
          autoFocus
          spellCheck={false}
          aria-label={m.title}
          placeholder={m.input.placeholder}
          value={text}
          onFocus={(e) => e.target.select()}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              confirm()
            }
          }}
        />
      )}
      {m.input && !m.input.line && (
        <textarea
          autoFocus
          spellCheck={false}
          className={m.wide ? 'tall' : ''}
          aria-label={m.title}
          placeholder={m.input.placeholder}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      )}
      {m.files && (
        <ul className="filelist">
          {m.files.map((f) => (
            <li key={f.path} title={f.path}>
              <Checkbox color="#36448a" label={f.name} checked={picked.has(f.path)} onChange={(on) => toggle(f.path, on)} />
              <span className={f.exists ? 'tag warn' : 'tag'}>{f.exists ? 'replaces the workspace copy' : 'copied in'}</span>
            </li>
          ))}
        </ul>
      )}
      <GlassDialogFooter>
        <button type="button" className="dialog-btn" onClick={() => m.resolve(null)}>Cancel</button>
        <button type="button" className={`dialog-btn ${m.danger ? 'danger' : 'solid'}`} autoFocus={!m.input} onClick={confirm}>{m.ok}</button>
      </GlassDialogFooter>
      {m.input && <p className="dialog-hint">{m.input.line ? 'Enter' : 'Ctrl+Enter'} to confirm, Esc to cancel</p>}
    </div>
  )
}
