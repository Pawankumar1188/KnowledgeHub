
from app.rag_service import get_client, get_embedding_model
from app.settings import CHUNKING_VERSION, COLLECTION_NAME, EMBEDDING_MODEL


def contextualized_embedding_text(chunk):
    """Add only source-backed filename/section/path hints to a separate vector input."""
    filename = str(chunk.get("filename", "")).strip()
    section = str(chunk.get("section", "")).strip()
    json_path = str(chunk.get("json_path", "")).strip()
    sheet = str(chunk.get("sheet_name", "")).strip()
    context = []
    if filename:
        context.append(f"Document: {filename}")
    if section:
        context.append(f"Section: {section}")
    if sheet:
        context.append(f"Sheet: {sheet}")
    if json_path:
        context.append(f"JSON path: {json_path}")
    context.append(chunk["text"])
    return "\n".join(context)


def index_chunks(chunks, cleanup_on_failure=True):

    if not chunks:
        return 0

    # Load embedding model (cached)
    model = get_embedding_model()

    # Connect to vector database
    client = get_client()

    collection_metadata = {"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL,
                           "chunking_version": CHUNKING_VERSION}
    collection = client.get_or_create_collection(name=COLLECTION_NAME,
                                                 metadata=collection_metadata,
                                                 embedding_function=None)

    all_ids = [chunk["chunk_id"] for chunk in chunks]

    batch_size = 32

    try:
        for start in range(0, len(chunks), batch_size):

            batch = chunks[start:start + batch_size]

            texts = [chunk["text"] for chunk in batch]
            embedding_inputs = [contextualized_embedding_text(chunk) for chunk in batch]

            # Convert text into vectors
            if hasattr(model, "embed_documents"):
                vectors = model.embed_documents(embedding_inputs)
            else:
                vectors = model.encode(embedding_inputs, normalize_embeddings=True)
            embeddings = vectors.tolist() if hasattr(vectors, "tolist") else vectors

            ids = [chunk["chunk_id"] for chunk in batch]

            metadatas = []
            for chunk in batch:
                # Chroma metadata accepts scalar values; omit absent fields to
                # retain compatibility with the historical PDF schema.
                metadata = {k: v for k, v in chunk.items()
                    if k not in {"text", "chunk_id"} and isinstance(v, (str, int, float, bool))}
                metadata.update({"embedding_model": EMBEDDING_MODEL,
                                 "chunking_version": CHUNKING_VERSION})
                metadatas.append(metadata)

            # Save embeddings to ChromaDB
            collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=texts,
                metadatas=metadatas
            )

    except Exception:
        # Upload rollback may clean newly allocated IDs; explicit reindexing
        # leaves prior same-ID vectors intact if a batch fails.
        if cleanup_on_failure:
            try:
                collection.delete(ids=all_ids)
            except Exception:
                pass
        raise

    return len(chunks)
