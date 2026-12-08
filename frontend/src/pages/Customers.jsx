import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { financeApi, fmtDay, inr } from '../api/services'
import Cohorts from '../components/Cohorts'
import { useAuth } from '../context/AuthContext'
import { promptDialog } from '../components/Dialog'

const SEGMENTS = ['new', 'occasional', 'frequent', 'loyal', 'lapsed']

// Blueprint §10: customers captured from bills by phone number, with visit-frequency segments.
export default function Customers() {
  const { session } = useAuth()
  const isManager = session.role === 'manager'
  const [rows, setRows] = useState([])
  const [search, setSearch] = useState('')
  const [segment, setSegment] = useState('')
  const [error, setError] = useState('')

  const load = () => financeApi.customers({ search: search || undefined, segment: segment || undefined })
    .then(setRows).catch((err) => setError(errorMessage(err)))
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t) }, [search, segment])

  const toggleConsent = async (c) => {
    const wording = c.whatsapp_opt_in ? 'Customer asked to stop WhatsApp offers' : await promptDialog('What did the customer agree to?', 'Send me offers on WhatsApp')
    if (!wording) return
    try {
      await financeApi.setConsent(c.id, !c.whatsapp_opt_in, wording)
      await load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <>
      <h1>Customers <small className="muted-text">· {rows.length}</small></h1>
      <Cohorts canEdit={isManager} />
      <div className="inline-form" style={{ marginBottom: 12 }}>
        <input aria-label="Search customers by phone or name" placeholder="Search phone or name" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Customer group" value={segment} onChange={(e) => setSegment(e.target.value)}>
          <option value="">All segments</option>
          {SEGMENTS.map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="card">
        {rows.length === 0 ? <p className="muted-text">No customers yet. They appear when the cashier enters a phone number on a bill.</p> : (
          <table>
            <thead><tr><th>Phone</th><th>Name</th><th>Visits</th><th>Last 30 days</th><th>Spent</th><th>Last visit</th><th>Segment</th><th>WhatsApp offers</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  <td>{c.phone}</td>
                  <td>{c.name || '—'}</td>
                  <td>{c.visit_count}</td>
                  <td>{c.visits_30d}</td>
                  <td>{inr(c.total_spend)}</td>
                  <td>{c.last_visit ? fmtDay(c.last_visit) : '—'}</td>
                  <td><span className="badge">{c.segment}</span></td>
                  <td>
                    {isManager ? (
                      <label className="switch"><input type="checkbox" checked={c.whatsapp_opt_in} onChange={() => toggleConsent(c)} />{c.whatsapp_opt_in ? 'opted in' : 'no'}</label>
                    ) : c.whatsapp_opt_in ? 'opted in' : 'no'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
