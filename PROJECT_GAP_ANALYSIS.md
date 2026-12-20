# Enterprise GenAI Knowledge Assistant — Project Status and Gaps

## Current implementation

This remains a lightweight academic RAG prototype built on FastAPI, Streamlit, ChromaDB, local Ollama embeddings, a configurable generation/verifier provider, and SQLite authentication. The final default configuration selects Ollama `qwen3-embedding:4b` and Groq `openai/gpt-oss-20b`. Local Ollama generation with `llama3.2:3b` remains a manual option. The existing MiniLM Chroma collection is retained separately for legacy use.

Recent refinements add format-aware chunking, source-backed embedding context, a model/version-specific cosine collection, runtime embedding dimension checks, and shared provider routing. Structured records remain intact in original Chroma documents; embedding context is a separate input. The sentence claim splitter no longer divides coordinated proper names and ordinary conjunctions indiscriminately. Entity/value checks and fail-closed citation grounding remain active.

## Phase status

| Area | Implemented functionality | Evidence and current limitation |
|---|---|---|
| Ingestion and management | Text PDF, TXT, DOCX, CSV, XLSX, flat/ordinary-record JSON; upload validation, duplicate detection, locators, listing, deletion. | Simple PDF table row extraction is supported when detected. OCR and complex merged tables are not. |
| Chunking | Prose uses paragraph/section-aware recursive splitting, starting at 400 whitespace-delimited words with 60-word overlap. CSV/XLSX rows, JSON records, and parsed PDF table rows are kept complete. | Word count approximates tokens; these are starting values, not tuned settings. Oversized structured rows remain intact. |
| Embeddings and vector store | Ollama Qwen3 `qwen3-embedding:4b`, query-only retrieval instruction, dimension validation, separate model/chunk-version cosine Chroma collection. MiniLM remains configurable. | Qwen returned 2,560 dimensions in the isolated run. Changing provider/model requires selecting or populating its matching collection. |
| Retrieval | Existing Chroma retrieval and deduplication; defaults of 10 candidates, up to 6 context chunks, and 14,000 characters; no context clipping of evidence. | These are initial settings. Cross-document recall and broad aggregation are not guaranteed; multi-hop is off by default. |
| Generation and grounding | Groq SDK route for `openai/gpt-oss-20b`; shared selected provider for generation and semantic verification; manual local Ollama route; strict structured verifier output when supported; citation membership and entity/attribute/value checks. | Groq was not live-tested because no `GROQ_API_KEY` is configured in this environment. No local model was silently substituted. |
| Prompts and answer form | Versioned `v3_claim_grounding` and `v4_prompt_optimized`; natural-language lookups, procedures, descriptions, and lists; supported partial answers and fail-closed abstention. | Previous prompt comparison was on the earlier MiniLM/Ollama stack and is not evidence of final Groq/Qwen answer accuracy. |
| Auth and guardrails | SQLite accounts, JWT, admin/user RBAC, upload/query checks, obvious prompt-injection patterns, request IDs and structured logs. | Injection detection is basic, not comprehensive security. Existing auth limitations remain. |

## Current measured result

The isolated Qwen/Chroma retrieval-only run used six fresh synthetic documents covering PDF, TXT, DOCX, CSV, XLSX, and JSON, indexed into temporary Chroma storage with cosine distance. The fixed fixture contains 15 questions: 13 answerable and 2 unanswerable.

- Expected-source hit: **13/13 answerable questions (1.00)**.
- Embedding model: `qwen3-embedding:4b`; configured and returned dimension: **2,560**.
- Indexed chunks: **10**.
- Generation, semantic verification, answer correctness, citation validity, false abstention, unsupported final claims, and end-to-end latency: **not measured** because Groq credentials were unavailable.
- New retrieval-only JSON/CSV artifacts: `reports/final_stack_retrieval_only.json` and `.csv`.

The source-hit metric only measures whether an expected source was retrieved. It does not prove the answer is correct. The two unanswerable questions are excluded from the source-hit denominator. Full generation/evidence evaluation can be run once a valid Groq key is configured with `python evaluate_final_stack.py`.

## Historical evaluation (not the final provider stack)

Existing benchmark and prompt reports have been preserved. The previous one-run prompt comparison used the old MiniLM/Ollama setup:

| Metric | v3 control | v4 optimized |
|---|---:|---:|
| Answer correctness | 4/8 (0.500) | 5/8 (0.625) |
| Citation validity | 8/8 (1.000) | 8/8 (1.000) |
| Grounding-safe, including safe abstentions | 8/8 (1.000) | 8/8 (1.000) |
| Abstention correctness | 5/8 (0.625) | 6/8 (0.750) |
| Mean latency | 8,057.38 ms | 7,328.54 ms |

These historical scores do not establish correctness for the newly selected Qwen/Groq stack.

## Reindexing and data compatibility

The active Qwen collection is separate from the legacy `company_knowledge` MiniLM collection. Existing Chroma vectors are not treated as Qwen-compatible and are not rewritten automatically. Upload documents again through the admin UI or explicitly run:

```powershell
python reindex_existing_documents.py
```

The command reads local originals under `data/uploads` and populates the active model/chunk-version collection. It leaves other Chroma collections and old evaluation reports intact. Document listings show the indexed count for the active collection; document deletion clears that document's vectors from project collections.

## Remaining gaps and future work

- Run one controlled 15-question end-to-end generation and verification evaluation after configuring a valid Groq key; report expected-fact correctness and latency independently of verifier success.
- Validate more realistic and independently labeled documents; the current corpus is synthetic and small.
- Improve retrieval for missed cross-document evidence without assuming the verifier can repair retrieval misses.
- Scanned-PDF OCR, complex merged table extraction, chart/image understanding, spreadsheet formula evaluation, deeply nested JSON interpretation, arbitrary full-document summaries, large-scale numerical aggregation, and advanced multi-hop reasoning remain out of scope.
- Broader verifier reliability calibration, multi-tenant auth, MFA/token revocation, login abuse controls, production monitoring, and deployment infrastructure remain future work.

## Latest verification

- Compile: `.venv\Scripts\python.exe -m compileall -q app frontend.py evaluate_final_stack.py reindex_existing_documents.py tests` — passed.
- Automated tests: `.venv\Scripts\python.exe -m pytest -q` — **75 passed**.
- Isolated Qwen/Chroma retrieval: 6 synthetic formats, 10 indexed chunks, 15 questions, 13/13 expected-source hits for answerable questions, verified 2,560 dimensions. Temporary Chroma was used; production knowledge data was not touched.
- Full Groq generation/verifier evaluation: not run because `GROQ_API_KEY` was not configured. No results or answer-quality claims are inferred from retrieval-only results.
- Existing evaluation reports were preserved; the new retrieval-only JSON/CSV reports are separate.
