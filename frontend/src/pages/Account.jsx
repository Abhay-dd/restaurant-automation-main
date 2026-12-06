import { useState } from 'react'
import { errorMessage } from '../api/client'
import { authApi } from '../api/services'
import { useAuth } from '../context/AuthContext'

export default function Account() {
  const { session } = useAuth()
  const [form, setForm] = useState({ current: '', next: '' })
  const [msg, setMsg] = useState({ ok: '', error: '' })

  const submit = async (e) => {
    e.preventDefault()
    try {
      await authApi.changePassword(form.current, form.next)
      setForm({ current: '', next: '' })
      setMsg({ ok: 'Password changed. Other devices have been signed out.', error: '' })
    } catch (err) {
      setMsg({ ok: '', error: errorMessage(err) })
    }
  }

  return (
    <>
      <h1>Account</h1>
      <div className="card">
        <p><strong>{session.user.name}</strong> · {session.role.replace('_', ' ')}</p>
        <p className="muted-text">{session.user.email || session.user.phone || ''}</p>
      </div>
      <form className="card login-card" onSubmit={submit}>
        <h3>Change password</h3>
        <label>Current password
          <input type="password" value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} required />
        </label>
        <label>New password (8+ characters)
          <input type="password" value={form.next} minLength={8} onChange={(e) => setForm({ ...form, next: e.target.value })} required />
        </label>
        {msg.error && <p className="error">{msg.error}</p>}
        {msg.ok && <p className="ok">{msg.ok}</p>}
        <button>Change password</button>
      </form>
    </>
  )
}
