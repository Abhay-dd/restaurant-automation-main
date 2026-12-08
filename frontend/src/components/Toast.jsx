import { useEffect, useState } from 'react'
import Icon from './Icon'

// Brief, self-dismissing confirmation of a completed action (feedback-patterns: 3-5 s, never for errors).
//   toast('Bill 2026-27/6 paid · ₹430.00')
//   toast('Paneer tikka removed.', 'ok', { action: { label: 'Undo', run: () => restore() } })   // stays 7 s
// Undo instead of "are you sure?" (principles.md §4): only for actions the app can reverse.
let push = null
export function toast(message, tone = 'ok', opts = {}) {
  if (message) push?.({ id: Date.now() + Math.random(), message, tone, action: opts.action })
}

export function ToastHost() {
  const [items, setItems] = useState([])
  const drop = (id) => setItems((xs) => xs.filter((x) => x.id !== id))
  useEffect(() => {
    push = (t) => {
      setItems((xs) => [...xs.slice(-2), t])
      setTimeout(() => drop(t.id), t.action ? 7000 : 4000)
    }
    return () => { push = null }
  }, [])
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast toast-${t.tone}`}>
          <Icon name="check" size={18} />
          <span>{t.message}</span>
          {t.action && (
            <button className="toast-action" onClick={() => { drop(t.id); t.action.run() }}>{t.action.label}</button>
          )}
          <button className="icon-btn" aria-label="Dismiss" onClick={() => drop(t.id)}><Icon name="close" size={16} /></button>
        </div>
      ))}
    </div>
  )
}
