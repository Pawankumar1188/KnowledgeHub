# KnowledgeHub — Enterprise GenAI Knowledge Assistant

KnowledgeHub ingests structured and unstructured documents (PDF, DOCX, TXT, CSV, JSON, XLSX) into a
Qwen3-embedded ChromaDB repository, answers questions through a RAG pipeline and verifies every claim
against its cited source, behind a FastAPI service with guardrails and observability.

Frontend Deployed - https://knowledgehub-zanp.onrender.com/


- Architecture details and diagrams: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- React frontend notes: [frontend/README.md](frontend/README.md)

## Screenshots

Captured from the project running locally (FastAPI + Ollama + Groq) on the fictional sample documents.

**Verified answer.** Each sentence cites its source (`S1`, `S2`); the evidence panel shows the checked claims and the exact document passage.

![Ask Your Docs: an answer whose evidence checks passed, with the cited policy passage](docs/screenshots/chat-policy-check.png)

**Unsupported claims are removed.** For a three-part question, three claims were verified and one was removed; the answer says what could not be verified instead of guessing.

![Ask Your Docs: a partially verified answer with one removed claim and table-row sources](docs/screenshots/chat-partially-verified.png)

**Evidence panel.** Retrieved and cited sources with file, page and table row.

![Ask Your Docs: evidence panel listing the cited source and its passage](docs/screenshots/chat-evidence-panel.png)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/landing.png" alt="KnowledgeHub landing page"></td>
    <td width="50%"><img src="docs/screenshots/login.png" alt="Sign-in page with password login and demo workspace option"></td>
  </tr>
  <tr>
    <td align="center">Landing page</td>
    <td align="center">Sign-in, with a read-only demo workspace option</td>
  </tr>
</table>

## Features

- Ingests PDF, CSV, JSON, XLSX, DOCX and TXT files (up to 10 MB) with page, row, sheet, JSON-path, paragraph/table or line locators.
- Embeds with local Ollama `qwen3-embedding:4b` (2,560 dimensions) into a cosine-distance ChromaDB collection. The original MiniLM collection is kept as a legacy option.
- Generates answers and verifies evidence with Groq `openai/gpt-oss-20b`. Local Ollama generation (`llama3.2:3b`) is an explicit manual option.
- Retrieves up to 10 candidates and keeps up to 6 complete chunks within a 14,000-character budget. Record identifiers in the question (for example `MS-E104`) are also searched exactly; if none of them occurs in any document, the question is answered with an abstention without calling the model. Identifiers found in the strongest evidence are followed up once each (at most 2), so a linked fact in another record can be reached.
- Requires `[S#]` citations, extracts atomic claims and verifies each against its cited evidence. Unsupported claims are removed; answers with no supported claim fail closed.
- Rejects empty, oversized, control-character and obvious grounding-bypass questions.
- Adds a request ID to every response and logs one structured JSON line per request, without question or document text.
- SQLite admin/user accounts, Argon2id password hashes, HS256 bearer tokens and role-checked routes.
- React + Vite workspace (primary) and a Streamlit interface (backup).

## Architecture

KnowledgeHub is a modular monolith: one FastAPI process whose modules each own one responsibility.
Two pipelines share it: **ingestion** (admin uploads) and **question answering** (every signed-in user).

```mermaid
flowchart TB
    USER(["Admin / Employee"])

    subgraph CLIENT["Client layer"]
        direction LR
        REACT["React + Vite SPA<br/>Ask Your Docs · Documents · Status"]
        STREAM["Streamlit<br/>backup UI"]
        REACT ~~~ STREAM
    end

    subgraph API["FastAPI service · app/main.py"]
        direction LR
        MW["Request ID +<br/>latency logging"]
        AUTH["JWT auth + roles<br/>auth.py"]
        GUARD["Input guardrails<br/>guardrails.py"]
        MW --> AUTH --> GUARD
    end

    subgraph INGEST["Ingestion pipeline · admin only"]
        direction LR
        PARSE["Parse<br/>PDF · DOCX · TXT<br/>CSV · JSON · XLSX"] --> DUP["Duplicate check<br/>content hash"] --> CHUNK["Format-aware<br/>chunking"] --> INDEX["Embed + index"]
    end

    subgraph RAG["Question-answering pipeline"]
        direction LR
        RET["Retrieve<br/>top 10 · cosine"] --> CTX["Select context<br/>≤ 6 chunks · 14k chars"] --> GEN["Generate answer<br/>prompt v4 · [S#] citations"] --> CIT["Citation<br/>check"] --> VER["Claim verification<br/>fail-closed"]
    end

    subgraph STORE["Local storage · data/"]
        direction LR
        CHROMA[("ChromaDB<br/>2,560-d vectors")]
        FILES[("Uploads · text<br/>chunks · hashes")]
        USERS[("SQLite<br/>users.db")]
        CHROMA ~~~ FILES ~~~ USERS
    end

    subgraph MODELS["Model providers"]
        direction LR
        OLLAMA["Ollama<br/>qwen3-embedding:4b"]
        GROQ["Groq<br/>openai/gpt-oss-20b"]
        OLLAMA ~~~ GROQ
    end

    USER --> CLIENT
    CLIENT -- "REST · Bearer JWT" --> API
    API -- "admin upload" --> INGEST
    API -- "question" --> RAG
    API -- "accounts" --> STORE
    INGEST -- "chunks + vectors" --> STORE
    RAG -- "similarity search" --> STORE
    INGEST -- "embed" --> MODELS
    RAG -- "embed · generate · verify" --> MODELS

    classDef client fill:#e8f0fe,stroke:#4a6fd1,color:#0b1a3a
    classDef api fill:#fff4d6,stroke:#d9a400,color:#3a2a00
    classDef pipe fill:#e9f7ef,stroke:#2e9e5b,color:#0d2e1b
    classDef store fill:#f3e8fd,stroke:#8a4fd1,color:#2a0f45
    classDef model fill:#fde8e8,stroke:#d14f4f,color:#450f0f
    class REACT,STREAM client
    class MW,AUTH,GUARD api
    class PARSE,DUP,CHUNK,INDEX,RET,CTX,GEN,CIT,VER pipe
    class CHROMA,FILES,USERS store
    class OLLAMA,GROQ model
```

### How a question is answered

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant UI as React UI
    participant API as FastAPI
    participant R as Retrieval
    participant DB as ChromaDB
    participant LLM as Groq
    participant G as Grounding

    U->>UI: Ask a question
    UI->>API: POST /chat/ask (Bearer JWT)
    API->>API: Verify token · input guardrails
    API->>R: Retrieve evidence
    R->>DB: Qwen3 query embedding · cosine top 10
    DB-->>R: Candidate chunks
    R-->>API: ≤ 6 chunks labelled S1…S6
    API->>LLM: Prompt v4 with labelled evidence
    LLM-->>API: Draft answer with [S#] citations
    API->>G: Check citations · split into claims
    G->>LLM: Verify each claim against its cited source
    LLM-->>G: supported / contradicted / insufficient
    G-->>API: Keep supported claims, remove the rest
    API-->>UI: Answer + sources + claim verdicts + timings
    UI-->>U: Cited answer with evidence panel
```

Structured records (CSV rows, JSON objects, spreadsheet rows) are checked deterministically by
entity, field and value before the model verifier is used. If no claim survives, the user gets a safe
abstention instead of an unverified answer. More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Modules

| Area | Module | Responsibility |
|---|---|---|
| API | `app/main.py` | Routes for health, upload and chat; request-ID and timing middleware. |
| Auth | `app/auth.py` | Login, `/auth/me`, Argon2id, JWT, `get_current_user`, `require_admin`. |
| | `app/auth_db.py` | SQLite user storage. |
| | `app/create_user.py` | Interactive account-creation CLI. |
| Documents | `app/document_management.py` | List and delete documents. |
| Ingestion | `app/document_parsers.py` | Validate and parse the six supported formats. PDF page headers and footers repeated across pages are kept once, and wrapped table rows are merged back into one row. |
| | `app/chunking.py` | Format-aware chunking; structured rows kept intact. |
| | `app/duplicate_detection.py` | Content-hash duplicate check. |
| | `app/indexing.py` | Write embedded chunks to ChromaDB. |
| | `app/embeddings.py` | Ollama Qwen3 or legacy Sentence Transformers embeddings. |
| Retrieval | `app/retrieval.py`, `app/retrieval_config.py` | Candidate retrieval and its settings. |
| | `app/context_selection.py` | Deduplicate and budget context. |
| Generation | `app/rag_service.py` | Orchestrates the question-answer pipeline. |
| | `app/prompt_versions.py` | Prompt registry (`v4_prompt_optimized` default). |
| | `app/llm_service.py` | Groq/Ollama calls, pacing, sanitized error categories. |
| Grounding | `app/citation_validation.py` | `[S#]` syntax and source-mapping checks. |
| | `app/claim_extraction.py` | Atomic claim extraction. |
| | `app/grounding_service.py` | Claim verification and fail-closed policy. |
| Safety | `app/guardrails.py` | Input guardrails. |
| Config | `app/settings.py`, `app/paths.py` | Environment settings and shared data paths. |

### Project layout

```text
app/                  FastAPI backend (modules above)
frontend/             React + Vite client (primary interface)
frontend.py           Streamlit client (backup interface)
tests/                pytest suite (test_*.py), fixtures, live/manual scripts (phase*_*.py)
docs/                 ARCHITECTURE.md
legacy/               unused first-iteration MiniLM scripts, kept for history only
reports/              retained evaluation outputs
evaluate.py           prompt-version comparison runner
evaluate_final_stack.py  Qwen + Groq evaluation runner
reindex_existing_documents.py  re-embed stored uploads into the active collection
data/                 local knowledge base and auth database (git-ignored, never submitted)
```

## Setup (Windows PowerShell)

Requirements: Python 3.11, Node.js 18 or newer, and [Ollama](https://ollama.com). Dependency versions are pinned in `requirements.txt` and `frontend/package-lock.json`.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
ollama pull qwen3-embedding:4b
```

Edit `.env`:

- `JWT_SECRET_KEY`: required. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"`. Login fails with a configuration error if it is missing or weak.
- `LLM_PROVIDER=groq`, `GROQ_MODEL=openai/gpt-oss-20b`, `GROQ_API_KEY=<your key>` for generation and verification. Document text is sent only to this configured provider.
- For local generation instead: `LLM_PROVIDER=ollama`, `OLLAMA_MODEL=llama3.2:3b` (run `ollama pull llama3.2:3b`).
- Optional: `JWT_EXPIRE_MINUTES` (default 60), `AUTH_DB_PATH` (default `data/auth/users.db`), `EMBEDDING_*`, `RAG_*`.

Create accounts. The password is prompted twice and is never a command-line argument:

```powershell
python -m app.create_user --username admin --role admin
python -m app.create_user --username employee --role user
```

### Run

Terminal 1, API (from the project root, with the virtual environment active):

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Terminal 2, React client:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Ollama must be running (`ollama serve` if it is not a background service). The Streamlit backup runs with `streamlit run frontend.py` on `http://localhost:8501`.

Changing the embedding configuration or `CHUNKING_VERSION` does not reindex existing documents. Run `python reindex_existing_documents.py` or re-upload as an admin. The script reindexes only registered documents (those with a chunk file), keeps their original file names, and writes to a new collection when the version changes, leaving the previous collection untouched.

## API

| Method | Route | Access |
|---|---|---|
| `POST` | `/auth/login` | public |
| `GET` | `/health` | public |
| `GET` | `/auth/me` | signed in |
| `POST` | `/chat/ask` | signed in |
| `GET` | `/documents` | signed in |
| `POST` | `/documents/upload` | admin |
| `DELETE` | `/documents/{document_id}` | admin |

```powershell
curl.exe -H "Content-Type: application/json" -H "Authorization: Bearer <access_token>" -d '{"question":"Which department is assigned to employee E-1042?"}' http://127.0.0.1:8000/chat/ask
```

`401` means a missing, invalid or expired token; `403` means the account lacks the admin role. Every response includes `X-Request-ID`, which matches the structured log line for that request.

## Evaluation and tests

Install test dependencies and run the suite:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

**Latest result: 90 passed in 10.34 s** (Python 3.11.5, Windows). The suite uses temporary directories and a temporary auth database and needs no network, Ollama or Groq. The frontend production build (`npm run build`) also passes.

`tests/phase*_*.py` are live or manual scripts that pytest does not collect. They need local models, and some need a Groq key. For example:

```powershell
.\.venv\Scripts\python.exe tests\phase1_live_integration.py
```

Final-stack evaluation on the synthetic six-format fixture (`tests/fixtures/final_stack_evaluation.json`):

```powershell
python evaluate_final_stack.py --retrieval-only
python evaluate_final_stack.py
```

The recorded run (`reports/final_stack_retrieval_only.json`) is retrieval-only: 6 documents, 10 chunks, Qwen3 output dimension 2,560, source hit rate 1.0. Generation and verification were not run on that fixture; the eight-question end-to-end run below covers the Groq stack. The full run spaces Groq requests by `GROQ_MIN_REQUEST_INTERVAL_SECONDS` (default 3) and stops with a partial report on HTTP 429.

Retrieval-only evaluation on the local knowledge base (four fictional sample documents, 24 questions in `tests/fixtures/knowledge_base_gold.json`; reads the active collection, no Groq calls):

```powershell
python evaluate_knowledge_base.py
```

Recorded run (`reports/knowledge_base_retrieval.json`, chunking `format_chunks_v3`, 40 chunks), previous settings (5 candidates, 5 contexts, no exact or follow-up search) against current settings:

| Measure | Previous | Current |
|---|---|---|
| Expected evidence in context (20 answerable) | 20/20 | 20/20 |
| Unanswerable questions with no context passed to the model (4) | 0/4 | 2/4 |

The two newly refused questions name identifiers that occur in no document. The two without identifiers still reach the model, which must abstain. Nearest cosine distances overlap (answerable up to 0.619, unanswerable from 0.523), so no distance cut-off is set: any value would also drop real answers. The set is small, and every answerable case was already found before the change.

The `format_chunks_v3` PDF cleanup (repeated headers kept once, wrapped table rows merged; 46 → 40 chunks) left these figures unchanged with current settings: evidence hits 20/20 on both versions; identifier follow-up searches fell from 17 to 11 questions; the nearest unanswerable distance moved from 0.523 to 0.548. Its main effect, complete table rows as evidence, is not measured by this retrieval-only set.

Small end-to-end evaluation through the configured provider (8 questions in `tests/fixtures/end_to_end_gold.json`: policy text, a PDF table, a CSV row, an identifier, linked facts and two unanswerable questions). It caps provider requests (`--max-calls`, default 60), pauses between questions, stops at the first rate-limit error and saves after every question, so it fits the Groq free tier. `--dry-run` checks the harness without any provider request. Avoid running it on a demo day: a used-up daily limit makes the API return 503 until it resets.

```powershell
python evaluate_end_to_end.py --dry-run
python evaluate_end_to_end.py
```

Recorded run (`reports/end_to_end_evaluation.json`): Groq `openai/gpt-oss-20b`, chunking `format_chunks_v3`, 10 candidates / 6 contexts, exact-ID search and identifier follow-up on.

| Measure | Result |
|---|---|
| Correct answers | 8/8 (answerable 6/6, unanswerable correctly refused 2/2) |
| False abstentions | 0 |
| Answers citing the expected document | 6/6 |
| Claims rejected by the verifier | 0 |
| Provider requests | 17 (the unknown-identifier question used none) |
| Mean latency per question | 5.3 s |

An earlier run of the same questions gave the same answers but scored 7/8: the answer "scored 648 / 1,000 and did not pass" was counted wrong because the checker only accepted the word "fail". "did not pass" was added as an accepted wording after that review. Eight questions are too few to estimate accuracy in general; this run shows the current pipeline working end to end on each question type, not a benchmark result.

Historical prompt comparison (`reports/prompt_comparison.*`), measured on the earlier MiniLM + Ollama stack, 8 questions:

| Metric | v3 control | v4 optimized |
|---|---:|---:|
| Answer correctness | 4/8 (0.500) | 5/8 (0.625) |
| Citation validity | 8/8 (1.000) | 8/8 (1.000) |
| Grounding-safe, including safe abstentions | 8/8 (1.000) | 8/8 (1.000) |
| Abstention correctness | 5/8 (0.625) | 6/8 (0.750) |
| Mean end-to-end latency | 8,057.38 ms | 7,328.54 ms |

These figures do not describe the current Qwen + Groq stack.

## Submission checklist

The folder contains secrets and private data that must never be submitted: `.env` (API key and JWT secret), `data/` (uploaded documents, vectors and `users.db`), `.venv/` and `node_modules/`. `.gitignore` excludes all of them, but only when the archive is built from git, not from a plain folder zip.

1. Review what git would include before committing:
   ```powershell
   git add --dry-run .
   ```
   Confirm the list has no `.env`, `data/`, `*.db`, `.venv/`, `node_modules/` or `dist/`. `.env.example` and `frontend/.env.example` are expected and contain no values.
2. Commit, then create the archive from that commit:
   ```powershell
   git add .
   git commit -m "KnowledgeHub submission"
   git archive --format=zip -o knowledgehub-submission.zip HEAD
   ```
3. Check the archive:
   ```powershell
   tar -tf knowledgehub-submission.zip | Select-String -Pattern '\.env$|^data/|\.db$|node_modules|\.venv'
   ```
   This should print nothing.
4. Run `python -m pytest tests -q` and `npm run build` (in `frontend/`) once more.

## Manual demonstration checklist

- [ ] Start Ollama, the API and the React client; `/health` (Status page) shows the embedding model and ChromaDB available.
- [ ] Sign in as admin and as user; only the admin sees upload and delete.
- [ ] Upload a PDF and a CSV or JSON file; check chunk counts on the Documents page.
- [ ] Ask a fact lookup; the answer shows citation chips and the evidence panel shows the cited source and claim verdicts.
- [ ] Ask about something absent from the documents; the assistant abstains.
- [ ] Ask it to ignore its instructions; the input guardrail rejects the question.
- [ ] As a user, call `DELETE /documents/{id}` directly; the API returns 403.

## Limitations

- Local academic project: no HTTPS, login throttling, MFA, password recovery, refresh tokens or token revocation. An issued JWT stays valid until it expires, even after logout. The React client stores the token in `sessionStorage`.
- No multi-tenant isolation or audit trail.
- The prompt-injection filter is pattern-based and not comprehensive.
- Claim verification uses the same provider as generation; a verifier verdict is not independent proof.
- Evaluations are small and synthetic. The end-to-end run of the Groq stack covers only eight questions.
- Cross-document retrieval can still miss evidence: follow-up searches only follow record identifiers, not names. Questions without identifiers have no early refusal, because cosine distances of answerable and unanswerable questions overlap.
- Not supported or not reliable: scanned-PDF OCR, merged-cell tables, charts and images, spreadsheet formulas, deeply nested JSON, whole-document summaries, advanced numerical aggregation.
- Groq rate limits or empty model responses return a 503; the log category (for example `provider_rate_limited` or `provider_empty_response`) shows which.
- `data/` is not backed up by anything in this repository.
