import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { fmtWhen, staffApi } from '../api/services'
import { useAuth } from '../context/AuthContext'
import { promptDialog } from '../components/Dialog'
import { toast } from '../components/Toast'

// Blueprint §3.2: Owner creates Managers (and can manage floor staff); Manager creates Cashier, Kitchen, Waiter.
const FLOOR_ROLES = ['waiter', 'kitchen', 'cashier']
const OWNER_ROLES = ['manager', ...FLOOR_ROLES]

export default function Staff() {
  const { session } = useAuth()
  const manageable = session.role === 'owner' ? OWNER_ROLES : FLOOR_ROLES
  const empty = { name: '', username: '', password: '', role: manageable[manageable.length - 1], phone: '' }
  const [staff, setStaff] = useState([])
  const [shifts, setShifts] = useState([])
  const [form, setForm] = useState(empty)
  const [editing, setEditing] = useState(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [pending, setPending] = useState({}) // user_id -> true while a switch is saving

  const canManage = (s) => manageable.includes(s.role)
  const canToggle = (s) => FLOOR_ROLES.includes(s.role) && s.active
  const isMe = (s) => s.user_id === session.user.id

  const load = () =>
    Promise.all([staffApi.list().then(setStaff), staffApi.shifts({ limit: 15 }).then(setShifts)])
      .catch((err) => setError(errorMessage(err)))
  useEffect(() => { load() }, [])

  const run = async (fn, okMessage) => {
    setError('')
    setInfo('')
    try {
      await fn()
      await load()
      if (okMessage) toast(okMessage)
      return true
    } catch (err) {
      setError(errorMessage(err))
      await load() // show the real server state, never a stale optimistic one
      return false
    }
  }

  // Switches update the screen at once, then the server; on failure the list is reloaded from the server.
  const patchRow = (id, change) => setStaff((list) => list.map((s) => (s.user_id === id ? { ...s, ...change } : s)))
  const toggle = async (s, change, call) => {
    patchRow(s.user_id, change)
    setPending((p) => ({ ...p, [s.user_id]: true }))
    try {
      const saved = await call()
      patchRow(s.user_id, saved)
      staffApi.shifts({ limit: 15 }).then(setShifts)
      setError('')
      return true
    } catch (err) {
      setError(errorMessage(err))
      await load()
      return false
    } finally {
      setPending((p) => ({ ...p, [s.user_id]: false }))
    }
  }

  const add = async (e) => {
    e.preventDefault()
    const ok = await run(() => staffApi.create({ ...form, phone: form.phone || null }), `${form.name} added. They can log in now.`)
    if (ok) setForm(empty)
  }

  const saveEdit = async (e) => {
    e.preventDefault()
    const ok = await run(
      () => staffApi.update(editing.user_id, { name: editing.name, phone: editing.phone || null }),
      'Saved.',
    )
    if (ok) setEditing(null)
  }

  const resetPassword = async (s) => {
    const password = await promptDialog(`New password for ${s.name} (min 8 characters)`)
    if (!password) return
    if (password.length < 8) return setError('Password must be at least 8 characters')
    run(() => staffApi.resetPassword(s.user_id, password), `Password reset for ${s.name}. Their other sessions were signed out.`)
  }

  const onFloor = staff.filter((s) => s.on_duty).length

  return (
    <>
      <h1>Staff <small className="muted-text">· {onFloor} on the floor now</small></h1>
      <form className="card form-grid" onSubmit={add}>
        <label className="field-inline"><span className="field-label">Full name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
        <label className="field-inline"><span className="field-label">Username</span><input placeholder="e.g. ravi" value={form.username} pattern="[a-zA-Z0-9._\-]{3,40}" title="3-40 letters, numbers, . _ -"
     onChange={(e) => setForm({ ...form, username: e.target.value })} required /></label>
        <label className="field-inline"><span className="field-label">Phone · optional</span><input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></label>
        <label className="field-inline"><span className="field-label">Password</span><input type="password" placeholder="At least 8 characters" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required minLength={8} /></label>
        <label className="field-inline"><span className="field-label">Role</span><select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          {manageable.map((r) => <option key={r}>{r}</option>)}
        </select></label>
        <button>Add staff</button>
      </form>
      {error && <p className="error">{error}</p>}
      {info && <p className="ok">{info}</p>}

      {editing && (
        <form className="card inline-form" onSubmit={saveEdit}>
          <h3 className="full">Edit {editing.username}</h3>
          <input aria-label="Full name" value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} required />
          <input aria-label="Phone" placeholder="Phone" value={editing.phone || ''} onChange={(e) => setEditing({ ...editing, phone: e.target.value })} />
          <button>Save</button>
          <button type="button" className="link-btn" onClick={() => setEditing(null)}>Cancel</button>
        </form>
      )}

      <div className="card">
        <table>
          <thead>
            <tr><th>Name</th><th>Username</th><th>Phone</th><th>Role</th><th>Online</th><th>Active</th><th>Last login</th><th /></tr>
          </thead>
          <tbody>
            {staff.map((s) => (
              <tr key={s.user_id} className={s.active ? '' : 'muted'}>
                <td>{s.name}{isMe(s) && <small> (you)</small>}</td>
                <td>{s.username}</td>
                <td>{s.phone || '—'}</td>
                <td>
                  {canManage(s) && !isMe(s) && manageable.length > 1 ? (
                    <select aria-label="Role" value={s.role} onChange={(e) => run(() => staffApi.update(s.user_id, { role: e.target.value }), 'Role changed.')}>
                      {manageable.map((r) => <option key={r}>{r}</option>)}
                    </select>
                  ) : s.role}
                </td>
                <td>
                  <label className="switch" title={canToggle(s) ? 'Switch shift' : 'Only active floor staff have shifts here'}>
                    <input type="checkbox" checked={s.on_duty} disabled={!canToggle(s) || pending[s.user_id]}
                      onChange={() => toggle(s, { on_duty: !s.on_duty }, () => staffApi.setDuty(s.user_id, !s.on_duty))} />
                    <span className={`badge ${s.on_duty ? 'badge-on' : 'badge-off'}`}>{s.on_duty ? 'online' : 'offline'}</span>
                  </label>
                </td>
                <td>
                  <input aria-label="Active" type="checkbox" checked={s.active} disabled={!canManage(s) || isMe(s) || pending[s.user_id]}
                    onChange={async () => {
                      const was = s.active
                      const ok = await toggle(s, { active: !was, on_duty: was ? false : s.on_duty }, () => staffApi.update(s.user_id, { active: !was }))
                      if (was && ok) toast(`${s.name} deactivated and signed out.`, 'ok', { action: { label: 'Undo', run: () => toggle({ ...s, active: false }, { active: true }, () => staffApi.update(s.user_id, { active: true })) } })
                    }} />
                </td>
                <td>{s.last_login_at ? fmtWhen(s.last_login_at) : '—'}</td>
                <td className="actions">
                  {canManage(s) && <button className="link-btn" onClick={() => setEditing({ ...s })}>Edit</button>}
                  {canManage(s) && <button className="link-btn" onClick={() => resetPassword(s)}>Reset password</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h2>Shift log</h2>
      <div className="card">
        {shifts.length === 0 ? <p className="muted-text">No shift changes yet. When staff start or end a shift, it is recorded here.</p> : (
          <table>
            <thead><tr><th>When</th><th>Who</th><th>Status</th></tr></thead>
            <tbody>
              {shifts.map((r, i) => (
                <tr key={i}>
                  <td>{fmtWhen(r.changed_at)}</td>
                  <td>{r.name}</td>
                  <td><span className={`badge ${r.status === 'online' ? 'badge-on' : 'badge-off'}`}>{r.status}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  )
}
