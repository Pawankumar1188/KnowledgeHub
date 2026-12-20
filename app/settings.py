"""Small environment-backed settings for the selected RAG providers."""
import os
import re

from dotenv import load_dotenv

from app.paths import CHROMA_DIR, PROJECT_DIR

load_dotenv(override=False)

BASE_DIR = str(PROJECT_DIR)
DB_DIR = str(CHROMA_DIR)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", os.getenv("RAG_GENERATION_MODEL", "llama3.2:3b"))
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "ollama").strip().lower()
_DEFAULT_EMBEDDING_MODEL = ("sentence-transformers/all-MiniLM-L6-v2"
                            if EMBEDDING_PROVIDER in {"sentence-transformers", "minilm"}
                            else "qwen3-embedding:4b")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", _DEFAULT_EMBEDDING_MODEL)
# v3: repeated PDF page headers/footers kept once; wrapped PDF table rows merged.
CHUNKING_VERSION = "format_chunks_v3"

if LLM_PROVIDER not in {"groq", "ollama"}:
    raise ValueError("LLM_PROVIDER must be 'groq' or 'ollama'")
if EMBEDDING_PROVIDER not in {"ollama", "sentence-transformers", "minilm"}:
    raise ValueError("EMBEDDING_PROVIDER must be 'ollama' or 'sentence-transformers'")

LLM_MODEL = GROQ_MODEL if LLM_PROVIDER == "groq" else OLLAMA_MODEL
_DEFAULT_DIMENSIONS = "384" if EMBEDDING_PROVIDER in {"sentence-transformers", "minilm"} else "2560"
EXPECTED_EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", _DEFAULT_DIMENSIONS))

if EMBEDDING_PROVIDER in {"sentence-transformers", "minilm"}:
    COLLECTION_NAME = "company_knowledge"
else:
    safe_model = re.sub(r"[^a-z0-9]+", "_", EMBEDDING_MODEL.lower()).strip("_")
    COLLECTION_NAME = f"company_knowledge_{safe_model}_{CHUNKING_VERSION}"

