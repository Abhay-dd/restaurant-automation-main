import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { staffApi, whatsappApi } from '../api/services'
import { useAuth } from '../context/AuthContext'
import { confirmDialog } from '../components/Dialog'
import { toast } from '../components/Toast'
import Loading from '../components/Loading'
import Icon from '../components/Icon'

const ROLES = { waiter: 'Waiters', kitchen: 'Kitchen', cashier: 'Cashiers' }
const WA = { queued: 'sending…', sent: '✓ sent', delivered: '✓✓ delivered', read: '✓✓ read', failed: '✕ failed', skipped: '– not sent' }
const when = (t) => new Date(t).toLocaleString('en-IN', { hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short' })

// WhatsApp API Configuration: the one place for WhatsApp. 1) the chain's API key (single source of truth for every
// message), 2) where messages go (bills -> cashier terminal; directives -> staff by rules), 3) send a directive.
export default function WhatsAppConfig() {
  const { hasRole } = useAuth()
  const isManager = hasRole('manager')
  return (
    <>
      <h1>WhatsApp API Configuration</h1>
      <ApiKey />
      <Routing />
      {isManager && <ManagerDirectives />}
    </>
  )
}

function ApiKey() {
  const [cfg, setCfg] = useState(null)
  const [key, setKey] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [checks, setChecks] = useState(null)

  useEffect(() => { whatsappApi.config().then(setCfg).catch((err) => setError(errorMessage(err))) }, [])

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    setInfo('')
    try {
      const c = await whatsappApi.saveKey(key)
      setCfg(c)
      setChecks(c.checks || null)
      setKey('')
      setShow(false)
      toast(`Key saved. Sending from ${c.display_phone_number || c.phone_number_id}${c.verified_name ? ` (${c.verified_name})` : ''}.`)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  const checkNow = async () => {
    setBusy(true)
    setError('')
    try {
      const c = await whatsappApi.checkKey()
      setCfg(c)
      if (c.health === 'ok' && !c.last_check_error) toast('Key checked with Meta: working. WhatsApp sending is on.')
      else if (c.health === 'ok') setError(`Could not reach Meta just now (${c.last_check_error}). The key was not changed; try again later.`)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }
  const remove = async () => {
    if (!await confirmDialog('Remove the WhatsApp key? Every restaurant in the chain stops sending WhatsApp messages.')) return
    try {
      await whatsappApi.removeKey()
      setCfg(await whatsappApi.config())
      toast('Key removed.')
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  if (!cfg) return error ? <p className="error">{error}</p> : <Loading label="Checking the WhatsApp connection" />
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>API key <small className="muted-text">· used by every restaurant in {cfg.chain_name}</small></h3>
      {cfg.configured && cfg.health === 'failing' && (
        <p className="error" role="alert">
          <strong>WhatsApp is paused for every restaurant in {cfg.chain_name}.</strong> Meta stopped accepting this key
          {cfg.failing_since && <> on {when(cfg.failing_since)}</>}: {cfg.failure_reason}. Bills, campaigns, staff messages and review requests are
          stored but not sent. Paste a working key below, or use Check now if the problem is fixed on Meta's side.
        </p>
      )}
      {cfg.configured ? (
        <p>
          {cfg.health === 'failing' ? <span className="badge badge-stopped">paused</span> : <span className="badge badge-on">connected</span>} Key <code>{cfg.key_hint}</code> · sending from <strong>{cfg.display_phone_number || cfg.phone_number_id}</strong>
          {cfg.verified_name && <> ({cfg.verified_name})</>}
          <br /><small className="muted-text">Saved {when(cfg.updated_at)}{cfg.updated_by && ` by ${cfg.updated_by}`}. The key is stored encrypted and is never shown again.
            {' '}{cfg.checked_at ? `Last checked with Meta ${when(cfg.checked_at)}; checked again every 6 hours.` : 'It is checked with Meta every 6 hours.'}</small>
        </p>
      ) : <p><span className="badge badge-stopped">not set</span> WhatsApp bills, campaigns and directives are not sent until a key is saved.</p>}
      <form className="inline-form" onSubmit={save} autoComplete="off">
        <input aria-label="WhatsApp Cloud API key" type={show ? 'text' : 'password'} placeholder={cfg.configured ? 'Paste a new key to replace it' : 'Paste the WhatsApp Cloud API key'}
          value={key} onChange={(e) => setKey(e.target.value)} className="grow" autoComplete="new-password" spellCheck={false} />
        <button type="button" className="link-btn" onClick={() => setShow(!show)}>{show ? 'Hide' : 'Show'}</button>
        <button disabled={busy || key.trim().length < 20}>{busy ? 'Checking with Meta…' : 'Save key'}</button>
        {cfg.configured && <button type="button" className="secondary" disabled={busy} onClick={checkNow}>Check now</button>}
        {cfg.configured && <button type="button" className="link-btn" onClick={remove}>Remove</button>}
      </form>
      {checks && (
        <ul className="check-list" aria-label="Checks the key passed">
          {checks.map((c) => <li key={c}><Icon name="check" size={16} /> {c}</li>)}
        </ul>
      )}
      <small className="muted-text">Use a permanent System User token from Meta Business Settings with the whatsapp_business_messaging permission. The business number is found from the key automatically.</small>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}
      <details style={{ marginTop: 8 }}>
        <summary className="small">Delivery receipts (webhook)</summary>
        <p className="small">In the Meta app → WhatsApp → Configuration, set the callback URL to <code>{cfg.webhook.callback_url}</code>, use the verify token from the server settings and subscribe to <code>messages</code>.
          {' '}{cfg.webhook.verify_token_set && cfg.webhook.app_secret_set ? <span className="ok">Server is ready for webhooks.</span>
            : <span className="error">The server administrator still needs to set WHATSAPP_VERIFY_TOKEN and WHATSAPP_APP_SECRET.</span>}</p>
      </details>
    </div>
  )
}

function Routing() {
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Where messages go</h3>
      <table>
        <tbody>
          <tr><td><strong>Bill summaries</strong></td><td>Sent to the customer after payment; delivery status appears only on the <strong>cashier terminal</strong> (POS).</td></tr>
          <tr><td><strong>Staff directives</strong></td><td>Sent by the manager to staff chosen by rules below; each person sees only their own in the app.</td></tr>
          <tr><td><strong>Campaigns</strong></td><td>Sent from Marketing to customers who agreed to messages.</td></tr>
        </tbody>
      </table>
      <small className="muted-text">Each message belongs to exactly one of these; bill data never appears in staff or campaign messages.</small>
    </div>
  )
}

const EMPTY = { message: '', priority: 'normal', target_roles: [], target_user_ids: [], on_duty_only: true, send_whatsapp: true, rule_id: '' }

function ManagerDirectives() {
  const [staff, setStaff] = useState([])
  const [rules, setRules] = useState([])
  const [form, setForm] = useState(EMPTY)
  const [ruleName, setRuleName] = useState('')
  const [preview, setPreview] = useState(null)
  const [sent, setSent] = useState([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [busy, setBusy] = useState(false)

  const loadSent = () => whatsappApi.directives().then(setSent).catch((err) => setError(errorMessage(err)))
  const loadRules = () => whatsappApi.rules().then(setRules).catch((err) => setError(errorMessage(err)))
  useEffect(() => {
    staffApi.list().then((s) => setStaff(s.filter((x) => ['waiter', 'kitchen', 'cashier'].includes(x.role) && x.active)))
      .catch((err) => setError(errorMessage(err)))
    loadRules()
    loadSent()
    const id = setInterval(loadSent, 15000)
    return () => clearInterval(id)
  }, [])

  const body = () => {
    const b = { ...form, message: form.message || 'preview' }
    if (!b.rule_id) delete b.rule_id
    return b
  }
  useEffect(() => {
    setPreview(null)
    if (!form.rule_id && !form.target_roles.length && !form.target_user_ids.length) return undefined
    const t = setTimeout(() => { whatsappApi.preview(body()).then(setPreview).catch(() => setPreview(null)) }, 300)
    return () => clearTimeout(t)
  }, [form.rule_id, form.target_roles, form.target_user_ids, form.on_duty_only, form.send_whatsapp])

  const toggle = (k, v) => setForm((f) => ({ ...f, rule_id: '', [k]: f[k].includes(v) ? f[k].filter((x) => x !== v) : [...f[k], v] }))
  const useRule = (id) => {
    const r = rules.find((x) => x.id === id)
    setForm((f) => (r ? { ...f, rule_id: id, target_roles: r.target_roles, target_user_ids: r.target_user_ids, on_duty_only: r.on_duty_only } : { ...f, rule_id: '' }))
  }

  const saveRule = async () => {
    setError('')
    try {
      const r = await whatsappApi.createRule({ name: ruleName.trim(), target_roles: form.target_roles, target_user_ids: form.target_user_ids, on_duty_only: form.on_duty_only })
      setRuleName('')
      await loadRules()
      setForm((f) => ({ ...f, rule_id: r.id }))
    } catch (err) {
      setError(errorMessage(err))
    }
  }
  const deleteRule = async (r) => {
    try {
      await whatsappApi.deleteRule(r.id)
      if (form.rule_id === r.id) setForm((f) => ({ ...f, rule_id: '' }))
      loadRules()
      toast(`Rule "${r.name}" deleted.`, 'ok', { action: { label: 'Undo', run: () => whatsappApi.createRule({ name: r.name, target_roles: r.target_roles, target_user_ids: r.target_user_ids, on_duty_only: r.on_duty_only })
        .then(loadRules).catch((err) => setError(errorMessage(err))) } })
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const send = async (e) => {
    e.preventDefault()
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const b = { ...form }
      if (!b.rule_id) delete b.rule_id
      const d = await whatsappApi.sendDirective(b)
      toast(`Sent to ${d.recipients.length} ${d.recipients.length === 1 ? 'person' : 'people'}.`)
      setForm((f) => ({ ...f, message: '', priority: 'normal' }))
      setTimeout(loadSent, 1500)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const ruleText = (r) => [
    ...r.target_roles.map((x) => `all ${ROLES[x].toLowerCase()}`),
    ...r.target_user_ids.map((id) => staff.find((s) => s.user_id === id)?.name || 'former staff'),
  ].join(', ') + (r.on_duty_only ? ' · on duty only' : '')

  return (
    <>
      <div className="card">
        <h3 style={{ marginTop: 0 }}>Routing rules <small className="muted-text">· saved groups of recipients</small></h3>
        {rules.length === 0 ? <p className="muted-text small">No rules yet. Pick recipients below and save them as a rule.</p> : (
          <table><tbody>
            {rules.map((r) => (
              <tr key={r.id}><td><strong>{r.name}</strong></td><td className="small">{ruleText(r)}</td>
                <td><button className="link-btn" onClick={() => useRule(r.id)}>Use</button> <button className="link-btn" onClick={() => deleteRule(r)}>Delete</button></td></tr>
            ))}
          </tbody></table>
        )}
      </div>

      <form className="card" onSubmit={send}>
        <h3 style={{ marginTop: 0 }}>Send a directive to staff</h3>
        <textarea aria-label="Directive message" rows={3} maxLength={1000} required minLength={2} style={{ width: '100%' }}
          placeholder="e.g. Prep 2 kg onions before 6 pm / Table 4 is a VIP booking at 8"
          value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} />
        <div className="inline-form">
          <strong>Rule</strong>
          <select aria-label="Recipient rule" value={form.rule_id} onChange={(e) => useRule(e.target.value)}>
            <option value="">— choose recipients by hand —</option>
            {rules.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
        <div className="inline-form">
          <strong>Send to</strong>
          {Object.entries(ROLES).map(([r, label]) => (
            <label key={r} className="switch"><input type="checkbox" checked={form.target_roles.includes(r)} onChange={() => toggle('target_roles', r)} /> All {label}</label>
          ))}
        </div>
        <div className="inline-form">
          <strong>or these people</strong>
          {staff.map((s) => (
            <button type="button" key={s.user_id} className={form.target_user_ids.includes(s.user_id) ? 'chip chip-on' : 'chip'}
              onClick={() => toggle('target_user_ids', s.user_id)}>{s.name} · {s.role}{s.on_duty ? ' ●' : ''}</button>
          ))}
        </div>
        <div className="inline-form">
          <label className="switch"><input type="checkbox" checked={form.on_duty_only} onChange={(e) => setForm({ ...form, rule_id: '', on_duty_only: e.target.checked })} /> Only people on duty now</label>
          <label className="switch"><input type="checkbox" checked={form.send_whatsapp} onChange={(e) => setForm({ ...form, send_whatsapp: e.target.checked })} /> Also send on WhatsApp</label>
          <label className="switch"><input type="checkbox" checked={form.priority === 'urgent'} onChange={(e) => setForm({ ...form, priority: e.target.checked ? 'urgent' : 'normal' })} /> Urgent</label>
          <button disabled={busy || !preview?.recipients.length}>{busy ? 'Sending…' : 'Send'}</button>
        </div>
        {!form.rule_id && (form.target_roles.length > 0 || form.target_user_ids.length > 0) && (
          <div className="inline-form">
            <label className="field-inline"><span className="field-label">Save as a rule · optional</span><input placeholder="e.g. Evening kitchen" maxLength={80} value={ruleName} onChange={(e) => setRuleName(e.target.value)} /></label>
            <button type="button" className="link-btn" disabled={ruleName.trim().length < 2} onClick={saveRule}>Save rule</button>
          </div>
        )}
        {preview && (
          <p className="small">
            {preview.recipients.length === 0 ? <span className="error">Nobody matches right now.</span>
              : <>Reaches <strong>{preview.recipients.map((r) => r.name).join(', ')}</strong>{form.send_whatsapp && ` · ${preview.whatsapp} on WhatsApp`}</>}
            {form.send_whatsapp && preview.recipients.some((r) => !r.has_phone) && <span className="muted-text"> (no phone: {preview.recipients.filter((r) => !r.has_phone).map((r) => r.name).join(', ')}, app only)</span>}
          </p>
        )}
        {error && <p className="error">{error}</p>}
        {info && <p className="ok">{info}</p>}
      </form>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Sent directives</h3>
        {sent.length === 0 ? <p className="muted-text">No directives sent yet. Instructions you send to staff appear here with who has read them.</p> : (
          <table>
            <thead><tr><th>Sent</th><th>Directive</th><th>People</th></tr></thead>
            <tbody>
              {sent.map((d) => (
                <tr key={d.id}>
                  <td className="small">{when(d.created_at)}</td>
                  <td>{d.priority === 'urgent' && <span className="badge badge-stopped">urgent</span>} {d.message}</td>
                  <td className="small">
                    {d.recipients.map((r) => (
                      <div key={r.user_id}>
                        {r.name} <span className="muted-text">({r.role})</span> · {r.acknowledged_at ? <span className="ok">done</span> : 'not yet'}
                        {r.whatsapp_status && <span className={`wa-${r.whatsapp_status} badge`} title={r.whatsapp_error || ''}>{WA[r.whatsapp_status]}</span>}
                      </div>
                    ))}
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
