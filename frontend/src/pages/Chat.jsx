import { Fragment, useEffect, useRef, useState } from 'react'
import { ArrowRight, ArrowUp, Check, Copy, FileSearch, PanelRight, Plus, ShieldCheck, Sparkles } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import EvidencePanel from '../components/EvidencePanel'
import useCopyFeedback from '../lib/useCopyFeedback'
import { DEMO_MODE, DEMO_SUGGESTIONS } from '../demo/demoMode'
import { grounding } from '../lib/grounding'

const suggestions = [
  ['What information is available in my documents?', 'Get an overview of the knowledge base'],
  ['Summarize the key policy requirements', 'Pull the main rules from policy documents'],
  ['Find a specific record or value', 'Look up a row, figure or field'],
]
const MAX = 2000
const SUGGESTIONS = DEMO_MODE ? DEMO_SUGGESTIONS : suggestions

/** Renders answer text with [S1] / [S1, S2] citations as clickable highlighter chips and **bold** runs. */
function AnswerText({ text, onCite, active }) {
  const parts = String(text).split(/(\[S\d+(?:\s*,\s*S\d+)*\])/g)
  return parts.map((part, i) => {
    const m = part.match(/^\[(S\d+(?:\s*,\s*S\d+)*)\]$/)
    if (m) return <Fragment key={i}>{m[1].split(/\s*,\s*/).map(l => <button type="button" key={l} className={`cite ${active === l ? 'is-active' : ''}`} onClick={() => onCite(l)} title={`Show source ${l}`}>{l}</button>)}</Fragment>
    return <Fragment key={i}>{part.split(/(\*\*[^*]+\*\*)/g).map((seg, j) => /^\*\*[^*]+\*\*$/.test(seg) ? <strong key={j}>{seg.slice(2, -2)}</strong> : seg)}</Fragment>
  })
}

function Thinking() {
  const [secs, setSecs] = useState(0)
  useEffect(() => { const t = setInterval(() => setSecs(s => s + 1), 1000); return () => clearInterval(t) }, [])
  return (
    <div className="msg msg-assistant">
      <span className="msg-avatar ai"><Sparkles size={15} /></span>
      <div className="msg-body">
        <div className="msg-name">KnowledgeHub</div>
        <div className="thinking"><span className="thinking-dots"><i /><i /><i /></span>Searching documents and verifying evidence…<span className="mono thinking-time">{secs}s</span></div>
      </div>
    </div>
  )
}

export default function Chat() {
  const { session, user } = useAuth()
  const [messages, setMessages] = useState([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null)
  const [active, setActive] = useState({ label: null, tick: 0 })
  const [drawer, setDrawer] = useState(false)
  const [copied, copy] = useCopyFeedback(1600)
  const nextId = useRef(0)
  const end = useRef(null)
  const input = useRef(null)
  const token = session?.access_token
  const initial = (user?.username || 'Y')[0].toUpperCase()

  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [messages, busy])
  useEffect(() => {
    const el = input.current; if (!el) return
    el.style.height = 'auto'; el.style.height = `${Math.min(el.scrollHeight, 180)}px`
  }, [question])

  async function send(value = question) {
    const q = value.trim()
    if (!q || busy) return
    setMessages(m => [...m, { id: nextId.current++, role: 'user', content: q }])
    setQuestion(''); setError(null); setBusy(true)
    try {
      const d = await api('/chat/ask', { token, method: 'POST', body: JSON.stringify({ question: q }), timeout: 210000 })
      const id = nextId.current++
      setMessages(m => [...m, {
        id,
        role: 'assistant',
        content: d.answer || 'The assistant returned no answer.',
        sources: d.retrieved_sources || [],
        citations_used: d.citations_used || [],
        citation_status: d.citation_status,
        grounding_status: d.grounding_status,
        grounding_details: d.grounding_details || [],
        claims_verified: d.claims_verified,
        claims_rejected: d.claims_rejected,
        generation_latency_ms: d.generation_latency_ms,
        verification_latency_ms: d.verification_latency_ms,
        retrieval_diagnostics: d.retrieval_diagnostics,
      }])
      setSelected(id)
      setActive({ label: null, tick: 0 })
    } catch (e) {
      setError({ message: e.message, requestId: e.requestId })
      setMessages(m => [...m, { id: nextId.current++, role: 'assistant', content: e.message, error: true }])
    } finally { setBusy(false) }
  }

  function clear() { setMessages([]); setError(null); setSelected(null); setActive({ label: null, tick: 0 }); input.current?.focus() }
  function cite(id, label) { setSelected(id); setActive({ label, tick: Date.now() }); setDrawer(true) }

  const selectedMessage = messages.find(m => m.id === selected && m.role === 'assistant' && !m.error) || null

  return (
    <main className="page page-chat">
      <section className="convo">
        <header className="convo-head">
          <div>
            <h1>Ask Your Docs</h1>
            <p>Grounded answers from your knowledge base, with evidence you can inspect.</p>
          </div>
          <div className="convo-actions">
            <button className="btn btn-ghost btn-sm ev-toggle" onClick={() => setDrawer(true)}><PanelRight size={15} /> Evidence</button>
            <button className="btn btn-ghost btn-sm" onClick={clear} disabled={!messages.length && !busy}><Plus size={15} /> New chat</button>
          </div>
        </header>

        <div className="convo-scroll">
          {!messages.length && !busy ? (
            <div className="welcome">
              <span className="welcome-mark"><Sparkles size={24} /></span>
              <h2>What would you like to know?</h2>
              <p>Ask about information in your documents. Each answer is checked against the passages it cites.</p>
              <div className="suggest">
                {SUGGESTIONS.map(([q, hint], i) => (
                  <button key={q} onClick={() => send(q)} className="suggest-item rise" style={{ animationDelay: `${0.1 + i * 0.06}s` }}>
                    <b>{q}</b><small>{hint}</small><ArrowRight size={16} />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="thread">
              {messages.map(m => m.role === 'user' ? (
                <div key={m.id} className="msg msg-user">
                  <div className="msg-body"><div className="bubble">{m.content}</div></div>
                  <span className="msg-avatar">{initial}</span>
                </div>
              ) : (
                <div key={m.id} className={`msg msg-assistant ${selected === m.id ? 'is-selected' : ''}`}>
                  <span className={`msg-avatar ai ${m.error ? 'err' : ''}`}><Sparkles size={15} /></span>
                  <div className="msg-body">
                    <div className="msg-name">KnowledgeHub</div>
                    <div className={`answer ${m.error ? 'answer-error' : ''}`}>
                      {m.error ? m.content : <AnswerText text={m.content} onCite={l => cite(m.id, l)} active={selected === m.id ? active.label : null} />}
                    </div>
                    {!m.error && (
                      <div className="answer-meta">
                        {(() => { const g = grounding(m.grounding_status); return <span className={`pill pill-${g.tone}`}><ShieldCheck size={13} />{g.label}</span> })()}
                        <button className="meta-btn" onClick={() => { setSelected(m.id); setActive({ label: null, tick: 0 }); setDrawer(true) }}>
                          <FileSearch size={14} /> {(m.citations_used || []).length} cited · {(m.sources || []).length} retrieved
                        </button>
                        <button className="meta-btn icon-only" title="Copy answer" aria-label="Copy answer" onClick={() => copy(m.id, m.content)}>{copied === m.id ? <Check size={14} /> : <Copy size={14} />}</button>
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {busy && <Thinking />}
              <div ref={end} />
            </div>
          )}
        </div>

        <div className="composer-wrap">
          {error?.requestId && <div className="request-id">Request ID: <span className="mono">{error.requestId}</span></div>}
          <form className="composer" onSubmit={e => { e.preventDefault(); send() }}>
            <textarea ref={input} aria-label="Question" rows="1" maxLength={MAX} placeholder="Ask about your documents…" value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} />
            <div className="composer-bar">
              <small><kbd>Enter</kbd> to send · <kbd>Shift</kbd> + <kbd>Enter</kbd> new line</small>
              <span className="composer-right">
                {question.length > MAX * 0.8 && <small className="mono">{question.length}/{MAX}</small>}
                <button className="send" disabled={!question.trim() || busy} aria-label="Send question"><ArrowUp size={18} /></button>
              </span>
            </div>
          </form>
          <p className="disclaimer"><ShieldCheck size={13} /> Evidence checks help ground answers; they do not guarantee factual accuracy.</p>
        </div>
      </section>

      <div className={`ev-dock ${drawer ? 'is-open' : ''}`}>
        <EvidencePanel message={selectedMessage} activeLabel={active.label} tick={active.tick} onSelect={l => setActive({ label: l, tick: Date.now() })} onClose={() => setDrawer(false)} />
      </div>
      {drawer && <button className="scrim ev-scrim" aria-label="Close evidence" onClick={() => setDrawer(false)} />}
    </main>
  )
}
