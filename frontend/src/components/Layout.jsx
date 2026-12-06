import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

const STAFF_ROLES = ['owner', 'manager', 'cashier', 'kitchen', 'waiter']

export const NAV = [
  { to: '/', label: 'Dashboard', roles: [...STAFF_ROLES, 'super_admin'] },
  { to: '/staff', label: 'Staff', roles: ['owner', 'manager'] },
  { to: '/admin', label: 'Restaurants', roles: ['super_admin'] },
  { to: '/account', label: 'Account', roles: [...STAFF_ROLES, 'super_admin'] },
]

export default function Layout() {
  const { session, logout, hasRole, setOnDuty } = useAuth()
  const isStaff = session.on_duty !== null && session.on_duty !== undefined
  return (
    <div className="layout">
      <aside className="sidebar">
        <h2>🍽 {session.restaurant?.name || 'Platform admin'}</h2>
        <nav>
          {NAV.filter((n) => hasRole(...n.roles)).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === '/'}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="user-box">
          <div>{session.user.name}</div>
          <small>{session.role.replace('_', ' ')}</small>
          {isStaff && (
            <button className={session.on_duty ? 'shift-on' : 'shift-off'} onClick={() => setOnDuty(!session.on_duty)}>
              {session.on_duty ? '● Online · end shift' : '○ Offline · start shift'}
            </button>
          )}
          <button onClick={logout}>Log out</button>
        </div>
      </aside>
      <main className="content">
        <Outlet />
      </main>
    </div>
  )
}
