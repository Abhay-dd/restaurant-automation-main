import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { PORTION_LABEL, publicApi } from '../../api/services'

// The bill a customer opens from WhatsApp (no login). Looks like the printed receipt.
export default function PublicBill() {
  const { token } = useParams()
  const [bill, setBill] = useState(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => { publicApi.bill(token).then(setBill).catch(() => setMissing(true)) }, [token])

  if (missing) return <div className="guest center"><h2>We couldn't find this bill</h2><p className="muted-text">The link may be incomplete. Please ask the restaurant to send it again.</p></div>
  if (!bill) return <div className="guest"><div className="card"><div className="skeleton" style={{ height: 24, width: '60%' }} /><div className="skeleton" style={{ height: 120, marginTop: 16 }} /></div></div>
  return (
    <div className="guest">
      <div className="card receipt" style={{ marginTop: 24 }}>
        <div style={{ textAlign: 'center', marginBottom: 16 }}>
          <h2 style={{ margin: 0 }}>{bill.restaurant_name}</h2>
          <p className="muted-text small" style={{ margin: '4px 0 0' }}>
            Bill {bill.bill_no}{bill.table_label && ` · Table ${bill.table_label}`} · {new Date(bill.created_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}
          </p>
          {bill.voided && <p className="error small" style={{ justifyContent: 'center', marginTop: 12 }}>This bill was cancelled and is not valid.</p>}
        </div>
        <table>
          <tbody>
            {bill.lines.map((l, i) => (
              <tr key={i}><td>{l.quantity} × {l.name}{l.portion !== 'full' && <span className="muted-text"> ({PORTION_LABEL[l.portion]})</span>}</td><td>₹{l.line_total}</td></tr>
            ))}
            {bill.discount !== '0.00' && <tr><td>Discount</td><td>−₹{bill.discount}</td></tr>}
            <tr className="receipt-total"><td>Total</td><td>₹{bill.total}</td></tr>
          </tbody>
        </table>
        <p className="small muted-text" style={{ textAlign: 'center', marginTop: 16 }}>Paid by {bill.payment_mode.toUpperCase()} · Thank you for dining with us!</p>
        <a href={bill.pdf_url} target="_blank" rel="noreferrer" className="button-link" style={{ width: '100%' }}>Download PDF</a>
      </div>
    </div>
  )
}
