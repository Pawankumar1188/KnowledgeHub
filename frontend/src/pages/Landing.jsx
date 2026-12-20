import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity, ArrowRight, ArrowUpRight, Check, Database, FileText, KeyRound, Layers, LockKeyhole,
  MessageSquareText, Search, Server, ShieldCheck, Sparkles, Upload, UserRound, X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import Brand, { BrandMark } from '../components/Brand'
import Pipeline, { ANSWER_FLOW, INDEX_FLOW } from '../components/Pipeline'
import useReveal from '../lib/useReveal'

const FORMAT_LOCATORS = [
  ['pdf', 'PDF', 'Page 7'],
  ['docx', 'DOCX', 'Table 2, Row 4'],
  ['xlsx', 'XLSX', 'Sheet: Budget, Row 18'],
  ['csv', 'CSV', 'Row 241'],
  ['json', 'JSON', 'JSON path'],
  ['txt', 'TXT', 'Lines 40–52'],
]

const STACK = [
  [MessageSquareText, 'React + Vite', 'Workspace interface'],
  [Server, 'FastAPI', 'API, auth and orchestration'],
  [Layers, 'Qwen3-Embedding 4B', 'Local embeddings via Ollama'],
  [Database, 'ChromaDB', 'Cosine vector collection'],
  [Sparkles, 'Groq · gpt-oss-20b', 'Generation and claim verification'],
  [KeyRound, 'SQLite · Argon2id · JWT', 'Accounts, hashing, bearer tokens'],
]

function HeroProduct() {
  return (
    <div className="hero-product rise d5" aria-label="Illustrative product preview with fictional data">
      <div className="hp-glow" />
      <div className="hp-window">
        <div className="hp-bar">
          <span className="hp-lights"><i /><i /><i /></span>
          <span className="hp-url mono">knowledgehub / workspace / ask</span>
          <span className="hp-tag">Illustrative · fictional data</span>
        </div>
        <div className="hp-body">
          <aside className="hp-rail">
            <span className="hp-rail-mark"><BrandMark size={16} /></span>
            <i className="on"><MessageSquareText size={16} /></i>
            <i><FileText size={16} /></i>
            <i><Activity size={16} /></i>
          </aside>
          <section className="hp-chat">
            <div className="hp-q"><span>What is the deadline for submitting travel expenses?</span></div>
            <div className="hp-steps">
              <span><Search size={13} /> Retrieved 6 passages</span>
              <span><Sparkles size={13} /> Answer drafted</span>
              <span className="ok"><ShieldCheck size={13} /> 2 claims verified</span>
            </div>
            <article className="hp-a">
              <p>Expense claims must be submitted <mark>within 30 calendar days</mark> of the trip end date <span className="cite is-active">S1</span>. Late claims need written approval from a budget holder <span className="cite">S3</span>.</p>
              <footer>
                <span className="pill pill-ok"><ShieldCheck size={13} /> Evidence checks passed</span>
                <span className="hp-cited">2 sources cited</span>
              </footer>
            </article>
            <div className="hp-compose"><span>Ask about your documents…</span><b><ArrowRight size={15} /></b></div>
          </section>
          <aside className="hp-evidence">
            <div className="hp-ev-head"><b>Evidence</b><span>S1 of 6</span></div>
            <div className="hp-src">
              <div className="hp-src-top"><span className="fmt fmt-pdf fmt-sm">PDF</span><div><b>Travel policy.pdf</b><small>Page 7 · Expense claims</small></div></div>
              <p>“…all expense claims must be submitted <mark>within 30 calendar days</mark> after the end of travel, together with itemised receipts…”</p>
              <span className="hp-verdict"><Check size={12} /> Supported</span>
            </div>
            <div className="hp-src dim">
              <div className="hp-src-top"><span className="fmt fmt-docx fmt-sm">DOC</span><div><b>Finance handbook.docx</b><small>Paragraph 14</small></div></div>
            </div>
            <div className="hp-src dim">
              <div className="hp-src-top"><span className="fmt fmt-xlsx fmt-sm">XLS</span><div><b>Cost centres.xlsx</b><small>Sheet: Owners, Row 9</small></div></div>
            </div>
          </aside>
        </div>
      </div>
    </div>
  )
}

function Nav({ workspace, signedIn }) {
  const [scrolled, setScrolled] = useState(false)
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 24)
    on(); window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [])
  return (
    <header className={`l-nav ${scrolled ? 'is-scrolled' : ''}`}>
      <div className="l-nav-inner">
        <Brand dark />
        <nav className="l-links" aria-label="Sections">
          <a href="#product">Product</a>
          <a href="#how">How it works</a>
          <a href="#grounding">Grounding</a>
          <a href="#stack">Architecture</a>
        </nav>
        <div className="l-nav-cta">
          {!signedIn && <Link to="/login" className="l-signin">Sign in</Link>}
          <Link to={workspace} className="btn btn-hl btn-sm">{signedIn ? 'Open workspace' : 'Get started'} <ArrowRight size={15} /></Link>
        </div>
      </div>
    </header>
  )
}

export default function Landing() {
  const { user } = useAuth()
  const workspace = user ? '/app' : '/login'
  useReveal()

  return (
    <div className="landing">
      <Nav workspace={workspace} signedIn={!!user} />

      {/* ------------------------------------------------ Hero */}
      <section className="l-hero">
        <div className="l-hero-bg" aria-hidden="true"><div className="l-grid" /><div className="l-orb o1" /><div className="l-orb o2" /></div>
        <div className="l-wrap l-hero-copy">
          <a href="#grounding" className="l-kicker rise"><span className="l-kicker-tag">RAG</span> Enterprise GenAI knowledge assistant <ArrowRight size={14} /></a>
          <h1 className="rise d1">Answers your documents<br />can <em className="hl-word">stand behind.</em></h1>
          <p className="l-lede rise d2">KnowledgeHub ingests structured and unstructured documents (PDF, DOCX, TXT, CSV, JSON, XLSX) into a Qwen3-embedded ChromaDB repository, answers questions through a RAG pipeline, and verifies every claim against its cited source, behind a FastAPI service with guardrails and observability.</p>
          <div className="l-actions rise d3">
            <Link to={workspace} className="btn btn-hl btn-lg">Open the workspace <ArrowRight size={18} /></Link>
            <a href="#how" className="btn btn-glass btn-lg">See how it works</a>
          </div>
          <ul className="l-facts rise d4">
            <li><Check size={15} /> 6 document formats</li>
            <li><Check size={15} /> Claim-level verification</li>
            <li><Check size={15} /> Admin &amp; user roles</li>
          </ul>
        </div>
        <div className="l-wrap"><HeroProduct /></div>
      </section>

      {/* ------------------------------------------------ Formats */}
      <section id="product" className="l-section">
        <div className="l-wrap">
          <div className="l-head reveal">
            <span className="l-eyebrow">Every source, precisely located</span>
            <h2>Reads the files your teams<br />already <em>work in.</em></h2>
            <p>Each passage keeps an exact source location, so every citation points somewhere you can check — a page, a row, a paragraph.</p>
          </div>
          <div className="format-grid">
            {FORMAT_LOCATORS.map(([key, name, loc], i) => (
              <div className="format-card reveal" style={{ transitionDelay: `${i * 60}ms` }} key={key}>
                <span className={`fmt fmt-${key}`}>{name}</span>
                <div><b>{name}</b><small className="mono">{loc}</small></div>
              </div>
            ))}
          </div>
          <p className="l-footnote reveal">Locators shown are examples of each format’s location style.</p>
        </div>
      </section>

      {/* ------------------------------------------------ Bento */}
      <section className="l-section l-section-tight">
        <div className="l-wrap bento">
          <article className="bento-card b-wide reveal">
            <div className="b-copy">
              <span className="b-icon"><Search size={20} /></span>
              <h3>Ask in plain language.</h3>
              <p>Semantic retrieval finds relevant passages and structured records by meaning, then hands only the best-matching context to the model.</p>
            </div>
            <div className="b-visual b-retrieve" aria-hidden="true">
              <div className="b-query"><Search size={15} /> Who owns the travel budget?</div>
              {[['S1', 'Cost centres.xlsx', 'Sheet: Owners, Row 9', 92], ['S2', 'Finance handbook.docx', 'Paragraph 14', 74], ['S3', 'Travel policy.pdf', 'Page 3', 58]].map(([l, f, loc, w], i) => (
                <div className="b-hit" key={l} style={{ '--w': `${w}%`, '--i': i }}><span className="cite">{l}</span><span><b>{f}</b><small>{loc}</small></span><i /></div>
              ))}
            </div>
          </article>
          <article className="bento-card reveal">
            <span className="b-icon"><Upload size={20} /></span>
            <h3>One governed library.</h3>
            <p>Administrators upload and remove documents; duplicate content is detected before it is indexed twice.</p>
            <div className="b-upload" aria-hidden="true"><span className="fmt fmt-pdf fmt-sm">PDF</span><div><b>Q3 procurement.pdf</b><i><em /></i></div><Check size={16} /></div>
          </article>
          <article className="bento-card reveal">
            <span className="b-icon"><LockKeyhole size={20} /></span>
            <h3>Role-aware by default.</h3>
            <p>Every request carries a JWT. Upload and deletion are enforced server-side for administrators only.</p>
            <div className="b-roles" aria-hidden="true">
              <div><UserRound size={15} /><b>User</b><span>Ask · Browse</span></div>
              <div className="admin"><KeyRound size={15} /><b>Admin</b><span>Ask · Browse · Upload · Delete</span></div>
            </div>
          </article>
          <article className="bento-card b-wide b-status reveal">
            <div className="b-copy">
              <span className="b-icon"><Activity size={20} /></span>
              <h3>Honest service health.</h3>
              <p>A live check of the API, vector store, embedding model and generation provider — reachability only, never a quality score.</p>
            </div>
            <div className="b-visual b-health" aria-hidden="true">
              {['FastAPI', 'ChromaDB', 'Ollama', 'Embedding model', 'Generation provider'].map((s, i) => (
                <div key={s} style={{ '--i': i }}><span className="dot" /><b>{s}</b><small>checked on request</small></div>
              ))}
            </div>
          </article>
        </div>
      </section>

      {/* ------------------------------------------------ How it works */}
      <section id="how" className="l-section l-how">
        <div className="l-wrap">
          <div className="l-head reveal">
            <span className="l-eyebrow">How it works</span>
            <h2>Two pipelines.<br /><em>One accountable answer.</em></h2>
            <p>An explanatory view of the existing indexing and question-answering flow behind the workspace.</p>
          </div>
          <div className="l-pipes">
            <div className="reveal"><Pipeline title="Indexing" caption="Prepare knowledge for search" steps={INDEX_FLOW} /></div>
            <div className="reveal"><Pipeline title="Answering" caption="Retrieve, respond, verify" steps={ANSWER_FLOW} accent /></div>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------ Grounding */}
      <section id="grounding" className="l-section">
        <div className="l-wrap l-ground">
          <div className="l-head l-head-left reveal">
            <span className="l-eyebrow">Grounding</span>
            <h2>Unsupported claims <em>don’t ship.</em></h2>
            <p>The draft answer is split into atomic claims. Each one is checked against the evidence it cites. Claims that fail are removed — and if nothing survives, the assistant abstains instead of guessing.</p>
            <ul className="g-list">
              <li><span className="pill pill-ok"><ShieldCheck size={13} /> Evidence checks passed</span></li>
              <li><span className="pill pill-warn">Partially verified</span></li>
              <li><span className="pill pill-warn">Insufficient evidence</span></li>
              <li><span className="pill pill-bad">Unsupported claims rejected</span></li>
            </ul>
          </div>
          <div className="g-card reveal" aria-label="Illustrative verification example">
            <div className="g-card-top"><span>Claim verification</span><span className="hp-tag">Illustrative</span></div>
            <div className="g-claim ok"><span className="g-mark"><Check size={14} /></span><div><p>Claims are due within 30 calendar days of travel.</p><small><span className="cite">S1</span> Supported by Travel policy.pdf · Page 7</small></div></div>
            <div className="g-claim ok"><span className="g-mark"><Check size={14} /></span><div><p>Late claims need budget-holder approval.</p><small><span className="cite">S3</span> Supported by Travel policy.pdf · Page 8</small></div></div>
            <div className="g-claim bad"><span className="g-mark"><X size={14} /></span><div><p>Receipts are optional for claims under $50.</p><small>No supporting evidence — removed from the answer</small></div></div>
            <div className="g-result"><ShieldCheck size={16} /> Released with 2 verified claims</div>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------ Stack */}
      <section id="stack" className="l-section l-stack">
        <div className="l-wrap">
          <div className="l-head reveal">
            <span className="l-eyebrow">Architecture</span>
            <h2>Purposeful, <em>inspectable</em> parts.</h2>
            <p>The workspace talks to the project’s existing FastAPI backend. No direct model calls from the browser, no hidden services.</p>
          </div>
          <div className="stack-grid">
            {STACK.map(([Icon, name, role], i) => (
              <div className="stack-item reveal" style={{ transitionDelay: `${i * 50}ms` }} key={name}>
                <span><Icon size={19} /></span>
                <div><b>{name}</b><small>{role}</small></div>
              </div>
            ))}
          </div>
          <div className="l-scope reveal">
            <b>Scope, stated plainly.</b>
            <span>KnowledgeHub is a local academic prototype — not a production deployment. Verification reduces unsupported answers but does not guarantee factual accuracy. Scanned-PDF OCR, complex merged tables and MFA are not included.</span>
          </div>
        </div>
      </section>

      {/* ------------------------------------------------ CTA */}
      <section className="l-cta-wrap">
        <div className="l-wrap">
          <div className="l-cta reveal">
            <div className="l-cta-mark"><BrandMark size={28} /></div>
            <h2>Put your documents <em>to work.</em></h2>
            <p>Sign in with the account your administrator created and start asking.</p>
            <Link to={workspace} className="btn btn-hl btn-lg">Open the workspace <ArrowUpRight size={18} /></Link>
          </div>
        </div>
      </section>

      <footer className="l-footer">
        <div className="l-wrap l-footer-inner">
          <Brand dark />
          <span>Enterprise knowledge assistant · local academic prototype</span>
          <a href="#top" onClick={e => { e.preventDefault(); window.scrollTo({ top: 0, behavior: 'smooth' }) }}>Back to top ↑</a>
        </div>
      </footer>
    </div>
  )
}
