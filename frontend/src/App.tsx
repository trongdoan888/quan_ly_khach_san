import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import { ToastProvider } from './contexts/ToastContext'
import Layout from './components/Layout'
import Login from './pages/Login'
import Resource from './pages/Resource'
import { resources } from './pages/resources'
import Reports from './pages/Reports'
import RoomMap from './pages/RoomMap'
import Quotes from './pages/Quotes'
import Help from './pages/Help'
import Dashboard from './pages/Dashboard'
import Rooms from './pages/Rooms'
import Customers from './pages/Customers'
import Reservations from './pages/Reservations'
import Availability from './pages/Availability'
import Password from './pages/Password'
import Permissions from './pages/Permissions'
import ProtectedRoute from './components/ProtectedRoute'

// Front desk lands on bookings, everyone else on the dashboard
function Home() {
  const { user } = useAuth()
  const start = user?.role === 'receptionist' ? '/reservations' : user?.role === 'housekeeping' ? '/room-map' : '/dashboard'
  return <Navigate to={start} replace />
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/forgot-password" element={<Password />} />
            <Route path="/reset-password" element={<Password reset />} />
            <Route path="/" element={
              <ProtectedRoute>
                <Layout />
              </ProtectedRoute>
            }>
              <Route index element={<Home />} />
              <Route path="dashboard" element={<Dashboard />} />
              <Route path="rooms" element={<Rooms />} />
              <Route path="customers" element={<Customers />} />
              <Route path="reservations" element={<Reservations />} />
              <Route path="availability" element={<Availability />} />
              <Route path="room-map" element={<RoomMap />} />
              <Route path="quotes" element={<Quotes />} />
              <Route path="reports" element={<Reports />} />
              <Route path="help" element={<Help />} />
              <Route path="permissions" element={<Permissions />} />
              {resources.map((r) => (
                <Route key={r.path} path={r.path} element={<Resource key={r.path} config={r} />} />
              ))}
            </Route>
          </Routes>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
