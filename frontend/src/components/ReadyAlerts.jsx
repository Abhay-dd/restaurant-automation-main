import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ordersApi } from '../api/services'
import Icon from './Icon'

const beep = () => {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)()
    const osc = ctx.createOscillator()
    osc.frequency.value = 880
    osc.connect(ctx.destination)
    osc.start()
    osc.stop(ctx.currentTime + 0.25)
  } catch {
    // sound is optional
  }
}

// Waiter "order ready" notification (blueprint v3 §3B.2): polls every 5 s on every screen, banner + beep.
export default function ReadyAlerts() {
  const [alerts, setAlerts] = useState([])
  const since = useRef(null)

  useEffect(() => {
    let stopped = false
    const poll = async () => {
      try {
        const feed = await ordersApi.readyFeed(since.current)
        if (stopped) return
        if (since.current && feed.ready.length) {
          setAlerts((a) => [...feed.ready.filter((o) => !a.some((x) => x.id === o.id)), ...a].slice(0, 5))
          beep()
          if ('Notification' in window && Notification.permission === 'granted') {
            feed.ready.forEach((o) => new Notification(`Table ${o.table_label}: order ready`))
          }
        }
        since.current = feed.now // the first call only sets the starting point
      } catch {
        // retry on the next tick
      }
    }
    poll()
    const id = setInterval(poll, 5000)
    if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission()
    return () => {
      stopped = true
      clearInterval(id)
    }
  }, [])

  if (!alerts.length) return null
  return (
    <div className="ready-alerts">
      {alerts.map((o) => (
        <div key={o.id} className="ready-alert" role="status">
          <span style={{ display: 'inline-flex', gap: 8, alignItems: 'center' }}><Icon name="bell" />Table <strong>{o.table_label}</strong> is ready to serve</span>
          <span>
            <Link to="/orders">Open orders</Link>
            <button className="link-btn" onClick={() => setAlerts((a) => a.filter((x) => x.id !== o.id))}>Dismiss</button>
          </span>
        </div>
      ))}
    </div>
  )
}
