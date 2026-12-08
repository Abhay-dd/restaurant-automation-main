import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { billsApi, whatsappApi } from '../api/services'

const TICKS = { queued: '…', sent: '✓', delivered: '✓✓', read: '✓✓', failed: '✕', skipped: '–' }
const LABEL = { queued: 'sending', sent: 'sent', delivered: 'delivered', read: 'read', failed: 'failed', skipped: 'not sent (WhatsApp not set up)' }

// Cashier interface: today's automated WhatsApp bills with live delivery status (Meta webhooks). Bills only.
export default function BillWhatsAppFeed() {
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')

  const load = () => whatsappApi.billFeed().then((r) => { setRows(r); setError('') }).catch((err) => setError(errorMessage(err)))
  useEffect(() => {
    load()
    const id = setInterval(load, 10000)
    return () => clearInterval(id)
  }, [])

  const retry = async (r) => {
    try {
      await billsApi.sendWhatsApp(r.bill_id)
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const failed = rows.filter((r) => r.status === 'failed').length
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>WhatsApp bills today <small className="muted-text">· {rows.length} sent{failed > 0 && <span className="error"> · {failed} failed</span>}</small></h3>
      {error && <p className="error small">{error}</p>}
      {rows.length === 0 ? <p className="muted-text small">Bills with a customer phone number are sent here automatically.</p> : (
        <table>
          <thead><tr><th>Bill</th><th>Phone</th><th>Total</th><th>Status</th><th /></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.message_id}>
                <td>{r.bill_no}</td>
                <td>{r.phone}</td>
                <td>₹{r.total}</td>
                <td title={r.error || ''}>
                  <span className={`wa-tick wa-${r.status}`}>{TICKS[r.status]}</span> {LABEL[r.status]}
                  {r.error && <div className="small error">{r.error}</div>}
                </td>
                <td>{['failed', 'skipped'].includes(r.status) && <button className="link-btn" onClick={() => retry(r)}>Resend</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
