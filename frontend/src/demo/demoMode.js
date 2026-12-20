/** True only in builds made with VITE_DEMO_MODE=true: the app then uses sample data, not the API. */
export const DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'true'

/** The questions the demo can answer, as [question, hint]; answers live in demoApi.js. */
export const DEMO_SUGGESTIONS = [
  ['What does the travel policy say about expense claims and hotels?', 'Policy lookup across a PDF'],
  ['Which department and cost centre is employee E-1042 in, and who owns that cost centre?', 'Structured lookup across CSV and XLSX'],
  ['What is the company’s parental leave policy?', 'See a safe abstention'],
]
