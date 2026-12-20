"""Embedding adapters for local Ollama Qwen and legacy Sentence Transformers."""
import logging
import math
from functools import lru_cache

import requests

from app.settings import (EMBEDDING_MODEL, EMBEDDING_PROVIDER,
                          EXPECTED_EMBEDDING_DIMENSIONS, OLLAMA_BASE_URL)

logger = logging.getLogger(__name__)
QUERY_INSTRUCTION = (
    "Instruct: Given a user question, retrieve relevant document passages that answer it.\n"
    "Query: "
)


class OllamaEmbeddings:
    def __init__(self, model=EMBEDDING_MODEL, dimensions=EXPECTED_EMBEDDING_DIMENSIONS,
                 base_url=OLLAMA_BASE_URL, timeout=(5, 120), post=requests.post):
        self.model = model
        self.dimensions = dimensions
        self.url = base_url.rstrip("/") + "/api/embed"
        self.timeout = timeout
        self.post = post
        self._actual_dimensions = None

    def _encode(self, texts, query=False):
        if isinstance(texts, str):
            texts = [texts]
        texts = list(texts)
        if not texts or any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError("Embedding input must contain non-empty text")
        inputs = [QUERY_INSTRUCTION + text.strip() if query else text.strip() for text in texts]
        try:
            response = self.post(self.url, json={"model": self.model, "input": inputs,
                                                  "truncate": False}, timeout=self.timeout)
            response.raise_for_status()
            payload = response.json()
            vectors = payload.get("embeddings") if isinstance(payload, dict) else None
            if not isinstance(vectors, list) or len(vectors) != len(inputs):
                raise ValueError("invalid embeddings response")
            checked = []
            for vector in vectors:
                if (not isinstance(vector, list) or not vector or
                        any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector)):
                    raise ValueError("invalid embedding vector")
                checked.append([float(value) for value in vector])
            dimensions = len(checked[0])
            if any(len(vector) != dimensions for vector in checked):
                raise ValueError("embedding dimensions vary within batch")
            if self.dimensions and dimensions != self.dimensions:
                raise ValueError("configured embedding dimension does not match model output")
            if self._actual_dimensions is not None and self._actual_dimensions != dimensions:
                raise ValueError("embedding dimension changed during process lifetime")
            self._actual_dimensions = dimensions
            return checked
        except (requests.RequestException, ValueError, TypeError, AttributeError) as error:
            logger.warning("embedding_request_failed category=unavailable_or_invalid")
            raise RuntimeError("The configured embedding service is unavailable or returned invalid data.") from error

    def embed_documents(self, texts):
        return self._encode(texts)

    def embed_query(self, text):
        return self._encode([text], query=True)[0]

    def encode(self, texts, normalize_embeddings=True):
        import numpy as np
        vectors = np.asarray(self._encode(texts), dtype="float32")
        if normalize_embeddings:
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            vectors = vectors / np.maximum(norms, 1e-12)
        return vectors


class SentenceTransformerEmbeddings:
    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(EMBEDDING_MODEL)

    def encode(self, texts, normalize_embeddings=True):
        return self.model.encode(texts, normalize_embeddings=normalize_embeddings)

    def embed_documents(self, texts):
        return self.encode(texts)

    def embed_query(self, text):
        return self.encode([text])[0].tolist()


@lru_cache(maxsize=1)
def get_embedding_model():
    if EMBEDDING_PROVIDER == "ollama":
        return OllamaEmbeddings()
    return SentenceTransformerEmbeddings()

