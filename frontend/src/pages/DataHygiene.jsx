import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { engagementApi, fmtWhen, SETTINGS_READONLY } from '../api/services'
import { confirmDialog } from '../components/Dialog'
import { toast } from '../components/Toast'
import Loading from '../components/Loading'

const fmt = (t) => (t ? new Date(t).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

// Module 5: customers with few visits and none for months are flagged by a regular sweep; purge erases them.
export default function DataHygiene() {
  const [h, setH] = useState(null)
  const [s, setS] = useState(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => Promise.all([engagementApi.hygiene().then(setH), engagementApi.settings().then(setS)])
    .catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const run = async (fn, done) => {
    setBusy(true)
    setError('')
    setInfo('')
    try {
      const r = await fn()
      toast(done(r))
      await load()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  const saveRules = (e) => {
    e.preventDefault()
    run(async () => {
      const body = Object.fromEntries(Object.entries(s).filter(([k]) => !SETTINGS_READONLY.includes(k)))
      await engagementApi.save(body)
      return engagementApi.sweep()
    }, (r) => `Saved and swept: ${r.flagged} newly flagged, ${r.cleared} no longer match.`)
  }
  const sweep = () => run(engagementApi.sweep, (r) => `Sweep done: ${r.flagged} newly flagged, ${r.cleared} no longer match.`)
  const purgeOne = async (c) => {
    if (!await confirmDialog(`Permanently erase ${c.name || c.phone}? Their profile, consent history and messages are deleted, and their phone and name are removed from old bills. This cannot be undone.`)) return
    run(() => engagementApi.purge({ customer_ids: [c.id] }), () => 'Profile erased.')
  }
  const purgeAll = async () => {
    if (!await confirmDialog(`Permanently erase all ${h.flagged.length} flagged profiles? This cannot be undone.`)) return
    run(() => engagementApi.purge({ all_flagged: true }), (r) => `${r.purged} profiles erased.`)
  }

  if (!h || !s) return error ? <p className="error">{error}</p> : <Loading label="Getting flagged profiles" />
  const num = (k) => (e) => setS({ ...s, [k]: Number(e.target.value) })
  return (
    <>
      <h1>Data hygiene</h1>
      <form className="card inline-form" onSubmit={saveRules}>
        <span>Flag customers with at most</span>
        <select aria-label="Most visits" value={s.hygiene_max_visits} onChange={num('hygiene_max_visits')}>{[1, 2, 3].map((n) => <option key={n} value={n}>{n} visit{n > 1 ? 's' : ''}</option>)}</select>
        <span>and no visit for</span>
        <select aria-label="No visit for" value={s.hygiene_window_months} onChange={num('hygiene_window_months')}>{[3, 4, 5].map((n) => <option key={n} value={n}>{n} months</option>)}</select>
        <span>· check</span>
        <select aria-label="How often to check" value={s.hygiene_sweep_days} onChange={num('hygiene_sweep_days')}>
          <option value={1}>daily</option><option value={7}>weekly</option><option value={30}>monthly</option>
        </select>
        <button disabled={busy}>Save</button>
      </form>
      <p className="small muted-text">
        Last check {h.last_sweep_at ? fmtWhen(h.last_sweep_at) : 'never'}{h.next_sweep_at && ` · next ${fmtWhen(h.next_sweep_at)}`}
        {' '}<button className="link-btn" disabled={busy} onClick={sweep}>Check now</button>
      </p>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Flagged profiles <span className="badge">{h.flagged.length}</span>
          {h.flagged.length > 0 && <button className="link-btn danger" disabled={busy} onClick={purgeAll} style={{ float: 'right' }}>Purge all flagged</button>}
        </h3>
        <p className="small muted-text">Purging erases the customer profile, consent history and marketing, review and loyalty messages, and removes their phone and name from old bills. The bills and amounts stay for your accounts.</p>
        {h.flagged.length === 0 ? <p className="muted-text">Nothing flagged.</p> : (
          <table>
            <thead><tr><th>Customer</th><th>Visits</th><th>First</th><th>Last</th><th>Spent</th><th>Offers</th><th /></tr></thead>
            <tbody>
              {h.flagged.map((c) => (
                <tr key={c.id}>
                  <td>{c.name || '—'} <span className="muted-text small">{c.phone}</span></td>
                  <td>{c.visit_count}</td>
                  <td>{fmt(c.first_visit)}</td>
                  <td>{fmt(c.last_visit)}</td>
                  <td>₹{c.total_spend}</td>
                  <td className="small">{c.whatsapp_opt_in ? 'yes' : 'no'}</td>
                  <td><button className="link-btn danger" disabled={busy} onClick={() => purgeOne(c)}>Purge profile</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
