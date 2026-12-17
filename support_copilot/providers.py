"""Offline extractive draft generation."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod

from .answering import extractive_claim, order_facts, sentences
from .models import ChunkRecord, Claim, GenerationOutput, OrderSnapshot, Principal

REVIEW_REQUIRED = "Insufficient verified evidence to safely draft an answer. Please inspect the original documents and escalate to a human specialist."


class DraftProvider(ABC):
    """Interface for grounded answer draft generation."""

    @abstractmethod
    def generate(
        self,
        *,
        question: str,
        principal: Principal,
        chunks: list[ChunkRecord],
        order_snapshot: OrderSnapshot | None,
        business_date: str,
    ) -> GenerationOutput:
        """Generate structured draft output from retrieved sources and optional order snapshot."""


class ExtractiveProvider(DraftProvider):
    """Cite each selected sentence or order fact individually."""

    def generate(
        self,
        *,
        question: str,
        principal: Principal,
        chunks: list[ChunkRecord],
        order_snapshot: OrderSnapshot | None,
        business_date: str,
    ) -> GenerationOutput:
        started = time.perf_counter()
        claims = []
        if order_snapshot is not None:
            claims.extend(
                Claim(text=fact, source_ids=[order_snapshot.source_id])
                for fact in order_facts(question, order_snapshot)
            )
        for chunk in chunks:
            claims.extend(
                Claim(text=extractive_claim(question, chunk.doc_id, sentence), source_ids=[chunk.chunk_id])
                for sentence in sentences(chunk.text)
            )

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        if not claims:
            return GenerationOutput(
                status="insufficient",
                claims=[],
                message="No eligible active documents matched this question. Please escalate to a support specialist for review.",
                provider="extractive",
                model="extractive-baseline",
                prompt_version="extractive-v4",
                usage={},
                latency_ms=elapsed_ms,
            )

        return GenerationOutput(
            status="answered",
            claims=claims,
            message="\n\n".join(c.text for c in claims),
            provider="extractive",
            model="extractive-baseline",
            prompt_version="extractive-v4",
            usage={},
            latency_ms=elapsed_ms,
        )
