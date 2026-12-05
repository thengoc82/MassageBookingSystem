"""KnowledgeService - high-level interface for the knowledge system.

Combines semantic vector search with accent-folded lexical scoring, soft
metadata-aware reranking, and section deduplication.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
from threading import Lock
from typing import Any, List

import numpy as np

from chatbot.knowledge.chunking import TextChunk
from chatbot.knowledge.embedding_service import EmbeddingService
from chatbot.knowledge.query_normalization import (
    detect_query_language,
    fold_accents,
    infer_query_categories,
    normalized_terms,
    raw_folded_terms,
    retrieval_query,
)
from chatbot.knowledge.vector_store import VectorStore

_STOPWORDS = {
    "a", "about", "an", "and", "are", "at", "be", "can", "could", "do", "does",
    "for", "from", "have", "how", "i", "in", "is", "it", "may", "me", "my",
    "of", "on", "or", "our", "please", "the", "their", "there", "these", "this",
    "to", "us", "we", "what", "when", "where", "which", "who", "why", "will",
    "with", "would", "you", "your",
    # Vietnamese folded stopwords
    "toi", "minh", "ban", "ben", "co", "the", "khong", "duoc", "cho", "ve",
    "la", "mot", "nhung", "nao", "sao", "thi", "lam", "nhu", "vay", "va",
    "cua", "o", "tai", "trong", "neu", "khi", "ma", "hay", "hoac", "gi",
}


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


def _meaningful_terms(text: str) -> set[str]:
    raw = set(raw_folded_terms(text))
    norm = set(normalized_terms(text))
    combined = {t for t in (raw | norm) if len(t) >= 2 and t not in _STOPWORDS}
    return combined


def _lexical_score(query_text: str, query_terms: set[str], chunk: TextChunk) -> float:
    if not query_terms:
        return 0.0
    heading_terms = _meaningful_terms(chunk.heading or "")
    body_terms = _meaningful_terms(chunk.content or "")
    if not heading_terms and not body_terms:
        return 0.0

    # Weight heading matches higher than body matches.
    weighted_hits = 0.0
    for term in query_terms:
        if term in heading_terms:
            weighted_hits += 1.35
        elif term in body_terms:
            weighted_hits += 1.0

    coverage = min(1.0, weighted_hits / len(query_terms))
    folded_q = fold_accents(query_text).strip(" ?!.")
    folded_h = fold_accents(chunk.heading or "")
    if len(folded_q) >= 8 and folded_q in folded_h:
        coverage = min(1.0, coverage + 0.15)
    return coverage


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
        self._bm25_cache_key: tuple[str, ...] | None = None
        self._bm25_docs: dict[str, tuple[Counter[str], set[str], set[str], int]] = {}
        self._bm25_df: Counter[str] = Counter()
        self._bm25_avgdl: float = 1.0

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
        """Query the knowledge base with hybrid vector + lexical search and reranking."""
        if not query_text or not query_text.strip():
            return []

        # PgVectorStore owns a single psycopg2 connection. FAQ calls run in
        # worker threads; serialize embedding/search on this service instance.
        with self._query_lock:
            normalized_q = retrieval_query(query_text) if normalize_query else query_text
            return self._query_locked(query_text, normalized_q, top_k, filter)

    def _query_locked(
        self,
        raw_query: str,
        embed_query: str,
        top_k: int,
        filter: dict[str, Any] | None,
    ) -> List[KnowledgeResult]:
        query_embeddings = self._embedding_service.embed_texts([embed_query])
        if len(query_embeddings) == 0:
            return []

        query_vector = np.asarray(query_embeddings[0], dtype=float).tolist()
        candidate_k = max(top_k * 5, 25)
        vector_results = (
            self._vector_store.search(query_vector, candidate_k, filter)
            if filter
            else self._vector_store.search(query_vector, candidate_k)
        )

        # Collect candidates from vector search and optional lexical scan.
        candidates: dict[str, tuple[TextChunk, float]] = {}
        for chunk, vec_score in vector_results:
            candidates[chunk.chunk_id] = (chunk, float(vec_score))

        if hasattr(self._vector_store, "fetch_active_chunks"):
            try:
                active_chunks = self._vector_store.fetch_active_chunks(filter)
                for chunk in active_chunks:
                    if chunk.chunk_id not in candidates:
                        candidates[chunk.chunk_id] = (chunk, 0.0)
            except Exception:
                # Fall back gracefully to vector-only candidates if lexical scan fails.
                pass

        query_lang = detect_query_language(raw_query)
        inferred_cats = set(infer_query_categories(raw_query))
        query_terms = _meaningful_terms(raw_query)

        # Compute Okapi BM25 scores using cached chunk token statistics.
        bm25_scores: dict[str, float] = {}
        if query_terms and len(candidates) > 1:
            cache_key = tuple(sorted(candidates.keys()))
            if self._bm25_cache_key != cache_key:
                docs_map: dict[str, tuple[Counter[str], set[str], set[str], int]] = {}
                df: Counter[str] = Counter()
                total_len = 0
                for cid, (ch, _) in candidates.items():
                    h_set = _meaningful_terms(ch.heading or "")
                    b_set = _meaningful_terms(ch.content or "")
                    h_toks = list(h_set)
                    b_toks = list(b_set)
                    toks = h_toks * 2 + b_toks
                    doc_cnt = Counter(toks)
                    dl = sum(doc_cnt.values())
                    total_len += dl
                    docs_map[cid] = (doc_cnt, h_set, b_set, dl)
                    for t in doc_cnt:
                        df[t] += 1
                self._bm25_docs = docs_map
                self._bm25_df = df
                self._bm25_avgdl = total_len / max(1, len(docs_map))
                self._bm25_cache_key = cache_key

            n_docs = len(self._bm25_docs)
            avgdl = self._bm25_avgdl
            k1, b_param = 1.5, 0.75
            max_bm25 = 0.0
            for cid in candidates:
                doc_cnt, _, _, dl = self._bm25_docs[cid]
                s = 0.0
                for t in query_terms:
                    tf = doc_cnt.get(t, 0)
                    if tf == 0:
                        continue
                    n_t = self._bm25_df.get(t, 0)
                    idf = math.log(1.0 + (n_docs - n_t + 0.5) / (n_t + 0.5))
                    s += idf * (tf * (k1 + 1.0)) / (tf + k1 * (1.0 - b_param + b_param * dl / max(1.0, avgdl)))
                bm25_scores[cid] = s
                if s > max_bm25:
                    max_bm25 = s
            if max_bm25 > 0.0:
                for cid in bm25_scores:
                    bm25_scores[cid] /= max_bm25

        reranked: list[tuple[TextChunk, float]] = []
        for cid, (chunk, vec_score) in candidates.items():
            lex = bm25_scores.get(cid, _lexical_score(raw_query, query_terms, chunk))
            cached = self._bm25_docs.get(cid)
            if cached is not None:
                _, h_terms, b_terms, _ = cached
            else:
                h_terms = _meaningful_terms(chunk.heading or "")
                b_terms = _meaningful_terms(chunk.content or "")
            h_cov = len(query_terms & h_terms) / max(1, len(query_terms))
            b_cov = len(query_terms & b_terms) / max(1, len(query_terms))

            if vec_score > 0.0:
                base_score = 0.45 * vec_score + 0.30 * lex + 0.15 * h_cov + 0.10 * b_cov
            else:
                base_score = 0.65 * lex + 0.20 * h_cov + 0.15 * b_cov

            # Only apply soft metadata boosts when there is real semantic or lexical signal.
            boost = 0.0
            if base_score >= max(0.25, self._min_score * 0.7):
                if chunk.language == query_lang:
                    boost += 0.05
                if chunk.category and chunk.category in inferred_cats:
                    boost += 0.04

            final_score = min(1.0, base_score + boost)
            if final_score >= self._min_score:
                reranked.append((chunk, final_score))

        reranked.sort(key=lambda item: item[1], reverse=True)

        # Deduplicate overlapping chunks from the same document section.
        seen_sections: set[tuple[str, str]] = set()
        results: list[KnowledgeResult] = []
        for chunk, score in reranked:
            section_key = (chunk.document_id or chunk.source_file, chunk.heading)
            if section_key in seen_sections:
                continue
            seen_sections.add(section_key)
            results.append(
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
            )
            if len(results) >= top_k:
                break

        return results
