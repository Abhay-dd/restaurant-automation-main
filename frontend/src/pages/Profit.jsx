import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { financeApi, fmtDay, inr, todayIST } from '../api/services'
import Loading from '../components/Loading'
import RevenueChart from '../components/RevenueChart'

// Blueprint §11: gross revenue - COGS - overhead - utilities = net operating profit.
export default function Profit() {
  const today = todayIST()
  const [range, setRange] = useState({ start: `${today.slice(0, 8)}01`, end: today })
  const [s, setS] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setError('')
    financeApi.summary(range).then(setS).catch((err) => setError(errorMessage(err)))
  }, [range])

  const row = (label, value, sign = '', strong = false) => (
    <tr><td>{label}</td><td style={{ textAlign: 'right' }}>{strong ? <strong>{sign}{inr(value)}</strong> : `${sign}${inr(value)}`}</td></tr>
  )

  return (
    <>
      <h1>Profit</h1>
      <div className="inline-form" style={{ marginBottom: 12 }}>
        <label className="field-inline"><span className="field-label">From</span><input type="date" value={range.start} onChange={(e) => e.target.value && setRange({ ...range, start: e.target.value })} /></label>
        <label className="field-inline"><span className="field-label">To</span><input type="date" value={range.end} onChange={(e) => e.target.value && setRange({ ...range, end: e.target.value })} /></label>
        <button className="link-btn" onClick={() => setRange({ start: today, end: today })}>Today</button>
        <button className="link-btn" onClick={() => setRange({ start: `${today.slice(0, 8)}01`, end: today })}>This month</button>
      </div>
      {error && <p className="error">{error}</p>}
      {!s && !error && <Loading label="Working out your profit" card />}
      {s && (
        <>
          <div className="grid">
            <div className="card stat"><span>{inr(s.gross_revenue)}</span>Gross revenue · {s.bills} bills</div>
            <div className="card stat"><span>{inr(s.gross_profit)}</span>Gross profit</div>
            <div className="card stat"><span className={Number(s.net_profit) < 0 ? 'error' : 'ok'}>{inr(s.net_profit)}</span>Net operating profit</div>
            <div className="card stat"><span>{inr(s.average_bill)}</span>Average bill</div>
          </div>
          {s.cogs_incomplete && (
            <p className="error">Some sold dishes use ingredients without a cost, so food cost is too low and profit is overstated.
              Set costs on the Inventory page.</p>
          )}
          {s.daily.length > 0 && <div className="card"><RevenueChart daily={s.daily} start={range.start} end={range.end} /></div>}
          <div className="two-col">
            <div className="card">
              <table>
                <tbody>
                  {row('Gross revenue', s.gross_revenue)}
                  {row('Food cost (COGS)', s.cogs, '− ')}
                  {row('Gross profit', s.gross_profit, '', true)}
                  {row('Overhead (salaries, rent, other)', s.overhead, '− ')}
                  {row('Utility bills (electricity, water)', s.utilities, '− ')}
                  {row('Net operating profit', s.net_profit, '', true)}
                </tbody>
              </table>
              {Object.keys(s.salary_by_role).length > 0 && (
                <p className="small muted-text">Salaries: {Object.entries(s.salary_by_role).map(([r, v]) => `${r} ${inr(v)}`).join(' · ')}</p>
              )}
            </div>
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Top dishes</h3>
              {s.top_dishes.length === 0 ? <p className="muted-text">No sales in this range.</p> : (
                <table><tbody>{s.top_dishes.map((d) => <tr key={d.name}><td>{d.name}</td><td>{d.quantity}</td><td>{inr(d.revenue)}</td></tr>)}</tbody></table>
              )}
              <h3>By day</h3>
              <table><tbody>{s.daily.map((d) => <tr key={d.date}><td>{fmtDay(d.date)}</td><td>{d.bills} bills</td><td>{inr(d.revenue)}</td></tr>)}</tbody></table>
            </div>
          </div>
        </>
      )}
    </>
  )
}
