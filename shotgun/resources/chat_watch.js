// Shotgun's chat window: this runs inside the chat site's page (any site; LibreChat, ChatGPT, Claude
// and Gemini get their known selectors first). It finds the AI's @@ACTIONS block as an answer finishes
// and offers it to Shotgun (window.pywebview.api.offer, the only call this window has), and types
// Shotgun's results into the message box (window.__shotgun.reply, called from Python), after any
// pictures the AI asked to see (window.__shotgun.picture).
//
// The first message the user sends in a new chat gets Shotgun's session message put in front of it
// (window.pywebview.api.session; empty when it doesn't apply), so there's nothing to copy: the user
// just writes the task.
//
// Only blocks from answers that finish while it watches: a block counts once the page is "armed" (the
// user sent a message, or a block was seen streaming in), it is the last block on the page, it ends
// with @@DONE, its text has been still for a moment and the site no longer shows a Stop button. Blocks
// already in the chat (history, chats switched to, older messages loaded by scrolling) are marked seen.
// "Seen" goes by message element, so the AI sending the very same block again later is still offered.
(() => {
  if (window.__shotgun) return
  const POLL = 400, QUIET = 1200, ARM_KEEP = 15000

  const KNOWN = {
    box: ['#prompt-textarea', '[data-testid="text-input"]', 'div.ProseMirror[contenteditable="true"]',
          'rich-textarea [contenteditable="true"]'],
    send: ['[data-testid="send-button"]', '#send-button', 'button[aria-label="Send message"]',
           'button[aria-label="Send Message"]', 'button[aria-label="Send prompt"]'],
    stop: ['[data-testid="stop-generation-button"]', '[data-testid="stop-button"]',
           'button[aria-label="Stop generating"]', 'button[aria-label="Stop streaming"]',
           'button[aria-label="Stop response"]'],
    user: ['.user-turn', '[data-message-author-role="user"]', '[data-testid="user-message"]', 'user-query'],
    ai: ['.agent-turn', '[data-message-author-role="assistant"]', '.font-claude-response', 'model-response',
         '[data-is-streaming]'],
  }
  const STOP_WORDS = /\b(stop|arr[eê]ter|abbrechen|detener|interrompi)/i
  const SEND_WORDS = /\b(send|submit|envoyer|senden|enviar|invia)/i

  const S = window.__shotgun = {
    seen: new Set(),    // texts of blocks already on the page or offered: they don't arm the page as they stream
    handled: new WeakMap(),   // block element -> the text it had when looked at: each AI message is offered once
    armedAt: 0, href: location.href,
    sentAt: 0,          // when the user last sent a message from this chat
    sentText: '',       // the end of that message
    check: false,       // the address changed while its answer was awaited: is this still that chat?
    last: null,         // {el, text, changed}: the last block on the page as seen at the previous poll
    starting: false,    // doing that right now
    started: false,     // done for this chat
    reply, picture,
  }

  // ---- the page
  const visible = (el) => {
    if (!el || !el.isConnected) return false
    const r = el.getBoundingClientRect()
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'
  }
  const first = (sels) => {
    for (const s of sels) for (const el of document.querySelectorAll(s)) if (visible(el)) return el
    return null
  }
  const words = (el) => [el.getAttribute('aria-label'), el.getAttribute('title'), el.dataset.testid, el.id].join(' ')
  const editable = (el) => el.matches('textarea, [contenteditable="true"], [contenteditable=""]') && !el.closest('[aria-hidden="true"]')

  function box() {
    const known = first(KNOWN.box)
    if (known && editable(known)) return known
    let best = null, bottom = -1
    for (const el of document.querySelectorAll('textarea, [contenteditable="true"], [contenteditable=""]')) {
      if (!visible(el) || el.disabled || el.readOnly || (el.parentElement && el.parentElement.closest('[contenteditable="true"]'))) continue
      const r = el.getBoundingClientRect()
      if (r.width < 120) continue
      if (r.bottom > bottom) { best = el; bottom = r.bottom }
    }
    return best
  }

  function generating() {
    if (first(KNOWN.stop)) return true
    for (const b of document.querySelectorAll('button')) {
      if (visible(b) && STOP_WORDS.test(words(b)) && !/stop (sharing|recording|reading)/i.test(words(b))) return true
    }
    return false
  }

  function sendButton(el) {
    const known = first(KNOWN.send)
    if (known) return known
    const form = el && el.closest('form')
    const scope = form || document
    for (const b of scope.querySelectorAll('button')) {
      if (visible(b) && (b.type === 'submit' && form || SEND_WORDS.test(words(b)))) return b
    }
    return null
  }

  const inUser = (el) => KNOWN.user.some((s) => el.closest(s))

  /** The @@ACTIONS code blocks on the page, in page order, with their text exactly as written. */
  function blocks() {
    const out = []
    for (const el of document.querySelectorAll('pre, code')) {
      const tc = el.textContent || ''
      if (!tc.trimStart().startsWith('@@ACTIONS')) continue
      if (el.tagName === 'PRE' && el.querySelector('code')) continue      // its <code> is the block
      if (inUser(el) || el.closest('[contenteditable], textarea')) continue
      // some sites draw each line as its own element, with no newline characters in the text
      const text = tc.includes('\n') ? tc : (el.innerText || tc)
      out.push({ el, text: text.replace(/ /g, ' ') })
    }
    return out
  }
  const done = (text) => /(^|\n)@@DONE[ \t]*\s*$/.test(text)
  const key = (text) => {
    let h = 2166136261
    for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619)
    return (h >>> 0).toString(36) + ':' + text.length
  }

  // ---- arming: a message was sent from this page
  const arm = () => { S.armedAt = Date.now() }
  const flat = (t) => (t || '').replace(/\s+/g, ' ').trim()
  const sent = (el) => {
    S.armedAt = S.sentAt = Date.now()
    if (el) S.sentText = flat(typed(el)).slice(-80)
  }
  addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing || !(e.target instanceof Element) || !editable(e.target)) return
    if (start(e, e.target)) return
    sent(e.target)
  }, true)
  addEventListener('click', (e) => {
    const b = e.target instanceof Element && e.target.closest('button')
    if (!(b && (b.type === 'submit' || SEND_WORDS.test(words(b)) || first(KNOWN.send) === b))) return
    if (start(e, box())) return
    sent(box())
  }, true)
  addEventListener('submit', () => sent(box()), true)

  // ---- a new chat's first message: the session message goes in front of it
  /** No message in this chat yet: not started from here, no user message by the known sites' selectors,
   * no @@ACTIONS block in an answer. An agent or a project may open a new chat with a greeting, or show
   * its instructions (which hold an example block) beside it: neither counts. */
  const fresh = () => !S.started && !document.querySelector(KNOWN.user.join(', ')) && !blocks().some(answered)
  const answered = ({ el }) => {
    if (el.closest(KNOWN.ai.join(', '))) return true
    if (first(KNOWN.box) || document.querySelector(KNOWN.ai.join(', '))) return false   // a known site: its answers are marked
    return !el.closest('aside, nav, header, form, dialog, [role="dialog"], [role="complementary"]')
  }
  const typed = (el) => (el.tagName === 'TEXTAREA' ? el.value : el.innerText || '').replace(/\u00a0/g, ' ')

  /** The user sends (a real Enter or click, not ours): if this is a new chat,
   * hold the message, ask Shotgun for the session message, put it in front, then send. True if held. */
  function start(e, el) {
    if (!e.isTrusted || !el) return false
    if (S.starting) { e.preventDefault(); e.stopImmediatePropagation(); return true }
    const text = typed(el)
    if (!text.trim() || text.trimStart().startsWith('### SHOTGUN') || !fresh()) return false
    const api = window.pywebview && window.pywebview.api
    if (!api || !api.session) return false
    e.preventDefault()
    e.stopImmediatePropagation()
    S.starting = true
    const go = (session) => {
      if (session) {
        insert(el, session.replace(/\s+$/, '') + '\n\n' + text.replace(/^\s+/, ''), true)
        S.started = true
      }
      S.starting = false
      submit(el)
    }
    Promise.resolve(api.session(text)).then(go, () => go(''))
    return true
  }

  // ---- the watch
  function tick() {
    const now = Date.now()
    if (location.href !== S.href) {           // another chat: start over, unless this is the chat just
      const was = new URL(S.href).pathname     // written in getting its address (/ -> /c/id, /g/x -> /g/x/c/id,
      const blank = (p) => /^\/?$|\/new\/?$/.test(p)   // a project's or agent's page -> /chat/id, maybe only
      const here = location.pathname          // once the answer is finished)
      const same = here === was || S.sentAt && !blank(here) &&
        (blank(was) || here.startsWith(was.replace(/\/?$/, '/')))
      // anything else is another chat, unless the page turns out to show the message just sent
      if (!same && S.armedAt && S.sentAt && !blank(here)) S.check = now - S.sentAt < ARM_KEEP ? 'soon' : 'late'
      else if (!same) S.armedAt = S.sentAt = 0, S.started = false, S.check = false
      S.href = location.href
      S.last = null
    }
    const all = blocks()
    const cur = all[all.length - 1]
    if (!cur) { S.last = null; return }
    const k = key(cur.text)
    const prev = S.last
    if (!prev || prev.el !== cur.el || prev.text !== cur.text) {
      // a block that grows, or shows up unfinished, is an answer being written right now
      if ((prev && prev.el === cur.el) || !done(cur.text)) { if (!S.seen.has(k)) arm() }
      S.last = { el: cur.el, text: cur.text, changed: now }
      return
    }
    // by element, not text: the AI may send the very same block again in a new message
    if (S.handled.get(cur.el) === k || !done(cur.text) || now - prev.changed < QUIET || generating()) return
    all.forEach((b) => { S.handled.set(b.el, key(b.text)); S.seen.add(key(b.text)) })
    if (S.check) {
      // by the last user message; on a site whose messages it can't find, by how soon the address changed
      const users = document.querySelectorAll(KNOWN.user.join(', '))
      const lastUser = users[users.length - 1]
      const ok = lastUser ? flat(lastUser.innerText || lastUser.textContent).includes(S.sentText) : S.check === 'soon'
      S.check = false
      if (!ok) {
        S.armedAt = S.sentAt = 0
        S.started = false
      }
    }
    if (!S.armedAt) return                     // there before we looked: history
    const api = window.pywebview && window.pywebview.api
    if (!(api && api.offer)) { S.handled.delete(cur.el); return }   // the bridge isn't up yet: next poll
    S.armedAt = 0
    api.offer(cur.text)
  }
  setInterval(() => { try { tick() } catch (e) { /* the page changed under us: next poll */ } }, POLL)

  // ---- results back into the chat
  /** Text into the message box, after what's there, or in its place with `replace`. */
  function insert(el, text, replace) {
    el.focus()
    if (el.tagName === 'TEXTAREA') {
      const at = el.value.length
      el.setSelectionRange(replace ? 0 : at, at)
    } else {
      const sel = getSelection(), r = document.createRange()
      r.selectNodeContents(el)
      if (!replace) r.collapse(false)
      sel.removeAllRanges()
      sel.addRange(r)
    }
    if (el.tagName !== 'TEXTAREA') {           // rich editors take a paste as a real one, line breaks included
      const dt = new DataTransfer()
      dt.setData('text/plain', text)
      const ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })
      if (!el.dispatchEvent(ev)) return true    // the editor handled it
    }
    if (document.execCommand('insertText', false, text)) return true
    if (el.tagName === 'TEXTAREA') {           // React keeps its own copy of the value: go through the setter
      const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set
      set.call(el, (replace ? '' : el.value) + text)
      el.dispatchEvent(new Event('input', { bubbles: true }))
      return true
    }
    return false
  }

  /** An image (base64) into the message box, as a pasted file; else into the page's file input.
   * Answers "pasted", "input", or "nobox"/"ignored" when the site took neither. */
  function picture(b64, name, type) {
    const el = box()
    if (!el) return 'nobox'
    const bin = atob(b64), bytes = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    const file = new File([bytes], name, { type })
    el.focus()
    const dt = new DataTransfer()
    dt.items.add(file)
    if (!el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }))) return 'pasted'
    const input = [...document.querySelectorAll('input[type="file"]')]
      .find((i) => !i.disabled && (!i.accept || /image|\*/.test(i.accept)))
    if (!input) return 'ignored'
    const files = new DataTransfer()
    files.items.add(file)
    input.files = files.files
    input.dispatchEvent(new Event('change', { bubbles: true }))
    return 'input'
  }

  /** mode: "copy" (just put the cursor in the box), "paste", or "send". Answers what happened. */
  function reply(text, mode) {
    const el = box()
    if (!el) return 'nobox'
    if (mode === 'copy') { el.focus(); return 'focused' }
    if (!insert(el, text)) return 'nobox'
    if (mode !== 'send') return 'pasted'
    submit(el)
    return 'sent'
  }

  /** Send what's in the message box. Let the site see the text and enable its Send button; pictures
   * may still be uploading, so wait for it (up to 30 s) before falling back to Enter. */
  function submit(el) {
    let tries = 0
    const send = () => {
      const b = sendButton(el)
      if (b && !b.disabled && b.getAttribute('aria-disabled') !== 'true') { sent(el); b.click(); return }
      if (b && ++tries < 75) { setTimeout(send, 400); return }    // no Send button at all: Enter now
      sent(el)
      el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true }))
    }
    setTimeout(send, 400)
  }
})()
