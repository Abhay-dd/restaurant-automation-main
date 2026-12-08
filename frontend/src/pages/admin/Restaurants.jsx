import { useEffect, useState } from 'react'
import { errorMessage } from '../../api/client'
import { adminApi, fmtWhen } from '../../api/services'
import Chains from './Chains'
import Independents from './Independents'

// Super admin restaurant management, split into two separate tabs: chains and independent venues.
export default function Restaurants() {
  const [tab, setTab] = useState(() => sessionStorage.getItem('admin-tab') || 'chains')
  const choose = (t) => { setTab(t); sessionStorage.setItem('admin-tab', t) }
  return (
    <>
      <h1>Restaurants</h1>
      <KeyAlerts />
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'chains'} className={tab === 'chains' ? 'tab tab-on' : 'tab'} onClick={() => choose('chains')}>Enterprise Chains</button>
        <button role="tab" aria-selected={tab === 'independents'} className={tab === 'independents' ? 'tab tab-on' : 'tab'} onClick={() => choose('independents')}>Independent Venues</button>
      </div>
      {tab === 'chains' ? <Chains /> : <Independents />}
      <AuditLog />
    </>
  )
}

// WhatsApp keys Meta stopped accepting: sending is paused for these chains / venues until a manager fixes it.
function KeyAlerts() {
  const [rows, setRows] = useState([])
  useEffect(() => {
    const load = () => adminApi.alerts().then(setRows).catch(() => {})
    load()
    const t = setInterval(load, 60000)
    return () => clearInterval(t)
  }, [])
  if (!rows.length) return null
  return (
    <p className="error" role="alert">
      <strong>WhatsApp paused for {rows.length} {rows.length === 1 ? 'tenant' : 'tenants'}: the API key stopped working.</strong>
      {rows.map((a) => (
        <span key={a.group_id} className="alert-line">
          {a.name} ({a.kind === 'chain' ? `chain: ${a.restaurants.join(', ')}` : 'independent venue'}) · since {fmtWhen(a.failing_since)} · {a.reason}
        </span>
      ))}
      <small className="alert-line">Their managers and owners see the same alert and can re-enter a key on the WhatsApp API Configuration page.</small>
    </p>
  )
}

function AuditLog() {
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  useEffect(() => { adminApi.audit({ limit: 20 }).then(setRows).catch((err) => setError(errorMessage(err))) }, [])
  return (
    <details className="card">
      <summary><strong>Audit log</strong> <small className="muted-text">· last 20 platform actions</small></summary>
      {error && <p className="error">{error}</p>}
      <table>
        <thead><tr><th>When</th><th>Action</th><th>What</th><th>Detail</th></tr></thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id}>
              <td>{fmtWhen(a.created_at)}</td>
              <td>{a.action.replaceAll('_', ' ')}</td>
              <td>{a.entity}</td>
              <td className="small">{Object.entries(a.detail).filter(([, v]) => v !== '' && v != null).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join(' · ') || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}
