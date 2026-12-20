import { createContext, useContext, useEffect, useMemo, useState } from 'react'
import { api } from '../services/api'
import { setDemo } from '../demo/demoMode'
const AuthContext = createContext(null)
const KEY = 'knowledgehub.session'
export function AuthProvider({ children }) {
  const [session, setSession] = useState(() => { try { return JSON.parse(sessionStorage.getItem(KEY)) } catch { return null } })
  const [ready, setReady] = useState(false)
  useEffect(() => {
    if (!session?.access_token) { setReady(true); return }
    api('/auth/me', { token: session.access_token, timeout: 10000 }).then(user => setSession(s => ({ ...s, user })))
      .catch(error => { if (error.status === 401) logout(); }).finally(() => setReady(true))
  }, [])
  useEffect(() => {
    const invalid = () => { sessionStorage.removeItem(KEY); setDemo(false); setSession(null) }
    window.addEventListener('knowledgehub:session-invalid', invalid)
    return () => window.removeEventListener('knowledgehub:session-invalid', invalid)
  }, [])
  const login = async (username, password) => {
    const result = await api('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }), timeout: 15000 })
    const next = { access_token: result.access_token, username: result.username, role: result.role }
    sessionStorage.setItem(KEY, JSON.stringify(next)); setSession(next); return next
  }
  const loginDemo = async () => {
    setDemo(true)
    try { return await login('demo', '') } catch (error) { setDemo(false); throw error }
  }
  const logout = () => { sessionStorage.removeItem(KEY); setDemo(false); setSession(null) }
  const value = useMemo(() => ({ session, user: session?.user || session, ready, login, loginDemo, logout }), [session, ready])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
export const useAuth = () => useContext(AuthContext)
