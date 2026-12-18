import { useEffect } from 'react'

import { GlassToaster } from '@/components/liquid-glass/glass-toast'

import { Sidebar, StatusBar, TopBar } from '@/components/Chrome'
import { Dialogs } from '@/components/Dialogs'
import { Help } from '@/components/Help'
import { Settings } from '@/components/Settings'
import { Tooltip } from '@/components/Tooltip'
import { cmd, getState, useStore } from '@/state/store'
import { History } from './views/History'
import { Idle, Setup } from './views/Home'
import { Results } from './views/Results'
import { Review } from './views/Review'

function onKey(e: KeyboardEvent) {
  const s = getState()
  if (s.modal || s.help) return
  if (e.key === 'Enter' && e.ctrlKey) {
    e.preventDefault()
    void cmd.run()
    return
  }
  // arrows belong to whatever control or menu holds the focus, and keys to a text box
  const inControl = (e.target as HTMLElement).closest?.('[role=radiogroup], [role=menu], [role=slider], textarea, input')
  if (e.defaultPrevented || s.view !== 'review' || !s.pending || e.ctrlKey || e.altKey || inControl) return
  // 1-8 pick a question's options
  const a = s.pending.actions[s.sel]
  if (a?.kind === 'ASK' && !s.running && /^[1-8]$/.test(e.key) && a.options?.[+e.key - 1] !== undefined) {
    e.preventDefault()
    cmd.pick(s.sel, a.options[+e.key - 1])
    return
  }
  // S skips a question, or takes the skip back
  if (a?.kind === 'ASK' && !s.running && e.key.toLowerCase() === 's') {
    e.preventDefault()
    cmd.skip(s.sel)
    return
  }
  const to = e.key === 'ArrowDown' || e.key === 'j' ? s.sel + 1
    : e.key === 'ArrowUp' || e.key === 'k' ? s.sel - 1
    : e.key === 'Home' ? 0
    : e.key === 'End' ? s.pending.actions.length - 1
    : null
  if (to === null) return
  e.preventDefault()
  cmd.select(to)
}

export function App() {
  const s = useStore()
  useEffect(() => {
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])
  return (
    <>
      <div className="app">
        <TopBar />
        <Sidebar />
        <main className="main">
          {s.ready && s.view === 'setup' && <Setup />}
          {s.ready && s.view === 'idle' && <Idle />}
          {s.view === 'review' && <Review />}
          {s.view === 'output' && <Results />}
          {s.view === 'history' && <History />}
        </main>
        <StatusBar />
      </div>
      <Dialogs />
      <Help />
      <Settings />
      <Tooltip />
      {/* Each toast gathers the page towards it as it arrives (the glass gather effect). */}
      <GlassToaster side="bottom" align="end" offset={40} />
    </>
  )
}
