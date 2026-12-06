import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { staffApi } from '../api/services'
import { useAuth } from '../context/AuthContext'

const ALL_ROLES = ['waiter', 'kitchen', 'cashier', 'manager', 'owner']
const MANAGER_ROLES = ['waiter', 'kitchen', 'cashier']
const EMPTY = { name: '', username: '', password: '', role: 'waiter', phone: '' }

export default function Staff() {
  const { session } = useAuth()
  const [staff, setStaff] = useState([])
  const [form, setForm] = useState(EMPTY)
  const [error, setError] = useState('')
  const manageable = session.role === 'owner' ? ALL_ROLES : MANAGER_ROLES
  const canManage = (s) => manageable.includes(s.role)
  const isMe = (s) => s.user_id === session.user.id

  const load = () => staffApi.list().then(setStaff)
  useEffect(() => { load() }, [])

  const run = async (fn) => {
    setError('')
    try {
      await fn()
      await load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const add = (e) => {
    e.preventDefault()
    run(async () => {
      await staffApi.create({ ...form, phone: form.phone || null })
      setForm(EMPTY)
    })
  }

  const resetPassword = (s) => {
    const password = window.prompt(`New password for ${s.name} (min 8 characters)`)
    if (password) run(() => staffApi.resetPassword(s.user_id, password))
  }

  const onFloor = staff.filter((s) => s.on_duty).length

  return (
    <>
      <h1>Staff <small className="muted-text">· {onFloor} on the floor now</small></h1>
      <form className="card inline-form" onSubmit={add}>
        <input placeholder="Full name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
        <input placeholder="Username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} required />
        <input placeholder="Phone (optional)" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
        <input type="password" placeholder="Password (8+)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required minLength={8} />
        <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          {manageable.map((r) => <option key={r}>{r}</option>)}
        </select>
        <button>Add staff</button>
      </form>
      {error && <p className="error">{error}</p>}
      <div className="card">
        <table>
          <thead>
            <tr><th>Name</th><th>Username</th><th>Phone</th><th>Role</th><th>Online</th><th>Active</th><th /></tr>
          </thead>
          <tbody>
            {staff.map((s) => (
              <tr key={s.user_id} className={s.active ? '' : 'muted'}>
                <td>{s.name}{isMe(s) && <small> (you)</small>}</td>
                <td>{s.username}</td>
                <td>{s.phone || '—'}</td>
                <td>
                  {canManage(s) && !isMe(s) ? (
                    <select value={s.role} onChange={(e) => run(() => staffApi.update(s.user_id, { role: e.target.value }))}>
                      {manageable.map((r) => <option key={r}>{r}</option>)}
                    </select>
                  ) : s.role}
                </td>
                <td>
                  <label className="switch" title={s.on_duty ? 'Online' : 'Offline'}>
                    <input type="checkbox" checked={s.on_duty} disabled={!canManage(s) || !s.active}
                      onChange={() => run(() => staffApi.setDuty(s.user_id, !s.on_duty))} />
                    <span className={`badge ${s.on_duty ? 'badge-on' : 'badge-off'}`}>{s.on_duty ? 'online' : 'offline'}</span>
                  </label>
                </td>
                <td>
                  <input type="checkbox" checked={s.active} disabled={!canManage(s) || isMe(s)}
                    onChange={() => run(() => staffApi.update(s.user_id, { active: !s.active }))} />
                </td>
                <td>{canManage(s) && <button className="link-btn" onClick={() => resetPassword(s)}>Reset password</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
