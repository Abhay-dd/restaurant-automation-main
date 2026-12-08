import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { financeApi, inr, todayIST } from '../api/services'
import { promptDialog } from '../components/Dialog'
import { toast } from '../components/Toast'

const CATEGORIES = { salary: 'Staff salary', electricity: 'Electricity bill', water: 'Water bill', rent: 'Rent', other: 'Other overhead' }
const SALARY_ROLES = { waiter: 'Waiter', kitchen: 'Cook / kitchen', cashier: 'Cashier', manager: 'Manager', other: 'Other staff' }
const monthOf = (d) => d.slice(0, 7)

// Blueprint §11 "Bills" module: overhead + utility bills that are subtracted in the net profit.
export default function Expenses() {
  const [month, setMonth] = useState(monthOf(todayIST()))
  const [rows, setRows] = useState([])
  const [form, setForm] = useState({ category: 'electricity', salary_role: 'waiter', amount: '', expense_date: todayIST(), note: '' })
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const range = () => {
    const [y, m] = month.split('-').map(Number)
    const last = new Date(Date.UTC(y, m, 0)).getUTCDate()
    return { start: `${month}-01`, end: `${month}-${String(last).padStart(2, '0')}` }
  }
  const load = () => financeApi.expenses(range()).then(setRows).catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [month])

  // Delete, then offer Undo (re-creates the same entry) instead of asking first.
  const remove = async (x) => {
    if (!await run(() => financeApi.deleteExpense(x.id))) return
    const again = { category: x.category, salary_role: x.salary_role, amount: x.amount, expense_date: x.expense_date, period_month: x.period_month, note: x.note }
    toast(`${CATEGORIES[x.category]} of ${inr(x.amount)} deleted.`, 'ok', { action: { label: 'Undo', run: () => run(() => financeApi.createExpense(again), 'Restored.') } })
  }
  const run = async (fn, ok) => {
    setError('')
    setInfo('')
    try {
      await fn()
      await load()
      if (ok) toast(ok)
      return true
    } catch (err) {
      setError(errorMessage(err))
      return false
    }
  }

  const add = async (e) => {
    e.preventDefault()
    const body = {
      category: form.category, amount: form.amount, expense_date: form.expense_date,
      period_month: monthOf(form.expense_date), note: form.note.trim() || null,
      salary_role: form.category === 'salary' ? form.salary_role : null,
    }
    const ok = await run(() => financeApi.createExpense(body), `${CATEGORIES[form.category]} of ₹${form.amount} saved.`)
    if (ok) {
      setForm({ ...form, amount: '', note: '' })
      if (monthOf(form.expense_date) !== month) setMonth(monthOf(form.expense_date))
    }
  }

  const edit = async (x) => {
    const amount = await promptDialog(`New amount for ${CATEGORIES[x.category]} (₹)`, x.amount)
    if (amount && amount !== x.amount) run(() => financeApi.updateExpense(x.id, { amount }), 'Amount updated.')
  }

  const total = (pred) => rows.filter(pred).reduce((s, x) => s + x.amount_paise, 0) / 100
  const salaries = Object.keys(SALARY_ROLES).map((r) => [r, total((x) => x.category === 'salary' && x.salary_role === r)]).filter(([, v]) => v)

  return (
    <>
      <h1>Expenses <small className="muted-text">· salaries, electricity, water, rent</small></h1>
      <form className="card form-grid" onSubmit={add}>
        <label className="field-inline"><span className="field-label">Category</span><select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
          {Object.entries(CATEGORIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select></label>
        {form.category === 'salary' && (
          <label className="field-inline"><span className="field-label">Role</span><select value={form.salary_role} onChange={(e) => setForm({ ...form, salary_role: e.target.value })}>
            {Object.entries(SALARY_ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></label>
        )}
        <label className="field-inline"><span className="field-label">Amount ₹</span><input inputMode="decimal" pattern="\d+(\.\d{1,2})?" required className="w-md"
     value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></label>
        <label className="field-inline"><span className="field-label">Date</span><input type="date" required value={form.expense_date} onChange={(e) => setForm({ ...form, expense_date: e.target.value })} /></label>
        <label className="field-inline"><span className="field-label">Note · optional</span><input placeholder={form.category === 'salary' ? 'Staff name / note' : 'Bill no. / note'} maxLength={200}
          value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
        <button>Save bill</button>
      </form>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}

      <div className="inline-form" style={{ marginBottom: 12 }}>
        <label>Month <input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} /></label>
      </div>
      <div className="grid">
        <div className="card stat"><span>{inr(total((x) => x.category === 'salary'))}</span>Salaries</div>
        <div className="card stat"><span>{inr(total((x) => x.category === 'electricity'))}</span>Electricity</div>
        <div className="card stat"><span>{inr(total((x) => x.category === 'water'))}</span>Water</div>
        <div className="card stat"><span>{inr(total((x) => ['rent', 'other'].includes(x.category)))}</span>Rent + other</div>
      </div>
      {salaries.length > 0 && (
        <p className="muted-text">Salaries by role: {salaries.map(([r, v]) => `${SALARY_ROLES[r]} ${inr(v)}`).join(' · ')}</p>
      )}
      <div className="card">
        {rows.length === 0 ? <p className="muted-text">No bills recorded for this month.</p> : (
          <table>
            <thead><tr><th>Date</th><th>Type</th><th>For</th><th>Amount</th><th>Note</th><th /></tr></thead>
            <tbody>
              {rows.map((x) => (
                <tr key={x.id}>
                  <td>{x.expense_date}</td>
                  <td>{CATEGORIES[x.category]}</td>
                  <td>{x.salary_role ? SALARY_ROLES[x.salary_role] : '—'}</td>
                  <td>{inr(x.amount)}</td>
                  <td className="small">{x.note || ''}</td>
                  <td className="actions">
                    <button className="link-btn" onClick={() => edit(x)}>Edit</button>
                    <button className="link-btn" onClick={() => remove(x)}>Delete</button>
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
