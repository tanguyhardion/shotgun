// The settings dialog, opened by the gear in the top bar. Starts small: the chat site's address,
// whether the chat window comes back at startup, and the theme. Approval, Results and Flagged
// scripts stay in the sidebar, where they're changed often.
import { useState } from 'react'

import { GlassTabs } from '@/components/liquid-glass'
import { Switch } from '@/components/liquid-glass/controls/Switch'
import {
  GlassDialog, GlassDialogContent, GlassDialogDescription, GlassDialogFooter, GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'

import { cmd, getState, useStore, type ThemePref } from '@/state/store'

const THEMES: { value: ThemePref; label: string }[] = [
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
  { value: 'system', label: 'Windows' },
]

export function Settings() {
  const { settings } = useStore()
  return (
    <GlassDialog open={settings} onOpenChange={(open: boolean) => { if (!open) cmd.setSettings(false) }}>
      <GlassDialogContent>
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
      </section>

      <section className="settings-group">
        <h3>Appearance</h3>
        <GlassTabs
          key={s.theme}
          aria-label="Theme"
          value={s.themePref}
          onValueChange={(v) => void cmd.setThemePref(v as ThemePref)}
          options={THEMES.map((t) => ({ value: t.value, label: <span className="seg-label">{t.label}</span> }))}
        />
        <span className="settings-note">Windows follows the Windows setting as Shotgun starts.</span>
      </section>

      <GlassDialogFooter>
        <button type="button" className="dialog-btn solid" autoFocus onClick={() => cmd.setSettings(false)}>Done</button>
      </GlassDialogFooter>
    </div>
  )
}
