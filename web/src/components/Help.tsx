// The help dialog: what Shotgun is for and how to use it. Opened by the ? in the top bar.
import {
  GlassDialog, GlassDialogContent, GlassDialogDescription, GlassDialogFooter, GlassDialogTitle,
} from '@/components/liquid-glass/glass-dialog'

import { cmd, useStore } from '@/state/store'

export function Help() {
  const { help } = useStore()
  return (
    <GlassDialog open={help} onOpenChange={(open: boolean) => { if (!open) cmd.setHelp(false) }}>
      <GlassDialogContent tint={0.82} className="dialog-wide">
        <div className="dialog-body">
          <GlassDialogTitle>How Shotgun works</GlassDialogTitle>
          <GlassDialogDescription>
            Shotgun lets an AI you only use in a web browser work on files on this PC,
            the way a coding agent would. You stay in between: you see everything before it runs.
          </GlassDialogDescription>
          <div className="help-scroll">
            <h3>The loop</h3>
            <ol>
              <li>The AI writes an <code>@@ACTIONS</code> block in the chat: read this file, edit that one, run this script…</li>
              <li>In the <b>chat window</b>, Shotgun takes the block itself when the answer finishes. In your usual browser,
                you click the code block's <b>copy</b> button: Shotgun sees it on the clipboard and comes to the front.</li>
              <li>You review each action (diffs for edits, full code for scripts), then <b>Run turn</b> or <b>Reject…</b> with a reason.</li>
              <li>The results go on your clipboard. Paste them back into the chat, or let Shotgun paste or send them (<b>Results</b>, in the sidebar), and the AI carries on.</li>
            </ol>

            <h3>Getting started</h3>
            <ol>
              <li><b>Pick a folder</b> (the workspace chip at the top). The AI's file actions can't leave it.</li>
              <li><b>Once:</b> click <b>Copy agent instructions</b> and paste them into a saved agent, project or gem in your AI,
                so every chat with it knows the protocol. When the AI says its instructions are out of date (Shotgun changed), copy them again and update the agent;
                if someone else set up the agent you use, tell them instead.</li>
              <li><b>Each chat:</b> click <b>New chat</b> (sidebar; the first time it asks for your chat's address), pick that agent in the window that opens and just write
                your task: Shotgun puts the session message in front of it. That's the easiest way, with nothing to copy.
                In your usual browser instead, click <b>Copy session</b> (under Tools), paste it into a new chat and write your task after it.</li>
            </ol>

            <h3>Approval mode (top bar)</h3>
            <ul>
              <li><b>Ask:</b> every turn waits for you. Start here.</li>
              <li><b>Auto read-only:</b> turns that only read files run on their own.</li>
              <li><b>Auto all:</b> everything runs as soon as it arrives (copied, or from the chat window), scripts included, except scripts the check flags (see below). Only if you trust the task.</li>
            </ul>
            <p>Questions (<code>@@ASK</code>) and plans (<code>@@PLAN</code>) always wait for you, whatever the mode. Pick an option (<kbd>1</kbd>–<kbd>8</kbd>) or type an answer;
              or <b>Skip question</b> (<kbd>S</kbd>) and the AI goes on without it, saying what it assumed.</p>
            <p>Shotgun reads every script before it runs and notes what it finds, line by line, in the review.
              Opening a document or an ordinary app (<code>Start-Process deck.pptx</code>), deleting files and reading the
              environment are <b>notes</b>. Going outside the folder, starting other programs or something Shotgun can't
              check are <b>risky</b>, and so are the network, the registry, running code built at run time and ending
              processes. The <b>Flagged scripts</b> setting (sidebar) says what waits for you even with Auto all:
              <b>Ask all</b> (notes too), <b>Ask risky</b> (the default) or <b>Never ask</b> (everything runs except scripts that write outside the folder or send something: reading outside it is fine). Undo last turn restores the
              workspace whatever the setting, but not what a script did outside it.</p>

            <h3>Chat window (sidebar)</h3>
            <p><b>New chat</b> opens your AI chat on its start page (and <b>Show chat</b> brings the window forward while it's open). It shows your AI chat (your company's LibreChat, say) in a Shotgun window. Give its address the
              first time and sign in once. In that window you copy nothing: start a new chat and write your task, and Shotgun
              puts the session message in front of your first message. It picks up the AI's block as soon as its answer
              finishes, and hands the results back in that window as the <b>Results</b> setting says. Change its address, whether it opens again at startup, whether it comes forward when results are sent, the beeps, or Outlook, in <b>Settings</b> (the gear at the top), where <b>Data</b> shows the space Shotgun's records take in the workspace and clears them, and <b>Advanced</b> also picks the Python and PowerShell that run the AI's scripts and sets the limits (output length, time limits, backup size).</p>
            <p>Blocks already in the chat are never picked up: copy one by hand to run it again. Pasting the session yourself
              still works too: Shotgun doesn't add it twice.</p>

            <h3>Results (sidebar)</h3>
            <p>What Shotgun does with the results of a turn. <b>Copy</b> puts them on the clipboard and switches back to the chat,
              with the cursor in its message box: you press <kbd>Ctrl</kbd>+<kbd>V</kbd>. <b>Paste</b> also pastes them; you press
              <kbd>Enter</kbd>. <b>Send</b> pastes and sends them for you: with Auto all, the loop runs hands-free.
              This works the same in the chat window and in your usual browser.</p>
            <p>Clicking the chat's copy button takes the cursor out of its message box, so Shotgun puts it back before pasting.
              If it can't find the box, it types nothing and asks you to click the box and press <kbd>Ctrl</kbd>+<kbd>V</kbd>.</p>

            <h3>Safety</h3>
            <ul>
              <li><b>Undo last turn</b> restores the files a turn changed and moves the ones it created to .shotgun\trash; other files are left alone, and your own later edits to its files go to the trash too. Shotgun backs up before every change; the last 20 turns are kept.</li>
              <li>PowerShell and Python scripts are <b>not</b> confined to the folder: they run with your permissions. Read them before running. Flagging reads the script, so it catches mistakes but not a script written to slip past it.</li>
              <li>Files the AI reads can contain text that tries to steer it. Reviewing each turn is your protection.</li>
            </ul>

            <h3>Handy</h3>
            <ul>
              <li><b>This chat</b> (sidebar) is the chat Shotgun counts turns in: its name, when it started and how many turns it has.
                A chat starts when you click <b>New chat</b> or <b>Copy session</b> (Tools), or write the first message of a new chat in the chat
                window; the Activity list marks where an earlier chat ends. The AI names the chat in its first block; you can rename it in the history.</li>
              <li><b>Continue in new chat:</b> when the chat gets too long, copies a summary (goal, task list, files changed) for a fresh chat.</li>
              <li><b>Chat history:</b> the past chats in this folder, by name and date (Today, Yesterday…), with each turn's block and results.
                Search finds names, dates (try <code>2026-12</code>), files, actions and what was said. <b>Resume in new chat</b>
                copies a session message that carries on one of them, with its task list.</li>
              <li><b>Share files…</b> pastes a text extract of files into the chat. You can also just attach them to the chat.</li>
              <li><b>Activity</b> lists everything Shotgun copied this session; click one to see it or copy it again.</li>
              <li><b>Pictures:</b> when the AI asks to see one (a rendered page, a chart), Shotgun pastes it into the chat before the
                results (with Paste or Send). With Copy, click <b>Copy picture</b> in the results and paste it too.</li>
              <li><b>Git:</b> in a Git repository, the session message gives the AI its branch and uncommitted changes. Anywhere,
                the AI can ask for a diff of what it changed in this chat.</li>
              <li><b>Outlook</b> (off until you turn it on in <b>Settings</b>; classic Outlook only): the AI can skim and read your mail
                and calendar, save attachments into the folder, and write drafts. It never sends: drafts wait in Outlook's Drafts for you,
                and Undo last turn deletes them. Reading doesn't mark mail as read. What it reads goes to the chat site.</li>
              <li><code>SHOTGUN.md</code> in the folder is the AI's memory between chats. Edit it, or ask the AI to "remember" something.</li>
              <li>Keys: <kbd>Ctrl</kbd>+<kbd>Enter</kbd> runs the turn, <kbd>↑</kbd>/<kbd>↓</kbd> step through actions, <kbd>1</kbd>–<kbd>8</kbd> pick an answer.</li>
            </ul>

            <h3>Nothing happens when I copy a block?</h3>
            <p>Check that <b>Watch clipboard</b> is on (top right) and that the copied text contains <code>@@ACTIONS</code>.
              If the AI wrote it oddly, say so in the chat: Shotgun's error message tells it what went wrong.</p>

            <h3>The chat window doesn't pick up a block?</h3>
            <ul>
              <li>Only answers that finish while the window is open count, and only once the AI has stopped writing. Blocks already
                in the chat are skipped on purpose: copy one by hand to run it.</li>
              <li>The block must end with a <code>@@DONE</code> line. If the AI left it out, ask it to resend the block.</li>
              <li>Some sign-ins (Google's, notably) refuse windows like this one. Email and password or Microsoft sign-in work.</li>
              <li>If your chat site changed its layout, copying the block still works. Tell whoever maintains Shotgun, with the
                chat page saved from your usual browser (<kbd>Ctrl</kbd>+<kbd>S</kbd>).</li>
            </ul>
          </div>
          <GlassDialogFooter>
            <button type="button" className="dialog-btn solid" autoFocus onClick={() => cmd.setHelp(false)}>Got it</button>
          </GlassDialogFooter>
        </div>
      </GlassDialogContent>
    </GlassDialog>
  )
}
