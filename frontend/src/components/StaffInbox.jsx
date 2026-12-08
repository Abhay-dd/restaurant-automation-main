import { useEffect, useState } from 'react'
import { whatsappApi } from '../api/services'
import Icon from './Icon'

// Floor staff: the manager's directives addressed to ME (never anyone else's). Urgent ones show as a banner.
export default function StaffInbox() {
  const [items, setItems] = useState([])
  const [open, setOpen] = useState(false)

  const load = () => whatsappApi.inbox().then(setItems).catch(() => {})
  useEffect(() => {
    load()
    const id = setInterval(load, 30000)
    return () => clearInterval(id)
  }, [])

  const ack = async (d) => {
    try {
      const r = await whatsappApi.ack(d.id)
      setItems((rows) => rows.map((x) => (x.id === d.id ? { ...x, acknowledged_at: r.acknowledged_at } : x)))
    } catch {
      load()
    }
  }

  const unread = items.filter((d) => !d.acknowledged_at)
  const urgent = unread.filter((d) => d.priority === 'urgent')
  const when = (t) => new Date(t).toLocaleString('en-IN', { hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short' })

  return (
    <>
      {urgent.map((d) => (
        <div key={d.id} className="directive-urgent">
          <span><Icon name="alert" size={16} /> <strong>Urgent from {d.from_name || 'manager'}:</strong> {d.message}</span>
          <button onClick={() => ack(d)}>Got it</button>
        </div>
      ))}
      <div className="inbox-bar">
        <button className="link-btn" onClick={() => setOpen(!open)}>
          <Icon name="chat" size={16} /> Instructions from the manager{unread.length > 0 && <span className="badge badge-stopped">{unread.length} new</span>}
        </button>
      </div>
      {open && (
        <div className="card">
          {items.length === 0 ? <p className="muted-text small">No instructions yet. Messages from your manager will show up here.</p> : items.map((d) => (
            <div key={d.id} className={`inbox-item ${d.acknowledged_at ? 'muted' : ''}`}>
              <div>{d.priority === 'urgent' && <span className="badge badge-stopped">urgent</span>} {d.message}</div>
              <small className="muted-text">{d.from_name || 'Manager'} · {when(d.created_at)}</small>
              {d.acknowledged_at ? <small className="ok"> · done</small> : <button className="link-btn" onClick={() => ack(d)}>Mark done</button>}
            </div>
          ))}
        </div>
      )}
    </>
  )
}
