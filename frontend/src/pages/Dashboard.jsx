import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { adminApi, billsApi, financeApi, inr, whatsappApi } from '../api/services'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'

const greeting = () => {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'
}

function Kpi({ icon, label, value, sub, tone }) {
  return (
    <div className="kpi">
      <div className="kpi-label"><span className="kpi-icon"><Icon name={icon} size={16} /></span>{label}</div>
      <div className={`kpi-value ${tone || ''} ${String(value).length > 9 ? 'is-long' : ''}`}>{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  )
}

function KpiSkeleton({ n = 4 }) {
  return (
    <div className="kpi-grid" aria-busy="true" aria-label="Getting today's numbers">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="kpi"><div className="skeleton" style={{ height: 16, width: '55%' }} /><div className="skeleton" style={{ height: 34, width: '70%', marginTop: 12 }} /></div>
      ))}
    </div>
  )
}

function HubCard({ title, meta, to, linkLabel, children }) {
  return (
    <div className="card hub-card">
      <h3>{title} {meta && <small className="muted-text">· {meta}</small>}</h3>
      {children}
      <Link className="card-link" to={to}>{linkLabel} →</Link>
    </div>
  )
}

// Owner / manager hub, cashier shift totals, super admin platform counts.
export default function Dashboard() {
  const { session, hasRole } = useAuth()
  const [hub, setHub] = useState(null)
  const [admin, setAdmin] = useState(null)
  const [shift, setShift] = useState(null)
  const [owner, setOwner] = useState(null)
  const [wa, setWa] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const fail = (err) => setError(errorMessage(err))
    if (hasRole('owner')) financeApi.owner().then(setOwner).catch(fail)
    if (hasRole('owner', 'manager')) financeApi.hub().then(setHub).catch(fail)
    if (hasRole('owner', 'manager')) whatsappApi.config().then(setWa).catch(() => {})  // banner only: never blocks the page
    else if (hasRole('cashier')) billsApi.summary().then(setShift).catch(fail)
    else if (hasRole('super_admin')) {
      adminApi.restaurants().then((rs) =>
        setAdmin({ restaurants: rs.length, suspended: rs.filter((r) => !r.active || !r.group_active).length }),
      ).catch(fail)
    }
  }, [hasRole])

  const firstName = session.user.name.split(' ')[0]
  const today = new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{greeting()}, {firstName}</h1>
          <p className="page-sub">{today}{session.restaurant ? ` · ${session.restaurant.name}` : ''}</p>
        </div>
        {hasRole('owner', 'manager') && <Link to="/pos" className="button-link secondary"><Icon name="pos" />Open billing</Link>}
      </div>
      {error && <p className="error">{error}</p>}
      {wa?.health === 'failing' && (
        <p className="error" role="alert">
          WhatsApp is paused for {wa.chain_name}: the API key stopped working ({wa.failure_reason}). Bills and messages are not being sent.
          {' '}<Link to="/whatsapp">Fix the WhatsApp key</Link>
        </p>
      )}
      {!error && hasRole('owner', 'manager') && !hub && <KpiSkeleton />}

      {admin && (
        <div className="kpi-grid">
          <Kpi icon="building" label="Restaurants" value={admin.restaurants} />
          <Kpi icon="alert" label="Stopped" value={admin.suspended} tone={admin.suspended ? 'error' : ''} sub={admin.suspended ? 'Restaurant or chain force-stopped' : 'Everyone is live'} />
        </div>
      )}

      {shift && (
        <div className="kpi-grid">
          <Kpi icon="pos" label="Bills today" value={shift.bills} />
          <Kpi icon="rupee" label="Collected today" value={inr(shift.total)} />
          {Object.entries(shift.by_mode).map(([m, v]) => <Kpi key={m} icon="expenses" label={m.toUpperCase()} value={inr(v)} />)}
        </div>
      )}

      {hub && (
        <>
          <div className="kpi-grid">
            <Kpi icon="rupee" label="Sales today" value={inr(hub.today.gross_revenue)} sub={`${hub.today.bills} bill${hub.today.bills === 1 ? '' : 's'}`} />
            <Kpi icon="profit" label="Sales this month" value={inr(hub.month.gross_revenue)} />
            <Kpi icon="expenses" label="Overheads this month" value={inr(Number(hub.month.overhead) + Number(hub.month.utilities))} sub="Including utility bills" />
            <Kpi icon="profit" label="Net profit this month" value={inr(hub.month.net_profit)} tone={hub.month.net_profit_paise < 0 ? 'error' : 'ok'}
              sub={hub.month.cogs_incomplete ? 'Some ingredient costs are missing' : 'After food cost and overheads'} />
          </div>
          {hub.month.cogs_incomplete && <p className="notice">Food cost is incomplete: some ingredients have no cost yet. Add them on the <Link to="/inventory">Inventory</Link> page for an exact profit.</p>}
        </>
      )}

      {owner?.scope === 'chain' && owner.locations.length > 0 && <ChainOverview owner={owner} />}

      {hub && (
        <div className="grid hub-grid">
          <HubCard title="Orders now" to="/kitchen" linkLabel="Kitchen">
            {Object.keys(hub.orders || {}).length === 0 ? <p className="muted-text small">No open orders. The kitchen is clear.</p> : (
              <ul className="plain">{Object.entries(hub.orders).map(([k, v]) => <li key={k}><span className={`badge status-${k}`}>{k}</span> <strong>{v}</strong></li>)}</ul>
            )}
          </HubCard>
          <HubCard title="On the floor" meta={`${hub.staff_online.length} of ${hub.staff_active}`} to="/staff" linkLabel="Manage staff">
            {hub.staff_online.length === 0 ? <p className="muted-text small">Nobody has started a shift yet.</p> : (
              <ul className="plain">{hub.staff_online.map((s) => <li key={s.user_id}><span className="badge badge-on">{s.role}</span> {s.name}</li>)}</ul>
            )}
          </HubCard>
          <HubCard title="Low stock" meta={hub.low_stock.length} to="/inventory" linkLabel="Inventory">
            {hub.low_stock.length === 0 ? <p className="muted-text small">Everything is above its reorder level.</p> : (
              <ul className="plain">{hub.low_stock.slice(0, 8).map((i) => (
                <li key={i.id} className={i.stock < 0 ? 'error' : ''}><strong>{i.name}</strong> · {i.stock} {i.base_unit}</li>
              ))}</ul>
            )}
          </HubCard>
          <HubCard title="This month's bills" to="/expenses" linkLabel="Expenses">
            {Object.keys(hub.month.expenses_by_category).length === 0 ? <p className="muted-text small">No overheads recorded yet this month.</p> : (
              <ul className="plain">{Object.entries(hub.month.expenses_by_category).map(([k, v]) => <li key={k} style={{ display: 'flex', justifyContent: 'space-between' }}><span style={{ textTransform: 'capitalize' }}>{k}</span><strong>{inr(v)}</strong></li>)}</ul>
            )}
          </HubCard>
          <HubCard title="Customers" meta={`${hub.customers.total} · ${hub.customers.opted_in} opted in`} to="/customers" linkLabel="All customers">
            {hub.customers.recent.length === 0 ? <p className="muted-text small">Customers appear here once a bill has their phone number.</p> : (
              <ul className="plain">{hub.customers.recent.map((c) => <li key={c.id}>{c.name || c.phone} <span className="muted-text">· {c.visit_count} visits</span> <span className="badge">{c.segment}</span></li>)}</ul>
            )}
          </HubCard>
        </div>
      )}
    </>
  )
}

// Chain owner: one card per outlet (revenue, expense, net) + the consolidated total, and the same numbers as a table.
const when = (t) => new Date(t).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const lowStock = (n) => (n > 0 ? <span className="badge badge-warn">{n} low on stock</span> : null)

function ChainOverview({ owner }) {
  const { switchOutlet } = useAuth()
  const [opening, setOpening] = useState(null)
  const open = async (l) => {
    setOpening(l.restaurant_id)
    try { await switchOutlet(l.restaurant_id) } catch { setOpening(null) }
  }
  const net = (paise, value) => (
    paise === 0 ? <span>{inr(value)}</span>
      : <span className={paise < 0 ? 'error' : 'ok'}>{paise < 0 ? 'Loss ' : 'Profit '}{inr(value)}</span>
  )
  const visits = (n) => `${n} visit${n === 1 ? '' : 's'}`
  const t = owner.total
  return (
    <section className="chain-overview" aria-labelledby="chain-overview-title">
      <h2 id="chain-overview-title">
        {owner.entity_name}{owner.region && ` · ${owner.region}`}{' '}
        <small className="muted-text">· {owner.role === 'master' ? 'all outlets' : 'your outlets'}, this month</small>
      </h2>
      {owner.regions?.length > 0 && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>By region</h3>
          <table>
            <thead><tr><th>Region</th><th>Sub-owner</th><th>Outlets</th><th>Visits</th><th>Revenue</th><th>Expense</th><th>Net</th></tr></thead>
            <tbody>
              {owner.regions.map((g) => (
                <tr key={g.sub_owner_id || 'direct'}>
                  <td>{g.name}</td><td>{g.owner_name || '—'}</td><td>{g.restaurant_ids.length}</td><td>{g.total.footfall}</td>
                  <td>{inr(g.total.revenue)}</td><td>{inr(g.total.expense)}</td><td>{net(g.total.net_profit_paise, g.total.net_profit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ul className="outlet-grid">
        {owner.locations.map((l) => (
          <li key={l.restaurant_id || `pending-${l.slug}`} className="outlet-card">
            <div className="outlet-card-head">
              <strong>{l.name}</strong>
              {l.current && <span className="badge badge-on">signed in here</span>}
              {l.status === 'stopped' && <span className="badge badge-stopped">stopped</span>}
              {l.status === 'pending' && <span className="badge">not open yet</span>}
              {lowStock(l.low_stock)}
            </div>
            <dl className="outlet-figures">
              <div><dt>Revenue</dt><dd>{inr(l.revenue)}</dd></div>
              <div><dt>Expense</dt><dd>{inr(l.expense)}</dd></div>
              <div><dt>Net</dt><dd>{net(l.net_profit_paise, l.net_profit)}</dd></div>
            </dl>
            <p className="small muted-text outlet-foot">
              {visits(l.footfall)}{l.footfall === 0 && l.status !== 'pending' && ' this period'}
              {l.cogs_incomplete && ' · some food costs missing'}
            </p>
            {!l.current && l.status === 'active' && (
              <button className="btn btn-sm outlet-open" onClick={() => open(l)} disabled={!!opening}>
                {opening === l.restaurant_id ? 'Opening…' : `Work in ${l.name}`}
              </button>
            )}
          </li>
        ))}
        <li className="outlet-card outlet-total">
          <div className="outlet-card-head"><strong>{owner.role === 'master' ? 'All outlets' : 'Your outlets'}</strong>{lowStock(t.low_stock)}</div>
          <dl className="outlet-figures">
            <div><dt>Revenue</dt><dd>{inr(t.revenue)}</dd></div>
            <div><dt>Expense</dt><dd>{inr(t.expense)}</dd></div>
            <div><dt>Net</dt><dd>{net(t.net_profit_paise, t.net_profit)}</dd></div>
          </dl>
          <p className="small muted-text outlet-foot">{visits(t.footfall)}{t.cogs_incomplete && ' · some food costs missing'}</p>
        </li>
      </ul>
      <details className="card">
        <summary>Show as a table</summary>
        <table>
          <thead><tr><th>Outlet</th><th>Status</th><th>Visits</th><th>Revenue</th><th>Food cost</th><th>Overhead</th><th>Utilities</th><th>Expense</th><th>Net profit</th><th>Low stock</th></tr></thead>
          <tbody>
            {owner.locations.map((l) => (
              <tr key={l.restaurant_id || `pending-${l.slug}`}>
                <td>{l.name}</td><td>{l.status}</td><td>{l.footfall}</td><td>{inr(l.revenue)}</td><td>{inr(l.cogs)}</td><td>{inr(l.overhead)}</td>
                <td>{inr(l.utilities)}</td><td>{inr(l.expense)}</td><td>{net(l.net_profit_paise, l.net_profit)}</td><td>{l.low_stock}</td>
              </tr>
            ))}
            <tr className="total-row">
              <td>All outlets</td><td></td><td>{t.footfall}</td><td>{inr(t.revenue)}</td><td>{inr(t.cogs)}</td><td>{inr(t.overhead)}</td>
              <td>{inr(t.utilities)}</td><td>{inr(t.expense)}</td><td>{net(t.net_profit_paise, t.net_profit)}</td><td>{t.low_stock}</td>
            </tr>
          </tbody>
        </table>
      </details>
      {owner.recent_bills?.length > 0 && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Latest bills{owner.locations.length > 1 && ', every outlet'}</h3>
          <table>
            <thead><tr><th>When</th><th>Outlet</th><th>Bill</th><th>Paid by</th><th>Amount</th></tr></thead>
            <tbody>
              {owner.recent_bills.map((b) => (
                <tr key={b.id}>
                  <td>{when(b.created_at)}</td><td>{b.outlet}</td><td>{b.bill_no}</td><td>{b.payment_mode.toUpperCase()}</td>
                  <td>{b.voided ? <><s>{inr(b.total)}</s> <span className="badge badge-stopped">void</span></> : inr(b.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
