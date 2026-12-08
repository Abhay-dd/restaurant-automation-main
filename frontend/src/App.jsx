import { Navigate, Route, Routes } from 'react-router-dom'
import { homeFor } from './api/services'
import { DialogHost } from './components/Dialog'
import ErrorBoundary from './components/ErrorBoundary'
import { useAuth } from './context/AuthContext'
import Layout from './components/Layout'
import ProtectedRoute from './components/ProtectedRoute'
import { ToastHost } from './components/Toast'
import Account from './pages/Account'
import Restaurants from './pages/admin/Restaurants'
import Customers from './pages/Customers'
import Dashboard from './pages/Dashboard'
import Expenses from './pages/Expenses'
import Floor from './pages/Floor'
import GuestMenu from './pages/guest/GuestMenu'
import Inventory from './pages/Inventory'
import Kitchen from './pages/Kitchen'
import WhatsAppConfig from './pages/WhatsAppConfig'
import Engagement from './pages/Engagement'
import DataHygiene from './pages/DataHygiene'
import Marketing from './pages/Marketing'
import PublicBill from './pages/guest/PublicBill'
import WaiterOrders from './pages/WaiterOrders'
import Login from './pages/Login'
import Menu from './pages/Menu'
import Pos from './pages/Pos'
import Profit from './pages/Profit'
import Settings from './pages/Settings'
import Staff from './pages/Staff'
import Tables from './pages/Tables'

const STAFF = ['owner', 'manager', 'cashier', 'kitchen', 'waiter']
const ADMINS = ['owner', 'manager']
// Floor roles go straight to their working screen; owners and managers see the dashboard.
function Home() {
  const { session } = useAuth()
  const home = homeFor(session.role)
  return home === '/' ? <Dashboard /> : <Navigate to={home} replace />
}
const guard = (roles, el) => <ProtectedRoute roles={roles}>{el}</ProtectedRoute>

export default function App() {
  return (
    <>
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/r/:slug/t/:token" element={<ErrorBoundary><GuestMenu /></ErrorBoundary>} />
      <Route path="/b/:token" element={<ErrorBoundary><PublicBill /></ErrorBoundary>} />
      <Route element={guard(null, <Layout />)}>
        <Route index element={<Home />} />
        <Route path="floor" element={guard(['waiter', 'cashier', 'manager', 'owner'], <Floor />)} />
        <Route path="settings" element={guard(['manager', 'owner'], <Settings />)} />
        <Route path="orders" element={guard(['waiter', 'manager'], <WaiterOrders />)} />
        <Route path="kitchen" element={guard(['kitchen', 'manager'], <Kitchen />)} />
        <Route path="engagement" element={guard(['manager', 'owner'], <Engagement />)} />
        <Route path="hygiene" element={guard(['manager'], <DataHygiene />)} />
        <Route path="whatsapp" element={guard(['manager', 'owner'], <WhatsAppConfig />)} />
        <Route path="directives" element={<Navigate to="/whatsapp" replace />} />
        <Route path="marketing" element={guard(ADMINS, <Marketing />)} />
        <Route path="pos" element={guard(['cashier', 'manager', 'owner'], <Pos />)} />
        <Route path="menu" element={guard(STAFF, <Menu />)} />
        <Route path="tables" element={guard(STAFF, <Tables />)} />
        <Route path="inventory" element={guard(['manager', 'owner', 'kitchen'], <Inventory />)} />
        <Route path="expenses" element={guard(ADMINS, <Expenses />)} />
        <Route path="profit" element={guard(ADMINS, <Profit />)} />
        <Route path="customers" element={guard(ADMINS, <Customers />)} />
        <Route path="staff" element={guard(ADMINS, <Staff />)} />
        <Route path="admin" element={guard(['super_admin'], <Restaurants />)} />
        <Route path="account" element={<Account />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    <DialogHost />
    <ToastHost />
    </>
  )
}
