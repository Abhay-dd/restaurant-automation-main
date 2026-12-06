import { useEffect, useState } from 'react'
import { errorMessage } from '../../api/client'
import { adminApi } from '../../api/services'

const EMPTY = { name: '', slug: '', group_id: '', owner_name: '', owner_username: '', owner_email: '', owner_password: '' }

export default function Restaurants() {
  const [groups, setGroups] = useState([])
  const [restaurants, setRestaurants] = useState([])
  const [form, setForm] = useState(EMPTY)
  const [groupName, setGroupName] = useState('')
  const [error, setError] = useState('')
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const load = () => {
    adminApi.groups().then(setGroups)
    adminApi.restaurants().then(setRestaurants)
  }
  useEffect(load, [])

  const run = async (fn) => {
    setError('')
    try {
      await fn()
      load()
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  const toggle = (kind, item) => {
    const stopping = item.active
    const reason = stopping ? window.prompt(`Reason for stopping ${item.name}?`, 'Subscription unpaid') : null
    if (stopping && reason === null) return
    const body = { active: !stopping, reason }
    run(() => (kind === 'group' ? adminApi.updateGroup(item.id, body) : adminApi.updateRestaurant(item.id, body)))
  }

  const createRestaurant = (e) => {
    e.preventDefault()
    run(async () => {
      await adminApi.createRestaurant({
        name: form.name,
        slug: form.slug,
        group_id: form.group_id || null,
        owner: {
          name: form.owner_name,
          username: form.owner_username,
          email: form.owner_email || null,
          password: form.owner_password,
        },
      })
      setForm(EMPTY)
    })
  }

  const resetOwner = (r) => {
    const password = window.prompt(`New owner password for ${r.name} (min 8 characters)`)
    if (password) run(() => adminApi.resetOwnerPassword(r.id, password))
  }

  return (
    <>
      <h1>Restaurants & chains</h1>
      {error && <p className="error">{error}</p>}

      <div className="card">
        <h3>Chains (groups)</h3>
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); run(async () => { await adminApi.createGroup(groupName); setGroupName('') }) }}>
          <input placeholder="New chain name" value={groupName} onChange={(e) => setGroupName(e.target.value)} required />
          <button>Add chain</button>
        </form>
        <table>
          <thead><tr><th>Name</th><th>Status</th><th>Reason</th><th /></tr></thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g.id}>
                <td>{g.name}</td>
                <td><span className={`badge ${g.active ? 'badge-on' : 'badge-stopped'}`}>{g.active ? 'active' : 'stopped'}</span></td>
                <td>{g.status_reason || '—'}</td>
                <td><button className={g.active ? 'danger' : ''} onClick={() => toggle('group', g)}>{g.active ? 'Force-stop chain' : 'Activate chain'}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <form className="card inline-form" onSubmit={createRestaurant}>
        <h3 className="full">New restaurant + owner</h3>
        <input placeholder="Restaurant name" value={form.name} onChange={set('name')} required />
        <input placeholder="Code (e.g. dosa-corner)" value={form.slug} onChange={set('slug')} required pattern="[a-z0-9]+(-[a-z0-9]+)*" />
        <select value={form.group_id} onChange={set('group_id')}>
          <option value="">New single-outlet chain</option>
          {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
        <input placeholder="Owner name" value={form.owner_name} onChange={set('owner_name')} required />
        <input placeholder="Owner username" value={form.owner_username} onChange={set('owner_username')} required />
        <input placeholder="Owner email (optional)" type="email" value={form.owner_email} onChange={set('owner_email')} />
        <input placeholder="Owner password (8+)" type="password" minLength={8} value={form.owner_password} onChange={set('owner_password')} required />
        <button>Create restaurant</button>
      </form>

      <div className="card">
        <table>
          <thead><tr><th>Restaurant</th><th>Code</th><th>Chain</th><th>Status</th><th>Reason</th><th /></tr></thead>
          <tbody>
            {restaurants.map((r) => {
              const live = r.active && r.group_active
              return (
                <tr key={r.id}>
                  <td>{r.name}</td>
                  <td><code>{r.slug}</code></td>
                  <td>{r.group_name}{!r.group_active && <small className="error"> (chain stopped)</small>}</td>
                  <td><span className={`badge ${live ? 'badge-on' : 'badge-stopped'}`}>{live ? 'active' : 'stopped'}</span></td>
                  <td>{r.status_reason || '—'}</td>
                  <td className="actions">
                    <button className={r.active ? 'danger' : ''} onClick={() => toggle('restaurant', r)}>{r.active ? 'Force-stop' : 'Activate'}</button>
                    <button className="link-btn" onClick={() => resetOwner(r)}>Reset owner password</button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}
