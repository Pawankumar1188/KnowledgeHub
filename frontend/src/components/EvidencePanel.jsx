import { useEffect, useRef, useState } from 'react'
import { Check, ChevronDown, FileSearch, ShieldAlert, ShieldCheck, ShieldX, X } from 'lucide-react'
import { CITATION, VERDICT, fmtClass, formatMs, grounding } from '../lib/grounding'

const toneIcon = { ok: ShieldCheck, warn: ShieldAlert, bad: ShieldX, muted: ShieldCheck }
export const locatorOf = s => s.source_locator || (s.page ? `Page ${s.page}` : 'Location unavailable')

function SourceCard({ source, cited, active, tick, onSelect }) {
  const [open, setOpen] = useState(cited)
  const ref = useRef(null)
  useEffect(() => { if (active) { setOpen(true); ref.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) } }, [active, tick])
  const excerpt = source.snippet || source.text
  return (
    <article ref={ref} className={`src ${cited ? 'is-cited' : ''} ${active ? 'is-active' : ''}`}>
      <button type="button" className="src-head" onClick={() => { setOpen(!open); onSelect?.(source.label) }} aria-expanded={open}>
        <span className={`${fmtClass(source.file_type)} fmt-sm`}>{String(source.file_type || 'file').slice(0, 4).toUpperCase()}</span>
        <span className="src-meta"><b title={source.filename}>{source.filename}</b><small>{locatorOf(source)}</small></span>
        <span className="cite">{source.label}</span>
        <ChevronDown size={16} className={`chev ${open ? 'up' : ''}`} />
      </button>
      {open && excerpt && <blockquote className="src-excerpt">{excerpt}{excerpt.length >= 350 && '…'}</blockquote>}
    </article>
  )
}

function OtherContext({ sources, activeLabel, tick, onSelect }) {
  const [open, setOpen] = useState(false)
  const containsActive = sources.some(s => s.label === activeLabel)
  useEffect(() => { if (containsActive) setOpen(true) }, [containsActive, activeLabel])
  return (
    <section className="ev-section ev-other">
      <button type="button" className="ev-other-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
        <h4>Other retrieved context <span>{sources.length}</span></h4><ChevronDown size={16} className={`chev ${open ? 'up' : ''}`} />
      </button>
      {open && sources.map(s => <SourceCard key={s.label} source={s} cited={false} active={activeLabel === s.label} tick={tick} onSelect={onSelect} />)}
    </section>
  )
}

export default function EvidencePanel({ message, activeLabel, tick, onSelect, onClose }) {
  if (!message) {
    return (
      <aside className="evidence">
        <div className="ev-head"><div><b>Evidence</b><small>Sources behind each answer</small></div>{onClose && <button className="icon-btn ev-close" onClick={onClose} aria-label="Close evidence"><X size={18} /></button>}</div>
        <div className="ev-empty">
          <span className="ev-empty-icon"><FileSearch size={22} /></span>
          <b>No answer selected</b>
          <p>Ask a question, then select a citation like <span className="cite">S1</span> to inspect the exact passage it came from.</p>
        </div>
      </aside>
    )
  }

  const sources = message.sources || []
  const usedLabels = message.citations_used || []
  const cited = sources.filter(s => usedLabels.includes(s.label))
  const other = sources.filter(s => !usedLabels.includes(s.label))
  const g = grounding(message.grounding_status)
  const Icon = toneIcon[g.tone] || ShieldCheck
  const verified = Array.isArray(message.claims_verified) ? message.claims_verified.length : null
  const rejected = Array.isArray(message.claims_rejected) ? message.claims_rejected.length : null
  const details = Array.isArray(message.grounding_details) ? message.grounding_details.filter(d => d && typeof d.claim === 'string') : []
  const timings = [
    ['Retrieval', formatMs(message.retrieval_diagnostics?.retrieval_latency_ms)],
    ['Generation', formatMs(message.generation_latency_ms)],
    ['Verification', formatMs(message.verification_latency_ms)],
  ].filter(([, v]) => v)

  return (
    <aside className="evidence">
      <div className="ev-head">
        <div><b>Evidence</b><small>{sources.length} retrieved · {cited.length} cited</small></div>
        {onClose && <button className="icon-btn ev-close" onClick={onClose} aria-label="Close evidence"><X size={18} /></button>}
      </div>
      <div className="ev-scroll">
        <div className={`ev-verdict tone-${g.tone}`}>
          <span className="ev-verdict-icon"><Icon size={18} /></span>
          <div><b>{g.label}</b><p>{g.description}</p></div>
        </div>

        {(verified !== null || rejected !== null || message.citation_status) && (
          <div className="ev-stats">
            {verified !== null && <div><b>{verified}</b><small>Verified</small></div>}
            {rejected !== null && <div><b>{rejected}</b><small>Removed</small></div>}
            {message.citation_status && <div className="ev-stat-text"><b>{CITATION[message.citation_status] || message.citation_status}</b><small>Citation check</small></div>}
          </div>
        )}

        {cited.length > 0 && (
          <section className="ev-section">
            <h4>Cited sources <span>{cited.length}</span></h4>
            {cited.map(s => <SourceCard key={s.label} source={s} cited active={activeLabel === s.label} tick={tick} onSelect={onSelect} />)}
          </section>
        )}

        {details.length > 0 && (
          <section className="ev-section">
            <h4>Claim verification <span>{details.length}</span></h4>
            <div className="claims">
              {details.map((d, i) => {
                const v = VERDICT[d.verdict] || { label: d.verdict || 'Unknown', tone: 'muted' }
                return (
                  <div key={i} className={`claim tone-${v.tone}`}>
                    <span className="claim-mark">{v.tone === 'ok' ? <Check size={13} /> : <X size={13} />}</span>
                    <div>
                      <p>{d.claim}</p>
                      <small>{v.label}{Array.isArray(d.sources) && d.sources.length > 0 && <> · {d.sources.map(l => <button type="button" key={l} className="cite" onClick={() => onSelect?.(l)}>{l}</button>)}</>}</small>
                    </div>
                  </div>
                )
              })}
            </div>
          </section>
        )}

        {other.length > 0 && <OtherContext sources={other} activeLabel={activeLabel} tick={tick} onSelect={onSelect} />}

        {!sources.length && <p className="ev-note">No sources were returned for this answer.</p>}

        {timings.length > 0 && (
          <div className="ev-timing">
            {timings.map(([k, v]) => <span key={k}><small>{k}</small><b className="mono">{v}</b></span>)}
          </div>
        )}
        <p className="ev-note">Evidence checks help ground answers; they do not guarantee factual accuracy.</p>
      </div>
    </aside>
  )
}
