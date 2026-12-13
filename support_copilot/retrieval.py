"""Lexical BM25 and Hybrid Reciprocal Rank Fusion (RRF) retrieval."""

from __future__ import annotations

import sqlite3

from .embeddings import EmbeddingCache, EmbeddingError, GeminiEmbeddingClient, cosine_similarity
from .kb import KnowledgeBase
from .models import ChunkRecord, RetrievalOutcome

RRF_K = 60


class Retriever:
    """Retrieves active tenant-scoped chunks using BM25 or RRF hybrid ranking."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        kb: KnowledgeBase,
        embedding_client: GeminiEmbeddingClient | None = None,
    ) -> None:
        self.conn = conn
        self.kb = kb
        self.cache = EmbeddingCache(conn)
        self.embedding_client = embedding_client

    def retrieve(
        self,
        *,
        query: str,
        tenant_id: str,
        business_date: str,
        mode: str = "lexical",
        top_k: int = 4,
    ) -> RetrievalOutcome:
        """Retrieve top_k active chunks. Falls back explicitly if hybrid prerequisites fail."""
        requested = (mode or "lexical").strip().lower()
        active_chunks = self.kb.list_active_chunks(tenant_id=tenant_id, business_date=business_date)
        lexical_all = self.kb.search(
            query=query,
            tenant_id=tenant_id,
            business_date=business_date,
            top_k=max(len(active_chunks), top_k, 10),
        )

        if requested != "hybrid":
            return RetrievalOutcome(
                chunks=lexical_all[:top_k],
                requested_mode=requested,
                retrieval_mode="lexical",
                fallback_reason=None,
            )

        if not active_chunks:
            return RetrievalOutcome(
                chunks=[],
                requested_mode="hybrid",
                retrieval_mode="hybrid",
                fallback_reason=None,
            )

        if self.embedding_client is None or not self.embedding_client.is_configured():
            return RetrievalOutcome(
                chunks=lexical_all[:top_k],
                requested_mode="hybrid",
                retrieval_mode="lexical_fallback",
                fallback_reason="Embedding client is not configured (missing API key or model).",
            )

        assert self.embedding_client.model is not None
        model_id = self.embedding_client.model.removeprefix("models/")
        profile = self.embedding_client.profile

        # Read vectors ONLY for the active filtered chunks (cache is never an auth source).
        chunk_vectors: dict[str, list[float]] = {}
        for chunk in active_chunks:
            vec = self.cache.get_vector(model=model_id, profile=profile, chunk=chunk)
            if vec is None:
                return RetrievalOutcome(
                    chunks=lexical_all[:top_k],
                    requested_mode="hybrid",
                    retrieval_mode="lexical_fallback",
                    fallback_reason=f"Missing cached embedding for active chunk {chunk.chunk_id}.",
                )
            chunk_vectors[chunk.chunk_id] = vec

        try:
            query_vec = self.embedding_client.embed_query(query)
            vector_scored: list[tuple[ChunkRecord, float]] = []
            for chunk in active_chunks:
                sim = cosine_similarity(query_vec, chunk_vectors[chunk.chunk_id])
                vector_scored.append((chunk, sim))
        except EmbeddingError as exc:
            return RetrievalOutcome(
                chunks=lexical_all[:top_k],
                requested_mode="hybrid",
                retrieval_mode="lexical_fallback",
                fallback_reason=f"Embedding/vector failure: {exc}",
            )

        vector_scored.sort(key=lambda item: (-item[1], item[0].chunk_id))
        lexical_ranks = {chunk.chunk_id: idx + 1 for idx, chunk in enumerate(lexical_all)}
        vector_ranks = {chunk.chunk_id: idx + 1 for idx, (chunk, _) in enumerate(vector_scored)}

        chunk_by_id = {c.chunk_id: c for c in active_chunks}
        rrf_results: list[ChunkRecord] = []
        for chunk_id, chunk in chunk_by_id.items():
            score = 0.0
            if chunk_id in lexical_ranks:
                score += 1.0 / (RRF_K + lexical_ranks[chunk_id])
            if chunk_id in vector_ranks:
                score += 1.0 / (RRF_K + vector_ranks[chunk_id])
            rrf_results.append(chunk.model_copy(update={"score": round(score, 6)}))

        rrf_results.sort(key=lambda item: (-float(item.score or 0.0), item.chunk_id))
        return RetrievalOutcome(
            chunks=rrf_results[:top_k],
            requested_mode="hybrid",
            retrieval_mode="hybrid",
            fallback_reason=None,
        )
