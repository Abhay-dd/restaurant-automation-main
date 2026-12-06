import { useEffect, useState } from 'react'
import { adminApi, staffApi } from '../api/services'
import { useAuth } from '../context/AuthContext'

export default function Dashboard() {
  const { session, hasRole } = useAuth()
  const [stats, setStats] = useState(null)

  useEffect(() => {
    if (hasRole('owner', 'manager')) {
      staffApi.list().then((staff) =>
        setStats({
          staff: staff.filter((s) => s.active).length,
          onFloor: staff.filter((s) => s.on_duty).length,
        }),
      )
    } else if (hasRole('super_admin')) {
      adminApi.restaurants().then((rs) =>
        setStats({ restaurants: rs.length, suspended: rs.filter((r) => !r.active || !r.group_active).length }),
      )
    }
  }, [hasRole])

  return (
    <>
      <h1>Welcome, {session.user.name}</h1>
      <p className="muted-text">
        {session.restaurant ? `${session.restaurant.name} · ${session.group?.name} · ` : ''}
        signed in as <strong>{session.role.replace('_', ' ')}</strong>
      </p>
      <div className="grid">
        {stats?.staff !== undefined && (
          <>
            <div className="card stat"><span>{stats.staff}</span>Active staff</div>
            <div className="card stat"><span>{stats.onFloor}</span>On the floor now</div>
          </>
        )}
        {stats?.restaurants !== undefined && (
          <>
            <div className="card stat"><span>{stats.restaurants}</span>Restaurants</div>
            <div className="card stat"><span>{stats.suspended}</span>Suspended</div>
          </>
        )}
      </div>
      <p className="muted-text">Menu, tables, orders, kitchen and billing are coming in the next build steps.</p>
    </>
  )
}
