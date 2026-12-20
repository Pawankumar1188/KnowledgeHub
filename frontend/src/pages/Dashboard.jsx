import { useEffect, useMemo, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { Activity, ArrowRight, ArrowUpRight, BookOpenText, Boxes, Database, FileStack, Layers, MessageSquareText, Search, ShieldCheck, Sparkles } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import PageHeader from '../components/PageHeader'
import { healthState } from '../components/AppShell'
import { fmtClass, formatBytes } from '../lib/grounding'

const SERVICES = [['FastAPI', 'fastapi'], ['ChromaDB', 'chromadb'], ['Ollama', 'ollama'], ['Embedding model', 'embedding_model_status'], ['Generation', 'generation_status']]

function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export default function Dashboard() {
  const { user, session } = useAuth()
  const { health, healthError } = useOutletContext()
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const token = session?.access_token

  useEffect(() => { api('/documents', { token }).then(setData).catch(e => setErr(e.message)) }, [token])

  const docs = data?.documents || []
  const stats = useMemo(() => {
    const counts = {}
    let chunks = 0, indexed = 0
    docs.forEach(d => {
      const t = String(d.file_type || 'other').toUpperCase()
      counts[t] = (counts[t] || 0) + 1
      chunks += d.chunks_created || 0
      indexed += d.indexed_chunks || 0
    })
    return { counts, chunks, indexed }
  }, [docs])
  const status = healthState(health, healthError)
  const svc = health?.services || {}
  const formatEntries = Object.entries(stats.counts).sort((a, b) => b[1] - a[1])

  return (
    <main className="page">
      <PageHeader eyebrow="Workspace overview" title={<>{greeting()}, <span className="name-hl">{user?.username || 'there'}</span>.</>} subtitle="Your knowledge base and services, at a glance." action={<Link to="/app/chat" className="btn btn-ink"><Sparkles size={16} /> Ask Your Docs</Link>} />

      <section className="hero-card rise d1">
        <div className="hero-card-copy">
          <span className="hero-chip"><ShieldCheck size={14} /> Grounded answers</span>
          <h2>Ask better questions of your documents.</h2>
          <p>Get a concise answer with cited evidence — every claim checked against the passages it came from.</p>
          <div className="hero-card-actions">
            <Link className="btn btn-hl" to="/app/chat">Start a conversation <ArrowRight size={16} /></Link>
            <Link className="btn btn-glass" to="/app/documents">Browse knowledge base</Link>
          </div>
        </div>
        <div className="hero-card-art" aria-hidden="true">
          <div className="hca-search"><Search size={16} /><span>Ask about your documents…</span></div>
          <div className="hca-line"><span className="cite">S1</span><i style={{ width: '82%' }} /></div>
          <div className="hca-line"><span className="cite">S2</span><i style={{ width: '64%' }} /></div>
          <div className="hca-line"><span className="cite">S3</span><i style={{ width: '48%' }} /></div>
          <div className="hca-ok"><ShieldCheck size={14} /> Evidence checked</div>
        </div>
      </section>

      <section className="metrics">
        <article className="metric rise d2">
          <div className="metric-top"><span className="metric-icon"><FileStack size={18} /></span><span>Documents</span></div>
          <b>{data?.total_documents ?? '—'}</b>
          <small>Available in the knowledge base</small>
        </article>
        <article className="metric rise d2">
          <div className="metric-top"><span className="metric-icon"><Layers size={18} /></span><span>Indexed chunks</span></div>
          <b>{data ? stats.indexed.toLocaleString() : '—'}</b>
          <small>{data ? `${stats.chunks.toLocaleString()} chunks created` : 'Searchable passages'}</small>
        </article>
        <article className="metric rise d3">
          <div className="metric-top"><span className="metric-icon"><BookOpenText size={18} /></span><span>File formats</span></div>
          <b>{data ? formatEntries.length : '—'}</b>
          <small>{formatEntries.map(([k]) => k).join(' · ') || 'No documents yet'}</small>
        </article>
        <article className={`metric metric-status tone-${status.tone} rise d3`}>
          <div className="metric-top"><span className="metric-icon"><Activity size={18} /></span><span>Core services</span></div>
          <b>{healthError ? 'Offline' : !health ? '—' : health.status === 'available' ? 'Ready' : 'Degraded'}</b>
          <small>{status.label}</small>
        </article>
      </section>

      <div className="dash-grid">
        <section className="card rise d4">
          <div className="card-head">
            <div><h3>Knowledge base</h3><p>Documents currently indexed in the workspace</p></div>
            <Link to="/app/documents" className="link-arrow">View all <ArrowRight size={15} /></Link>
          </div>
          {data && formatEntries.length > 0 && (
            <div className="format-bar" aria-label="Documents by format">
              {formatEntries.map(([k, n]) => <span key={k} className={`fb-seg fb-${k.toLowerCase()}`} style={{ flex: n }} title={`${k}: ${n}`} />)}
            </div>
          )}
          {err ? <div className="inline-error">{err}</div>
            : !data ? <div className="skeleton-list">{[0, 1, 2].map(i => <div key={i} className="skeleton-row" />)}</div>
              : docs.length ? (
                <div className="doc-list">
                  {docs.slice(0, 5).map(d => (
                    <div className="doc-row" key={d.document_id}>
                      <span className={`${fmtClass(d.file_type)} fmt-sm`}>{String(d.file_type || 'file').slice(0, 4).toUpperCase()}</span>
                      <div className="doc-row-main"><b title={d.filename}>{d.filename}</b><small>{d.chunks_created ?? 0} chunks · {formatBytes(d.file_size)}</small></div>
                      <span className={`pill ${d.indexed_chunks > 0 && d.indexed_chunks === d.chunks_created ? 'pill-ok' : 'pill-warn'}`}><span className="dot" />{d.indexed_chunks ?? 0} indexed</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="empty"><span className="empty-icon"><BookOpenText size={22} /></span><b>No documents yet</b><span>{user?.role === 'admin' ? 'Upload a document to start building the knowledge base.' : 'Ask your administrator to add documents.'}</span>{user?.role === 'admin' && <Link to="/app/documents" className="btn btn-ink btn-sm">Upload documents</Link>}</div>
              )}
        </section>

        <div className="dash-side">
          <section className="card rise d4">
            <div className="card-head"><div><h3>Quick actions</h3></div></div>
            <div className="quick">
              <Link to="/app/chat" className="quick-item"><span><MessageSquareText size={18} /></span><div><b>Ask Your Docs</b><small>Grounded answers with citations</small></div><ArrowUpRight size={17} /></Link>
              <Link to="/app/documents" className="quick-item"><span><Database size={18} /></span><div><b>{user?.role === 'admin' ? 'Manage documents' : 'Browse documents'}</b><small>{user?.role === 'admin' ? 'Upload, review and delete' : 'Search indexed files'}</small></div><ArrowUpRight size={17} /></Link>
              <Link to="/app/architecture" className="quick-item"><span><Boxes size={18} /></span><div><b>How it works</b><small>Pipeline and architecture</small></div><ArrowUpRight size={17} /></Link>
            </div>
          </section>
          <section className="card rise d5">
            <div className="card-head"><div><h3>Service snapshot</h3></div><Link to="/app/status" className="link-arrow">Details <ArrowRight size={15} /></Link></div>
            <div className="svc-mini">
              {SERVICES.map(([name, key]) => {
                const s = svc[key]
                const tone = healthError ? 'bad' : !health ? 'muted' : s === 'available' ? 'ok' : 'bad'
                return <div key={key} className={`tone-${tone}`}><span className="dot" /><span>{name}</span><small>{healthError ? 'unreachable' : s || '—'}</small></div>
              })}
            </div>
          </section>
        </div>
      </div>
    </main>
  )
}
