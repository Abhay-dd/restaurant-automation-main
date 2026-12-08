import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { fmtDay, marketingApi, todayIST } from '../api/services'
import Cohorts from '../components/Cohorts'
import { useAuth } from '../context/AuthContext'
import { confirmDialog } from '../components/Dialog'
import { toast } from '../components/Toast'

const COHORTS = { one_time: 'One-time visitors', repeat: 'Repeat customers', frequent: 'Frequent diners', lapsed: 'Lapsed customers', all: 'Everyone' }
const empty = () => {
  const today = todayIST()
  return { name: '', cohort: 'frequent', period_start: `${today.slice(0, 8)}01`, period_end: today, message: '', media_url: '', media_type: '' }
}

// Marketing (blueprint v3 §4B): WhatsApp campaigns to a customer group. Only customers who agreed to
// WhatsApp offers are messaged, never 9 pm-9 am, at most once a week per customer.
export default function Marketing() {
  const { session } = useAuth()
  const isManager = session.role === 'manager'
  const [campaigns, setCampaigns] = useState([])
  const [form, setForm] = useState(empty)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => marketingApi.campaigns().then(setCampaigns).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const create = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const c = await marketingApi.createCampaign({
        ...form, media_url: form.media_url.trim() || null, media_type: form.media_url.trim() ? form.media_type || 'image' : null,
      })
      setForm(empty())
      toast(`Draft “${c.name}” saved: ${c.audience.reachable} of ${c.audience.cohort_size} customers can receive it.`)
      await load()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const send = async (c) => {
    if (!await confirmDialog(`Send “${c.name}” on WhatsApp to ${c.audience?.reachable} customers?`)) return
    setError('')
    try {
      await marketingApi.send(c.id)
      toast(`“${c.name}” is being sent.`)
      setTimeout(load, 1500)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <>
      <h1>Campaigns</h1>
      <Cohorts canEdit={isManager} onCampaign={isManager ? (cohort, range) => setForm({ ...form, cohort, period_start: range.start, period_end: range.end }) : null} />
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}
      {isManager && (
        <form className="card" onSubmit={create}>
          <h3 style={{ marginTop: 0 }}>New WhatsApp campaign</h3>
          <div className="form-grid">
            <label className="field-inline"><span className="field-label">Campaign name</span><input placeholder="e.g. Weekend offer" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required minLength={2} maxLength={120} /></label>
            <label className="field-inline"><span className="field-label">Send to</span><select value={form.cohort} onChange={(e) => setForm({ ...form, cohort: e.target.value })}>
              {Object.entries(COHORTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></label>
            <label className="small">visits from <input type="date" value={form.period_start} onChange={(e) => setForm({ ...form, period_start: e.target.value })} /></label>
            <label className="small">to <input type="date" value={form.period_end} onChange={(e) => setForm({ ...form, period_end: e.target.value })} /></label>
          </div>
          <label className="field-inline"><span className="field-label">Message</span><textarea placeholder="e.g. Thank you for dining with us! 20% off this weekend." rows={3} maxLength={1000} required minLength={2}
      value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} style={{ width: '100%', marginTop: 8 }} /></label>
          <div className="inline-form">
            <label className="field-inline"><span className="field-label">Image or PDF link · optional</span><input placeholder="https://…" type="url" value={form.media_url} style={{ flex: 1 }}
       onChange={(e) => setForm({ ...form, media_url: e.target.value })} /></label>
            <select aria-label="Attachment type" value={form.media_type || 'image'} disabled={!form.media_url} onChange={(e) => setForm({ ...form, media_type: e.target.value })}>
              <option value="image">Image</option>
              <option value="document">PDF</option>
            </select>
            <button disabled={busy}>Save draft</button>
          </div>
          <p className="small muted-text">Only customers who agreed to WhatsApp offers receive it; nothing is sent between 9 pm and 9 am; each customer gets at most one offer a week.</p>
        </form>
      )}
      <div className="card">
        {campaigns.length === 0 ? <p className="muted-text">No campaigns yet. Write a message above, save it as a draft, then send it to a customer group.</p> : (
          <table>
            <thead><tr><th>Campaign</th><th>Group</th><th>Message</th><th>Status</th><th>Results</th><th /></tr></thead>
            <tbody>
              {campaigns.map((c) => (
                <tr key={c.id}>
                  <td>{c.name}<div className="small muted-text">{fmtDay(c.created_at)}</div></td>
                  <td>{COHORTS[c.cohort]}<div className="small muted-text">{c.period_start} → {c.period_end}</div></td>
                  <td className="small">{c.message}{c.media_url && <div><a href={c.media_url} target="_blank" rel="noreferrer">{c.media_type}</a></div>}</td>
                  <td><span className="badge">{c.status}</span></td>
                  <td className="small">
                    {c.status === 'draft' && c.audience ? `${c.audience.reachable} of ${c.audience.cohort_size} reachable`
                      : `${c.results.sent} sent · ${c.results.failed} failed · ${c.results.skipped} skipped${c.results.queued ? ` · ${c.results.queued} queued` : ''}`}
                  </td>
                  <td>{isManager && c.status === 'draft' && <button disabled={!c.audience?.reachable} onClick={() => send(c)}>Send</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
