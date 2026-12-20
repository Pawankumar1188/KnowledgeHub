/**
 * Demo responses, used after "Explore the demo" on the login page, so the workspace can be explored
 * without the FastAPI backend (for example on a static host). Everything here is fictional sample data for the company
 * "Brightwater Analytics". Response shapes mirror the real API so every page renders as it would.
 */
import { ApiError } from '../services/api'
import { DEMO_SUGGESTIONS } from './demoMode'

const doc = (document_id, filename, file_type, file_size, chunks) =>
  ({ document_id, filename, file_type, file_size, chunks_created: chunks, indexed_chunks: chunks })

const DOCUMENTS = [
  doc('demo-travel-policy', 'Travel_Expense_Policy.pdf', 'pdf', 248_310, 14),
  doc('demo-employees', 'Employee_Directory.csv', 'csv', 18_944, 42),
  doc('demo-security', 'IT_Security_Standard.docx', 'docx', 96_120, 11),
  doc('demo-cost-centres', 'Cost_Centres.xlsx', 'xlsx', 27_402, 9),
  doc('demo-catalog', 'Product_Catalog.json', 'json', 12_870, 16),
  doc('demo-onboarding', 'Onboarding_Guide.txt', 'txt', 8_215, 5),
]

const source = (label, documentId, locator, snippet, page = null) => {
  const d = DOCUMENTS.find(x => x.document_id === documentId)
  return { label, filename: d.filename, document_id: d.document_id, file_type: d.file_type, page, source_locator: locator, snippet }
}

const claim = (text, sources, verdict = 'supported') => ({ claim: text, sources, verdict })

function answer({ text, sources, claims, status = 'supported_by_verifier' }) {
  const supported = claims.filter(c => c.verdict === 'supported').map(c => c.claim)
  return {
    answer: text,
    retrieved_sources: sources,
    citations_used: [...new Set(claims.flatMap(c => c.sources))],
    citation_status: 'valid',
    grounding_status: status,
    grounding_details: claims,
    claims_verified: supported,
    claims_rejected: claims.filter(c => c.verdict !== 'supported').map(c => c.claim),
    // Timings are deliberately omitted: nothing was measured in demo mode.
    generation_latency_ms: null,
    verification_latency_ms: null,
    retrieval_diagnostics: null,
  }
}

const TRAVEL = [
  source('S1', 'demo-travel-policy', 'Page 4 · Expense claims', 'Employees must submit travel expense claims within 30 days of returning from a trip. Claims above 500 EUR require approval from the employee’s cost-centre owner before reimbursement.', 4),
  source('S2', 'demo-travel-policy', 'Page 6 · Hotels', 'Hotel bookings are reimbursed up to 160 EUR per night in standard cities and 220 EUR per night in high-cost cities listed in Appendix B.', 6),
  source('S3', 'demo-security', 'Section 3.2 · Passwords', 'All accounts must use passwords of at least 14 characters. Multi-factor authentication is mandatory for remote access.'),
  source('S4', 'demo-onboarding', 'Lines 12–18', 'New starters receive their laptop on day one and complete security training within their first week.'),
]

const RECORD = [
  source('S1', 'demo-employees', 'Row 17', 'employee_id: E-1042 | name: Mira Solberg | department: Finance | location: Oslo | cost_centre: CC-310'),
  source('S2', 'demo-cost-centres', 'Sheet: Owners · Row 9', 'cost_centre: CC-310 | name: Finance Operations | owner: Daniel Okafor | annual_budget_eur: 420000'),
  source('S3', 'demo-employees', 'Row 18', 'employee_id: E-1043 | name: Jonas Weber | department: Sales | location: Berlin | cost_centre: CC-220'),
]

const OVERVIEW = [
  source('S1', 'demo-onboarding', 'Lines 1–6', 'This guide introduces Brightwater Analytics: our teams, the tools you will use and the policies every employee should read in their first month.'),
  source('S2', 'demo-catalog', '$.products[0]', 'id: BW-INSIGHT | name: Brightwater Insight | type: analytics platform | tiers: Starter, Team, Enterprise'),
  source('S3', 'demo-travel-policy', 'Page 1 · Scope', 'This policy covers business travel, accommodation and expense reimbursement for all Brightwater employees.', 1),
]

const SCRIPTED = [
  {
    question: DEMO_SUGGESTIONS[0][0],
    response: answer({
      text: 'Travel expense claims must be submitted within **30 days** of returning, and claims above 500 EUR need approval from the cost-centre owner [S1]. Hotels are reimbursed up to 160 EUR per night in standard cities and 220 EUR in high-cost cities [S2].',
      sources: TRAVEL,
      claims: [
        claim('Travel expense claims must be submitted within 30 days of returning.', ['S1']),
        claim('Claims above 500 EUR need approval from the cost-centre owner.', ['S1']),
        claim('Hotels are reimbursed up to 160 EUR per night in standard cities and 220 EUR in high-cost cities.', ['S2']),
      ],
    }),
  },
  {
    question: DEMO_SUGGESTIONS[1][0],
    response: answer({
      text: 'Employee E-1042, Mira Solberg, works in **Finance** and belongs to cost centre CC-310 [S1]. CC-310 (Finance Operations) is owned by Daniel Okafor [S2].',
      sources: RECORD,
      claims: [
        claim('Employee E-1042, Mira Solberg, works in Finance and belongs to cost centre CC-310.', ['S1']),
        claim('CC-310 (Finance Operations) is owned by Daniel Okafor.', ['S2']),
      ],
    }),
  },
  {
    question: DEMO_SUGGESTIONS[2][0],
    response: {
      ...answer({ text: 'I could not find this in the provided documents.', sources: OVERVIEW, claims: [], status: 'not_required' }),
      citation_status: 'not_required',
    },
  },
]

const UNSCRIPTED = {
  ...answer({
    text: 'This is the read-only demo with sample data, so it can only answer the suggested questions. Run KnowledgeHub locally with the FastAPI backend to ask anything about your own documents.',
    sources: [], claims: [], status: 'not_required',
  }),
  citation_status: 'not_required',
}

const HEALTH = {
  status: 'available',
  demo: true,
  services: {
    fastapi: 'available', chromadb: 'available', ollama: 'available',
    embedding_provider: 'ollama', embedding_model: 'qwen3-embedding:4b', embedding_model_status: 'available',
    generation_provider: 'groq', generation_model: 'openai/gpt-oss-20b', generation_status: 'available',
    collection: 'demo_sample_collection',
  },
}

const USER = { username: 'demo', role: 'admin' }
const normalize = q => q.trim().toLowerCase().replace(/[’']/g, "'")
const wait = ms => new Promise(resolve => setTimeout(resolve, ms))

export async function demoApi(path, { method = 'GET', body } = {}) {
  await wait(path === '/chat/ask' ? 1400 : 250)
  if (path === '/auth/login') return { access_token: 'demo-session', token_type: 'bearer', expires_in: 3600, ...USER }
  if (path === '/auth/me') return USER
  if (path === '/health') return HEALTH
  if (path === '/documents' && method === 'GET') {
    return { total_documents: DOCUMENTS.length, active_collection: HEALTH.services.collection, documents: DOCUMENTS }
  }
  if (path === '/chat/ask') {
    const question = normalize(JSON.parse(body || '{}').question || '')
    return structuredClone(SCRIPTED.find(s => normalize(s.question) === question)?.response || UNSCRIPTED)
  }
  if (path === '/documents/upload' || method === 'DELETE') {
    throw new ApiError('Uploading and deleting documents are disabled in the demo.', 403)
  }
  throw new ApiError('This request is not available in the demo.', 404)
}
