"""Explicitly reindex locally uploaded sources into the selected vector collection."""
import json
from pathlib import Path

from app.chunking import chunk_segments
from app.document_parsers import parse_document
from app.indexing import index_chunks
from app.rag_service import get_collection
from app.settings import COLLECTION_NAME, EMBEDDING_MODEL

ROOT = Path(__file__).resolve().parent
UPLOADS = ROOT / "data" / "uploads"
EXTRACTED = ROOT / "data" / "extracted"
CHUNKS = ROOT / "data" / "chunks"


def main():
    collection = get_collection()
    total = 0
    for path in sorted(UPLOADS.iterdir()):
        if not path.is_file() or len(path.stem) != 32:
            continue
        document_id = path.stem
        file_type = path.suffix.lower().lstrip(".")
        content = path.read_bytes()
        segments = parse_document(path.name, file_type, content)
        records = chunk_segments(segments, file_type, path.name)
        chunks = []
        for number, record in enumerate(records, 1):
            chunks.append({"chunk_id": f"{document_id}_c{number}",
                           "document_id": document_id, "filename": path.name,
                           "file_type": file_type, "chunk_number": number,
                           "source_type": "structured" if file_type in {"csv", "json", "xlsx"} or
                               record.get("record_type") in {"table_row", "structured_row", "json_record", "docx_table_row"}
                               else "unstructured", "text": record["text"],
                           **{key: value for key, value in record.items() if key != "text"}})
        old = collection.get(where={"document_id": document_id}, include=[])["ids"]
        index_chunks(chunks, cleanup_on_failure=False)
        keep = {chunk["chunk_id"] for chunk in chunks}
        stale = [chunk_id for chunk_id in old if chunk_id not in keep]
        if stale:
            collection.delete(ids=stale)
        text_path = EXTRACTED / f"{document_id}.txt"
        chunks_path = CHUNKS / f"{document_id}.json"
        text_path.write_text("\n\n".join(segment.text for segment in segments), encoding="utf-8")
        chunks_path.write_text(json.dumps(chunks, indent=2, ensure_ascii=False), encoding="utf-8")
        total += len(chunks)
        print(f"Indexed {path.name}: {len(chunks)} chunks")
    print(f"Reindex complete: {total} chunks in {COLLECTION_NAME} ({EMBEDDING_MODEL}).")
    print("Other Chroma collections were preserved.")


if __name__ == "__main__":
    main()
