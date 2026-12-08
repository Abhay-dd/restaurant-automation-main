import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { dishPortions, menuApi, ordersApi, PORTION_LABEL } from '../api/services'
import { toast } from '../components/Toast'

const COLUMNS = [
  { status: 'pending', title: 'New', next: 'cooking', action: 'Start cooking' },
  { status: 'cooking', title: 'Cooking', next: 'ready', action: 'Mark ready' },
  { status: 'ready', title: 'Ready (waiting for the waiter)' },
]

// Kitchen display (blueprint v3 §3B.1): Pending -> Cooking -> Ready. No prices. Refreshes every 5 seconds.
export default function Kitchen() {
  const [orders, setOrders] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(null)
  const [dishes, setDishes] = useState([])
  const [stockSearch, setStockSearch] = useState('')
  const [showStock, setShowStock] = useState(false)

  const loadDishes = () => menuApi.dishes().then(setDishes).catch((err) => setError(errorMessage(err)))
  useEffect(() => { loadDishes() }, [])

  // Out of stock: ordering stops at once for guests (QR) and waiters; the POS shows it as sold out.
  const toggleStock = async (d, portion) => {
    const nowOut = portion ? (d.sold_out_portions || []).includes(portion) : !d.available
    try {
      const updated = portion
        ? await menuApi.setPortionAvailability(d.id, portion, nowOut)
        : await menuApi.setAvailability(d.id, !d.available)
      setDishes((rows) => rows.map((x) => (x.id === d.id ? updated : x)))
    } catch (err) {
      setError(errorMessage(err))
      loadDishes()
    }
  }
  const outLabel = (d) => (!d.available ? d.name
    : (d.sold_out_portions || []).length ? `${d.name} (${d.sold_out_portions.map((p) => PORTION_LABEL[p]).join(', ')})` : null)
  const outOfStock = dishes.map(outLabel).filter(Boolean)

  const load = () => ordersApi.active().then((o) => { setOrders(o); setError('') }).catch((err) => setError(errorMessage(err)))
  useEffect(() => {
    load()
    const id = setInterval(load, 5000)
    return () => clearInterval(id)
  }, [])

  const move = async (o, status) => {
    setBusy(o.id)
    try {
      const updated = await ordersApi.setStatus(o.id, status)
      setOrders((rows) => rows.map((r) => (r.id === o.id ? updated : r)))
      toast(status === 'ready' ? `Table ${o.table_label} is ready. The waiter has been alerted.` : `Table ${o.table_label} is cooking`)
    } catch (err) {
      setError(errorMessage(err))
      load()
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <h1>Kitchen <small className="muted-text">· refreshes every 5 s</small></h1>
      {error && <p className="error">{error}</p>}
      <div className="card">
        <div className="inline-form">
          <strong className={outOfStock.length ? 'error' : ''}>Out of stock: {outOfStock.length ? outOfStock.join(', ') : 'none'}</strong>
          <button className="link-btn" onClick={() => setShowStock(!showStock)}>{showStock ? 'Close' : 'Mark items out of stock'}</button>
        </div>
        {showStock && (
          <>
            <input aria-label="Search dishes" placeholder="Search dishes" value={stockSearch} onChange={(e) => setStockSearch(e.target.value)} style={{ margin: '8px 0' }} />
            <div className="stock-grid">
              {dishes.filter((d) => d.name.toLowerCase().includes(stockSearch.trim().toLowerCase())).map((d) => (
                <div key={d.id} className={`stock-toggle ${d.available ? '' : 'off'}`}>
                  <label className="stock-main">
                    <input type="checkbox" checked={d.available} onChange={() => toggleStock(d)} />
                    {d.name}<small>{d.available ? 'in stock' : 'OUT OF STOCK'}</small>
                  </label>
                  {d.available && Object.keys(dishPortions(d)).length > 1 && (
                    <div className="portion-pick">
                      {['quarter', 'half', 'full'].filter((p) => dishPortions(d)[p]).map((p) => {
                        const isOut = (d.sold_out_portions || []).includes(p)
                        return (
                          <button key={p} className={isOut ? 'chip chip-out' : 'chip chip-on'} onClick={() => toggleStock(d, p)}
                            title={isOut ? `Tap when ${PORTION_LABEL[p]} is back` : `Tap when ${PORTION_LABEL[p]} runs out`}>
                            {PORTION_LABEL[p]} {isOut ? '· out' : '✓'}
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </>
        )}
      </div>
      <div className="kds">
        {COLUMNS.map((col) => {
          const rows = orders.filter((o) => o.status === col.status)
          return (
            <div key={col.status} className="kds-col">
              <h3>{col.title} <span className="badge">{rows.length}</span></h3>
              {rows.map((o) => (
                <div key={o.id} className={`card kds-ticket ${o.minutes_waiting >= 20 && col.status !== 'ready' ? 'late' : ''}`}>
                  <div className="kds-head">
                    <strong>Table {o.table_label}</strong>
                    <small>{o.minutes_waiting} min · {o.source}</small>
                  </div>
                  <ul>
                    {o.items.map((i, n) => (
                      <li key={n}>
                        <strong>{i.quantity}×</strong> {i.name}
                        {i.portion !== 'full' && <span className="badge portion">{PORTION_LABEL[i.portion]}</span>}
                        {i.note && <div className="kds-note">↳ {i.note}</div>}
                      </li>
                    ))}
                  </ul>
                  {o.order_note && <div className="kds-note">Order note: {o.order_note}</div>}
                  {col.next && <button disabled={busy === o.id} onClick={() => move(o, col.next)}>{col.action}</button>}
                </div>
              ))}
              {rows.length === 0 && <p className="empty-col">{{ pending: 'No new orders. New orders from tables and waiters appear here.', cooking: 'Nothing on the stove. Tap “Start cooking” on a new order.', ready: 'Nothing waiting. Finished dishes wait here for the waiter.' }[col.status]}</p>}
            </div>
          )
        })}
      </div>
    </>
  )
}
