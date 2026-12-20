/**
 * The demo is a per-tab choice made on the login page ("Explore the demo"). While it is on, API calls
 * are answered with fictional sample data from demoApi.js instead of the FastAPI backend.
 */
const FLAG = 'knowledgehub.demo'

export function isDemo() {
  try { return sessionStorage.getItem(FLAG) === '1' } catch { return false }
}

export function setDemo(on) {
  try { if (on) sessionStorage.setItem(FLAG, '1'); else sessionStorage.removeItem(FLAG) } catch { /* storage unavailable */ }
}

/** The questions the demo can answer, as [question, hint]; answers live in demoApi.js. */
export const DEMO_SUGGESTIONS = [
  ['What does the travel policy say about expense claims and hotels?', 'Policy lookup across a PDF'],
  ['Which department and cost centre is employee E-1042 in, and who owns that cost centre?', 'Structured lookup across CSV and XLSX'],
  ['What is the company’s parental leave policy?', 'See a safe abstention'],
]
