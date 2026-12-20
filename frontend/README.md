# KnowledgeHub React frontend

KnowledgeHub is the React/Vite local web client for the existing Enterprise GenAI Knowledge Assistant API. The original Streamlit application remains at the repository root as a backup.

## Local setup

From the repository root, start FastAPI in one PowerShell terminal:

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). Vite proxies `/api/*` to the existing API on `127.0.0.1:8000`. Optionally set `VITE_API_BASE_URL` in a local, untracked `.env` to override the API base. Do not put secrets in Vite environment variables.

## Features and API

- Public dark product landing and existing-account sign-in.
- Protected light workspace with overview, Ask AI (with an evidence panel), knowledge base, system status, and architecture pages. `/app/about` redirects to `/app/architecture`.
- The evidence panel shows the grounding status, citation status, verified/removed claim counts, per-claim verdicts from `grounding_details`, cited and other retrieved sources, and the latency values the API returns — nothing is computed or invented client-side.
- Workspace health indicators come from a live `/health` call; the UI shows "API unreachable" when the call fails.
- Fonts (Geist, Geist Mono, Instrument Serif) load from Google Fonts with system fallbacks. No new npm dependencies.

### Source layout

- `src/pages/` — Landing, Login, Dashboard, Chat, Documents, Status, Architecture
- `src/components/` — AppShell, Brand, EvidencePanel, PageHeader, Pipeline
- `src/lib/` — grounding status labels and formatters, scroll-reveal hook
- `src/styles/` — `landing.css` (dark) and `app.css` (auth + workspace); design tokens live in `src/index.css`
- Existing `/auth/login`, `/auth/me`, `/chat/ask`, `/documents`, `/documents/upload`, `DELETE /documents/{document_id}`, and `/health` endpoints only.
- Bearer token is kept in `sessionStorage` for same-tab reload continuity and cleared on logout or HTTP 401. This is a prototype tradeoff, not a production security guarantee.
- Admin upload and deletion controls mirror the UI role; backend role checks remain authoritative.
- Citation IDs, filenames, source locators, retrieved excerpts, and distinct cited/other context sections use the backend response as returned.
- No direct provider calls, mocks, streaming claims, or invented service metrics.

## Build

```powershell
npm run build
```

The generated `dist/` and `node_modules/` directories are local build artifacts and are ignored by Git.

## Demo workspace

The login page offers both a normal sign-in (username and password, checked by FastAPI) and an
**Explore the demo workspace** button. The demo lets anyone look around without an account or a running
backend, which is useful on a static host such as a Render Static Site (root directory `frontend`, build
command `npm ci && npm run build`, publish directory `dist`, rewrite `/*` to `/index.html`).

- The choice is stored per browser tab; signing out ends it.
- While it is on, API calls are answered by `src/demo/demoApi.js` with fictional sample documents and
  three scripted questions. The demo data is a separate chunk loaded only when the demo is opened.
- Every workspace page shows a "Demo mode" banner; uploading and deleting are disabled.
- No timings or evaluation figures are shown, because nothing is measured.
- On a host without the backend, normal sign-in reports that no API is connected.
