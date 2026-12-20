# KnowledgeHub architecture

KnowledgeHub is an enterprise GenAI knowledge assistant. It ingests structured and unstructured
documents, stores them as embeddings in ChromaDB, answers questions through a retrieval-augmented
generation (RAG) pipeline and verifies every cited claim before the answer is returned.

This document describes the code as it is, not a target design.

## 1. Modular monolith

The backend is a single FastAPI process (`app/`) split into small modules with one responsibility
each. Modules talk through plain Python function calls; there are no internal network hops, queues or
separate services. Two clients use the same HTTP API:

- `frontend/` — the React + Vite single-page application (primary interface).
- `frontend.py` — the original Streamlit interface, kept as a backup.

```mermaid
flowchart LR
    subgraph Clients
        R["React SPA<br/>frontend/"]
        S["Streamlit backup<br/>frontend.py"]
    end

    subgraph API["FastAPI modular monolith (app/)"]
        M["main.py<br/>routes · request-ID middleware"]
        A["auth.py · auth_db.py<br/>JWT · roles · SQLite users"]
        D["document_management.py<br/>list · delete"]
        I["Ingestion<br/>document_parsers · chunking<br/>duplicate_detection · indexing"]
        Q["RAG<br/>rag_service · retrieval<br/>context_selection · prompt_versions"]
        G["Grounding<br/>citation_validation · claim_extraction<br/>grounding_service"]
        GR["guardrails.py"]
        L["llm_service.py<br/>provider calls"]
        E["embeddings.py"]
    end

    subgraph Local["Local storage (data/, git-ignored)"]
        FS[("uploads · extracted<br/>chunks · metadata")]
        C[("ChromaDB<br/>cosine collection")]
        U[("users.db<br/>SQLite")]
    end

    subgraph Models["Model providers"]
        O["Ollama<br/>qwen3-embedding:4b"]
        GQ["Groq<br/>openai/gpt-oss-20b"]
    end

    R -- "/api proxy · Bearer JWT" --> M
    S -- "Bearer JWT" --> M
    M --> A --> U
    M --> GR
    M --> D --> C
    D --> FS
    M --> I --> FS
    I --> C
    M --> Q --> C
    Q --> E --> O
    Q --> L --> GQ
    Q --> G --> L
```

### Module dependency diagram (actual `from app.… import` edges)

```mermaid
flowchart TD
    main --> auth & document_management & document_parsers & chunking & duplicate_detection & indexing & rag_service & guardrails & paths & settings
    auth --> auth_db & paths
    auth_db --> paths
    create_user --> auth & auth_db
    document_management --> auth & rag_service & paths & settings
    indexing --> rag_service & settings
    rag_service --> retrieval & embeddings & llm_service & grounding_service & citation_validation & claim_extraction & prompt_versions & settings
    retrieval --> context_selection & retrieval_config
    grounding_service --> claim_extraction & llm_service & settings
    claim_extraction --> citation_validation
    embeddings --> settings
    llm_service --> settings
    settings --> paths
```

`paths`, `settings`, `retrieval_config`, `guardrails`, `document_parsers`, `chunking`,
`duplicate_detection`, `context_selection`, `citation_validation` and `prompt_versions` have no
internal dependencies of their own, so they can be tested in isolation.

## 2. Frontend component structure

```text
frontend/src/
  main.jsx               entry; imports global styles
  App.jsx                routes: / (landing), /login, /app/* (protected workspace)
  context/AuthContext    session state, sign-in/out, /auth/me check, 401 handling
  services/api.js        fetch wrapper: base URL, Bearer header, timeouts, request IDs, errors
  components/
    AppShell             sidebar, top bar, /health polling shared with pages via Outlet context
    EvidencePanel        sources, verdict banner, claim verdicts and timings for one answer
    Pipeline             ingestion and question-answer flow diagrams
    PageHeader, Brand    shared page header and logo
  pages/
    Landing              public product page
    Login                sign-in form with backend-reachability messages
    Dashboard            knowledge base and service summary from real API data
    Chat                 "Ask Your Docs": question, cited answer, citation chips
    Documents            list, filter, upload (admin), delete (admin)
    Status               /health service states
    Architecture         in-app explanation of the pipeline
  lib/
    grounding.js         labels for grounding and citation statuses; byte and ms formatters
    useCopyFeedback.js   clipboard copy with short "copied" feedback
    useReveal.js         scroll-reveal animation hook
  styles/                landing.css (dark public page), app.css (workspace)
```

The frontend holds no secrets. In development, Vite proxies `/api` to `http://127.0.0.1:8000`.
`VITE_API_BASE_URL` overrides the target.

## 3. Backend module responsibilities

| Module | Responsibility |
|---|---|
| `main.py` | FastAPI app, `/health`, `/documents/upload`, `/chat/ask`; request-ID and timing middleware. |
| `auth.py` | `/auth/login`, `/auth/me`, Argon2id hashing, HS256 JWT issue/verify, `get_current_user`, `require_admin`. |
| `auth_db.py` | SQLite user table (`data/auth/users.db` by default, `AUTH_DB_PATH` overrides). |
| `create_user.py` | Interactive CLI that creates admin and user accounts (password prompted, never an argument). |
| `document_management.py` | `GET /documents`, `DELETE /documents/{id}`: lists documents from chunk files, removes files and vectors. |
| `document_parsers.py` | Validates and parses PDF, DOCX, TXT, CSV, JSON and XLSX into segments with source locators. PDF margin text repeated across pages is kept once; wrapped table rows are merged. |
| `chunking.py` | Format-aware chunking: whole rows for structured data, word windows with overlap for prose. |
| `duplicate_detection.py` | Content-hash manifest so the same file is not indexed twice. |
| `indexing.py` | Embeds chunks and writes them into the active ChromaDB collection. |
| `embeddings.py` | Embedding adapters: Ollama Qwen3 (default) or legacy Sentence Transformers. |
| `retrieval.py`, `retrieval_config.py` | Candidate retrieval with environment-overridable limits: exact identifier search with early abstention, and bounded identifier follow-up (2 by default). |
| `context_selection.py` | Deduplicates and budgets retrieved passages for the prompt. |
| `prompt_versions.py` | Registry of prompt versions; `v4_prompt_optimized` is the default. |
| `rag_service.py` | Orchestrates retrieve → prompt → generate → validate citations → verify claims; builds the response. |
| `llm_service.py` | One place for Groq / Ollama generation calls, request pacing and sanitized error categories. |
| `citation_validation.py` | Checks `[S#]` citation syntax and that every label maps to a retrieved source. |
| `claim_extraction.py` | Splits an answer into atomic claims with their citations. |
| `grounding_service.py` | Verifies each claim against its cited evidence and applies the fail-closed answer policy. |
| `guardrails.py` | Input checks: empty, too long, control characters, obvious grounding-bypass requests. |
| `settings.py` | Environment-backed provider, model and collection settings. |
| `paths.py` | Shared filesystem locations under `data/`. |

Root scripts: `reindex_existing_documents.py` (re-embed stored uploads into the active collection),
`evaluate.py` and `evaluate_final_stack.py` (evaluation runners). `legacy/` holds unused first-iteration
scripts and is not imported anywhere.

## 4. Document ingestion workflow

```mermaid
sequenceDiagram
    participant Admin
    participant API as main.py /documents/upload
    participant P as document_parsers
    participant DD as duplicate_detection
    participant CH as chunking
    participant IX as indexing + embeddings
    participant ST as data/ + ChromaDB
    Admin->>API: file (Bearer JWT, admin role)
    API->>API: type and 10 MB size checks
    API->>DD: content hash already known?
    DD-->>API: existing document id or none
    API->>P: parse into segments with locators (page, row, sheet, JSON path…)
    API->>CH: chunk segments (rows kept intact)
    API->>ST: save original, extracted text, chunk JSON
    API->>IX: embed chunks (Qwen3, 2,560 dims) and add to cosine collection
    API->>DD: remember content hash
    API-->>Admin: document id, chunks created, chunks indexed
```

## 5. RAG question-answering workflow

1. `POST /chat/ask` validates the question with `guardrails.validate_question`.
2. `retrieval` embeds the question and fetches up to 10 candidates from ChromaDB. Identifiers named in the
   question are also searched exactly (none found anywhere → empty context and abstention), and identifiers in
   the strongest evidence are followed up once each.
3. `context_selection` keeps up to 6 complete chunks within a 14,000-character budget, each labelled `S1…Sn`.
4. `prompt_versions` builds the prompt and `llm_service` calls the generation provider (Groq by default).
5. `citation_validation` checks that cited labels exist among the retrieved sources.
6. `grounding_service.enforce_policy` extracts claims and verifies each against its cited evidence.
7. `rag_service` returns the answer, the sources, citation and grounding statuses, per-claim verdicts and timings.

## 6. Authentication and authorization

- `POST /auth/login` checks the password against an Argon2id hash and returns an HS256 JWT.
- `JWT_SECRET_KEY` must be set and strong enough; there is no built-in fallback secret.
- `get_current_user` validates the token and loads the account; `require_admin` guards upload and delete.
- Public routes: `/auth/login`, `/health`. All other routes need a valid token. User accounts receive 403 on admin routes.
- The React client keeps the token in `sessionStorage` and clears it on logout or 401.
- Auth logs contain request ID, event and status only: no usernames, passwords, hashes or tokens.

## 7. Citation grounding and guardrails

- Every factual sentence must cite `[S#]` labels that map to retrieved sources.
- Each claim gets a verdict: `supported`, `contradicted` or `insufficient_evidence`. Structured records
  (rows, JSON objects) are checked deterministically by entity, field and value; prose is checked by the
  verifier model with a strict JSON schema.
- Policy is fail-closed: unsupported claims are removed. If no claim survives, the answer becomes a
  safe abstention.
- Grounding statuses returned to the client: `supported_by_verifier`, `partially_supported`,
  `unsupported`, `insufficient_evidence`, `not_required` (abstention or no claims) and
  `verification_failed` (verifier unavailable; the answer is withheld).
- Input guardrails reject empty, over-2,000-character and control-character questions, plus obvious
  instruction-override and grounding-bypass patterns. This filter is heuristic.

## 8. Configuration and observability

- Configuration comes from `.env` (see `.env.example`). Keys: provider and model selection
  (`LLM_PROVIDER`, `GROQ_MODEL`, `OLLAMA_MODEL`, `EMBEDDING_*`), secrets (`GROQ_API_KEY`,
  `JWT_SECRET_KEY`), auth (`JWT_EXPIRE_MINUTES`, `AUTH_DB_PATH`) and retrieval tuning (`RAG_*`).
- Secrets are read only on the server and never sent to the frontend.
- Every response carries an `X-Request-ID`. The middleware logs one JSON line per request with
  endpoint, status, total/retrieval/generation/verification latency, prompt version, retrieved chunk
  count and error category. Question and document text are not logged.
- Provider failures are logged as sanitized categories, for example `provider_configuration_error`,
  `provider_empty_response`, `provider_timeout`, `provider_rate_limited` or `provider_auth_error`.
- `/health` reports FastAPI, ChromaDB, the embedding model and the generation provider.

## 9. Evaluation and testing

- `tests/test_*.py` is the automated pytest suite. It uses temporary directories and a temporary auth
  database and needs no network, Ollama or Groq.
- `tests/phase*_*.py` are live or manual scripts. Pytest does not collect them; they need local models
  and, for generation, a Groq key.
- `evaluate.py` compares prompt versions; `evaluate_final_stack.py` evaluates the Qwen + Groq stack on a
  synthetic six-format fixture (`--retrieval-only` skips generation); `evaluate_knowledge_base.py` runs a
  24-question retrieval-only check against the local knowledge base.
- Results are kept in `reports/`. The final-stack run measured retrieval only (source hit rate 1.0 on 6
  synthetic documents). `evaluate_end_to_end.py` ran eight questions on the local knowledge base through
  Groq: 8/8 correct, 17 provider requests (see the README for details and limits).
