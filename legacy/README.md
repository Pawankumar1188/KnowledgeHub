# Legacy scripts (not used by the application)

These standalone command-line scripts come from the project's first iteration, before the
current FastAPI service, Qwen3 embeddings and Groq generation existed. Nothing in `app/`,
`tests/` or the evaluation scripts imports them. They are kept only as a record of how the
project evolved.

| Script | Original path | What it did |
|---|---|---|
| `minilm_semantic_index.py` | `app/semantic_search.py` | Embedded `data/chunks/*.json` with `all-MiniLM-L6-v2` into the legacy `company_knowledge` Chroma collection, then ran a sample search. |
| `minilm_rag_cli.py` | `app/rag.py` | Interactive terminal Q&A over the legacy collection using local Ollama `llama3.2:3b`. |

Do not run them against a knowledge base you care about: `minilm_semantic_index.py` writes into
the legacy collection under `data/chroma/`. The supported workflows are the FastAPI service
(`app/main.py`), `reindex_existing_documents.py` and the evaluation scripts in the project root.
