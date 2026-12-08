import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { billsApi, dishPortions, menuApi, newKey, ordersApi, PORTION_LABEL, tablesApi, whatsappApi } from '../api/services'
import BillWhatsAppFeed from '../components/BillWhatsAppFeed'
import { useAuth } from '../context/AuthContext'
import { promptDialog } from '../components/Dialog'
import Icon from '../components/Icon'
import { toast } from '../components/Toast'

const rupees = (paise) => (paise / 100).toFixed(2)

// Blueprint §6.5 / §7.4 cashier POS. Completing payment = bill number + stock deduction + CRM capture.
export default function Pos() {
  const { session } = useAuth()
  const canDiscount = ['manager', 'owner'].includes(session.role)
  const canVoid = ['manager', 'owner'].includes(session.role)
  const canBill = ['cashier', 'manager'].includes(session.role) // the owner reads and voids only
  const [dishes, setDishes] = useState([])
  const [categories, setCategories] = useState([])
  const [tables, setTables] = useState([])
  const [cart, setCart] = useState([]) // extra dishes: {dish_id, name, portion, price_paise, quantity, note}
  const [openTables, setOpenTables] = useState([])
  const [tableOrders, setTableOrders] = useState(null) // the selected table's unpaid orders (bill pre-fill)
  const [portion, setPortion] = useState({})
  const [form, setForm] = useState({ table_id: '', payment_mode: 'cash', customer_phone: '', customer_name: '', whatsapp_consent: false, discount: '' })
  const [bills, setBills] = useState([])
  const [totals, setTotals] = useState(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)
  const [params] = useSearchParams()
  const key = useRef(newKey()) // one key per payment attempt: a double tap or retry never bills twice

  const loadBills = () => Promise.all([billsApi.list().then(setBills), billsApi.summary().then(setTotals),
    ordersApi.openTables().then(setOpenTables)])
  useEffect(() => {
    Promise.all([menuApi.dishes().then(setDishes), menuApi.categories().then(setCategories),
      tablesApi.list().then((t) => setTables(t.filter((x) => x.active))), loadBills()])
      .catch((err) => setError(errorMessage(err)))
    if (params.get('table')) pickTable(params.get('table')) // from Floor: "Bill this table"
  }, [])

  // Refresh the floor every 15 s so newly served tables appear.
  useEffect(() => {
    const id = setInterval(() => ordersApi.openTables().then(setOpenTables).catch(() => {}), 15000)
    return () => clearInterval(id)
  }, [])

  const billable = useMemo(() => (tableOrders?.orders || []).filter((o) => o.billable), [tableOrders])
  const subtotal = useMemo(() => cart.reduce((sum, l) => sum + l.price_paise * l.quantity, 0)
    + billable.reduce((sum, o) => sum + Math.round(Number(o.total) * 100), 0), [cart, billable])

  const pickTable = async (tableId) => {
    setForm((f) => ({ ...f, table_id: tableId }))
    setTableOrders(null)
    if (!tableId) return
    try {
      setTableOrders(await ordersApi.table(tableId))
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const add = (d) => {
    setInfo('')
    const p = portion[d.id] || 'full'
    const price_paise = Math.round(Number(dishPortions(d)[p]) * 100)
    setCart((c) => {
      const i = c.findIndex((l) => l.dish_id === d.id && l.portion === p && !l.note)
      if (i >= 0) return c.map((l, j) => (j === i ? { ...l, quantity: Math.min(100, l.quantity + 1) } : l))
      return [...c, { dish_id: d.id, name: d.name, portion: p, price_paise, quantity: 1, note: '' }]
    })
  }
  const setLine = (i, change) => setCart((c) => c.map((l, j) => (j === i ? { ...l, ...change } : l)).filter((l) => l.quantity > 0))

  const pay = async () => {
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const bill = await billsApi.create({
        order_ids: billable.map((o) => o.id),
        items: cart.map((l) => ({ dish_id: l.dish_id, portion: l.portion, quantity: l.quantity, note: l.note.trim() || null })),
        payment_mode: form.payment_mode,
        table_id: form.table_id || null,
        discount: canDiscount && form.discount ? form.discount : 0,
        customer_phone: form.customer_phone.trim() || null,
        customer_name: form.customer_name.trim() || null,
        whatsapp_consent: form.whatsapp_consent,
        idempotency_key: key.current,
      })
      key.current = newKey()
      setCart([])
      setForm({ ...form, customer_phone: '', customer_name: '', whatsapp_consent: false, discount: '', table_id: '' })
      setTableOrders(null)
      toast(`Bill ${bill.bill_no} paid · ₹${bill.total} (${bill.payment_mode}). Stock deducted.`
        + (bill.customer_phone ? ' Sending the PDF bill on WhatsApp…' : ''))
      await loadBills()
    } catch (err) {
      setError(errorMessage(err)) // same key on retry, so trying again is always safe
    } finally {
      setBusy(false)
    }
  }

  const resend = async (b) => {
    try {
      const r = await billsApi.sendWhatsApp(b.id)
      toast(r.status === 'sent' ? `Bill ${b.bill_no} sent on WhatsApp.` : '')
      if (r.status !== 'sent') setError(`WhatsApp ${r.status}: ${r.error || ''}`)
      await loadBills()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const voidBill = async (b) => {
    const reason = await promptDialog(`Void bill ${b.bill_no} (₹${b.total})? Reason:`)
    if (!reason) return
    try {
      await billsApi.void(b.id, reason)
      toast(`Bill ${b.bill_no} voided. Stock and customer visit reversed.`)
      await loadBills()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <>
      <h1>{canBill ? 'Billing' : 'Bills'} <small className="muted-text">· {session.restaurant.name}</small></h1>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}
      {canBill && <div className="two-col pos">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Bill</h3>
          {openTables.length > 0 && (
            <div className="open-tables">
              {openTables.map((t) => (
                <button key={t.table_id} className={form.table_id === t.table_id ? 'chip chip-on' : 'chip'} onClick={() => pickTable(t.table_id)}
                  title={`${t.orders} open orders, ${t.billable_orders} ready to bill`}>
                  {t.table_label} · ₹{t.total}{t.billable_orders < t.orders && <Icon name="clock" size={13} title="Some dishes are still cooking" />}
                </button>
              ))}
            </div>
          )}
          <div className="inline-form">
            <select aria-label="Table or counter" value={form.table_id} onChange={(e) => pickTable(e.target.value)}>
              <option value="">Counter / takeaway</option>
              {tables.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </select>
          </div>
          {tableOrders && tableOrders.orders.length > 0 && (
            <table className="prefill">
              <tbody>
                {tableOrders.orders.flatMap((o) => o.items.map((i, n) => (
                  <tr key={`${o.id}-${n}`} className={o.billable ? '' : 'muted'}>
                    <td>{i.name}{i.portion !== 'full' && <span className="badge portion">{PORTION_LABEL[i.portion]}</span>}
                      {i.note && <div className="small muted-text">{i.note}</div>}
                      {!o.billable && n === 0 && <div className="small">still {o.status}: not billed yet</div>}</td>
                    <td className="qty">{i.quantity}</td>
                    <td>₹{i.line_total}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          )}
          {cart.length === 0 && !billable.length && <p className="muted-text">Pick a table with orders, or tap dishes to add them.</p>}
          {cart.length > 0 && billable.length > 0 && <p className="small muted-text">Extra items:</p>}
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
                    <button className="link-btn" onClick={() => setLine(i, { quantity: Math.min(100, l.quantity + 1) })}>+</button>
                  </td>
                  <td>₹{rupees(l.price_paise * l.quantity)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>Subtotal <strong>₹{rupees(subtotal)}</strong> <small className="muted-text">(final amount is set by the server)</small></p>
          {canDiscount && (
            <label className="field-inline"><span className="field-label">Discount ₹</span><input placeholder="0" inputMode="decimal" value={form.discount} className="w-sm"
       onChange={(e) => setForm({ ...form, discount: e.target.value })} /></label>
          )}
          <div className="inline-form" style={{ marginTop: 8 }}>
            <label className="field-inline"><span className="field-label">Customer phone</span><input placeholder="10-digit mobile" value={form.customer_phone} onChange={(e) => setForm({ ...form, customer_phone: e.target.value })} /></label>
            <label className="field-inline"><span className="field-label">Name · optional</span><input value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} /></label>
            <label className="switch small">
              <input type="checkbox" checked={form.whatsapp_consent} disabled={!form.customer_phone}
                onChange={(e) => setForm({ ...form, whatsapp_consent: e.target.checked })} />
              Customer agrees to WhatsApp offers
            </label>
          </div>
          <div className="inline-form" style={{ marginTop: 8 }}>
            {['cash', 'upi', 'card'].map((m) => (
              <label key={m} className="switch">
                <input type="radio" name="mode" checked={form.payment_mode === m} onChange={() => setForm({ ...form, payment_mode: m })} /> {m.toUpperCase()}
              </label>
            ))}
            <button disabled={busy || (cart.length === 0 && billable.length === 0)} onClick={pay}>{busy ? 'Saving…' : 'Complete payment'}</button>
          </div>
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
                    const chosen = portion[d.id] || 'full'
                    return (
                      <div key={d.id} className="dish-tile">
                        <button className="dish-add" onClick={() => add(d)} title={d.available ? '' : 'Marked sold out'}>
                          {d.name}<br /><small>₹{sizes[chosen]}{!d.available && ' · sold out'}</small>
                        </button>
                        {Object.keys(sizes).length > 1 && (
                          <div className="portion-pick">
                            {['quarter', 'half', 'full'].filter((p) => sizes[p]).map((p) => (
                              <button key={p} className={chosen === p ? 'chip chip-on' : 'chip'} onClick={() => setPortion({ ...portion, [d.id]: p })}>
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
          {dishes.length === 0 && <p className="muted-text">No dishes yet: the manager adds them on the Menu page.</p>}
        </div>
      </div>}

      {canBill && <BillWhatsAppFeed />}

      <h2>Today {totals && <small className="muted-text">· {totals.bills} bills · ₹{totals.total} {Object.entries(totals.by_mode).map(([m, v]) => `· ${m} ₹${v}`).join(' ')}</small>}</h2>
      <div className="card">
        {bills.length === 0 ? <p className="muted-text">No bills yet today.</p> : (
          <table>
            <thead><tr><th>Bill</th><th>Time</th><th>Table</th><th>Items</th><th>Customer</th><th>WhatsApp</th><th>Mode</th><th>Total</th><th /></tr></thead>
            <tbody>
              {bills.map((b) => (
                <tr key={b.id} className={b.voided ? 'muted' : ''}>
                  <td>{b.bill_no}</td>
                  <td>{new Date(b.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}</td>
                  <td>{b.table_label || '—'}</td>
                  <td className="small">{b.lines.map((l) => `${l.quantity}× ${l.name}${l.portion !== 'full' ? ` ${PORTION_LABEL[l.portion]}` : ''}${l.note ? ` (${l.note})` : ''}`).join(', ')}</td>
                  <td>{b.customer_phone || '—'}</td>
                  <td className="small">
                    {b.whatsapp_status ? <span className={`badge wa-${b.whatsapp_status}`} title={b.whatsapp_error || ''}>{b.whatsapp_status}</span> : '—'}
                    {b.whatsapp_status && b.whatsapp_status !== 'sent' && !b.voided && <button className="link-btn" onClick={() => resend(b)}>Retry</button>}
                    {' '}<a href={whatsappApi.receiptUrl(b.id)} target="_blank" rel="noreferrer" title="80 mm receipt, ready to print">Print</a>
                  </td>
                  <td>{b.payment_mode}</td>
                  <td>₹{b.total}{b.discount !== '0.00' && <div className="small muted-text">−₹{b.discount}</div>}</td>
                  <td>{b.voided ? <span className="badge badge-stopped" title={b.void_reason}>void</span>
                    : canVoid && <button className="link-btn" onClick={() => voidBill(b)}>Void</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
