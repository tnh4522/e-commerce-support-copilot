"""Local BM25 retrieval for active, tenant-scoped documents."""

from __future__ import annotations

from .kb import KnowledgeBase
from .models import RetrievalOutcome


class Retriever:
    """Retrieve the top matching policy chunks for a support request."""

    def __init__(self, kb: KnowledgeBase) -> None:
        self.kb = kb

    def retrieve(
        self,
        *,
        query: str,
        tenant_id: str,
        business_date: str,
        mode: str = "lexical",
        top_k: int = 4,
    ) -> RetrievalOutcome:
        if mode != "lexical":
            raise ValueError(f"Unsupported retrieval mode: {mode}")
        chunks = self.kb.search(query, tenant_id, business_date, top_k=top_k)
        return RetrievalOutcome(chunks=chunks, requested_mode=mode, retrieval_mode=mode)
