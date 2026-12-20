import { useCallback, useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { Activity, BookOpenText, Boxes, Info, LayoutGrid, LogOut, Menu, MessageSquareText, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import Brand from './Brand'
import { DEMO_MODE } from '../demo/demoMode'

export const NAVIGATION = [
  { name: 'Overview', path: '/app', icon: LayoutGrid },
  { name: 'Ask Your Docs', path: '/app/chat', icon: MessageSquareText },
  { name: 'Knowledge base', path: '/app/documents', icon: BookOpenText },
  { name: 'System status', path: '/app/status', icon: Activity },
  { name: 'Architecture', path: '/app/architecture', icon: Boxes },
]

/** Maps the /health response (or a failed request) to a compact UI state. */
export function healthState(health, error) {
  if (error) return { tone: 'bad', label: 'API unreachable' }
  if (!health) return { tone: 'muted', label: 'Checking services…' }
  if (health.demo) return { tone: 'muted', label: 'Demo · sample data' }
  return health.status === 'available' ? { tone: 'ok', label: 'Core services available' } : { tone: 'warn', label: 'Services degraded' }
}

export default function AppShell() {
  const { user, logout } = useAuth()
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState('')
  const [checkedAt, setCheckedAt] = useState(null)
  const [checking, setChecking] = useState(false)

  const refreshHealth = useCallback(() => {
    setChecking(true); setHealthError('')
    return api('/health', { timeout: 8000 })
      .then(setHealth)
      .catch(e => { setHealth(null); setHealthError(e.message) })
      .finally(() => { setCheckedAt(new Date()); setChecking(false) })
  }, [])

  useEffect(() => { refreshHealth() }, [refreshHealth])
  useEffect(() => { setOpen(false) }, [location.pathname])

  const current = NAVIGATION.find(n => n.path === location.pathname) || NAVIGATION[0]
  const status = healthState(health, healthError)
  const initial = (user?.username || 'U')[0].toUpperCase()
  const isAdmin = user?.role === 'admin'

  return (
    <div className="shell">
      <aside className={`side ${open ? 'is-open' : ''}`}>
        <div className="side-top">
          <Brand to="/app" />
          <button className="icon-btn side-close" onClick={() => setOpen(false)} aria-label="Close navigation"><X size={18} /></button>
        </div>
        <div className="side-label">Workspace</div>
        <nav className="side-nav">
          {NAVIGATION.map(({ name, path, icon: Icon }) => (
            <NavLink key={path} to={path} end={path === '/app'} className={({ isActive }) => `side-link ${isActive ? 'is-active' : ''}`}>
              <Icon size={18} strokeWidth={1.9} /><span>{name}</span>
            </NavLink>
          ))}
        </nav>
        <div className="side-bottom">
          <NavLink to="/app/status" className={`side-health tone-${status.tone}`}>
            <span className={`dot ${status.tone === 'ok' ? 'dot-live' : ''}`} />
            <span><b>{status.label}</b><small>{checkedAt ? `Checked ${checkedAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : 'Health check pending'}</small></span>
          </NavLink>
          <div className="side-user">
            <span className="avatar">{initial}</span>
            <span className="side-user-meta"><b>{user?.username || 'User'}</b><small className={isAdmin ? 'role-admin' : ''}>{isAdmin ? 'Administrator' : user?.role === 'user' ? 'Standard user' : (user?.role || 'User')}</small></span>
            <button title="Sign out" aria-label="Sign out" onClick={logout} className="icon-btn"><LogOut size={17} /></button>
          </div>
        </div>
      </aside>
      {open && <button aria-label="Close navigation" className="scrim" onClick={() => setOpen(false)} />}

      <div className="main">
        <header className="topbar">
          <button className="icon-btn topbar-menu" onClick={() => setOpen(true)} aria-label="Open navigation"><Menu size={20} /></button>
          <div className="crumbs"><span>Workspace</span><i>/</i><b>{current.name}</b></div>
          <div className="topbar-right">
            <span className={`pill pill-${status.tone === 'muted' ? 'muted' : status.tone} topbar-status`}><span className="dot" />{status.tone === 'ok' ? 'Connected' : status.label}</span>
            <span className="avatar avatar-sm" title={user?.username}>{initial}</span>
          </div>
        </header>
        {DEMO_MODE && (
          <div className="demo-banner" role="note">
            <Info size={16} />
            <span><b>Demo mode.</b> Fictional sample documents and scripted answers; no backend is connected. Run KnowledgeHub locally to use your own documents.</span>
          </div>
        )}
        <Outlet context={{ health, healthError, checkedAt, checking, refreshHealth }} />
      </div>
    </div>
  )
}
