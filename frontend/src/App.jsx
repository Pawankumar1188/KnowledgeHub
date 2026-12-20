import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './context/AuthContext'
import { BrandMark } from './components/Brand'
import AppShell from './components/AppShell'
import Landing from './pages/Landing'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Chat from './pages/Chat'
import Documents from './pages/Documents'
import Status from './pages/Status'
import Architecture from './pages/Architecture'

function Boot() {
  return (
    <div className="boot">
      <div className="boot-inner">
        <span className="brand-mark"><BrandMark /></span>
        <span className="boot-bar" />
        <span>Loading workspace…</span>
      </div>
    </div>
  )
}

export default function App() {
  const { user, ready } = useAuth()
  if (!ready) return <Boot />
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/app" element={user ? <AppShell /> : <Navigate to="/login" replace />}>
        <Route index element={<Dashboard />} />
        <Route path="chat" element={<Chat />} />
        <Route path="documents" element={<Documents />} />
        <Route path="status" element={<Status />} />
        <Route path="architecture" element={<Architecture />} />
        <Route path="about" element={<Navigate to="/app/architecture" replace />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
