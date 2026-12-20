
import json
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer


BASE_DIR = Path(__file__).resolve().parent.parent

CHUNK_DIR = BASE_DIR / "data" / "chunks"
DB_DIR = BASE_DIR / "data" / "chroma"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def main():

    # Step 1: Load the embedding model
    print("Loading embedding model...")

    model = SentenceTransformer(MODEL_NAME)

    # Step 2: Connect to the local vector database
    client = chromadb.PersistentClient(path=str(DB_DIR))

    collection = client.get_or_create_collection(
        name="company_knowledge",
        embedding_function=None
    )

    # Step 3: Read all previously created chunks
    all_chunks = []

    for file_path in sorted(CHUNK_DIR.glob("*.json")):

        with open(file_path, "r", encoding="utf-8") as file:
            chunks = json.load(file)

        all_chunks.extend(chunks)

    if not all_chunks:
        print("No chunks found. Upload a PDF first.")
        return

    print(f"Found {len(all_chunks)} chunks")

    # Step 4: Convert chunks into embeddings
    batch_size = 32

    for start in range(0, len(all_chunks), batch_size):

        batch = all_chunks[start:start + batch_size]

        texts = [chunk["text"] for chunk in batch]

        embeddings = model.encode(
            texts,
            normalize_embeddings=True
        ).tolist()

        ids = [chunk["chunk_id"] for chunk in batch]

        metadatas = []

        for chunk in batch:
            metadatas.append({k: v for k, v in chunk.items()
                if k not in {"text", "chunk_id"} and isinstance(v, (str, int, float, bool))})

        # Save vectors, text and metadata
        collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas
        )

    print(f"Vectors stored: {collection.count()}")

    # Step 5: Ask a question
    question = input("\nAsk a question: ").strip()

    if not question:
        print("Please enter a question.")
        return

    # Convert the question into an embedding
    query_vector = model.encode(
        [question],
        normalize_embeddings=True
    ).tolist()

    # Step 6: Find the most similar chunks
    results = collection.query(
        query_embeddings=query_vector,
        n_results=min(3, collection.count()),
        include=["documents", "metadatas", "distances"]
    )

    print("\nTOP MATCHING CHUNKS\n")

    for i, (text, metadata, distance) in enumerate(
        zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0]
        ),
        start=1
    ):

        print(f"Result {i}")
        print(f"Source: {metadata['filename']}")
        print(f"Location: {metadata.get('source_locator') or ('Page ' + str(metadata.get('page_number')) if metadata.get('page_number') else 'unknown')}")
        print(f"Distance: {distance:.4f}")
        print(f"Text: {text[:500]}")
        print("-" * 50)


if __name__ == "__main__":
    main()
