// Display metadata for the grounding and citation statuses returned by /chat/ask.
// Labels describe the backend's own statuses; nothing here is computed client-side.

export const GROUNDING = {
  supported_by_verifier: { label: 'Evidence checks passed', tone: 'ok', description: 'Every remaining claim was verified against the cited evidence.' },
  partially_supported: { label: 'Partially verified', tone: 'warn', description: 'Some claims were verified; unsupported ones were removed.' },
  unsupported: { label: 'Unsupported claims rejected', tone: 'bad', description: 'The verifier could not support the generated claims, so they were rejected.' },
  insufficient_evidence: { label: 'Insufficient evidence', tone: 'warn', description: 'The retrieved documents did not contain enough evidence to answer.' },
  not_required: { label: 'No verification required', tone: 'muted', description: 'The answer made no factual claims (for example, a safe abstention).' },
  verification_failed: { label: 'Verification unavailable', tone: 'bad', description: 'The evidence verifier could not run, so no answer was released.' },
}

export function grounding(status) {
  return GROUNDING[status] || { label: 'Grounding status unavailable', tone: 'muted', description: 'The service did not return a grounding status.' }
}

export const CITATION = {
  valid: 'Citations valid',
  invalid: 'Unknown citation labels',
  not_required: 'No citations required',
  verification_failed: 'Citation check unavailable',
}

export const VERDICT = {
  supported: { label: 'Supported', tone: 'ok' },
  contradicted: { label: 'Contradicted', tone: 'bad' },
  insufficient_evidence: { label: 'Insufficient evidence', tone: 'warn' },
}

export const FORMATS = ['pdf', 'docx', 'txt', 'csv', 'json', 'xlsx']

export const fmtClass = type => `fmt fmt-${FORMATS.includes(String(type).toLowerCase()) ? String(type).toLowerCase() : 'other'}`

export function formatBytes(bytes) {
  if (typeof bytes !== 'number' || Number.isNaN(bytes)) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

export function formatMs(ms) {
  if (typeof ms !== 'number' || Number.isNaN(ms)) return null
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`
}
