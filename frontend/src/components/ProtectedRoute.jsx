import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function ProtectedRoute({ roles, children }) {
  const { session, loading, hasRole } = useAuth()
  const location = useLocation()
  if (loading) return <div className="center" role="status" aria-busy="true"><span className="sr-only">Checking your sign-in…</span><div className="skeleton" style={{ height: 12, width: 160, margin: '40vh auto 0' }} /></div>
  // Remember the page: after signing in again the user lands back where they were (no lost order screen).
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  if (roles && !hasRole(...roles)) return <p className="card">You do not have access to this page.</p>
  return children
}
