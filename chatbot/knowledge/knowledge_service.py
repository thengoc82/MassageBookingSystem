"""KnowledgeService - high-level interface for the knowledge system.

Provides simple methods for the FAQ tool to query the knowledge base.
Handles embedding of user queries and vector search.
"""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from typing import Any, List

import numpy as np

from chatbot.knowledge.embedding_service import EmbeddingService
from chatbot.knowledge.query_normalization import retrieval_query
from chatbot.knowledge.vector_store import VectorStore


@dataclass
class KnowledgeResult:
    """A search result with citation information."""

    chunk_id: str
    source_file: str
    title: str
    heading: str
    content: str
    score: float
    document_id: str = ""
    category: str | None = None
    shop_id: int | None = None
    language: str = "en"
    source: str = "file"


class KnowledgeService:
    """High-level service for querying the knowledge base."""

    def __init__(
        self,
        vector_store: VectorStore,
        embedding_service: EmbeddingService | None = None,
        min_score: float = 0.0,
    ) -> None:
        self._vector_store = vector_store
        self._embedding_service = embedding_service or vector_store.get_embedding_service()
        self._min_score = min_score
        self._query_lock = Lock()

    @property
    def vector_store(self) -> VectorStore:
        """Get the underlying vector store."""
        return self._vector_store

    @property
    def embedding_service(self) -> EmbeddingService:
        """Get the embedding service."""
        return self._embedding_service

    def query(
        self, query_text: str, top_k: int = 5,
        filter: dict[str, Any] | None = None,  # noqa: A002
        *, normalize_query: bool = True,
    ) -> List[KnowledgeResult]:
        """Query the knowledge base with a text query.

        Embeds the query and performs vector search.
        Returns a list of relevant chunks with metadata.
        """
        if not query_text or not query_text.strip():
            return []

        # PgVectorStore owns a single psycopg2 connection. FAQ calls run in
        # worker threads; serialize embedding/search on this service instance.
        with self._query_lock:
            return self._query_locked(retrieval_query(query_text) if normalize_query else query_text, top_k, filter)

    def _query_locked(self, query_text: str, top_k: int,
                      filter: dict[str, Any] | None) -> List[KnowledgeResult]:
        query_embeddings = self._embedding_service.embed_texts([query_text])
        if len(query_embeddings) == 0:
            return []

        query_vector = np.asarray(query_embeddings[0], dtype=float).tolist()
        results = self._vector_store.search(query_vector, top_k, filter) if filter else self._vector_store.search(query_vector, top_k)

        return [
            KnowledgeResult(
                chunk_id=chunk.chunk_id,
                source_file=chunk.source_file,
                title=chunk.title,
                heading=chunk.heading,
                content=chunk.content,
                score=score,
                document_id=chunk.document_id or chunk.source_file,
                category=chunk.category,
                shop_id=chunk.shop_id,
                language=chunk.language,
                source=chunk.source,
            )
            for chunk, score in results if score >= self._min_score
        ]
