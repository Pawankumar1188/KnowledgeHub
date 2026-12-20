import { isDemo } from '../demo/demoMode'

const BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
export class ApiError extends Error {
  constructor(message, status, requestId, detail) { super(message); this.status = status; this.requestId = requestId; this.detail = detail }
}
export async function api(path, { token, timeout = 30000, ...options } = {}) {
  if (isDemo()) {
    const { demoApi } = await import('../demo/demoApi')
    return demoApi(path, options)
  }
  const controller = new AbortController(); const timer = setTimeout(() => controller.abort(), timeout)
  const headers = new Headers(options.headers || {})
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  try {
    const response = await fetch(`${BASE}${path}`, { ...options, headers, signal: controller.signal })
    let payload = null
    try { payload = await response.json() } catch { /* malformed/empty response */ }
    if (!response.ok) {
      if (response.status === 401 && token) window.dispatchEvent(new Event('knowledgehub:session-invalid'))
      const raw = payload?.detail
      const detail = typeof raw === 'string' ? raw : raw?.message || ''
      const message = response.status === 429 || detail.toLowerCase().includes('rate limit')
        ? 'The answer service is rate limited. Wait a moment and try again.'
        : response.status === 503 ? 'The assistant service is temporarily unavailable. Please retry shortly.'
          : detail || `Request failed (${response.status}).`
      throw new ApiError(message, response.status, response.headers.get('X-Request-ID'), raw)
    }
    if (payload === null) {
      // FastAPI always replies with JSON. A static host without the backend answers /api routes with
      // its HTML page or an empty body instead.
      const json = (response.headers.get('content-type') || '').includes('application/json')
      throw new ApiError(!json ? 'No API is connected to this site. Run the FastAPI backend to sign in, or explore the demo.'
        : 'The service returned an invalid response.', response.status)
    }
    return payload
  } catch (error) {
    if (error.name === 'AbortError') throw new ApiError('The request took too long. Please try again.')
    if (error instanceof ApiError) throw error
    throw new ApiError('Could not connect to the API. Check that FastAPI is running.')
  } finally { clearTimeout(timer) }
}
