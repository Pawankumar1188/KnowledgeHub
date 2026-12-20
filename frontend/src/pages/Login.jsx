import { useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Check, Eye, EyeOff, LockKeyhole, PlayCircle, ShieldCheck, XCircle } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import Brand from '../components/Brand'

export default function Login() {
  const { login, loginDemo, user } = useAuth()
  const nav = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(null)
  if (user) return <Navigate to="/app" replace />

  async function submit(e) {
    e.preventDefault(); setError(''); setBusy('login')
    try { await login(username, password); nav('/app') }
    catch (err) {
      // The Vite dev proxy answers 500/502/504 with an empty body when FastAPI is not running.
      const unreachable = !err.status || ([500, 502, 504].includes(err.status) && !err.detail)
      setError(err.status === 401 ? 'Invalid username or password.'
        : unreachable ? 'Could not reach the API. Check that FastAPI is running on 127.0.0.1:8000, then try again.'
          : err.message)
    }
    finally { setBusy(null) }
  }

  async function openDemo() {
    setError(''); setBusy('demo')
    try { await loginDemo(); nav('/app') }
    catch (err) { setError(err.message) }
    finally { setBusy(null) }
  }

  return (
    <div className="auth">
      <aside className="auth-art" aria-hidden="true">
        <div className="auth-art-bg" />
        <Brand dark />
        <div className="auth-art-copy">
          <h2>Every answer,<br /><em>with its receipts.</em></h2>
          <p>Ask questions across your organization’s documents and review the exact passages behind each response.</p>
        </div>
        <div className="auth-stack">
          <div className="auth-card c1">
            <span className="fmt fmt-pdf fmt-sm">PDF</span>
            <div><b>Travel policy.pdf</b><small>Page 7 · Expense claims</small></div>
            <span className="cite">S1</span>
          </div>
          <div className="auth-card c2">
            <span className="auth-check"><Check size={14} /></span>
            <div><b>Evidence checks passed</b><small>2 claims verified against cited sources</small></div>
          </div>
          <div className="auth-card c3">
            <span className="fmt fmt-xlsx fmt-sm">XLS</span>
            <div><b>Cost centres.xlsx</b><small>Sheet: Owners, Row 9</small></div>
            <span className="cite">S2</span>
          </div>
        </div>
        <span className="auth-note">Illustrative example · fictional data</span>
      </aside>

      <main className="auth-main">
        <div className="auth-top">
          <span className="auth-brand-mobile"><Brand /></span>
          <Link to="/" className="auth-back"><ArrowLeft size={16} /> Back to home</Link>
        </div>
        <div className="auth-panel rise">
          <span className="auth-badge"><LockKeyhole size={14} /> Secure workspace</span>
          <h1>Welcome back</h1>
          <p className="auth-sub">Sign in to your organization’s knowledge workspace, or explore the demo.</p>
          {error && <div className="alert alert-error" role="alert"><XCircle size={18} /><span>{error}</span></div>}
          <form onSubmit={submit} className="auth-form">
            <label className="field">Username
              <input className="input" autoComplete="username" value={username} onChange={e => setUsername(e.target.value)} required minLength="3" maxLength="64" placeholder="Enter your username" autoFocus />
            </label>
            <label className="field">Password
              <span className="pw-wrap">
                <input className="input" type={show ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required maxLength="1024" placeholder="Enter your password" />
                <button type="button" className="pw-toggle" onClick={() => setShow(!show)} aria-label={show ? 'Hide password' : 'Show password'}>{show ? <EyeOff size={18} /> : <Eye size={18} />}</button>
              </span>
            </label>
            <button className="btn btn-ink btn-lg btn-full" disabled={busy !== null}>
              {busy === 'login' ? <><span className="spinner" /> Signing in…</> : <>Sign in <ArrowRight size={17} /></>}
            </button>
          </form>
          <div className="auth-or"><span>or</span></div>
          <button type="button" className="btn btn-ghost btn-lg btn-full" onClick={openDemo} disabled={busy !== null}>
            {busy === 'demo' ? <><span className="spinner" /> Opening demo…</> : <><PlayCircle size={18} /> Explore the demo workspace</>}
          </button>
          <p className="auth-demo-note">No account needed. The demo uses fictional sample documents and scripted answers; uploading and deleting are disabled.</p>
          <div className="auth-foot"><ShieldCheck size={16} /><span>Accounts are created by your administrator. Contact them if you need access.</span></div>
        </div>
        <p className="auth-legal">Answers are grounded in the documents available to your workspace.</p>
      </main>
    </div>
  )
}
