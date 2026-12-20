import { Check, Database, FileSearch, FileUp, Layers, MessageSquareText, ScanSearch, ShieldAlert, ShieldCheck, Sparkles, Split } from 'lucide-react'

// Describes the existing backend pipeline (see repository README). Explanatory only.
export const INDEX_FLOW = [
  { icon: FileUp, title: 'Upload', text: 'Admin uploads PDF, DOCX, TXT, CSV, JSON or XLSX up to 10 MB' },
  { icon: FileSearch, title: 'Parse & locate', text: 'Text keeps its page, row, sheet, paragraph, line or JSON path' },
  { icon: Split, title: 'Chunk', text: 'Format-aware chunks with document and section context' },
  { icon: Layers, title: 'Embed', text: 'Qwen3-Embedding 4B via local Ollama' },
  { icon: Database, title: 'Store', text: 'Cosine-distance ChromaDB collection' },
]

export const ANSWER_FLOW = [
  { icon: MessageSquareText, title: 'Ask', text: 'Authenticated question sent with a bearer token' },
  { icon: ShieldAlert, title: 'Guardrail', text: 'Rejects empty, oversized or grounding-bypass questions' },
  { icon: ScanSearch, title: 'Retrieve', text: 'Up to 10 candidates, up to 6 chunks selected' },
  { icon: Sparkles, title: 'Generate', text: 'Groq gpt-oss-20b writes an answer with [S#] citations' },
  { icon: ShieldCheck, title: 'Verify', text: 'Atomic claims checked against the cited evidence' },
  { icon: Check, title: 'Deliver', text: 'Cited answer — or a safe abstention' },
]

export default function Pipeline({ title, caption, steps, tone = 'dark', accent = false }) {
  return (
    <div className={`pipe pipe-${tone} ${accent ? 'pipe-accent' : ''}`}>
      <div className="pipe-head">
        <b>{title}</b>
        <span>{caption}</span>
      </div>
      <ol className="pipe-steps" style={{ '--n': steps.length }}>
        {steps.map(({ icon: Icon, title: t, text }, i) => (
          <li key={t} className="pipe-step" style={{ '--i': i }}>
            <span className="pipe-node"><Icon size={18} strokeWidth={1.8} /></span>
            <span className="pipe-index mono">{String(i + 1).padStart(2, '0')}</span>
            <b>{t}</b>
            <small>{text}</small>
          </li>
        ))}
      </ol>
    </div>
  )
}
