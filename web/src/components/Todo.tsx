// The AI's task list (@@TODO): in the sidebar, and as the preview of a TODO action.
import { Icon } from './icons'
import type { TodoItem } from '@/state/store'

const ICON = { todo: 'circle', doing: 'dot', done: 'check' } as const
const SAY = { todo: 'To do', doing: 'In progress', done: 'Done' }

export const TodoList = ({ items, className = '' }: { items: TodoItem[]; className?: string }) => (
  <ul className={`todo ${className}`}>
    {items.map((t, i) => (
      <li key={i} data-state={t.state}>
        <Icon name={ICON[t.state]} />
        <span><span className="sr-only">{SAY[t.state]}: </span>{t.text}</span>
      </li>
    ))}
  </ul>
)

/** "[x] text" lines, as describe() sends a TODO action's body. */
export const parseTodo = (body: string): TodoItem[] =>
  body.split('\n').filter((l) => l.trim()).map((l) => {
    const m = /^\[([ x>])\] (.*)$/.exec(l)
    return { text: m ? m[2] : l, state: !m ? 'todo' : m[1] === 'x' ? 'done' : m[1] === '>' ? 'doing' : 'todo' }
  })
