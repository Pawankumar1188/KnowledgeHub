
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

from pathlib import Path
from uuid import uuid4


import requests
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.chunking import chunk_segments
from app.indexing import index_chunks
from app.rag_service import answer_question, get_collection
from app.settings import (COLLECTION_NAME, EMBEDDING_MODEL, EMBEDDING_PROVIDER,
                          LLM_MODEL, LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL)
from app.document_management import router as documents_router
from app.document_parsers import parse_document, validate_document
from app.duplicate_detection import find_duplicate, remember
from app.guardrails import validate_question
from app.auth import get_current_user, require_admin, router as auth_router
from app.paths import CHUNK_DIR, METADATA_DIR, TEXT_DIR, UPLOAD_DIR


app = FastAPI(title="Enterprise GenAI Knowledge Assistant")

# Register document management endpoints
app.include_router(documents_router)
app.include_router(auth_router)

logger = logging.getLogger(__name__)
_health_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chroma-health")

for folder in [UPLOAD_DIR, TEXT_DIR, CHUNK_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 10 * 1024 * 1024


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value):
        message = validate_question(value, detect_injection=False)
        if message:
            raise ValueError(message)
        return value.strip()


@app.middleware("http")
async def request_observability(request: Request, call_next):
    request_id = uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        if status_code >= 400 and not getattr(request.state, "error_category", None):
            request.state.error_category = f"http_{status_code}"
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        request.state.error_category = getattr(request.state, "error_category", "unhandled_exception")
        status_code = 500
        response = JSONResponse(status_code=500, content={"detail": "An internal error occurred. Please retry."})
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        route = request.scope.get("route")
        endpoint = getattr(route, "path", request.url.path)
        record = {
            "request_id": request_id,
            "endpoint": endpoint,
            "response_status": status_code,
            "total_latency_ms": round((time.perf_counter() - started) * 1000, 2),
            "retrieval_latency_ms": getattr(request.state, "retrieval_latency_ms", None),
            "generation_latency_ms": getattr(request.state, "generation_latency_ms", None),
            "citation_verification_latency_ms": getattr(request.state, "citation_verification_latency_ms", None),
            "prompt_version": getattr(request.state, "prompt_version", None),
            "retrieved_chunks": getattr(request.state, "retrieved_chunks", None),
            "error_category": getattr(request.state, "error_category", None),
        }
        logger.info("api_request %s", json.dumps(record, separators=(",", ":")))


@app.get("/health")
def health_check():
    chroma_available = False
    ollama_available = False
    embedding_model_available = False
    generation_available = False
    try:
        _health_executor.submit(lambda: get_collection().count()).result(timeout=1.5)
        chroma_available = True
    except Exception:
        logger.warning("health_dependency_unavailable dependency=chromadb")
    try:
        response = requests.get(OLLAMA_BASE_URL + "/api/tags", timeout=(0.5, 1.5))
        response.raise_for_status()
        ollama_available = True
        payload = response.json()
        names = [str(item.get("name", "")) for item in payload.get("models", [])] if isinstance(payload, dict) else []
        if EMBEDDING_PROVIDER == "ollama":
            embedding_model_available = any(name == EMBEDDING_MODEL or
                                             name.startswith(EMBEDDING_MODEL + ":") for name in names)
        if LLM_PROVIDER == "ollama":
            generation_available = any(name == OLLAMA_MODEL or name.startswith(OLLAMA_MODEL + ":") for name in names)
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        logger.warning("health_dependency_unavailable dependency=ollama")
    if LLM_PROVIDER == "groq":
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if api_key:
            try:
                response = requests.get("https://api.groq.com/openai/v1/models",
                                        headers={"Authorization": f"Bearer {api_key}"},
                                        timeout=(0.5, 1.5))
                response.raise_for_status()
                generation_available = True
            except requests.RequestException:
                logger.warning("health_dependency_unavailable dependency=generation_provider")
    generation_status = "available" if generation_available else "unavailable"
    services = {"fastapi": "available", "chromadb": "available" if chroma_available else "unavailable",
                "ollama": "available" if ollama_available else "unavailable",
                "embedding_provider": EMBEDDING_PROVIDER,
                "embedding_model": EMBEDDING_MODEL,
                "embedding_model_status": "available" if embedding_model_available else "unavailable",
                "generation_provider": LLM_PROVIDER,
                "generation_model": LLM_MODEL,
                "generation_status": generation_status,
                "collection": COLLECTION_NAME}
    core_ok = (chroma_available and generation_available and
               (EMBEDDING_PROVIDER != "ollama" or embedding_model_available))
    return {"status": "available" if core_ok else "degraded", "services": services}


@app.post("/documents/upload")
def upload_document(file: UploadFile = File(...), _admin: dict = Depends(require_admin)):

    filename = (file.filename or "").replace("\\", "/").split("/")[-1]

    file_type = Path(filename).suffix.lower().lstrip(".")
    if file_type not in {"pdf", "csv", "json", "xlsx", "docx", "txt"}:
        raise HTTPException(status_code=400, detail="Supported formats: PDF, CSV, JSON, XLSX, DOCX, TXT")

    try:
        content = file.file.read(MAX_FILE_SIZE + 1)
    finally:
        file.file.close()

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File is too large"
        )
    try:
        validate_document(filename, content, MAX_FILE_SIZE)
        existing_id = find_duplicate(content, UPLOAD_DIR, METADATA_DIR)
        if existing_id:
            raise HTTPException(status_code=409, detail={"message": "Duplicate document content", "document_id": existing_id})
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    document_id = uuid4().hex
    all_chunks = []
    try:
        segments = parse_document(filename, file_type, content)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    for chunk in chunk_segments(segments, file_type, filename):
        chunk_number = len(all_chunks) + 1
        metadata = {key: value for key, value in chunk.items() if key != "text"}
        all_chunks.append({"chunk_id": f"{document_id}_c{chunk_number}", "document_id": document_id,
            "filename": filename, "file_type": file_type, "chunk_number": chunk_number,
            "source_type": "structured" if file_type in {"csv", "json", "xlsx"} or
                chunk.get("record_type") in {"table_row", "structured_row", "json_record", "docx_table_row"}
                else "unstructured", **metadata, "text": chunk["text"]})
    full_text = "\n\n".join(s.text for s in segments)

    if not all_chunks:
        raise HTTPException(
            status_code=422,
            detail="No readable text found"
        )

    file_path = UPLOAD_DIR / f"{document_id}.{file_type}"
    text_path = TEXT_DIR / f"{document_id}.txt"
    chunks_path = CHUNK_DIR / f"{document_id}.json"

    try:
        file_path.write_bytes(content)

        text_path.write_text(
            full_text,
            encoding="utf-8"
        )

        chunks_path.write_text(
            json.dumps(
                all_chunks,
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

        indexed_count = index_chunks(all_chunks)
        remember(content, document_id, METADATA_DIR)

    except Exception:
        logger.exception("Document indexing failed")

        # Remove only this upload's generated vector IDs if a later persistence
        # step failed after indexing had already succeeded.
        try:
            from app.rag_service import get_collection
            get_collection().delete(ids=[chunk["chunk_id"] for chunk in all_chunks])
        except Exception:
            logger.exception("Best-effort vector rollback failed for %s", document_id)

        for path in [file_path, text_path, chunks_path]:
            path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=503,
            detail="Document indexing failed. Check server logs."
        )

    return {
        "status": "success",
        "document_id": document_id,
        "filename": filename,
        "file_type": file_type,
        "records": len(segments),
        "characters": len(full_text),
        "chunks_created": len(all_chunks),
        "indexed_chunks": indexed_count,
        "indexing_status": "completed"
    }


@app.post("/chat/ask")
def chat(request: ChatRequest, http_request: Request, _user: dict = Depends(get_current_user)):

    rejection = validate_question(request.question)
    if rejection:
        http_request.state.error_category = "input_guardrail_rejection"
        raise HTTPException(status_code=400, detail=rejection)

    try:
        result = answer_question(request.question)
        diagnostics = result.get("retrieval_diagnostics", {})
        http_request.state.retrieval_latency_ms = diagnostics.get("retrieval_latency_ms")
        http_request.state.generation_latency_ms = result.get("generation_latency_ms")
        http_request.state.citation_verification_latency_ms = result.get("verification_latency_ms")
        http_request.state.prompt_version = result.get("prompt_version")
        http_request.state.retrieved_chunks = diagnostics.get("selected_context_count", len(result.get("retrieved_sources", [])))
        return result

    except RuntimeError as error:
        http_request.state.error_category = "assistant_service_unavailable"
        http_request.state.generation_latency_ms = getattr(error, "generation_latency_ms", None)
        logger.warning("chat_request_failed category=assistant_service_unavailable")
        raise HTTPException(
            status_code=503,
            detail="Knowledge assistant is temporarily unavailable. Please try again."
        ) from error
