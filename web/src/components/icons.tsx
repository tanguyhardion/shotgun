// Inline icons (24px grid, 1.6 stroke).
const PATHS = {
  folder: <path d="M3 7.5A1.5 1.5 0 0 1 4.5 6h4.2l2 2h8.8A1.5 1.5 0 0 1 21 9.5v8A1.5 1.5 0 0 1 19.5 19h-15A1.5 1.5 0 0 1 3 17.5z" />,
  chev: <path d="m8 10 4 4 4-4" />,
  copy: <><rect x="8.5" y="8.5" width="11" height="11" rx="2" /><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2" /></>,
  files: <><path d="M14 3.5H8a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V8.5z" /><path d="M14 3.5v5h5M9.5 13h6M9.5 16.5h4" /></>,
  map: <path d="M5 5h5M5 12h4M5 19h4M9 5v14M13 12h6M13 19h6M13 5h6" />,
  undo: <><path d="M9 14 4.5 9.5 9 5" /><path d="M4.5 9.5H15a4.5 4.5 0 0 1 0 9h-3" /></>,
  clip: <><rect x="6" y="4.5" width="12" height="16" rx="2" /><path d="M9.5 4.5V4a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v.5M9.5 11h5M9.5 14.5h5" /></>,
  paste: <><path d="M9 4.5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-12a2 2 0 0 0-2-2h-2" /><rect x="9" y="3" width="6" height="3.5" rx="1" /><path d="M12 10v6.5M9.5 14l2.5 2.5 2.5-2.5" /></>,
  play: <path d="M8 5.5v13l10-6.5z" />,
  x: <path d="M6.5 6.5l11 11M17.5 6.5l-11 11" />,
  sun: <><circle cx="12" cy="12" r="3.8" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></>,
  moon: <path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z" />,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  alert: <><path d="M12 4 2.8 19.5h18.4z" /><path d="M12 10v4.5M12 17.2v.1" /></>,
  skip: <><circle cx="12" cy="12" r="8" /><path d="M8 12h8" /></>,
  eye: <><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" /><circle cx="12" cy="12" r="2.8" /></>,
  edit: <><path d="M4.5 19.5h4L19 9a2.8 2.8 0 0 0-4-4L4.5 15.5z" /><path d="m13.5 6.5 4 4" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  term: <><rect x="3" y="4.5" width="18" height="15" rx="2" /><path d="m7 9.5 3 2.5-3 2.5M12.5 15h4.5" /></>,
  trash: <path d="M4.5 7h15M10 7V5h4v2M6.5 7l1 12.5h9l1-12.5" />,
  pin: <path d="M15.5 7.5 9 14a2.1 2.1 0 0 0 3 3l7-7a3.6 3.6 0 0 0-5-5l-7.2 7.2a5 5 0 0 0 7.1 7.1l6-6" />,
  book: <><path d="M5 5.5A1.5 1.5 0 0 1 6.5 4H19v14H6.5A1.5 1.5 0 0 0 5 19.5z" /><path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19v-3" /></>,
  search: <><circle cx="11" cy="11" r="6" /><path d="m15.5 15.5 4 4" /></>,
  open: <path d="M13.5 4.5h6v6M19.5 4.5 11 13M18 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1H10" />,
  list: <path d="M9.5 6.5h10M9.5 12h10M9.5 17.5h10M4.5 6.5h1M4.5 12h1M4.5 17.5h1" />,
  next: <><path d="M4.5 12h12" /><path d="m12.5 7 5 5-5 5" /></>,
  circle: <circle cx="12" cy="12" r="7" />,
  dot: <><circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="2.6" fill="currentColor" stroke="none" /></>,
  help: <><circle cx="12" cy="12" r="8.5" /><path d="M9.7 9.6a2.4 2.4 0 1 1 3.3 2.2c-.6.3-1 .8-1 1.5v.4M12 16.6v.1" /></>,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="2" />,
  gear: <><path d="M9.87 5.44 L10.56 2.91 L13.44 2.91 L14.13 5.44 L15.13 5.85 L17.41 4.56 L19.44 6.59 L18.15 8.87 L18.56 9.87 L21.09 10.56 L21.09 13.44 L18.56 14.13 L18.15 15.13 L19.44 17.41 L17.41 19.44 L15.13 18.15 L14.13 18.56 L13.44 21.09 L10.56 21.09 L9.87 18.56 L8.87 18.15 L6.59 19.44 L4.56 17.41 L5.85 15.13 L5.44 14.13 L2.91 13.44 L2.91 10.56 L5.44 9.87 L5.85 8.87 L4.56 6.59 L6.59 4.56 L8.87 5.85z" /><circle cx="12" cy="12" r="2.8" /></>,
  chat: <path d="M4.5 6.5a2 2 0 0 1 2-2h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H10l-4 3.5v-3.5a2 2 0 0 1-1.5-2z" />,
}
export type IconName = keyof typeof PATHS

export const Icon = ({ name, className = '' }: { name: IconName; className?: string }) => (
  <svg className={`ico ${className}`} viewBox="0 0 24 24" aria-hidden="true">{PATHS[name]}</svg>
)

// the app icon; tools/make_icon.py draws it
export const Mark = () => <img className="brand-mark" src="./shotgun.svg" alt="" />
