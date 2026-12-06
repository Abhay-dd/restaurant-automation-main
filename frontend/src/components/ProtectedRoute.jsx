import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

export default function ProtectedRoute({ roles, children }) {
  const { session, loading, hasRole } = useAuth()
  if (loading) return <p className="center muted-text">Loading…</p>
  if (!session) return <Navigate to="/login" replace />
  if (roles && !hasRole(...roles)) return <p className="card">You do not have access to this page.</p>
  return children
}
