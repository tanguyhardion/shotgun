import { useEffect, useRef } from 'react'

// One tooltip for the whole page, in place of the browser's own. It watches for the pointer (or
// keyboard focus) landing on anything with a `title`, moves the text to `data-tip` so the native
// tooltip never shows, and draws it in the app's style. The element sits in the top layer
// (`popover`), so it also shows above the dialogs. Text with line breaks keeps them.

const DELAY = 450
const GAP = 8
const MARGIN = 8

function tipTarget(node: EventTarget | null): HTMLElement | null {
  const el = node instanceof Element ? node.closest<HTMLElement>('[title], [data-tip]') : null
  if (!el) return null
  const title = el.getAttribute('title')
  if (title !== null) {
    // keep the accessible name the title gave a control with nothing else to call it by
    if (title && !el.hasAttribute('aria-label') && !el.textContent?.trim()) el.setAttribute('aria-label', title.split('\n')[0])
    el.removeAttribute('title')
    if (title) el.dataset.tip = title
  }
  return el.dataset.tip ? el : null
}

export function Tooltip() {
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const tip = box.current
    if (!tip) return
    let timer = 0
    let current: HTMLElement | null = null

    const hide = () => {
      window.clearTimeout(timer)
      current = null
      tip.dataset.on = 'false'
      if (tip.matches(':popover-open')) tip.hidePopover()
    }

    const place = (el: HTMLElement) => {
      tip.textContent = el.dataset.tip ?? ''
      tip.style.left = '0px'
      tip.style.top = '0px'
      if (!tip.matches(':popover-open')) tip.showPopover()
      const r = el.getBoundingClientRect()
      const w = tip.offsetWidth
      const h = tip.offsetHeight
      const below = r.bottom + GAP + h <= window.innerHeight - MARGIN
      const top = below ? r.bottom + GAP : Math.max(MARGIN, r.top - GAP - h)
      const left = Math.min(Math.max(MARGIN, r.left + r.width / 2 - w / 2), window.innerWidth - w - MARGIN)
      tip.style.left = `${left}px`
      tip.style.top = `${top}px`
      tip.dataset.side = below ? 'below' : 'above'
      tip.dataset.on = 'true'
    }

    const show = (el: HTMLElement, wait: number) => {
      window.clearTimeout(timer)
      // moving between neighbours keeps the tooltip up and just moves it
      const shown = tip.dataset.on === 'true'
      current = el
      timer = window.setTimeout(() => current === el && place(el), shown ? 0 : wait)
    }

    const over = (e: MouseEvent) => {
      const el = tipTarget(e.target)
      if (el === current) return
      if (el) show(el, DELAY)
      else hide()
    }
    const focus = (e: FocusEvent) => {
      const el = e.target instanceof Element && e.target.matches(':focus-visible') ? tipTarget(e.target) : null
      if (el) show(el, DELAY)
    }
    const away = (e: Event) => {
      if (e.type === 'mouseout' && (e as MouseEvent).relatedTarget) return
      hide()
    }

    document.addEventListener('mouseover', over)
    document.addEventListener('mouseout', away)
    document.addEventListener('focusin', focus)
    document.addEventListener('focusout', hide)
    document.addEventListener('pointerdown', hide, true)
    document.addEventListener('keydown', hide, true)
    document.addEventListener('scroll', hide, true)
    window.addEventListener('blur', hide)
    return () => {
      hide()
      document.removeEventListener('mouseover', over)
      document.removeEventListener('mouseout', away)
      document.removeEventListener('focusin', focus)
      document.removeEventListener('focusout', hide)
      document.removeEventListener('pointerdown', hide, true)
      document.removeEventListener('keydown', hide, true)
      document.removeEventListener('scroll', hide, true)
      window.removeEventListener('blur', hide)
    }
  }, [])

  return <div ref={box} className="tooltip" popover="manual" role="tooltip" data-on="false" />
}
