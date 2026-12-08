import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { dishPortions, menuApi, newKey, ordersApi, PORTION_LABEL, tablesApi } from '../api/services'
import { promptDialog } from '../components/Dialog'
import { toast } from '../components/Toast'

// Waiter app (blueprint v3 §3B.2): take an order for a table with portions and notes, then serve when Ready.
export default function WaiterOrders() {
  const [tables, setTables] = useState([])
  const [dishes, setDishes] = useState([])
  const [categories, setCategories] = useState([])
  const [params] = useSearchParams()
  const [tableId, setTableId] = useState(params.get('table') || '') // from Floor: "Take order" / "Add dishes"
  const [portion, setPortion] = useState({})
  const [cart, setCart] = useState([])
  const [orderNote, setOrderNote] = useState('')
  const [active, setActive] = useState([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)
  const key = useRef(newKey())

  const loadActive = () => ordersApi.active().then(setActive).catch((err) => setError(errorMessage(err)))
  useEffect(() => {
    Promise.all([tablesApi.list().then((t) => setTables(t.filter((x) => x.active))),
      menuApi.dishes().then((d) => setDishes(d.filter((x) => !x.archived))), menuApi.categories().then(setCategories), loadActive()])
      .catch((err) => setError(errorMessage(err)))
    const id = setInterval(() => {
      loadActive()
      menuApi.dishes().then((d) => setDishes(d.filter((x) => !x.archived))).catch(() => {}) // kitchen out-of-stock
    }, 10000)
    return () => clearInterval(id)
  }, [])

  const total = useMemo(() => cart.reduce((s, l) => s + Number(l.price) * l.quantity, 0), [cart])
  // The table's open tab: every unpaid round on it (guest QR and waiter), billed together on one invoice.
  const tab = useMemo(() => active.filter((o) => o.table_id === tableId), [active, tableId])
  const tabTotal = useMemo(() => tab.reduce((s, o) => s + Number(o.total || 0), 0), [tab])
  const tableLabel = tables.find((t) => t.id === tableId)?.label

  const add = (d, chosen) => {
    const p = chosen || portion[d.id] || 'full'
    const price = dishPortions(d)[p]
    setCart((c) => {
      const i = c.findIndex((l) => l.dish_id === d.id && l.portion === p && !l.note)
      if (i >= 0) return c.map((l, j) => (j === i ? { ...l, quantity: Math.min(50, l.quantity + 1) } : l))
      return [...c, { dish_id: d.id, name: d.name, portion: p, price, quantity: 1, note: '' }]
    })
  }
  const setLine = (i, change) => setCart((c) => c.map((l, j) => (j === i ? { ...l, ...change } : l)).filter((l) => l.quantity > 0))

  const send = async () => {
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const o = await ordersApi.create({
        table_id: tableId,
        items: cart.map((l) => ({ dish_id: l.dish_id, portion: l.portion, quantity: l.quantity, note: l.note.trim() || null })),
        order_note: orderNote.trim() || null,
        idempotency_key: key.current,
      })
      key.current = newKey()
      setCart([])
      setOrderNote('')
      toast(`Order for table ${o.table_label} sent to the kitchen.`)
      loadActive()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const act = async (o, status) => {
    const reason = status === 'cancelled' ? await promptDialog('Why cancel this order?') : null
    if (status === 'cancelled' && !reason) return
    try {
      await ordersApi.setStatus(o.id, status, reason)
      loadActive()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <>
      <h1>Orders</h1>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}

      <h2>On the floor</h2>
      <div className="card">
        {active.length === 0 ? <p className="muted-text">No open orders.</p> : (
          <table>
            <thead><tr><th>Table</th><th>Status</th><th>Items</th><th>Waiting</th><th /></tr></thead>
            <tbody>
              {active.map((o) => (
                <tr key={o.id} className={o.status === 'ready' ? 'row-ready' : ''}>
                  <td>{o.table_label}<div className="small muted-text">{o.source}</div></td>
                  <td><span className={`badge status-${o.status}`}>{o.status}</span></td>
                  <td className="small">{o.items.map((i) => `${i.quantity}× ${i.name}${i.portion !== 'full' ? ` (${PORTION_LABEL[i.portion]})` : ''}${i.note ? ` [${i.note}]` : ''}`).join(', ')}</td>
                  <td>{o.minutes_waiting} min</td>
                  <td>
                    {o.status === 'ready' && <button onClick={() => act(o, 'served')}>Served</button>}
                    {['pending', 'cooking'].includes(o.status) && <button className="link-btn" onClick={() => act(o, 'cancelled')}>Cancel</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <h2>New order</h2>
      <div className="two-col pos">
        <div className="card">
          <select aria-label="Table" value={tableId} onChange={(e) => setTableId(e.target.value)}>
            <option value="">Choose table…</option>
            {tables.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
          </select>
          {tab.length > 0 && (
            <div className="tab-summary" aria-live="polite">
              <p className="small"><strong>Already on table {tableLabel}'s tab</strong> · ₹{tabTotal.toFixed(2)} · new dishes are added to this tab and billed together</p>
              <ul className="small">
                {tab.map((o) => (
                  <li key={o.id}><span className={`badge status-${o.status}`}>{o.status}</span> {o.items.map((i) => `${i.quantity}× ${i.name}${i.portion !== 'full' ? ` (${PORTION_LABEL[i.portion]})` : ''}`).join(', ')}
                    <span className="muted-text"> · {o.source}</span></li>
                ))}
              </ul>
            </div>
          )}
          {cart.length === 0 && <p className="muted-text">Tap a dish to add it.</p>}
          <table>
            <tbody>
              {cart.map((l, i) => (
                <tr key={i}>
                  <td>
                    {l.name}{l.portion !== 'full' && <span className="badge portion">{PORTION_LABEL[l.portion]}</span>}
                    <input aria-label="Note for this dish" className="note-input" placeholder="note (e.g. less spicy)" maxLength={200} value={l.note}
                      onChange={(e) => setLine(i, { note: e.target.value })} />
                  </td>
                  <td className="qty">
                    <button className="link-btn" onClick={() => setLine(i, { quantity: l.quantity - 1 })}>−</button>
                    {l.quantity}
                    <button className="link-btn" onClick={() => setLine(i, { quantity: Math.min(50, l.quantity + 1) })}>+</button>
                  </td>
                  <td>₹{(Number(l.price) * l.quantity).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <label className="field-inline"><span className="field-label">Order note · optional</span><input className="note-input" placeholder="e.g. serve together" maxLength={200} value={orderNote} onChange={(e) => setOrderNote(e.target.value)} /></label>
          <p>{tab.length > 0 ? 'This round' : 'Total'} <strong>₹{total.toFixed(2)}</strong>{tab.length > 0 && <span className="muted-text"> · tab after sending ₹{(tabTotal + total).toFixed(2)}</span>}</p>
          {!tableId && cart.length > 0 && <p className="small muted-text">Choose the table to send this order.</p>}
          <button disabled={busy || !tableId || cart.length === 0} onClick={send}>{busy ? 'Sending…' : tab.length > 0 ? `Add to table ${tableLabel}'s tab` : 'Send to kitchen'}</button>
        </div>
        <div>
          {categories.map((c) => {
            const items = dishes.filter((d) => d.category_id === c.id)
            if (!items.length) return null
            return (
              <div key={c.id} className="card">
                <h3 style={{ marginTop: 0 }}>{c.name}</h3>
                <div className="dish-grid">
                  {items.map((d) => {
                    const sizes = dishPortions(d)
                    const open = d.orderable_portions || (d.available ? Object.keys(sizes) : [])
                    const chosen = open.includes(portion[d.id]) ? portion[d.id] : open.includes('full') ? 'full' : open[0]
                    const out = !chosen // nothing orderable: grey tile, no add
                    return (
                      // The whole card adds the dish (photo, name, background); the inner button keeps it keyboard-usable.
                      <div key={d.id} className={`dish-tile ${out ? 'muted' : 'tap-add'}`} onClick={() => { if (!out) add(d, chosen) }}>
                        {d.image_url && <img className="tile-photo" src={d.image_url} alt="" loading="lazy" />}
                        <button className="dish-add" disabled={out}>
                          {d.name}<br /><small>{out ? 'out of stock' : `₹${sizes[chosen]}`}</small>
                        </button>
                        {Object.keys(sizes).length > 1 && !out && (
                          // One tap on a size adds that size (and remembers it for the next tap on the card).
                          <div className="portion-pick" onClick={(e) => e.stopPropagation()}>
                            {['quarter', 'half', 'full'].filter((p) => sizes[p]).map((p) => (
                              <button key={p} disabled={!open.includes(p)} title={open.includes(p) ? `Add ${PORTION_LABEL[p]}` : `${PORTION_LABEL[p]} out of stock`}
                                aria-label={`Add ${d.name}, ${PORTION_LABEL[p]}`}
                                className={!open.includes(p) ? 'chip chip-out' : chosen === p ? 'chip chip-on' : 'chip'}
                                onClick={() => { setPortion((cur) => ({ ...cur, [d.id]: p })); add(d, p) }}>
                                {PORTION_LABEL[p][0]}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      </div>
    </>
  )
}
