import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import ProtectedRoute from './components/ProtectedRoute'
import Account from './pages/Account'
import Restaurants from './pages/admin/Restaurants'
import Dashboard from './pages/Dashboard'
import Login from './pages/Login'
import Staff from './pages/Staff'

const guard = (roles, el) => <ProtectedRoute roles={roles}>{el}</ProtectedRoute>

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={guard(null, <Layout />)}>
        <Route index element={<Dashboard />} />
        <Route path="staff" element={guard(['owner', 'manager'], <Staff />)} />
        <Route path="admin" element={guard(['super_admin'], <Restaurants />)} />
        <Route path="account" element={<Account />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
