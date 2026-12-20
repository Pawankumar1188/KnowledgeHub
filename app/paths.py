"""Filesystem locations shared by the API, ingestion, document management and auth.

Pure constants with no side effects, so any module can import them. Modules re-export the
names they use (for example ``main.UPLOAD_DIR``) so tests can monkeypatch them per module.
"""
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"

UPLOAD_DIR = DATA_DIR / "uploads"      # original uploaded files, named <document_id>.<ext>
TEXT_DIR = DATA_DIR / "extracted"      # full extracted text per document
CHUNK_DIR = DATA_DIR / "chunks"        # chunk JSON per document (source of the document list)
METADATA_DIR = DATA_DIR / "metadata"   # content-hash manifest for duplicate detection
CHROMA_DIR = DATA_DIR / "chroma"       # persistent ChromaDB vector store
