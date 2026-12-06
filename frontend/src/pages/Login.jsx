import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { useAuth } from '../context/AuthContext'

export default function Login() {
  const { session, login, notice } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ restaurant_slug: '', identifier: '', password: '' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  if (session) return <Navigate to="/" replace />
  const isEmail = form.identifier.includes('@')
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await login({ ...form, restaurant_slug: form.restaurant_slug.trim() || null })
      navigate('/')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <form className="card login-card" onSubmit={submit}>
        <h1>Sign in</h1>
        {notice && <p className="error">{notice}</p>}
        <label>
          Restaurant code {isEmail && <small>(optional with email)</small>}
          <input value={form.restaurant_slug} onChange={set('restaurant_slug')} placeholder="e.g. spice-garden"
            required={!isEmail} autoCapitalize="none" />
        </label>
        <label>
          Username, phone or email
          <input value={form.identifier} onChange={set('identifier')} required autoCapitalize="none" />
        </label>
        <label>
          Password
          <input type="password" value={form.password} onChange={set('password')} required />
        </label>
        {error && <p className="error">{error}</p>}
        <button disabled={loading}>{loading ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </div>
  )
}
