// Setup (no workspace) and the waiting screen.
import { GlassButton } from '@/components/liquid-glass'

import { Icon } from '@/components/icons'
import { cmd, useStore } from '@/state/store'

const COLS = 17
const ROWS = 7
const fade = (col: number, row: number) => {
  const d = Math.hypot((col - (COLS - 1) / 2) / (COLS / 2), (row - (ROWS - 1) / 2) / (ROWS / 2))
  return Math.min(1, Math.max(0, (1 - d) / 0.55))
}

/** Something for the clear glass to bend: a fine grid, drawn in plain DOM so the glass can see it. */
const Grid = () => (
  <div aria-hidden className="grid-backdrop" style={{ gridTemplateColumns: `repeat(${COLS}, 32px)` }}>
    {Array.from({ length: COLS * ROWS }, (_, i) => (
      <span key={i} style={{ opacity: fade(i % COLS, Math.floor(i / COLS)) }} />
    ))}
  </div>
)

export const Setup = () => (
  <section className="view view-center">
    <h1>Pick a workspace folder.</h1>
    <p className="lead">The AI can read and change files only inside this folder. Scripts you approve run there too.</p>
    <div className="stage">
      <Grid />
      <GlassButton size="lg" icon={<Icon name="folder" />} iconPosition="start" onClick={() => void cmd.chooseWs()}>
        Choose folder…
      </GlassButton>
    </div>
  </section>
)

type Step = { word: string; title: string; text: string }

/** The loop as it goes: with or without the chat window (how the block arrives), and by the
 *  Results setting (0 copy, 1 paste, 2 send: what happens to the results). */
function steps(chat: boolean, back: number): Step[] {
  const start: Step = chat && back === 2
    ? { word: 'Start', title: 'a new chat', text: 'Just write your task in the chat window. Shotgun puts the session in front of it.' }
    : { word: 'Copy', title: 'the session', text: chat
        ? 'Paste it into a new chat in the chat window, plus your task.'
        : 'Paste it into a new chat with your agent, plus your task.' }
  const grab: Step = chat
    ? { word: 'Grab', title: 'done for you', text: "Shotgun takes the AI's block as soon as its answer finishes." }
    : { word: 'Grab', title: "the AI's block", text: "Use the code block's copy button. Shotgun picks it up." }
  const run: Step = [
    { word: 'Run', title: 'after review', text: chat
        ? "Results land on your clipboard, with the cursor in the chat's message box. Press Ctrl+V."
        : 'Results land on your clipboard and Shotgun switches back to the chat. Paste them.' },
    { word: 'Run', title: 'after review', text: "Shotgun pastes the results into the chat's message box. You press Enter." },
    { word: 'Run', title: 'and repeat', text: 'Shotgun pastes and sends the results, so the AI carries on by itself.' },
  ][back] ?? { word: 'Run', title: 'after review', text: 'Results land on your clipboard. Paste them.' }
  return [start, grab, run]
}

export function Idle() {
  const { watch, back, chat } = useStore()
  return (
    <section className="view view-center">
      <h1>{chat.open ? "Waiting for the AI's answer." : watch ? 'Waiting for an action block.' : 'Clipboard watching is off.'}</h1>
      <p className="lead">
        {chat.open
          ? <>Shotgun takes the <code>@@ACTIONS</code> block from the chat window when the answer finishes.</>
          : watch
            ? <>Copy an <code>@@ACTIONS</code> block in your AI chat and review it here.</>
            : <>Turn on <b>Watch clipboard</b>, or read the clipboard after copying a block.</>}
      </p>
      <div className="stage">
        <Grid />
        <GlassButton size="lg" icon={<Icon name="clip" />} iconPosition="start" onClick={cmd.readClipboard}>
          Read clipboard
        </GlassButton>
        <GlassButton size="lg" icon={<Icon name="paste" />} iconPosition="start" onClick={() => void cmd.paste()}>
          Paste a block…
        </GlassButton>
      </div>
      <ol className="steps">
        {steps(chat.open, back).map((step) => (
          <li key={step.word}>
            <b>{step.word}</b>
            <strong>{step.title}</strong>
            <span>{step.text}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}
