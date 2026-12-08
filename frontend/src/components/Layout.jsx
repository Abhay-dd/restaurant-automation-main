import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { authApi } from '../api/services'
import { useAuth } from '../context/AuthContext'
import useTheme from '../context/useTheme'
import ErrorBoundary from './ErrorBoundary'
import Icon from './Icon'
import ReadyAlerts from './ReadyAlerts'
import StaffInbox from './StaffInbox'
import { watchStackedTables } from './stackTables'

const STAFF_ROLES = ['owner', 'manager', 'cashier', 'kitchen', 'waiter']

// Navigation grouped by job-to-be-done (service -> menu -> money -> guests -> setup), filtered by role.
export const NAV = [
  { heading: 'Service', items: [
    { to: '/', label: 'Dashboard', icon: 'dashboard', roles: ['owner', 'manager', 'super_admin'] },
    { to: '/floor', label: 'Floor', icon: 'floor', roles: ['waiter', 'cashier', 'manager', 'owner'] },
    { to: '/orders', label: 'Orders', icon: 'orders', roles: ['waiter', 'manager'] },
    { to: '/kitchen', label: 'Kitchen', icon: 'kitchen', roles: ['kitchen', 'manager'] },
    { to: '/pos', label: 'Billing (POS)', short: 'Billing', icon: 'pos', roles: ['cashier', 'manager', 'owner'] },
    { to: '/tables', label: 'Tables & QR', short: 'Tables', icon: 'tables', roles: STAFF_ROLES },
  ] },
  { heading: 'Menu & stock', items: [
    { to: '/menu', label: 'Menu', icon: 'menu', roles: STAFF_ROLES },
    { to: '/inventory', label: 'Inventory', icon: 'inventory', roles: ['manager', 'owner', 'kitchen'] },
  ] },
  { heading: 'Money', items: [
    { to: '/expenses', label: 'Expenses', icon: 'expenses', roles: ['owner', 'manager'] },
    { to: '/profit', label: 'Profit', icon: 'profit', roles: ['owner', 'manager'] },
  ] },
  { heading: 'Guests', items: [
    { to: '/customers', label: 'Customers', icon: 'customers', roles: ['owner', 'manager'] },
    { to: '/marketing', label: 'Campaigns', icon: 'marketing', roles: ['owner', 'manager'] },
    { to: '/engagement', label: 'Reviews & loyalty', icon: 'star', roles: ['manager', 'owner'] },
  ] },
  { heading: 'Platform', items: [
    { to: '/admin', label: 'Restaurants', icon: 'building', roles: ['super_admin'] },
  ] },
  { heading: 'Setup', items: [
    { to: '/staff', label: 'Staff', icon: 'staff', roles: ['owner', 'manager'] },
    { to: '/settings', label: 'Settings', icon: 'settings', roles: ['manager', 'owner'], match: ['/whatsapp', '/hygiene'] },
    { to: '/account', label: 'My account', short: 'Account', icon: 'account', roles: [...STAFF_ROLES, 'super_admin'] },
  ] },
]

const initials = (name = '') => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('') || '?'

// Outlets of the same chain this login can work in: a picker instead of signing out and in again.
function OutletPicker({ session, switchOutlet }) {
  const [outlets, setOutlets] = useState([])
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!session.restaurant) return
    authApi.outlets().then(setOutlets).catch(() => setOutlets([]))
  }, [session.restaurant])
  if (outlets.length < 2) return null
  const change = async (e) => {
    setBusy(true)
    try { await switchOutlet(e.target.value) } catch { setBusy(false) }
  }
  return (
    <label className="outlet-picker">
      <span className="small muted-text">Working in</span>
      <select value={session.restaurant.id} onChange={change} disabled={busy}>
        {outlets.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
    </label>
  )
}

export default function Layout() {
  const { session, logout, hasRole, setOnDuty, switchOutlet } = useAuth()
  const { resolved, toggle } = useTheme()
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const isStaff = session.on_duty !== null && session.on_duty !== undefined
  const place = session.restaurant?.name || 'Platform admin'
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((n) => hasRole(...n.roles)) })).filter((g) => g.items.length)
  const flat = groups.flatMap((g) => g.items)
  // 3-5 destinations (waiter, kitchen, cashier): bottom tab bar on phones, in thumb reach (navigation-patterns, Fitts)
  const useTabs = flat.length <= 5
  const isAt = (n) => (n.to === '/' ? location.pathname === '/' : [n.to, ...(n.match || [])].some((p) => location.pathname.startsWith(p)))
  const current = flat.find(isAt)

  const mainRef = useRef(null)
  useEffect(() => watchStackedTables(mainRef.current), [])
  useEffect(() => { setOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <div className={`layout ${open ? 'nav-open' : ''} ${useTabs ? 'has-tabs' : ''}`}>
      <a href="#main" className="skip-link">Skip to content</a>
      <aside className="sidebar" aria-label="Main navigation">
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true">{initials(place)}</div>
          <div className="brand-text">
            <div className="brand-name" title={place}>{place}</div>
            <div className="brand-sub">{session.group?.name && session.group.name !== place ? session.group.name : 'Restaurant OS'}</div>
          </div>
        </div>
        <OutletPicker session={session} switchOutlet={switchOutlet} />
        <nav>
          {groups.map((g) => (
            <div key={g.heading} className="nav-group">
              {groups.length > 1 && <div className="nav-heading">{g.heading}</div>}
              {g.items.map((n) => (
                <NavLink key={n.to} to={n.to} end={n.to === '/'} className={() => (isAt(n) ? 'active' : '')} aria-current={isAt(n) ? 'page' : undefined} title={n.label}>
                  <Icon name={n.icon} /><span className="nav-label">{n.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="user-box">
          {isStaff && (
            <button className={`shift-toggle ${session.on_duty ? 'on' : ''}`} onClick={() => setOnDuty(!session.on_duty)} aria-pressed={!!session.on_duty}
              title={session.on_duty ? 'On shift · end shift' : 'Off shift · start shift'}>
              <span className="shift-dot" aria-hidden="true" /><span className="shift-label">{session.on_duty ? 'On shift · end shift' : 'Off shift · start shift'}</span>
            </button>
          )}
          <div className="user-row">
            <div className="avatar" aria-hidden="true">{initials(session.user.name)}</div>
            <div className="user-meta">
              <div className="user-name">{session.user.name}</div>
              <div className="user-role">{session.role.replace('_', ' ')}</div>
            </div>
            <button className="icon-btn" onClick={toggle} title={resolved === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} aria-label="Toggle colour theme">
              <Icon name={resolved === 'dark' ? 'sun' : 'moon'} />
            </button>
            <button className="icon-btn" onClick={logout} title="Log out" aria-label="Log out"><Icon name="logout" /></button>
          </div>
        </div>
      </aside>
      <div className="scrim" onClick={() => setOpen(false)} aria-hidden="true" />
      <div className="main">
        <header className="topbar">
          <button className="icon-btn" onClick={() => setOpen(true)} aria-label="Open menu" aria-expanded={open}><Icon name="burger" size={22} /></button>
          <div className="topbar-title">{current?.label || place}<span className="muted-text"> · {place}</span></div>
          {isStaff && (
            <button className={`shift-chip ${session.on_duty ? 'on' : ''}`} onClick={() => setOnDuty(!session.on_duty)} aria-pressed={!!session.on_duty}
              aria-label={session.on_duty ? 'On shift. Tap to end your shift' : 'Off shift. Tap to start your shift'}>
              <span className={`shift-dot ${session.on_duty ? 'on' : ''}`} aria-hidden="true" />{session.on_duty ? 'On shift' : 'Off shift'}
            </button>
          )}
        </header>
        <main className="content" id="main" tabIndex={-1} ref={mainRef}>
          {hasRole('waiter', 'manager') && <ReadyAlerts />}
          {hasRole('waiter', 'kitchen', 'cashier') && <StaffInbox />}
          <ErrorBoundary key={location.pathname}>
            <div className="route-view"><Outlet /></div>
          </ErrorBoundary>
        </main>
      </div>
      {useTabs && (
        <nav className="tabbar" aria-label="Main navigation (tabs)">
          {flat.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === '/'}>
              <Icon name={n.icon} size={22} /><span>{n.short || n.label}</span>
            </NavLink>
          ))}
        </nav>
      )}
    </div>
  )
}
