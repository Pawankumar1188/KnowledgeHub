import { AlertTriangle, ArrowDown, Database, KeyRound, Layers, MonitorSmartphone, Server, ShieldCheck, Sparkles, UserRound } from 'lucide-react'
import PageHeader from '../components/PageHeader'
import Pipeline, { ANSWER_FLOW, INDEX_FLOW } from '../components/Pipeline'
import { GROUNDING } from '../lib/grounding'

const LAYERS = [
  { icon: MonitorSmartphone, name: 'React workspace', tech: 'React · Vite · React Router', text: 'Calls the API through /api with a bearer token. No direct model or database access from the browser.' },
  { icon: Server, name: 'FastAPI service', tech: 'Python · FastAPI', text: 'Authentication, role checks, upload validation, retrieval orchestration, request IDs and structured logs.' },
  { icon: Layers, name: 'Embeddings', tech: 'Qwen3-Embedding 4B · Ollama', text: 'Local embeddings for documents and queries, with document and section context added to inputs.' },
  { icon: Database, name: 'Vector store', tech: 'ChromaDB · cosine distance', text: 'Stores chunk vectors with original evidence text and source metadata.' },
  { icon: Sparkles, name: 'Generation & verification', tech: 'Groq · gpt-oss-20b', text: 'Writes cited answers and verifies extracted claims against application-mapped evidence IDs.' },
  { icon: KeyRound, name: 'Accounts', tech: 'SQLite · Argon2id · HS256 JWT', text: 'Admin and user accounts with hashed passwords and signed bearer tokens.' },
]

const LIMITS = [
  'Local academic prototype — not a production deployment.',
  'No MFA, password recovery, refresh tokens or server-side token revocation.',
  'The prompt-injection filter is heuristic and not a complete security measure.',
  'Cross-document retrieval can miss relevant evidence.',
  'Scanned-PDF OCR, complex merged tables and chart understanding are not supported.',
  'Evidence checks reduce unsupported claims but do not guarantee factual accuracy.',
]

export default function Architecture() {
  return (
    <main className="page">
      <PageHeader eyebrow="System design" title="Architecture" subtitle="How KnowledgeHub turns documents into grounded, cited answers." />

      <section className="arch-pipes rise d1">
        <Pipeline tone="light" title="Indexing" caption="Admin upload → searchable knowledge" steps={INDEX_FLOW} />
        <Pipeline tone="light" title="Answering" caption="Question → verified, cited answer" steps={ANSWER_FLOW} accent />
      </section>

      <div className="arch-grid">
        <section className="card rise d2">
          <div className="card-head"><div><h3>System layers</h3><p>Each layer and its responsibility</p></div></div>
          <div className="layers">
            {LAYERS.map(({ icon: Icon, name, tech, text }, i) => (
              <div className="layer" key={name}>
                <span className="layer-icon"><Icon size={19} /></span>
                <div><b>{name}</b><span className="tag mono">{tech}</span><p>{text}</p></div>
                {i < LAYERS.length - 1 && <ArrowDown size={14} className="layer-arrow" />}
              </div>
            ))}
          </div>
        </section>

        <div className="arch-side">
          <section className="card rise d3">
            <div className="card-head"><div><h3>Access model</h3><p>Enforced by the API, mirrored in the UI</p></div></div>
            <div className="roles">
              <div className="role"><span><UserRound size={17} /></span><div><b>Standard user</b><small>Ask questions · browse the knowledge base · view status</small></div></div>
              <div className="role role-admin"><span><KeyRound size={17} /></span><div><b>Administrator</b><small>Everything a user can do, plus upload and delete documents</small></div></div>
            </div>
          </section>
          <section className="card rise d3">
            <div className="card-head"><div><h3>Grounding statuses</h3><p>Returned with every answer</p></div></div>
            <div className="g-statuses">
              {Object.entries(GROUNDING).map(([key, g]) => (
                <div key={key}><span className={`pill pill-${g.tone}`}><ShieldCheck size={13} />{g.label}</span><small>{g.description}</small></div>
              ))}
            </div>
          </section>
        </div>
      </div>

      <section className="card limits rise d4">
        <div className="card-head"><div><h3><AlertTriangle size={18} /> Known limitations</h3><p>Stated plainly, from the project documentation</p></div></div>
        <ul>{LIMITS.map(l => <li key={l}>{l}</li>)}</ul>
      </section>
    </main>
  )
}
