import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { ordersApi, PORTION_LABEL, tablesApi } from '../api/services'
import { promptDialog } from '../components/Dialog'
import Icon from '../components/Icon'
import Loading from '../components/Loading'
import { toast } from '../components/Toast'
import { useAuth } from '../context/AuthContext'

const LATE_MIN = 20 // same threshold as the kitchen board
const STATES = {
  ready: { label: 'Ready to serve', order: 0 },
  late: { label: 'Running late', order: 1 },
  kitchen: { label: 'In the kitchen', order: 2 },
  served: { label: 'To bill', order: 3 },
  free: { label: 'Free', order: 4 },
}
const rupees = (n) => `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
const itemLine = (i) => `${i.quantity}× ${i.name}${i.portion !== 'full' ? ` (${PORTION_LABEL[i.portion]})` : ''}${i.note ? ` [${i.note}]` : ''}`

// One table's state from its unpaid orders: the most urgent thing wins.
function tableState(orders) {
  if (!orders.length) return 'free'
  if (orders.some((o) => o.status === 'ready')) return 'ready'
  const inKitchen = orders.filter((o) => ['pending', 'cooking'].includes(o.status))
  if (inKitchen.some((o) => o.minutes_waiting >= LATE_MIN)) return 'late'
  if (inKitchen.length) return 'kitchen'
  return 'served'
}

// Floor (heuristic-evaluation item B): every table, its orders and running bill in one place,
// so waiters and cashiers no longer switch between Orders, Tables and Billing.
export default function Floor() {
  const { session } = useAuth()
  const canServe = ['waiter', 'manager'].includes(session.role)
  const canBill = ['cashier', 'manager'].includes(session.role)
  const [tables, setTables] = useState(null)
  const [orders, setOrders] = useState([])
  const [filter, setFilter] = useState('all')
  const [selected, setSelected] = useState(null)
  const [error, setError] = useState('')
  const sheet = useRef(null)

  const load = useCallback(() => Promise.all([tablesApi.list(), ordersApi.active()])
    .then(([t, o]) => { setTables(t.filter((x) => x.active)); setOrders(o); setError('') })
    .catch((err) => setError(errorMessage(err))), [])
  useEffect(() => {
    load()
    const id = setInterval(load, 10000)
    return () => clearInterval(id)
  }, [load])

  const floor = useMemo(() => (tables || []).map((t) => {
    const mine = orders.filter((o) => o.table_id === t.id)
    const state = tableState(mine)
    const total = mine.reduce((s, o) => s + Number(o.total || 0), 0)
    const oldest = Math.max(0, ...mine.filter((o) => o.status !== 'served').map((o) => o.minutes_waiting))
    const billable = mine.filter((o) => ['ready', 'served'].includes(o.status)).reduce((s, o) => s + Number(o.total || 0), 0)
    return { ...t, orders: mine, state, total, billable, oldest }
  }), [tables, orders])
  const counts = useMemo(() => floor.reduce((c, t) => {
    const k = t.state === 'late' ? 'kitchen' : t.state
    return { ...c, [k]: (c[k] || 0) + 1 }
  }, {}), [floor])
  const shown = floor.filter((t) => filter === 'all' || t.state === filter || (filter === 'kitchen' && t.state === 'late'))
  const current = selected && floor.find((t) => t.id === selected)

  const openTable = (id) => {
    setSelected(id)
    if (!sheet.current.open) sheet.current.showModal()
  }
  const close = () => { sheet.current.close(); setSelected(null) }

  const act = async (o, status) => {
    const reason = status === 'cancelled' ? await promptDialog(`Why cancel this order for table ${o.table_label}?`, '', { confirmLabel: 'Cancel order' }) : null
    if (status === 'cancelled' && !reason) return
    try {
      await ordersApi.setStatus(o.id, status, reason)
      toast(status === 'served' ? `Table ${o.table_label} served.` : `Order for table ${o.table_label} cancelled.`)
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  if (!tables) return <><h1>Floor</h1>{error ? <p className="error">{error}</p> : <Loading label="Getting the floor" card />}</>

  const FILTERS = [['all', 'All', floor.length], ['ready', 'Ready', counts.ready || 0], ['kitchen', 'In kitchen', counts.kitchen || 0],
    ['served', 'To bill', counts.served || 0], ['free', 'Free', counts.free || 0]]

  return (
    <>
      <h1>Floor <small className="muted-text">· refreshes every 10 s</small></h1>
      {error && <p className="error">{error}</p>}

      <div className="floor-filters" role="group" aria-label="Show tables">
        {FILTERS.map(([k, label, n]) => (
          <button key={k} className={`chip ${filter === k ? 'chip-on' : ''}`} aria-pressed={filter === k} onClick={() => setFilter(k)}>
            {k !== 'all' && <span className={`floor-dot floor-dot-${k}`} aria-hidden="true" />}{label} <span className="floor-count">{n}</span>
          </button>
        ))}
      </div>

      {floor.length === 0 ? (
        <div className="card empty"><p>No tables yet. A manager adds tables under Tables &amp; QR, and they appear here.</p></div>
      ) : shown.length === 0 ? (
        <div className="card empty"><p>No tables are {STATES[filter].label.toLowerCase()} right now.</p></div>
      ) : (
        <ul className="floor-grid">
          {shown.map((t) => (
            <li key={t.id}>
              <button className={`floor-tile floor-${t.state}`} onClick={() => openTable(t.id)}
                aria-label={`Table ${t.label}: ${STATES[t.state].label}${t.orders.length ? `, ${t.orders.length} order${t.orders.length === 1 ? '' : 's'}` : ''}`}>
                <span className="floor-tile-label">{t.label}</span>
                <span className="floor-tile-state">{t.state === 'ready' && <Icon name="bell" size={14} />}{t.state === 'late' && <Icon name="alert" size={14} />}{STATES[t.state].label}</span>
                <span className="floor-tile-meta">
                  {t.state === 'free' ? 'Tap to take an order' : (
                    <>
                      {t.oldest > 0 && <span><Icon name="clock" size={13} />{t.oldest} min</span>}
                      {t.total > 0 && <span className="num">{rupees(t.total)}</span>}
                    </>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <dialog ref={sheet} className="app-dialog floor-sheet" aria-labelledby="floor-sheet-title"
        onCancel={(e) => { e.preventDefault(); close() }} onClick={(e) => { if (e.target === sheet.current) close() }}>
        {current && (
          <>
            <div className="floor-sheet-head">
              <div>
                <h2 id="floor-sheet-title">Table {current.label}</h2>
                <span className={`badge floor-badge-${current.state}`}>{STATES[current.state].label}</span>
              </div>
              <button className="icon-btn" aria-label="Close" onClick={close}><Icon name="close" size={18} /></button>
            </div>

            {current.orders.length === 0 ? (
              <p className="muted-text">No orders at this table. Take an order and it goes straight to the kitchen.</p>
            ) : (
              <ul className="floor-orders">
                {current.orders.map((o) => (
                  <li key={o.id}>
                    <div className="floor-order-top">
                      <span className={`badge status-${o.status}`}>{o.status}</span>
                      <span className="small muted-text">{o.source} · {o.status === 'served' ? 'served' : `${o.minutes_waiting} min`}</span>
                      {o.total && <span className="num floor-order-total">{rupees(o.total)}</span>}
                    </div>
                    <p className="small">{o.items.map(itemLine).join(', ')}</p>
                    {o.order_note && <p className="small muted-text">Note: {o.order_note}</p>}
                    {canServe && (o.status === 'ready' || ['pending', 'cooking'].includes(o.status)) && (
                      <div className="floor-order-actions">
                        {o.status === 'ready' && <button onClick={() => act(o, 'served')}>Mark served</button>}
                        {['pending', 'cooking'].includes(o.status) && <button className="link-btn" onClick={() => act(o, 'cancelled')}>Cancel order</button>}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}

            <div className="floor-sheet-foot">
              {current.total > 0 && <div className="floor-sheet-total">Running bill <strong className="num">{rupees(current.total)}</strong></div>}
              {canBill && current.orders.length > 0 && current.billable === 0 && <p className="small muted-text">Nothing to bill yet. Dishes can be billed once they are ready.</p>}
              <div className="app-dialog-actions">
                {canServe && <Link className={`button-link ${canBill && current.billable > 0 ? 'secondary' : ''}`} to={`/orders?table=${current.id}`}>{current.orders.length ? 'Add dishes' : 'Take order'}</Link>}
                {canBill && current.billable > 0 && <Link className="button-link" to={`/pos?table=${current.id}`}>Bill {rupees(current.billable)}</Link>}
              </div>
            </div>
          </>
        )}
      </dialog>
    </>
  )
}
