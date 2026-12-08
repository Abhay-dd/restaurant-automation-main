import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { homeFor } from '../api/services'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'
import useTheme from '../context/useTheme'

const POINTS = [
  ['orders', 'QR ordering straight to the kitchen'],
  ['pos', 'Bills on WhatsApp, stock deducted automatically'],
  ['profit', 'Live profit across every outlet'],
]

export default function Login() {
  const { session, login, notice } = useAuth()
  useTheme() // keeps the saved theme applied on this screen too
  const navigate = useNavigate()
  const from = useLocation().state?.from
  const [form, setForm] = useState({ restaurant_slug: localStorage.getItem('last-restaurant') || '', identifier: '', password: '' })
  const [show, setShow] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  if (session) return <Navigate to={from && from !== '/login' ? from : homeFor(session.role)} replace />
  const isEmail = form.identifier.includes('@')
  const isMaster = /_master\d*$/i.test(form.identifier.trim()) // a chain's master ID needs no restaurant code
  const codeOptional = isEmail || isMaster
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const code = form.restaurant_slug.trim().toLowerCase()
      const s = await login({ ...form, restaurant_slug: code || null })
      if (code) localStorage.setItem('last-restaurant', code)
      navigate(from && from !== '/login' ? from : homeFor(s.role), { replace: true })
    } catch (err) {
      setError(errorMessage(err)) // form values are kept: nothing to retype
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <section className="login-hero" aria-hidden="true">
        <div className="brand-mark">R</div>
        <div>
          <h2>Run the whole restaurant from one place.</h2>
          <p>Floor, kitchen, counter and back office stay in step, from the first order to the last bill of the night.</p>
          <ul className="hero-points">
            {POINTS.map(([icon, text]) => <li key={text}><Icon name={icon} size={20} />{text}</li>)}
          </ul>
        </div>
        <p className="hero-foot small">Restaurant OS</p>
      </section>
      <main className="login-pane">
        <form className="login-card" onSubmit={submit} noValidate={false}>
          <h1>Sign in</h1>
          <p className="lede">Use the restaurant code your manager gave you.</p>
          {notice && <p className="notice">{notice}</p>}
          <label className="field">
            <span>Restaurant code {codeOptional && <span className="hint">· optional when you sign in with {isEmail ? 'email' : 'a master ID'}</span>}</span>
            <input value={form.restaurant_slug} onChange={set('restaurant_slug')} placeholder="e.g. spice-garden"
              required={!codeOptional} autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="organization" />
          </label>
          <label className="field">
            <span>Username, phone, email or master ID</span>
            <input value={form.identifier} onChange={set('identifier')} required autoCapitalize="none" autoCorrect="off"
              spellCheck={false} autoComplete="username" autoFocus />
          </label>
          <label className="field">
            <span>Password</span>
            <span className="password-wrap">
              <input type={show ? 'text' : 'password'} value={form.password} onChange={set('password')} required autoComplete="current-password" />
              <button type="button" className="link-btn" onClick={() => setShow(!show)} aria-label={show ? 'Hide password' : 'Show password'}>{show ? 'Hide' : 'Show'}</button>
            </span>
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button type="submit" disabled={loading}>{loading ? 'Signing you in…' : 'Sign in'}</button>
          <p className="small muted-text" style={{ margin: 0 }}>Forgot your password? Ask your manager to reset it.</p>
        </form>
      </main>
    </div>
  )
}
