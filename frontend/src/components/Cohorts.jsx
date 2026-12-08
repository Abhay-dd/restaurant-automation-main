import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { inr, marketingApi, todayIST } from '../api/services'

// CRM cohorts (blueprint v3 §4A): grouped customers with revenue, never a raw transaction list.
export default function Cohorts({ canEdit, onCampaign }) {
  const today = todayIST()
  const [range, setRange] = useState({ start: `${today.slice(0, 8)}01`, end: today })
  const [data, setData] = useState(null)
  const [threshold, setThreshold] = useState('')
  const [open, setOpen] = useState(null)
  const [error, setError] = useState('')

  const load = () => marketingApi.cohorts(range)
    .then((d) => { setData(d); setThreshold(String(d.frequent_min)); setError('') })
    .catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [range.start, range.end])

  const saveThreshold = async () => {
    try {
      await marketingApi.setThreshold(Number(threshold))
      await load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <div className="card">
      <div className="inline-form">
        <h3 style={{ margin: 0 }}>Customer groups</h3>
        <label className="small">From <input type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} /></label>
        <label className="small">To <input type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} /></label>
        {canEdit && (
          <label className="small">“Frequent” from
            <input type="number" min={2} max={100} value={threshold} className="w-xs" onChange={(e) => setThreshold(e.target.value)} />
            visits <button className="link-btn" onClick={saveThreshold} disabled={!data || Number(threshold) === data.frequent_min}>Save</button>
          </label>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      {data && (
        <div className="cohort-grid">
          {data.cohorts.map((c) => (
            <div key={c.key} className="cohort">
              <div className="cohort-num">{c.customers}</div>
              <div>{c.label}</div>
              <div className="small muted-text">
                {c.key === 'lapsed' ? 'no visits in this period' : `${c.visits} visits · ${inr(c.revenue)} revenue · avg ${inr(c.average_spend)}`}
              </div>
              <div className="small muted-text">{c.opted_in} accept WhatsApp offers</div>
              <div>
                {c.customers > 0 && <button className="link-btn" onClick={() => setOpen(open === c.key ? null : c.key)}>{open === c.key ? 'Hide' : 'Show'} customers</button>}
                {onCampaign && c.opted_in > 0 && <button className="link-btn" onClick={() => onCampaign(c.key, range)}>Message them</button>}
              </div>
            </div>
          ))}
        </div>
      )}
      {data && open && (
        <table>
          <thead><tr><th>Phone</th><th>Name</th><th>Visits (period)</th><th>Spent (period)</th><th>Lifetime visits</th><th>WhatsApp</th></tr></thead>
          <tbody>
            {data.cohorts.find((c) => c.key === open).members.map((m) => (
              <tr key={m.customer_id}>
                <td>{m.phone}</td><td>{m.name || '—'}</td><td>{m.visits}</td><td>{inr(m.spend)}</td>
                <td>{m.lifetime_visits}</td><td>{m.whatsapp_opt_in ? 'opted in' : 'no'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
