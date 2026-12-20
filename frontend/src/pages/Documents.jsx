import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, BookOpenText, Check, CheckCircle2, Copy, FileUp, Info, LockKeyhole, RefreshCw, Search, Trash2, UploadCloud, X, XCircle } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import PageHeader from '../components/PageHeader'
import { FORMATS, fmtClass, formatBytes } from '../lib/grounding'
import useCopyFeedback from '../lib/useCopyFeedback'

const ACCEPT = '.pdf,.docx,.txt,.csv,.json,.xlsx'
const MAX_BYTES = 10 * 1024 * 1024

function UploadPanel({ busy, onUpload, notice, onDismiss }) {
  const [file, setFile] = useState(null)
  const [drag, setDrag] = useState(false)
  const picker = useRef()
  const ext = file ? file.name.split('.').pop().toLowerCase() : ''
  const tooBig = file && file.size > MAX_BYTES

  function choose(f) { if (f) setFile(f) }
  async function submit() {
    if (!file) return
    const ok = await onUpload(file)
    if (ok) { setFile(null); if (picker.current) picker.current.value = '' }
  }

  return (
    <section className="card upload rise d1">
      <div className="card-head">
        <div><h3>Add documents</h3><p>PDF, DOCX, TXT, CSV, JSON or XLSX · up to 10 MB · duplicates are detected automatically</p></div>
        <span className="pill pill-info"><LockKeyhole size={13} /> Admin</span>
      </div>
      <label
        className={`drop ${drag ? 'is-drag' : ''} ${file ? 'has-file' : ''}`}
        onDragOver={e => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={e => { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files?.[0]) }}
      >
        <input ref={picker} type="file" accept={ACCEPT} className="sr-only" onChange={e => choose(e.target.files?.[0] || null)} />
        {file ? (
          <div className="drop-file">
            <span className={fmtClass(ext)}>{ext.slice(0, 4).toUpperCase()}</span>
            <div><b>{file.name}</b><small className={tooBig ? 'text-bad' : ''}>{formatBytes(file.size)}{tooBig && ' · exceeds the 10 MB limit'}</small></div>
            <button type="button" className="icon-btn" aria-label="Remove selected file" onClick={e => { e.preventDefault(); setFile(null); if (picker.current) picker.current.value = '' }}><X size={17} /></button>
          </div>
        ) : (
          <div className="drop-empty">
            <span className="drop-icon"><UploadCloud size={24} /></span>
            <b>Drop a file here, or <u>browse</u></b>
            <small>{FORMATS.map(f => f.toUpperCase()).join(' · ')}</small>
          </div>
        )}
      </label>
      <div className="upload-foot">
        {notice ? (
          <div className={`notice notice-${notice.tone}`} role="status">
            {notice.tone === 'ok' ? <CheckCircle2 size={17} /> : notice.tone === 'warn' ? <AlertTriangle size={17} /> : <XCircle size={17} />}
            <span>{notice.text}</span>
            <button className="icon-btn" onClick={onDismiss} aria-label="Dismiss"><X size={15} /></button>
          </div>
        ) : <span className="upload-hint"><Info size={15} /> Indexing runs on upload and can take a moment for large files.</span>}
        <button className="btn btn-ink" disabled={!file || busy || tooBig} onClick={submit}>
          {busy ? <><span className="spinner" /> Indexing…</> : <><FileUp size={16} /> Upload and index</>}
        </button>
      </div>
    </section>
  )
}

export default function Documents() {
  const { session, user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [search, setSearch] = useState('')
  const [format, setFormat] = useState('all')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState(null)
  const [confirm, setConfirm] = useState(null)
  const [copied, copy] = useCopyFeedback(1400)
  const token = session?.access_token
  const isAdmin = user?.role === 'admin'

  const refresh = () => {
    setLoading(true); setError('')
    return api('/documents', { token }).then(setData).catch(e => setError(e.message)).finally(() => setLoading(false))
  }
  useEffect(() => { refresh() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const all = data?.documents || []
  const docs = all.filter(d => d.filename.toLowerCase().includes(search.toLowerCase()) && (format === 'all' || d.file_type === format))
  const counts = useMemo(() => all.reduce((a, d) => ({ ...a, [d.file_type]: (a[d.file_type] || 0) + 1 }), {}), [all])
  const totals = useMemo(() => all.reduce((a, d) => ({ chunks: a.chunks + (d.chunks_created || 0), indexed: a.indexed + (d.indexed_chunks || 0), bytes: a.bytes + (d.file_size || 0) }), { chunks: 0, indexed: 0, bytes: 0 }), [all])

  async function upload(file) {
    setBusy(true); setNotice(null)
    try {
      const form = new FormData(); form.append('file', file)
      await api('/documents/upload', { token, method: 'POST', body: form, timeout: 300000 })
      setNotice({ tone: 'ok', text: `${file.name} uploaded and indexed.` })
      await refresh()
      return true
    } catch (e) {
      setNotice(e.status === 409 ? { tone: 'warn', text: 'This document content is already indexed.' } : { tone: 'bad', text: e.message })
      return false
    } finally { setBusy(false) }
  }

  async function remove() {
    if (!confirm) return
    setBusy(true)
    try {
      await api(`/documents/${confirm.document_id}`, { token, method: 'DELETE', timeout: 60000 })
      setNotice({ tone: 'ok', text: `${confirm.filename} deleted.` })
      setConfirm(null); await refresh()
    } catch (e) { setNotice({ tone: 'bad', text: e.message }); setConfirm(null) }
    finally { setBusy(false) }
  }

  useEffect(() => {
    if (!confirm) return
    const onKey = e => { if (e.key === 'Escape' && !busy) setConfirm(null) }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  }, [confirm, busy])

  return (
    <main className="page">
      <PageHeader eyebrow="Document library" title="Knowledge base" subtitle="The files currently available to the assistant, with their indexing state." action={<button className="btn btn-ghost" onClick={refresh} disabled={loading}><RefreshCw size={16} className={loading ? 'spin' : ''} /> Refresh</button>} />

      <div className="kb-stats rise d1">
        <div><small>Documents</small><b>{data?.total_documents ?? '—'}</b></div>
        <div><small>Chunks created</small><b>{data ? totals.chunks.toLocaleString() : '—'}</b></div>
        <div><small>Indexed vectors</small><b>{data ? totals.indexed.toLocaleString() : '—'}</b></div>
        <div><small>Stored size</small><b>{data ? formatBytes(totals.bytes) : '—'}</b></div>
        <div className="kb-collection"><small>Active collection</small><b className="mono" title={data?.active_collection}>{data?.active_collection || '—'}</b></div>
      </div>

      {isAdmin
        ? <UploadPanel busy={busy} onUpload={upload} notice={notice} onDismiss={() => setNotice(null)} />
        : <div className="permission rise d1"><LockKeyhole size={17} /><span><b>Read-only access.</b> Upload and deletion are reserved for administrators.</span></div>}
      {!isAdmin && notice && <div className={`notice notice-${notice.tone}`}><span>{notice.text}</span></div>}

      <section className="card table-card rise d2">
        <div className="toolbar">
          <label className="search">
            <Search size={16} />
            <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search by filename" aria-label="Search documents" />
            {search && <button className="icon-btn" onClick={() => setSearch('')} aria-label="Clear search"><X size={14} /></button>}
          </label>
          <div className="seg" role="tablist" aria-label="Filter by format">
            <button role="tab" aria-selected={format === 'all'} className={format === 'all' ? 'on' : ''} onClick={() => setFormat('all')}>All <span>{all.length}</span></button>
            {FORMATS.map(f => (
              <button role="tab" key={f} aria-selected={format === f} className={format === f ? 'on' : ''} onClick={() => setFormat(f)} disabled={!counts[f]}>{f.toUpperCase()} {counts[f] ? <span>{counts[f]}</span> : null}</button>
            ))}
          </div>
        </div>

        {error ? (
          <div className="inline-error"><XCircle size={17} /> {error} <button className="btn btn-ghost btn-sm" onClick={refresh}>Retry</button></div>
        ) : !data ? (
          <div className="skeleton-list pad">{[0, 1, 2, 3].map(i => <div key={i} className="skeleton-row" />)}</div>
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr><th>Document</th><th>Format</th><th>Size</th><th>Chunks</th><th>Index status</th><th>Document ID</th>{isAdmin && <th aria-label="Actions" />}</tr>
              </thead>
              <tbody>
                {docs.map(d => {
                  const complete = d.indexed_chunks > 0 && d.indexed_chunks === d.chunks_created
                  return (
                    <tr key={d.document_id}>
                      <td><div className="doc-cell"><span className={`${fmtClass(d.file_type)} fmt-sm`}>{String(d.file_type || 'file').slice(0, 4).toUpperCase()}</span><b title={d.filename}>{d.filename}</b></div></td>
                      <td><span className="tag mono">{String(d.file_type || '').toUpperCase()}</span></td>
                      <td className="num">{formatBytes(d.file_size)}</td>
                      <td className="num">{d.chunks_created ?? '—'}</td>
                      <td>
                        <span className={`pill ${complete ? 'pill-ok' : 'pill-warn'}`}><span className="dot" />{complete ? 'Indexed' : 'Partially indexed'}</span>
                        <small className="sub">{d.indexed_chunks ?? 0} / {d.chunks_created ?? 0} vectors</small>
                      </td>
                      <td><button className="id-chip mono" onClick={() => copy(d.document_id, d.document_id)} title="Copy document ID">{d.document_id.length > 14 ? `${d.document_id.slice(0, 8)}…${d.document_id.slice(-4)}` : d.document_id}{copied === d.document_id ? <Check size={13} /> : <Copy size={13} />}</button></td>
                      {isAdmin && <td className="actions"><button className="btn-delete" onClick={() => setConfirm(d)} aria-label={`Delete ${d.filename}`}><Trash2 size={15} /> Delete</button></td>}
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {!docs.length && (
              <div className="empty">
                <span className="empty-icon"><BookOpenText size={22} /></span>
                <b>{search || format !== 'all' ? 'No matching documents' : 'No documents uploaded yet'}</b>
                <span>{search || format !== 'all' ? 'Try a different search or format.' : 'Documents added to the knowledge base will appear here.'}</span>
              </div>
            )}
          </div>
        )}
      </section>

      {confirm && (
        <div className="modal-backdrop" role="presentation" onClick={() => !busy && setConfirm(null)}>
          <section className="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-title" onClick={e => e.stopPropagation()}>
            <span className="modal-icon"><Trash2 size={20} /></span>
            <h2 id="confirm-title">Delete this document?</h2>
            <p><b>{confirm.filename}</b> and its indexed vectors will be removed from the local knowledge base. This cannot be undone.</p>
            <div className="modal-actions">
              <button className="btn btn-ghost" onClick={() => setConfirm(null)} disabled={busy}>Cancel</button>
              <button className="btn btn-danger" disabled={busy} onClick={remove}>{busy ? <><span className="spinner" /> Deleting…</> : 'Delete document'}</button>
            </div>
          </section>
        </div>
      )}
    </main>
  )
}
