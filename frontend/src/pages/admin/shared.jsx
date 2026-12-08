import { formDialog, promptDialog } from '../../components/Dialog'

// Pieces used by both tabs (owner + settlement inputs, subscription editing). No chain logic here.
export const OWNER = { name: '', username: '', email: '', password: '' }
export const SETTLEMENT = { legal_name: '', gstin: '', billing_email: '', settlement_upi: '' }
export const blankToNull = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v === '' ? null : v]))

export function OwnerFields({ value, onChange, title = 'Owner' }) {
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value })
  return (
    <fieldset className="plain-fieldset inline-form">
      <strong className="full">{title}</strong>
      <label className="field-inline"><span className="field-label">Full name</span><input value={value.name} onChange={set('name')} required /></label>
      <label className="field-inline"><span className="field-label">Username</span><input value={value.username} onChange={set('username')} required /></label>
      <label className="field-inline"><span className="field-label">Email · optional</span><input type="email" value={value.email} onChange={set('email')} /></label>
      <label className="field-inline"><span className="field-label">Password</span><input placeholder="At least 8 characters" type="password" minLength={8} value={value.password} onChange={set('password')} required autoComplete="new-password" /></label>
    </fieldset>
  )
}

export function SettlementFields({ value, onChange }) {
  const set = (k) => (e) => onChange({ ...value, [k]: k === 'gstin' ? e.target.value.toUpperCase() : e.target.value })
  return (
    <fieldset className="plain-fieldset inline-form">
      <strong className="full">Billing &amp; settlement</strong>
      <label className="field-inline"><span className="field-label">Legal name</span><input value={value.legal_name} onChange={set('legal_name')} /></label>
      <label className="field-inline"><span className="field-label">GSTIN · optional</span><input placeholder="15 characters" value={value.gstin} onChange={set('gstin')} maxLength={15} pattern="\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]" title="15-character GSTIN" /></label>
      <label className="field-inline"><span className="field-label">Billing email</span><input type="email" value={value.billing_email} onChange={set('billing_email')} /></label>
      <label className="field-inline"><span className="field-label">Settlement UPI</span><input placeholder="name@bank" value={value.settlement_upi} onChange={set('settlement_upi')} /></label>
    </fieldset>
  )
}

export async function askSubscription(r) {
  const v = await formDialog(`Subscription for ${r.name}`, [
    { name: 'plan', label: 'Plan', value: r.subscription_plan || 'basic', placeholder: 'e.g. basic' },
    { name: 'paid', label: 'Paid until · optional', type: 'date', value: r.paid_until || '', hint: 'Leave empty to clear' },
    { name: 'note', label: 'Last payment note · optional', value: r.subscription_note || '', placeholder: 'e.g. UPI, 12 Dec' },
  ])
  if (!v) return null
  return { subscription_plan: v.plan.trim() || null, paid_until: v.paid || null, subscription_note: v.note.trim() || null }
}

export async function askStatus(item) {
  if (!item.active) return { active: true }
  const reason = await promptDialog(`Reason for stopping ${item.name}?`, 'Subscription unpaid')
  return reason === null ? null : { active: false, reason }
}

export const Status = ({ active }) => <span className={`badge ${active ? 'badge-on' : 'badge-stopped'}`}>{active ? 'active' : 'stopped'}</span>

export function Paid({ until }) {
  if (!until) return null
  return <div className={`small ${new Date(until) < new Date() ? 'error' : 'muted-text'}`}>paid until {until}</div>
}

// Guarded purge, step 2: typed confirmation. Step 1 (the bills ZIP download) is a plain link next to the button;
// the server refuses the purge without a download in the last 24 hours, and unless the tenant is stopped.
export async function askPurge(what, code) {
  const v = await formDialog(`Delete ${what} permanently`, [
    { name: 'confirm', label: `Type ${code} to confirm`, placeholder: code,
      hint: 'Deletes every order, bill, stock entry, customer and staff login of it for good. This cannot be undone. Download the bills ZIP first.' },
  ], { confirmLabel: 'Delete permanently', danger: true })
  return v ? v.confirm : null
}

export function PurgeActions({ exportUrl, onPurge }) {
  return (
    <>
      <a className="link-btn" href={exportUrl} download>Bills ZIP</a>
      <button className="link-btn danger" onClick={onPurge}>Delete permanently</button>
    </>
  )
}
