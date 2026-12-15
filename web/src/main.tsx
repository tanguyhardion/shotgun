import '@fontsource/cal-sans/400.css'
import '@fontsource-variable/geist/wght.css'
import '@fontsource-variable/geist-mono/wght.css'
import './app.css'

import { createRoot } from 'react-dom/client'

import { App } from './App'
import { boot, receive, type Api } from '@/state/store'

declare global {
  interface Window {
    pywebview?: { api?: Api }
    shotgun: { receive: typeof receive }
  }
}

window.shotgun = { receive }
createRoot(document.getElementById('root')!).render(<App />)

if (window.pywebview?.api?.init) void boot(window.pywebview.api)
else if (location.search.includes('mock')) void import('@/mock/mock').then((m) => boot(m.api))
else window.addEventListener('pywebviewready', () => void boot(window.pywebview!.api!))
