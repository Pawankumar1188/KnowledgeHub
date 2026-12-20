
import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException

from app.rag_service import get_client, get_collection
from app.settings import COLLECTION_NAME
from app.paths import CHUNK_DIR, METADATA_DIR, TEXT_DIR, UPLOAD_DIR
from app.auth import get_current_user, require_admin

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/documents")
def list_documents(_user: dict = Depends(get_current_user)):

    documents = []

    try:
        collection = get_collection()

        for path in sorted(CHUNK_DIR.glob("*.json")):

            chunks = json.loads(
                path.read_text(encoding="utf-8")
            )

            if not chunks:
                continue

            document_id = path.stem

            # Count vectors belonging to this document
            matching = collection.get(
                where={"document_id": document_id},
                include=[]
            )

            documents.append({
                "document_id": document_id,
                "filename": chunks[0]["filename"],
                "file_type": chunks[0].get("file_type", "pdf"),
                "file_size": (UPLOAD_DIR / f"{document_id}.{chunks[0].get('file_type','pdf')}").stat().st_size if (UPLOAD_DIR / f"{document_id}.{chunks[0].get('file_type','pdf')}").exists() else None,
                "chunks_created": len(chunks),
                "indexed_chunks": len(matching["ids"])
            })

    except Exception as error:
        logger.warning("document_listing_failed category=database_or_storage_unavailable")
        raise HTTPException(
            status_code=503,
            detail="Document listing is temporarily unavailable. Please try again."
        ) from error

    return {
        "total_documents": len(documents),
        "active_collection": COLLECTION_NAME,
        "documents": documents
    }


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, _admin: dict = Depends(require_admin)):

    # Validate ID to prevent unsafe file paths
    if not re.fullmatch(r"[0-9a-f]{32}", document_id):
        raise HTTPException(
            status_code=400,
            detail="Invalid document ID"
        )

    chunks_path = CHUNK_DIR / f"{document_id}.json"

    if not chunks_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    # Step 1: Delete embeddings from ChromaDB
    try:
        client = get_client()
        vector_ids = []
        for item in client.list_collections():
            name = item if isinstance(item, str) else item.name
            if not name.startswith("company_knowledge"):
                continue
            collection = client.get_collection(name=name, embedding_function=None)
            matching = collection.get(where={"document_id": document_id}, include=[])
            ids = matching["ids"]
            if ids:
                collection.delete(ids=ids)
                vector_ids.extend(ids)

    except Exception as error:
        logger.warning("document_deletion_failed category=database_unavailable")
        raise HTTPException(
            status_code=503,
            detail="Vector deletion is temporarily unavailable. Please try again."
        ) from error

    # Step 2: Delete locally stored files
    paths = [
        *[UPLOAD_DIR / f"{document_id}.{ext}" for ext in ("pdf", "csv", "json", "xlsx", "docx", "txt")],
        TEXT_DIR / f"{document_id}.txt",
        chunks_path
    ]

    try:
        for path in paths:
            path.unlink(missing_ok=True)
        manifest = METADATA_DIR / "content_hashes.json"
        if manifest.exists():
            try:
                hashes = json.loads(manifest.read_text(encoding="utf-8"))
                hashes = {key: value for key, value in hashes.items() if value != document_id}
                manifest.write_text(json.dumps(hashes, indent=2), encoding="utf-8")
            except (OSError, json.JSONDecodeError):
                pass

    except OSError as error:
        logger.warning("document_deletion_failed category=storage_unavailable")
        raise HTTPException(
            status_code=503,
            detail="Document file deletion is temporarily unavailable. Please try again."
        ) from error

    return {
        "status": "deleted",
        "document_id": document_id,
        "vectors_deleted": len(vector_ids)
    }
