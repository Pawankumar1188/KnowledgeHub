import { useOutletContext } from 'react-router-dom'
import { Activity, Check, Cpu, Database, Info, Layers, RefreshCw, Server, Sparkles, XCircle } from 'lucide-react'
import PageHeader from '../components/PageHeader'

export default function Status() {
  const { health, healthError, checkedAt, checking, refreshHealth } = useOutletContext()
  const svc = health?.services || {}
  const ok = health?.status === 'available'
  const rows = [
    { name: 'FastAPI', role: 'API service', icon: Server, status: svc.fastapi },
    { name: 'ChromaDB', role: 'Vector store', icon: Database, status: svc.chromadb, detail: svc.collection },
    { name: 'Ollama', role: 'Local model runtime', icon: Cpu, status: svc.ollama },
    { name: 'Embedding model', role: svc.embedding_provider ? `Provider: ${svc.embedding_provider}` : 'Embeddings', icon: Layers, status: svc.embedding_model_status, detail: svc.embedding_model },
    { name: 'Generation provider', role: svc.generation_provider ? `Provider: ${svc.generation_provider}` : 'Answer generation', icon: Sparkles, status: svc.generation_status, detail: svc.generation_model },
  ]
  const up = rows.filter(r => r.status === 'available').length

  return (
    <main className="page">
      <PageHeader eyebrow="Service health" title="System status" subtitle={health?.demo ? 'Demo mode: the services the full deployment uses, shown with sample states.' : 'A point-in-time view of configured service availability.'} action={<button onClick={refreshHealth} className="btn btn-ghost" disabled={checking}><RefreshCw size={16} className={checking ? 'spin' : ''} /> {checking ? 'Checking…' : 'Run check'}</button>} />

      {healthError ? (
        <section className="status-hero tone-bad rise d1">
          <span className="status-orb"><XCircle size={26} /></span>
          <div><h2>The API could not be reached</h2><p>{healthError} Check that FastAPI is running on 127.0.0.1:8000.</p></div>
        </section>
      ) : (
        <>
          <section className={`status-hero tone-${!health ? 'muted' : ok ? 'ok' : 'warn'} rise d1`}>
            <span className="status-orb">{!health ? <Activity size={26} /> : ok ? <Check size={28} /> : <Info size={26} />}</span>
            <div>
              <h2>{!health ? 'Checking services…' : health.demo ? 'Demo mode · sample service states' : ok ? 'Core services available' : 'Service availability needs attention'}</h2>
              <p>{health ? `${up} of ${rows.length} checks reporting available.` : 'Contacting the health endpoint.'} Availability does not measure answer accuracy or end-to-end quality.</p>
            </div>
            <span className="status-time">{checkedAt ? <>Last checked<b>{checkedAt.toLocaleTimeString()}</b></> : 'Pending'}</span>
          </section>

          <div className="svc-grid">
            {rows.map(({ name, role, icon: Icon, status, detail }, i) => {
              const tone = !health ? 'muted' : status === 'available' ? 'ok' : 'bad'
              return (
                <article className={`svc tone-${tone} rise`} style={{ animationDelay: `${0.1 + i * 0.05}s` }} key={name}>
                  <div className="svc-top">
                    <span className="svc-icon"><Icon size={19} /></span>
                    <span className={`pill pill-${tone}`}><span className="dot" />{status || (health ? 'unknown' : 'checking')}</span>
                  </div>
                  <b>{name}</b>
                  <small>{role}</small>
                  {detail && <code className="svc-detail" title={detail}>{detail}</code>}
                </article>
              )
            })}
          </div>
        </>
      )}

      <p className="muted-note"><Info size={15} /> Health checks report service reachability and model configuration only. They do not run a generated answer.</p>
    </main>
  )
}
