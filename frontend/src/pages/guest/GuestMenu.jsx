import { useEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { errorMessage } from '../../api/client'
import { newKey, PORTION_LABEL, publicApi } from '../../api/services'
import Icon from '../../components/Icon'
import { confirmDialog } from '../../components/Dialog'
import Loading from '../../components/Loading'

const STATUS_TEXT = {
  pending: 'Sent to the kitchen',
  cooking: 'Being cooked',
  ready: 'Ready: on its way to your table',
  served: 'Served. Enjoy your meal!',
  paid: 'Paid. Thank you!',
  cancelled: 'Cancelled',
}

// Blueprint v3 §3A: guest self-ordering from the table QR (no login). Prices are shown but always set by the server.
export default function GuestMenu() {
  const { slug, token } = useParams()
  const [table, setTable] = useState(null)
  const [menu, setMenu] = useState(null)
  const [state, setState] = useState('loading') // loading | ready | paused | invalid
  const [search, setSearch] = useState('')
  const [portion, setPortion] = useState({}) // dish id -> chosen portion
  const [cart, setCart] = useState([]) // {dish_id, name, portion, price, quantity, note}
  const [orderNote, setOrderNote] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [placed, setPlaced] = useState(null) // the order just sent: shown as a clear confirmation (peak-end)
  const trackKey = `orders:${slug}:${token}`
  const [tracking, setTracking] = useState(() => JSON.parse(sessionStorage.getItem(trackKey) || '[]'))
  const [orders, setOrders] = useState([])
  const key = useRef(newKey())

  useEffect(() => {
    Promise.all([publicApi.table(slug, token), publicApi.menu(slug)])
      .then(([t, m]) => {
        setTable(t)
        setMenu(m)
        setState('ready')
      })
      .catch((err) => setState(err.response?.data?.error?.code === 'SERVICE_PAUSED' ? 'paused' : 'invalid'))
  }, [slug, token])

  // Keep the menu live: items the kitchen marks out of stock become unorderable within 30 s.
  const refreshMenu = () => publicApi.menu(slug).then((m) => {
    setMenu(m)
    // drop cart lines the kitchen has just marked out of stock (whole dish or that portion)
    const dishes = new Map(m.categories.flatMap((c) => c.dishes.map((d) => [d.id, d])))
    setCart((c) => c.filter((l) => {
      const d = dishes.get(l.dish_id)
      return d && !d.sold_out && !(d.sold_out_portions || []).includes(l.portion)
    }))
  }).catch(() => {})
  useEffect(() => {
    if (state !== 'ready') return undefined
    const id = setInterval(refreshMenu, 30000)
    return () => clearInterval(id)
  }, [state])

  // live status of this phone's orders (polls every 10 s)
  useEffect(() => {
    sessionStorage.setItem(trackKey, JSON.stringify(tracking))
    if (!tracking.length) return undefined
    const load = () => Promise.all(tracking.map((t) => publicApi.order(t).catch(() => null)))
      .then((rows) => setOrders(rows.filter(Boolean)))
    load()
    const id = setInterval(load, 10000)
    return () => clearInterval(id)
  }, [tracking])

  const categories = useMemo(() => {
    if (!menu) return []
    const q = search.trim().toLowerCase()
    return menu.categories
      .map((c) => ({ ...c, dishes: c.dishes.filter((d) => !q || d.name.toLowerCase().includes(q)) }))
      .filter((c) => c.dishes.length)
  }, [menu, search])

  const total = cart.reduce((s, l) => s + Number(l.price) * l.quantity, 0)

  const add = (d, chosen) => {
    const p = chosen || portion[d.id] || 'full'
    setCart((c) => {
      const i = c.findIndex((l) => l.dish_id === d.id && l.portion === p && !l.note)
      if (i >= 0) return c.map((l, j) => (j === i ? { ...l, quantity: Math.min(50, l.quantity + 1) } : l))
      return [...c, { dish_id: d.id, name: d.name, portion: p, price: d.portions[p], quantity: 1, note: '' }]
    })
  }
  const setLine = (i, change) => setCart((c) => c.map((l, j) => (j === i ? { ...l, ...change } : l)).filter((l) => l.quantity > 0))

  const place = async () => {
    setError('')
    setBusy(true)
    try {
      const order = await publicApi.placeOrder(slug, token, {
        items: cart.map((l) => ({ dish_id: l.dish_id, portion: l.portion, quantity: l.quantity, note: l.note.trim() || null })),
        order_note: orderNote.trim() || null,
        idempotency_key: key.current,
      })
      key.current = newKey()
      setCart([])
      setOrderNote('')
      setTracking((t) => (t.includes(order.tracking_token) ? t : [order.tracking_token, ...t]))
      setPlaced(order)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (err) {
      setError(errorMessage(err)) // same key on retry: never ordered twice
      if (err.response?.data?.error?.code === 'DISH_SOLD_OUT') refreshMenu()
    } finally {
      setBusy(false)
    }
  }

  const cancel = async (o) => {
    if (!await confirmDialog('Cancel this order?')) return
    try {
      await publicApi.cancelOrder(o.tracking_token)
      setOrders((rows) => rows.map((r) => (r.id === o.id ? { ...r, status: 'cancelled' } : r)))
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  if (state === 'loading') return <div className="guest"><Loading label="Getting the menu" lines={5} card={false} /></div>
  if (state === 'paused') return <div className="center guest"><h2>Service paused</h2><p>Ordering is paused at this restaurant right now. Please ask the staff.</p></div>
  if (state === 'invalid') return <div className="center guest"><h2>Link not valid</h2><p>Please scan the QR code on your table again.</p></div>

  return (
    <div className="guest">
      <header className="guest-header">
        <h2>{table.restaurant_name}</h2>
        <span className="badge badge-on">Table {table.table_label}</span>
      </header>

      {placed && (
        <section className="card order-placed" role="status">
          <div className="order-placed-icon" aria-hidden="true"><Icon name="check" size={22} /></div>
          <div style={{ flex: 1 }}>
            <h3>Your order is with the kitchen</h3>
            <p className="small">{placed.items.reduce((n, i) => n + i.quantity, 0)} item{placed.items.reduce((n, i) => n + i.quantity, 0) === 1 ? '' : 's'} · ₹{placed.total}. Watch the status below. You can keep adding dishes any time.</p>
          </div>
          <button className="icon-btn" aria-label="Close" onClick={() => setPlaced(null)}><Icon name="close" size={18} /></button>
        </section>
      )}

      {orders.length > 0 && (
        <section className="card">
          <h3 style={{ marginTop: 0 }}>Your orders</h3>
          {orders.map((o) => (
            <div key={o.id} className="guest-order">
              <div>
                <span className={`badge status-${o.status}`}>{o.status}</span> {STATUS_TEXT[o.status]}
                {o.status === 'pending' && <button className="link-btn" onClick={() => cancel(o)}>Cancel</button>}
              </div>
              <small className="muted-text">{o.items.map((i) => `${i.quantity}× ${i.name}${i.portion !== 'full' ? ` (${PORTION_LABEL[i.portion]})` : ''}`).join(', ')} · ₹{o.total}</small>
            </div>
          ))}
        </section>
      )}

      <input aria-label="Search dishes" className="guest-search" placeholder="Search dishes" value={search} onChange={(e) => setSearch(e.target.value)} />
      {categories.map((c) => (
        <section key={c.id}>
          <h3>{c.name}</h3>
          {c.dishes.map((d) => {
            const sizes = Object.keys(d.portions || { full: d.price })
            const out = d.sold_out_portions || []
            const open = ['quarter', 'half', 'full'].filter((p) => sizes.includes(p) && !out.includes(p))
            const chosen = open.includes(portion[d.id]) ? portion[d.id] : open.includes('full') ? 'full' : open[0]
            return (
              <div key={d.id} className={`guest-dish ${d.image_url ? 'has-photo' : ''} ${d.sold_out ? 'muted' : ''}`}>
                {d.image_url && <img className="guest-photo" src={d.image_url} alt="" loading="lazy" onError={(e) => { e.currentTarget.style.display = 'none' }} />}
                <span className={d.veg ? 'veg-mark' : 'nonveg-mark'} title={d.veg ? 'Veg' : 'Non-veg'} />
                <div className="guest-dish-info">
                  <div className="guest-dish-name">{d.name}</div>
                  {d.description && <small className="muted-text">{d.description}</small>}
                </div>
                <div className="guest-dish-actions">
                  {!d.sold_out && sizes.length > 1 && (
                    <div className="portion-pick">
                      {['quarter', 'half', 'full'].filter((p) => sizes.includes(p)).map((p) => (
                        <button key={p} disabled={out.includes(p)} className={out.includes(p) ? 'chip chip-out' : chosen === p ? 'chip chip-on' : 'chip'}
                          onClick={() => setPortion({ ...portion, [d.id]: p })} title={out.includes(p) ? 'Out of stock' : ''}>
                          {PORTION_LABEL[p]} {out.includes(p) ? '· out' : `₹${d.portions[p]}`}
                        </button>
                      ))}
                    </div>
                  )}
                  <div className="guest-dish-add">
                    {d.sold_out || !chosen ? <span className="badge badge-stopped">out of stock</span> : (
                      <button onClick={() => add(d, chosen)}>Add · ₹{(d.portions || { full: d.price })[chosen]}</button>
                    )}
                  </div>
                </div>
              </div>
            )
          })}
        </section>
      ))}
      {categories.length === 0 && <p className="muted-text">No dishes match “{search}”. Try a shorter word, or clear the search.</p>}

      {cart.length > 0 && (
        <section className="card guest-cart">
          <h3 style={{ marginTop: 0 }}>Your order</h3>
          {cart.map((l, i) => (
            <div key={i} className="guest-cart-line">
              <div className="guest-cart-item">
                {l.name}{l.portion !== 'full' && <small> · {PORTION_LABEL[l.portion]}</small>}
                <input aria-label="Note for this dish" className="note-input" placeholder="Note (e.g. less spicy, no onion)" maxLength={200} value={l.note}
                  onChange={(e) => setLine(i, { note: e.target.value })} />
              </div>
              <div className="qty">
                <button className="link-btn" onClick={() => setLine(i, { quantity: l.quantity - 1 })}>−</button>
                {l.quantity}
                <button className="link-btn" onClick={() => setLine(i, { quantity: Math.min(50, l.quantity + 1) })}>+</button>
              </div>
              <div>₹{(Number(l.price) * l.quantity).toFixed(2)}</div>
            </div>
          ))}
          <input aria-label="Note for the whole order" className="note-input" placeholder="Note for the whole order (optional)" maxLength={200} value={orderNote}
            onChange={(e) => setOrderNote(e.target.value)} />
          {error && <p className="error">{error}</p>}
          <button disabled={busy} onClick={place} style={{ width: '100%', marginTop: 8 }}>
            {busy ? 'Sending…' : `Place order · ₹${total.toFixed(2)}`}
          </button>
        </section>
      )}
    </div>
  )
}
