import { useEffect, useState } from 'react'
import { errorMessage } from '../../api/client'
import { adminApi } from '../../api/services'
import { askPurge, askStatus, askSubscription, blankToNull, OWNER, OwnerFields, Paid, PurgeActions, SETTLEMENT, SettlementFields, Status } from './shared'
import { promptDialog } from '../../components/Dialog'
import { toast } from '../../components/Toast'

const VENUE = { name: '', slug: '', phone: '', address: '' }

// Independent single-entity restaurants: one venue, one owner, direct settlement. No chain or outlet fields.
export default function Independents() {
  const [rows, setRows] = useState([])
  const [venue, setVenue] = useState(VENUE)
  const [owner, setOwner] = useState(OWNER)
  const [settle, setSettle] = useState(SETTLEMENT)
  const [open, setOpen] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const load = () => adminApi.independents().then(setRows).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const run = async (fn, done) => {
    setError('')
    setInfo('')
    try {
      await fn()
      if (done) toast(done)
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  const create = (e) => {
    e.preventDefault()
    run(async () => {
      await adminApi.createIndependent({ ...blankToNull(venue), ...blankToNull(settle), owner: blankToNull(owner) })
      setVenue(VENUE)
      setOwner(OWNER)
      setSettle(SETTLEMENT)
      setOpen(false)
    }, 'Venue registered.')
  }
  const update = (r, body) => body && run(() => adminApi.updateIndependent(r.id, body))
  const editSettlement = async (r) => {
    const upi = await promptDialog(`Settlement UPI for ${r.name}`, r.settlement_upi || '')
    if (upi === null) return
    const email = await promptDialog('Billing email', r.billing_email || '')
    if (email === null) return
    update(r, { settlement_upi: upi || null, billing_email: email || null })
  }
  const resetOwner = async (r) => {
    const password = await promptDialog(`New owner password for ${r.name} (min 8 characters)`)
    if (password) run(() => adminApi.resetOwnerPassword(r.id, password), 'Owner password reset.')
  }
  const setV = (k) => (e) => setVenue({ ...venue, [k]: e.target.value })

  return (
    <>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}
      {!open ? <button onClick={() => setOpen(true)}>+ Register independent restaurant</button> : (
        <form className="card" onSubmit={create}>
          <h3 style={{ marginTop: 0 }}>Independent single-entity restaurant</h3>
          <fieldset className="plain-fieldset inline-form">
            <strong className="full">Venue</strong>
            <label className="field-inline"><span className="field-label">Restaurant name</span><input value={venue.name} onChange={setV('name')} required /></label>
            <label className="field-inline"><span className="field-label">Restaurant code</span><input placeholder="e.g. dosa-corner" value={venue.slug} onChange={setV('slug')} required pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label>
            <label className="field-inline"><span className="field-label">Phone</span><input value={venue.phone} onChange={setV('phone')} /></label>
            <label className="field-inline grow"><span className="field-label">Address</span><input value={venue.address} onChange={setV('address')} /></label>
          </fieldset>
          <OwnerFields value={owner} onChange={setOwner} />
          <SettlementFields value={settle} onChange={setSettle} />
          <button>Register venue</button> <button type="button" className="link-btn" onClick={() => setOpen(false)}>Cancel</button>
        </form>
      )}
      <div className="card">
        {rows.length === 0 ? <p className="muted-text">No independent venues yet. Add a single restaurant that is not part of a chain.</p> : (
          <table>
            <thead><tr><th>Venue</th><th>Owner</th><th>Settlement</th><th>Subscription</th><th>Status</th><th /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}<div className="small"><code>{r.slug}</code>{r.address && ` · ${r.address}`}</div></td>
                  <td>{r.owner_name || '—'}<div className="small muted-text">{r.owner_username}{r.owner_email && ` · ${r.owner_email}`}</div></td>
                  <td className="small">{r.legal_name || '—'}{r.gstin && <div>GSTIN {r.gstin}</div>}{r.settlement_upi && <div>UPI {r.settlement_upi}</div>}</td>
                  <td>{r.subscription_plan || '—'}<Paid until={r.paid_until} /></td>
                  <td><Status active={r.active} />{r.status_reason && !r.active && <div className="small muted-text">{r.status_reason}</div>}</td>
                  <td className="actions">
                    <button className={r.active ? 'danger' : ''} onClick={async () => update(r, await askStatus(r))}>{r.active ? 'Force-stop' : 'Activate'}</button>
                    <button className="link-btn" onClick={async () => update(r, await askSubscription(r))}>Subscription</button>
                    <button className="link-btn" onClick={() => editSettlement(r)}>Settlement</button>
                    <button className="link-btn" onClick={() => resetOwner(r)}>Reset owner password</button>
                    {!r.active && <PurgeActions exportUrl={adminApi.restaurantExportUrl(r.id)} onPurge={async () => {
                      const confirm = await askPurge(r.name, r.slug)
                      if (confirm !== null) run(() => adminApi.purgeRestaurant(r.id, confirm), `${r.name} was deleted permanently.`)
                    }} />}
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
