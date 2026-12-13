"""Gemini embeddings adapter, vector validation, and SQLite embedding cache."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Sequence

import httpx

from .config import Settings
from .db import connect_db, ensure_seeded, utc_now_iso
from .kb import KnowledgeBase
from .models import ChunkRecord


class EmbeddingError(RuntimeError):
    """Raised when embedding generation, configuration, or validation fails."""


def validate_vector(values: Any) -> list[float]:
    """Validate that an embedding vector is non-empty, finite, and has non-zero norm."""
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise EmbeddingError("Embedding vector must be a sequence of numbers.")
    if len(values) == 0:
        raise EmbeddingError("Embedding vector must not be empty.")

    cleaned: list[float] = []
    sq_sum = 0.0
    for item in values:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise EmbeddingError("Embedding vector contains non-numeric value.")
        val = float(item)
        if not math.isfinite(val):
            raise EmbeddingError("Embedding vector contains NaN or Infinity.")
        cleaned.append(val)
        sq_sum += val * val

    if sq_sum <= 0.0:
        raise EmbeddingError("Embedding vector must not be the zero vector.")
    return cleaned


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute validated cosine similarity between two equal-dimension vectors."""
    a = validate_vector(vec_a)
    b = validate_vector(vec_b)
    if len(a) != len(b):
        raise EmbeddingError(f"Vector dimension mismatch: {len(a)} != {len(b)}.")

    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    denom = math.sqrt(norm_a) * math.sqrt(norm_b)
    if denom <= 0.0:
        raise EmbeddingError("Zero norm encountered during cosine similarity.")
    return dot / denom


def compute_embedding_cache_key(
    model: str,
    profile: str,
    tenant_id: str,
    chunk_id: str,
    title: str,
    text: str,
) -> str:
    """Build cache key bound to model, profile, tenant, chunk ID, title, and text."""
    payload = json.dumps(
        [model, profile, tenant_id, chunk_id, title, text],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def format_embed_payload(
    *,
    model: str,
    profile: str,
    text: str,
    is_query: bool,
    title: str | None = None,
) -> dict[str, Any]:
    """Build REST payload for Gemini embedContent using either prefix or task_type profile."""
    normalized_model = model if model.startswith("models/") else f"models/{model}"
    prof = profile.strip().lower()
    if prof not in ("prefix", "task_type"):
        raise EmbeddingError(f"Unsupported embedding profile: {profile}")

    if prof == "prefix":
        if is_query:
            formatted = f"task: search result | query: {text}"
        else:
            doc_title = title.strip() if title and title.strip() else "none"
            formatted = f"title: {doc_title} | text: {text}"
        return {
            "model": normalized_model,
            "content": {"parts": [{"text": formatted}]},
        }

    # task_type profile
    config: dict[str, Any] = {
        "taskType": "RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT",
    }
    if not is_query and title and title.strip():
        config["title"] = title.strip()
    return {
        "model": normalized_model,
        "content": {"parts": [{"text": text}]},
        "embedContentConfig": config,
    }


class GeminiEmbeddingClient:
    """HTTPX-based client for Gemini embedContent endpoint."""

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str | None,
        profile: str = "prefix",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_s: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.profile = profile.strip().lower()
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self._external_client = http_client

    def is_configured(self) -> bool:
        return bool(self.api_key and self.model and self.profile in ("prefix", "task_type"))

    def _embed(self, text: str, *, is_query: bool, title: str | None = None) -> list[float]:
        if not self.api_key:
            raise EmbeddingError("GEMINI_API_KEY is not configured.")
        if not self.model:
            raise EmbeddingError("GEMINI_EMBEDDING_MODEL is not configured.")

        model_id = self.model.removeprefix("models/")
        url = f"{self.base_url}/models/{model_id}:embedContent"
        payload = format_embed_payload(
            model=model_id,
            profile=self.profile,
            text=text,
            is_query=is_query,
            title=title,
        )
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        try:
            if self._external_client is not None:
                resp = self._external_client.post(url, json=payload, headers=headers)
            else:
                with httpx.Client(timeout=self.timeout_s) as client:
                    resp = client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Embedding HTTP request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise EmbeddingError(f"Embedding API returned HTTP {resp.status_code}: {resp.text[:300]}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise EmbeddingError("Embedding API returned invalid JSON.") from exc

        raw_values = data.get("embedding", {}).get("values")
        return validate_vector(raw_values)

    def embed_document(self, text: str, title: str | None = None) -> list[float]:
        return self._embed(text, is_query=False, title=title)

    def embed_query(self, query: str) -> list[float]:
        return self._embed(query, is_query=True, title=None)


class EmbeddingCache:
    """SQLite-backed cache storing validated chunk embeddings keyed by full metadata+text."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_vector(
        self,
        *,
        model: str,
        profile: str,
        chunk: ChunkRecord,
    ) -> list[float] | None:
        key = compute_embedding_cache_key(
            model=model,
            profile=profile,
            tenant_id=chunk.tenant_id,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            text=chunk.text,
        )
        row = self.conn.execute(
            "SELECT vector_json FROM embedding_cache WHERE cache_key = ?;",
            (key,),
        ).fetchone()
        if row is None:
            return None
        try:
            return validate_vector(json.loads(row["vector_json"]))
        except (ValueError, EmbeddingError):
            return None

    def put_vector(
        self,
        *,
        model: str,
        profile: str,
        chunk: ChunkRecord,
        vector: Sequence[float],
    ) -> list[float]:
        validated = validate_vector(vector)
        key = compute_embedding_cache_key(
            model=model,
            profile=profile,
            tenant_id=chunk.tenant_id,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            text=chunk.text,
        )
        now = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            self.conn.execute(
                """
                INSERT INTO embedding_cache (
                    cache_key, model, profile, tenant_id, chunk_id,
                    title, dimensions, vector_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    dimensions = excluded.dimensions,
                    vector_json = excluded.vector_json,
                    updated_at = excluded.updated_at;
                """,
                (
                    key,
                    model,
                    profile,
                    chunk.tenant_id,
                    chunk.chunk_id,
                    chunk.title,
                    len(validated),
                    json.dumps(validated),
                    now,
                ),
            )
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise
        return validated


def build_tenant_embeddings(
    conn: sqlite3.Connection,
    kb: KnowledgeBase,
    client: GeminiEmbeddingClient,
    *,
    tenant_id: str,
    business_date: str,
) -> dict[str, Any]:
    """Build and cache embeddings for all active chunks of a tenant."""
    if not client.is_configured():
        raise EmbeddingError(
            "Cannot build embeddings: GEMINI_API_KEY and GEMINI_EMBEDDING_MODEL must be set."
        )
    assert client.model is not None
    model_id = client.model.removeprefix("models/")
    cache = EmbeddingCache(conn)
    chunks = kb.list_active_chunks(tenant_id=tenant_id, business_date=business_date)

    cached_hits = 0
    embedded_now = 0
    for chunk in chunks:
        existing = cache.get_vector(model=model_id, profile=client.profile, chunk=chunk)
        if existing is not None:
            cached_hits += 1
            continue
        vec = client.embed_document(chunk.text, title=chunk.title)
        cache.put_vector(model=model_id, profile=client.profile, chunk=chunk, vector=vec)
        embedded_now += 1

    return {
        "tenant_id": tenant_id,
        "business_date": business_date,
        "model": model_id,
        "profile": client.profile,
        "active_chunks": len(chunks),
        "cached_hits": cached_hits,
        "embedded_now": embedded_now,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build Gemini embedding index cache for active tenant chunks.",
    )
    parser.add_argument("--tenant", required=True, help="Tenant ID (e.g. shop-a or shop-b)")
    parser.add_argument("--data-dir", default=None, help="Runtime SQLite data directory")
    parser.add_argument("--model", default=None, help="Embedding model ID override")
    parser.add_argument(
        "--profile",
        choices=("prefix", "task_type"),
        default=None,
        help="Embedding prompt/task profile",
    )
    parser.add_argument("--business-date", default=None, help="Business date YYYY-MM-DD")
    args = parser.parse_args(argv)

    settings = Settings.from_env(data_dir=args.data_dir)
    model = args.model or settings.gemini_embedding_model
    profile = args.profile or settings.gemini_embedding_profile
    business_date = args.business_date or settings.business_date

    conn = connect_db(settings.db_path)
    try:
        ensure_seeded(conn, settings.corpus_path, settings.orders_path)
        kb = KnowledgeBase(conn)
        client = GeminiEmbeddingClient(
            api_key=settings.gemini_api_key,
            model=model,
            profile=profile,
            base_url=settings.gemini_base_url,
            timeout_s=settings.request_timeout_s,
        )
        summary = build_tenant_embeddings(
            conn,
            kb,
            client,
            tenant_id=args.tenant,
            business_date=business_date,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
