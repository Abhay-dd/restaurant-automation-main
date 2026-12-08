import { useState } from 'react'
import { errorMessage } from '../api/client'
import { authApi } from '../api/services'
import { useAuth } from '../context/AuthContext'

export default function Account() {
  const { session, refreshSession } = useAuth()
  const [profile, setProfile] = useState({ name: session.user.name, phone: session.user.phone || '' })
  const [form, setForm] = useState({ current: '', next: '' })
  const [msg, setMsg] = useState({ ok: '', error: '' })
  const [pmsg, setPmsg] = useState({ ok: '', error: '' })

  const saveProfile = async (e) => {
    e.preventDefault()
    try {
      const s = await authApi.updateMe({ name: profile.name, phone: profile.phone || null })
      refreshSession(s)
      setProfile({ name: s.user.name, phone: s.user.phone || '' }) // show what the server stored
      setPmsg({ ok: 'Profile saved.', error: '' })
    } catch (err) {
      setPmsg({ ok: '', error: errorMessage(err) })
    }
  }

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
      <h1>My account</h1>
      <div className="card">
        <p><strong>{session.user.name}</strong> · {session.role.replace('_', ' ')}{session.restaurant && ` · ${session.restaurant.name}`}</p>
        <p className="muted-text">{session.user.email || ''}</p>
      </div>
      <form className="card login-card" onSubmit={saveProfile}>
        <h3>Profile</h3>
        <label>Name
          <input value={profile.name} onChange={(e) => setProfile({ ...profile, name: e.target.value })} required maxLength={120} />
        </label>
        <label>Phone (also works as your login)
          <input value={profile.phone} onChange={(e) => setProfile({ ...profile, phone: e.target.value })} placeholder="10-digit mobile" />
        </label>
        {pmsg.error && <p className="error">{pmsg.error}</p>}
        {pmsg.ok && <p className="ok">{pmsg.ok}</p>}
        <button>Save profile</button>
      </form>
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
