import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { tablesApi } from '../api/services'
import { useAuth } from '../context/AuthContext'
import { confirmDialog, promptDialog } from '../components/Dialog'

// Blueprint §7.5 item 4 and §8: every table with its exact guest URL and a QR download (PNG for print, SVG).
export default function Tables() {
  const { session } = useAuth()
  const isManager = session.role === 'manager'
  const [tables, setTables] = useState([])
  const [count, setCount] = useState(5)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState('')

  const load = () => tablesApi.list().then(setTables).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const run = async (fn) => {
    setError('')
    setBusy(true)
    try {
      await fn()
      await load()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const addTables = (e) => {
    e.preventDefault()
    const n = Number(count)
    if (!Number.isInteger(n) || n < 1 || n > 200) return setError('Enter a number of tables between 1 and 200')
    run(() => tablesApi.bulk(n))
  }

  const localOnly = tables.some((t) => /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?\//.test(t.url))

  const download = async (t, format) => {
    setError('')
    try {
      const res = await tablesApi.qrBlob(t.id, format)
      const url = URL.createObjectURL(res.data)
      const a = document.createElement('a')
      a.href = url
      a.download = `${session.restaurant.slug}-${t.label}.${format}`
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const copy = async (t) => {
    try {
      await navigator.clipboard.writeText(t.url)
      setCopied(t.id)
      setTimeout(() => setCopied(''), 1500)
    } catch {
      await promptDialog('Copy this link', t.url)
    }
  }

  const regenerate = async (t) => {
    if (await confirmDialog(`Make a new QR for ${t.label}? The printed QR for this table will stop working.`)) {
      run(() => tablesApi.regenerate(t.id))
    }
  }

  return (
    <>
      <h1>Tables & QR codes</h1>
      {localOnly && (
        <div className="card warn">
          <strong>These QR codes only work on this computer.</strong> They point to <code>localhost</code>, and a phone that scans
          them cannot open that. Open this app using your computer's Wi-Fi address instead (when you run <code>npm run dev</code>, it
          shows as <em>Network: http://192.168.x.x:5173</em>). The links and QR codes then use that address, so phones on the same
          Wi-Fi can order. For a real deployment, set <code>PUBLIC_APP_URL</code> in <code>backend/.env</code> to your domain.
        </div>
      )}
      {isManager ? (
        <form className="card inline-form" onSubmit={addTables}>
          <span>Add</span>
          <input aria-label="Number of tables to add" type="number" min={1} max={200} value={count} onChange={(e) => setCount(e.target.value)} className="w-sm" />
          <button disabled={busy}>{busy ? 'Adding…' : 'Add tables'}</button>
          <small className="muted-text">Numbered after the highest existing table (T1, T2, …)</small>
        </form>
      ) : (
        <p className="muted-text">Tables and QR codes are managed by the restaurant manager.</p>
      )}
      {error && <p className="error">{error}</p>}
      <div className="card">
        {tables.length === 0 ? <p className="muted-text">No tables yet.{isManager && ' Add some above.'}</p> : (
          <table>
            <thead><tr><th>Table</th><th>Guest link (what the QR opens)</th><th>Status</th>{isManager && <th>QR code</th>}</tr></thead>
            <tbody>
              {tables.map((t) => (
                <tr key={t.id} className={t.active ? '' : 'muted'}>
                  <td><strong>{t.label}</strong></td>
                  <td className="url-cell">
                    <a href={t.url} target="_blank" rel="noreferrer">{t.url}</a>{' '}
                    <button className="link-btn" onClick={() => copy(t)}>{copied === t.id ? 'Copied ✓' : 'Copy'}</button>
                  </td>
                  <td><span className={`badge ${t.active ? 'badge-on' : 'badge-off'}`}>{t.active ? 'active' : 'inactive'}</span></td>
                  {isManager && (
                    <td className="actions">
                      <button onClick={() => download(t, 'png')}>Download QR (PNG)</button>
                      <button className="link-btn" onClick={() => download(t, 'svg')}>SVG</button>
                      <button className="link-btn" onClick={() => run(() => tablesApi.update(t.id, { active: !t.active }))}>
                        {t.active ? 'Deactivate' : 'Activate'}
                      </button>
                      <button className="link-btn" onClick={() => regenerate(t)}>New QR</button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <p className="muted-text small">
        QR links use the PUBLIC_APP_URL setting in backend/.env. Set it to your real domain (or this computer's
        network address) before printing, so guests' phones can open it.
      </p>
    </>
  )
}
