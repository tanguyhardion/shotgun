// The settings dialog, opened by the gear in the top bar. Starts small: the chat site's address,
// whether the chat window comes back at startup, and the theme. Approval, Results and Flagged
// scripts stay in the sidebar, where they're changed often. Advanced (folded): the Python and the
// PowerShell that run the AI's scripts.
import { useEffect, useState } from 'react'

import { GlassTabs } from '@/components/liquid-glass'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import {
  GlassDialog, GlassDialogContent, GlassDialogDescription, GlassDialogFooter, GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'

import { Icon } from './icons'
import { cmd, getState, useStore, type DataKind, type DataUsage, type Limits, type ScriptTool, type ThemePref } from '@/state/store'

const THEMES: { value: ThemePref; label: string }[] = [
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
  { value: 'system', label: 'System' },
]

export function Settings() {
  const { settings } = useStore()
  return (
    <GlassDialog open={settings} onOpenChange={(open: boolean) => { if (!open) cmd.setSettings(false) }}>
      <GlassDialogContent tint={0.82} className="dialog-settings">
        <Body />
      </GlassDialogContent>
    </GlassDialog>
  )
}

function Body() {
  const s = useStore()
  const [url, setUrl] = useState(s.chat.url)
  const [error, setError] = useState<string | null>(null)
  const changed = url.trim() !== s.chat.url
  const save = async () => {
    if (!changed) return
    const err = await cmd.setChatUrl(url)
    setError(err)
    if (!err) setUrl(getState().chat.url)    // as saved: https:// may have been added
  }
  return (
    <div className="dialog-body settings">
      <GlassDialogTitle>Settings</GlassDialogTitle>
      <GlassDialogDescription>
        Approval, Results and Flagged scripts are at the bottom of the sidebar.
      </GlassDialogDescription>

      <div className="settings-scroll">
      <section className="settings-group">
        <h3>Chat</h3>
        <label className="settings-field">
          <span>Chat site address</span>
          <span className="settings-input">
            <input
              type="text" inputMode="url" spellCheck={false} placeholder="https://chat.example.com"
              value={url} aria-invalid={error ? true : undefined}
              onChange={(e) => { setUrl(e.target.value); setError(null) }}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void save() } }}
            />
            <button type="button" className="dialog-btn solid" disabled={!changed} onClick={() => void save()}>Save</button>
          </span>
          {error
            ? <span className="settings-note bad" role="alert">{error}</span>
            : <span className="settings-note">An open chat window goes to the new address at once.</span>}
        </label>
        <div className="settings-row">
          <Switch key={s.theme} size="sm" label="Open the chat window again at startup" labelSide="left"
            checked={s.chatRestore} onChange={cmd.setChatRestore} color={s.theme === 'dark' ? '#5566c4' : '#232c5c'} />
        </div>
        <span className="settings-note">Only if it was open when you closed Shotgun.</span>
        <div className="settings-row">
          <Switch key={s.theme} size="sm" label="Bring the chat window forward when results are sent" labelSide="left"
            checked={s.chatForward} onChange={cmd.setChatForward} color={s.theme === 'dark' ? '#5566c4' : '#232c5c'} />
        </div>
        <span className="settings-note">Applies when Results is Send. With Copy or Paste it always comes forward, since you have something to do there.</span>
      </section>

      <section className="settings-group">
        <h3>Appearance</h3>
        <GlassTabs
          key={s.theme}
          className="theme-tabs !flex w-full [&_button]:!flex-1 [&_button]:basis-0"
          aria-label="Theme"
          value={s.themePref}
          onValueChange={(v) => void cmd.setThemePref(v as ThemePref)}
          options={THEMES.map((t) => ({ value: t.value, label: <span className="seg-label">{t.label}</span> }))}
        />
        <span className="settings-note">System follows the Windows setting as Shotgun starts.</span>
      </section>

      <section className="settings-group">
        <h3>Sound</h3>
        <div className="settings-row">
          <Switch key={s.theme} size="sm" label="Beep when something needs you or results go back" labelSide="left"
            checked={s.sound} onChange={cmd.setSound} color={s.theme === 'dark' ? '#5566c4' : '#232c5c'} />
        </div>
      </section>

      <section className="settings-group">
        <h3>Outlook</h3>
        <div className="settings-row">
          <Switch key={s.theme} size="sm" label="Let the AI read mail and the calendar, and save drafts" labelSide="left"
            checked={s.outlook} onChange={cmd.setOutlook} color={s.theme === 'dark' ? '#5566c4' : '#232c5c'} />
        </div>
        <span className="settings-note">Classic Outlook only. What the AI reads goes to the chat site. Drafts are never sent: you send them from Outlook. Takes effect at once; the next session message tells the AI.</span>
      </section>

      <DataSection />

      <Advanced />
      </div>

      <GlassDialogFooter>
        <button type="button" className="dialog-btn solid" autoFocus onClick={() => cmd.setSettings(false)}>Done</button>
      </GlassDialogFooter>
    </div>
  )
}

const DATA_ROWS: { kind: DataKind; label: string; note: string }[] = [
  { kind: 'history', label: 'Chat history', note: 'Past chats, their names and the activity log. Turn numbers keep counting.' },
  { kind: 'snapshots', label: 'Undo backups', note: 'Copies made before each change. Once cleared, Undo can no longer bring files back.' },
  { kind: 'out', label: 'Saved outputs', note: 'Full text of results that were cut short, and logs of background processes.' },
  { kind: 'trash', label: 'Trash', note: 'Files removed by Delete and by Undo.' },
]

function bytes(n: number) {
  if (n < 1024) return `${n} B`
  const units = ['KB', 'MB', 'GB']
  let v = n / 1024, i = 0
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++ }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`
}

/** The space Shotgun's records take in this workspace's .shotgun/ folder, and clearing each kind. */
function DataSection() {
  const s = useStore()
  const [usage, setUsage] = useState<DataUsage | null>(null)
  const [asking, setAsking] = useState<DataKind | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { void cmd.dataUsage().then(setUsage) }, [s.ws?.path])
  if (!s.ws || !usage) return null
  const clear = async (kind: DataKind) => {
    setAsking(null)
    const res = await cmd.clearData(kind)
    if ('error' in res) setError(res.error)
    else { setError(null); setUsage(res) }
  }
  const total = Object.values(usage).reduce((a, b) => a + b, 0)
  return (
    <section className="settings-group">
      <h3>Data <span className="settings-total">{bytes(total)}</span></h3>
      <span className="settings-note">What Shotgun keeps in this workspace's .shotgun folder. Your own files are never touched.</span>
      <div className="data-list">
        {DATA_ROWS.map((r) => (
          <div className="data-row" key={r.kind}>
            <span className="data-text">
              <span className="data-label">{r.label}<span className="data-size">{bytes(usage[r.kind])}</span></span>
              <span className="settings-note">{r.note}</span>
            </span>
            {asking === r.kind ? (
              <span className="data-actions">
                <button type="button" className="dialog-btn solid" onClick={() => void clear(r.kind)}>Clear</button>
                <button type="button" className="dialog-btn" onClick={() => setAsking(null)}>Keep</button>
              </span>
            ) : (
              <button type="button" className="dialog-btn" disabled={usage[r.kind] === 0} onClick={() => setAsking(r.kind)}>Clear…</button>
            )}
          </div>
        ))}
      </div>
      {error && <span className="settings-note bad" role="alert">{error}</span>}
    </section>
  )
}

/** The folded section: which Python and which PowerShell run the AI's scripts. */
function Advanced() {
  const [open, setOpen] = useState(false)
  const [tools, setTools] = useState<{ python: ScriptTool; powershell: ScriptTool } | null>(null)
  const [error, setError] = useState<string | null>(null)
  // looked for when first opened: finding them starts programs, which takes a moment
  useEffect(() => {
    if (open && !tools) void cmd.scriptTools().then(setTools)
  }, [open, tools])
  const python = async (path: string) => {
    const res = await cmd.setPython(path)
    setError(res.error ?? null)
    if (!res.error && tools) setTools({ ...tools, python: { ...tools.python, chosen: path, using: res.path ?? path } })
  }
  const powershell = async (exe: string) => {
    const res = await cmd.setPowershell(exe)
    setError(res.error ?? null)
    if (!res.error && tools) setTools({ ...tools, powershell: { ...tools.powershell, chosen: exe, using: res.value ?? (exe || 'powershell') } })
  }
  const other = async (set: (v: string) => Promise<void>) => {
    const path = await cmd.pickProgram()
    if (path) await set(path)
  }
  return (
    <section className="settings-group">
      <button type="button" className="settings-fold" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="chev" className={open ? '' : 'turned'} />Advanced
      </button>
      {open && (
        !tools ? <span className="settings-note">Looking for Python and PowerShell…</span> : (
          <>
            <ToolPicker title="Python for scripts" note="Automatic picks a Python installed on this PC, and falls back to Shotgun's own."
              auto={{ selected: !tools.python.chosen, using: tools.python.using }}
              options={tools.python.found.map((f) => ({ key: f.path!, label: f.path!, version: f.version, selected: tools.python.chosen === f.path }))}
              custom={tools.python.chosen && !tools.python.found.some((f) => f.path === tools.python.chosen) ? tools.python.chosen : ''}
              onPick={(v, key) => void python(v === 'auto' ? '' : key)} onOther={() => void other(python)} />
            <ToolPicker title="PowerShell for scripts" note="Windows PowerShell is on every PC; PowerShell 7 (pwsh) is optional."
              options={tools.powershell.found.map((f) => ({ key: f.value!, label: f.value === 'pwsh' ? 'PowerShell 7 (pwsh)' : 'Windows PowerShell', version: f.version,
                selected: (tools.powershell.chosen || 'powershell') === f.value }))}
              custom={tools.powershell.chosen && !tools.powershell.found.some((f) => f.value === tools.powershell.chosen) ? tools.powershell.chosen : ''}
              onPick={(_, key) => void powershell(key === 'powershell' ? '' : key)} onOther={() => void other(powershell)} />
            {error && <span className="settings-note bad" role="alert">{error}</span>}
            <span className="settings-note">A program is run once to check it before it's saved. New scripts use it straight away.</span>
            <LimitsList />
          </>
        )
      )}
    </section>
  )
}

type Option = { key: string; label: string; version?: string; selected: boolean }

function ToolPicker({ title, note, auto, options, custom, onPick, onOther }: {
  title: string; note: string
  auto?: { selected: boolean; using: string }
  options: Option[]; custom: string
  onPick: (kind: 'auto' | 'option', key: string) => void
  onOther: () => void
}) {
  const row = (key: string, selected: boolean, label: string, version?: string, kind: 'auto' | 'option' = 'option') => (
    <button type="button" role="radio" aria-checked={selected} key={`${kind}:${key}`} className="tool-option" onClick={() => onPick(kind, key)}>
      <Icon name={selected ? 'dot' : 'circle'} />
      <span className="tool-label" title={label}>{label}</span>
      {version && <span className="tool-version">{version}</span>}
    </button>
  )
  return (
    <div className="tool-picker" role="radiogroup" aria-label={title}>
      <span className="tool-title">{title}</span>
      {auto && row('', auto.selected, `Automatic: ${auto.using}`, undefined, 'auto')}
      {options.map((o) => row(o.key, o.selected, o.label, o.version))}
      {custom && row(custom, true, custom)}
      <button type="button" className="tool-other" onClick={onOther}>Other program…</button>
      <span className="settings-note">{note}</span>
    </div>
  )
}

// Text limits are kept in characters; the page can show them as tokens (about 4 characters each, English text).
const CHARS_PER_TOKEN = 4
type TextUnit = 'tokens' | 'characters'
const TEXT_UNITS: { value: TextUnit; label: string }[] = [
  { value: 'tokens', label: 'Tokens' },
  { value: 'characters', label: 'Characters' },
]

const LIMIT_ROWS: { name: string; label: string; unit: string; note: string; text?: boolean }[] = [
  { name: 'max_output_chars', label: 'Output per action', unit: 'characters', text: true,
    note: 'A longer output is cut to its start and end; the whole text stays on disk and the AI can READ the rest.' },
  { name: 'max_total_chars', label: 'Whole results message', unit: 'characters', text: true,
    note: 'What goes back into the chat. Keep it within what your chat site takes in a message.' },
  { name: 'memory_chars', label: 'Project memory', unit: 'characters', text: true,
    note: "How much of the workspace's SHOTGUN.md goes in the session message." },
  { name: 'default_timeout', label: 'Script time limit', unit: 'seconds',
    note: 'For a script that names none. A script over it is stopped.' },
  { name: 'max_timeout', label: 'Longest time limit', unit: 'seconds',
    note: 'The most the AI can ask for in one script.' },
  { name: 'snapshot_limit_mb', label: 'Backup before scripts', unit: 'MB',
    note: "A script in a workspace bigger than this can't be undone: Shotgun backs up the whole workspace only below it." },
  { name: 'read_limit', label: 'Lines per READ', unit: 'lines', note: 'When the AI gives no limit.' },
]

/** One number to edit, saved on Enter or when the box is left. */
function LimitsList() {
  const s = useStore()
  const [limits, setLimits] = useState<Limits | null>(null)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [unit, setUnit] = useState<TextUnit>(() => (localStorage.getItem('shotgun.textUnit') === 'characters' ? 'characters' : 'tokens'))
  useEffect(() => { void cmd.limits().then(setLimits) }, [])
  if (!limits) return null
  const tokens = unit === 'tokens'
  const rowOf = (name: string) => LIMIT_ROWS.find((r) => r.name === name)
  const inTokens = (name: string) => tokens && !!rowOf(name)?.text
  const shown = (name: string, chars: number) => (inTokens(name) ? Math.round(chars / CHARS_PER_TOKEN) : chars)
  const show = (n: number) => n.toLocaleString('en-US')
  const pick = (u: TextUnit) => { localStorage.setItem('shotgun.textUnit', u); setUnit(u); setDrafts({}); setErrors({}) }
  const commit = async (name: string) => {
    const draft = drafts[name]
    if (draft === undefined || draft === show(shown(name, limits[name].value))) return
    let sent = draft
    if (inTokens(name)) {
      const n = Number(draft.replace(/[,\s]/g, ''))
      const lo = Math.ceil(limits[name].min / CHARS_PER_TOKEN), hi = Math.floor(limits[name].max / CHARS_PER_TOKEN)
      if (!Number.isInteger(n)) { setErrors({ ...errors, [name]: 'Enter a whole number.' }); return }
      if (n < lo || n > hi) { setErrors({ ...errors, [name]: `Between ${show(lo)} and ${show(hi)}.` }); return }
      sent = String(n * CHARS_PER_TOKEN)
    }
    const res = await cmd.setLimit(name, sent)
    const error = (res as { error?: unknown }).error
    if (typeof error === 'string') {
      setErrors({ ...errors, [name]: error })
      return
    }
    const next = res as Limits
    setLimits(next)
    setErrors({ ...errors, [name]: '' })
    setDrafts({ ...drafts, [name]: show(shown(name, next[name].value)) })
  }
  const changed = Object.values(limits).some((l) => l.value !== l.default)
  return (
    <div className="limits">
      <div className="limits-head">
        <span className="tool-title">Limits</span>
        <span title={`Tokens are about ${CHARS_PER_TOKEN} characters each. Shotgun keeps characters either way.`}>
        <GlassTabs
          key={s.theme}
          size="sm"
          className="unit-toggle !gap-0.5 !p-0.5 [&_button]:!h-5 [&_button]:!px-2 [&_button]:!text-[11px]"
          aria-label="Show text limits as tokens or characters"
          value={unit}
          onValueChange={(v) => pick(v as TextUnit)}
          options={TEXT_UNITS.map((t) => ({ value: t.value, label: <span className="seg-label">{t.label}</span> }))}
        />
        </span>
      </div>
      {LIMIT_ROWS.map((r) => {
        const l = limits[r.name]
        return (
          <div className="limit-row" key={r.name}>
            <label>
              <span className="limit-label">{r.label}</span>
              <span className="limit-field">
                <input
                  type="text" inputMode="numeric" spellCheck={false} aria-invalid={errors[r.name] ? true : undefined}
                  value={drafts[r.name] ?? show(shown(r.name, l.value))}
                  onChange={(e) => { setDrafts({ ...drafts, [r.name]: e.target.value }); setErrors({ ...errors, [r.name]: '' }) }}
                  onBlur={() => void commit(r.name)}
                  onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void commit(r.name) } }}
                />
                <span className="limit-unit">{inTokens(r.name) ? 'tokens' : r.unit}</span>
              </span>
            </label>
            {errors[r.name]
              ? <span className="settings-note bad" role="alert">{errors[r.name]}</span>
              : <span className="settings-note">{r.note}{l.value !== l.default && ` Default: ${show(shown(r.name, l.default))}.`}</span>}
          </div>
        )
      })}
      {changed && (
        <button type="button" className="tool-other" onClick={() => void cmd.resetLimits().then((l) => { setLimits(l); setDrafts({}); setErrors({}) })}>
          Back to the defaults
        </button>
      )}
    </div>
  )
}
