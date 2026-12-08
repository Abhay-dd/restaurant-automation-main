import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { engagementApi, SETTINGS_READONLY } from '../api/services'
import { useAuth } from '../context/AuthContext'
import { toast } from '../components/Toast'
import Loading from '../components/Loading'

const strip = (s) => Object.fromEntries(Object.entries(s).filter(([k]) => !SETTINGS_READONLY.includes(k)))

// Module 3 (Google review requests after a sale) + Module 4 (loyalty tiers with WhatsApp rewards).
export default function Engagement() {
  const { hasRole } = useAuth()
  const canEdit = hasRole('manager')
  const [s, setS] = useState(null)
  const [loyalty, setLoyalty] = useState(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => Promise.all([engagementApi.settings().then(setS), engagementApi.loyalty().then(setLoyalty)])
    .catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const set = (k) => (e) => setS({ ...s, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.type === 'number' ? Number(e.target.value) : e.target.value })
  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    setInfo('')
    try {
      setS(await engagementApi.save(strip({ ...s, review_url: s.review_url || null })))
      setLoyalty(await engagementApi.loyalty())
      toast('Saved.')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (!s) return error ? <p className="error">{error}</p> : <Loading label="Getting review and loyalty settings" lines={4} />
  const fieldset = { disabled: !canEdit }
  return (
    <>
      <h1>Reviews &amp; loyalty</h1>
      {!s.whatsapp_configured && <p className="error">WhatsApp is not set up yet: messages will show as “not sent” until the API key is saved on the WhatsApp API page.</p>}
      <form onSubmit={save}>
        <fieldset {...fieldset} className="card plain-fieldset">
          <h3 style={{ marginTop: 0 }}>Google review requests</h3>
          <p className="small muted-text">After a completed sale the customer gets one WhatsApp message with your Google review link, asking for a review with a photo. Everyone gets the same message, with no reward for reviewing (Google does not allow either).</p>
          <div className="inline-form">
            <label className="field-inline grow"><span className="field-label">Google review link</span><input type="url" placeholder="https://g.page/r/…/review" value={s.review_url || ''} onChange={set('review_url')} /></label>
            <label className="switch"><input type="checkbox" checked={s.review_enabled} onChange={set('review_enabled')} /> Send review requests</label>
          </div>
          <small className="muted-text">Find it in Google Business Profile → “Ask for reviews” → copy the link.</small>
          <label className="field-inline"><span className="field-label">Message · optional</span><textarea rows={2} maxLength={500} style={{ width: '100%', marginTop: 8 }} placeholder="Use {name} and {restaurant}. The link is added at the end."
      value={s.review_message || ''} onChange={set('review_message')} /></label>
          <div className="inline-form">
            <label>At most once every <input className="w-xs" type="number" min={1} max={365} value={s.review_every_days} onChange={set('review_every_days')} /> days per customer</label>
          </div>
          <div className="wa-preview small"><strong>Preview:</strong><br />{s.review_preview}</div>
        </fieldset>

        <fieldset {...fieldset} className="card plain-fieldset">
          <h3 style={{ marginTop: 0 }}>Loyalty tiers</h3>
          <div className="inline-form">
            <label className="switch"><input type="checkbox" checked={s.loyalty_enabled} onChange={set('loyalty_enabled')} /> Send tier rewards on WhatsApp</label>
            <label>Count visits in the last <input className="w-xs" type="number" min={30} max={365} value={s.loyalty_window_days} onChange={set('loyalty_window_days')} /> days</label>
          </div>
          <table>
            <thead><tr><th>Tier</th><th>Who</th><th>Reward when they reach it</th><th>Reward for staying in it</th></tr></thead>
            <tbody>
              {[['elite', 'Top 10% of customers, and at least'], ['regular', 'At least']].map(([t, who]) => (
                <tr key={t}>
                  <td><input className="w-sm" aria-label="Tier name" value={s[`${t}_label`]} onChange={set(`${t}_label`)} maxLength={30} /></td>
                  <td className="small">{who} <input className="w-xs" aria-label="Minimum visits" type="number" min={t === 'elite' ? 3 : 2} max={100} value={s[`${t}_min_visits`]} onChange={set(`${t}_min_visits`)} /> visits</td>
                  <td><textarea aria-label="Reward message when a customer reaches this tier" rows={2} maxLength={500} placeholder="e.g. Hi {name}, you are now {tier}! Free dessert on your next visit." value={s[`${t}_advance_message`] || ''} onChange={set(`${t}_advance_message`)} /></td>
                  <td><textarea aria-label="Reward message for staying in this tier" rows={2} maxLength={500} placeholder="optional" value={s[`${t}_maintain_message`] || ''} onChange={set(`${t}_maintain_message`)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="inline-form small">
            <label>“Staying” rewards at most every <input className="w-xs" type="number" min={7} max={365} value={s.maintain_every_days} onChange={set('maintain_every_days')} /> days</label>
            <span className="muted-text">Rewards go only to customers who agreed to WhatsApp offers. Use {'{name}'}, {'{tier}'}, {'{restaurant}'}. Empty message = no reward.</span>
          </div>
        </fieldset>
        {canEdit && <button disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>}
        {error && <p className="error">{error}</p>}
        {info && <p className="ok">{info}</p>}
      </form>

      {loyalty && (
        <div className="card" style={{ marginTop: 16 }}>
          <h3 style={{ marginTop: 0 }}>Customers by tier <small className="muted-text">· last {loyalty.window_days} days · {loyalty.rewards_sent_30d} rewards sent in 30 days</small></h3>
          <div className="stat-row">
            {['elite', 'regular', 'member'].map((t) => (
              <div key={t} className="stat"><strong>{loyalty.counts[t]}</strong><span>{loyalty.labels[t]}</span></div>
            ))}
          </div>
          <p className="small muted-text">{loyalty.labels.elite} now needs {loyalty.elite_needs}+ visits{loyalty.top_decile_visits != null && ` (top 10% = ${loyalty.top_decile_visits}+)`}; {loyalty.labels.regular} needs {loyalty.regular_needs}+.</p>
          {loyalty.customers.length > 0 && (
            <table>
              <thead><tr><th>Customer</th><th>Visits</th><th>Tier</th><th>Offers</th></tr></thead>
              <tbody>
                {loyalty.customers.slice(0, 100).map((c) => (
                  <tr key={c.id}>
                    <td>{c.name || '—'} <span className="muted-text small">{c.phone}</span></td>
                    <td>{c.visits}</td>
                    <td><span className={`badge tier-${c.tier}`}>{loyalty.labels[c.tier]}</span></td>
                    <td className="small">{c.whatsapp_opt_in ? 'yes' : 'no'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </>
  )
}
