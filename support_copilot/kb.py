"""Versioned knowledge base, active pre-filtering, BM25 search, and upsert/delete."""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter

from .db import _insert_document_and_chunks, utc_now_iso
from .models import ChunkRecord, DocumentInput, DocumentMeta
from .text_utils import normalize_text, tokenize_bm25

_ACTIVE_DOCS_SQL = """
SELECT d.doc_id, d.version, d.tenant_id, d.title, d.locale, d.status,
       d.effective_from, d.effective_to, d.content_hash
FROM documents d
JOIN (
    SELECT tenant_id, doc_id, MAX(version) AS max_version
    FROM documents
    WHERE tenant_id = ?
      AND status = 'published'
      AND effective_from <= ?
      AND (effective_to IS NULL OR effective_to >= ?)
    GROUP BY tenant_id, doc_id
) active
  ON d.tenant_id = active.tenant_id
 AND d.doc_id = active.doc_id
 AND d.version = active.max_version
WHERE d.status = 'published'
ORDER BY d.doc_id ASC;
"""

_ACTIVE_CHUNKS_SQL = """
SELECT c.chunk_id, c.doc_id, c.version, c.tenant_id, c.title, c.locale,
       c.status, c.effective_from, c.effective_to, c.chunk_index,
       c.content_hash, c.text
FROM chunks c
JOIN (
    SELECT tenant_id, doc_id, MAX(version) AS max_version
    FROM documents
    WHERE tenant_id = ?
      AND status = 'published'
      AND effective_from <= ?
      AND (effective_to IS NULL OR effective_to >= ?)
    GROUP BY tenant_id, doc_id
) active
  ON c.tenant_id = active.tenant_id
 AND c.doc_id = active.doc_id
 AND c.version = active.max_version
WHERE c.status = 'published'
ORDER BY c.doc_id ASC, c.chunk_index ASC;
"""

_ACTIVE_CHUNK_BY_ID_SQL = """
SELECT c.chunk_id, c.doc_id, c.version, c.tenant_id, c.title, c.locale,
       c.status, c.effective_from, c.effective_to, c.chunk_index,
       c.content_hash, c.text
FROM chunks c
JOIN (
    SELECT tenant_id, doc_id, MAX(version) AS max_version
    FROM documents
    WHERE tenant_id = ?
      AND status = 'published'
      AND effective_from <= ?
      AND (effective_to IS NULL OR effective_to >= ?)
    GROUP BY tenant_id, doc_id
) active
  ON c.tenant_id = active.tenant_id
 AND c.doc_id = active.doc_id
 AND c.version = active.max_version
WHERE c.chunk_id = ?
  AND c.status = 'published';
"""


def _row_to_chunk(row: sqlite3.Row, score: float | None = None) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=row["chunk_id"],
        doc_id=row["doc_id"],
        version=int(row["version"]),
        tenant_id=row["tenant_id"],
        title=row["title"],
        locale=row["locale"],
        status=row["status"],
        effective_from=row["effective_from"],
        effective_to=row["effective_to"],
        chunk_index=int(row["chunk_index"]),
        content_hash=row["content_hash"],
        text=row["text"],
        score=score,
    )


class KnowledgeBase:
    """Tenant-, status-, and date-filtered knowledge store with pure-Python BM25."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_revision(self) -> int:
        row = self.conn.execute("SELECT kb_revision FROM kb_state WHERE id = 1;").fetchone()
        return int(row["kb_revision"]) if row else 1

    def list_active_documents(self, tenant_id: str, business_date: str) -> list[DocumentMeta]:
        rows = self.conn.execute(
            _ACTIVE_DOCS_SQL,
            (tenant_id, business_date, business_date),
        ).fetchall()
        return [
            DocumentMeta(
                doc_id=r["doc_id"],
                version=int(r["version"]),
                tenant_id=r["tenant_id"],
                title=r["title"],
                locale=r["locale"],
                status=r["status"],
                effective_from=r["effective_from"],
                effective_to=r["effective_to"],
                content_hash=r["content_hash"],
            )
            for r in rows
        ]

    def list_active_chunks(self, tenant_id: str, business_date: str) -> list[ChunkRecord]:
        rows = self.conn.execute(
            _ACTIVE_CHUNKS_SQL,
            (tenant_id, business_date, business_date),
        ).fetchall()
        return [_row_to_chunk(r) for r in rows]

    def get_active_chunk(
        self,
        chunk_id: str,
        tenant_id: str,
        business_date: str,
    ) -> ChunkRecord | None:
        """Fetch a chunk ONLY if it passes the exact active/tenant/version filter."""
        row = self.conn.execute(
            _ACTIVE_CHUNK_BY_ID_SQL,
            (tenant_id, business_date, business_date, chunk_id),
        ).fetchone()
        return _row_to_chunk(row) if row else None

    def search(
        self,
        query: str,
        tenant_id: str,
        business_date: str,
        top_k: int = 4,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> list[ChunkRecord]:
        """Run BM25 over pre-filtered active chunks for (tenant_id, business_date)."""
        chunks = self.list_active_chunks(tenant_id=tenant_id, business_date=business_date)
        if not chunks:
            return []

        # Match equivalent policy title phrases independently without altering body semantics
        # or creating spurious cross-bigrams with the original question.
        lexical_query = normalize_text(query)
        query_tokens = tokenize_bm25(lexical_query)
        for intent, title in (
            (r"email|support email|contact address|hotline", "contact channels support hours"),
            (r"return window|return period|change of mind", "returns timeframes conditions"),
            (r"warranty (?:handling|inspection|service|period)|months.*warranty|battery.*defect|technical defect.*warranty", "product warranty policy"),
            (r"bubble wrap|shockproof|pack(?:ing|ed)?", "packaging instructions returns"),
        ):
            if re.search(r"\b(?:" + intent + r")\b", lexical_query):
                query_tokens.extend(tokenize_bm25(title))
        if not query_tokens:
            return []

        # Weight title terms higher so policy titles dominate incidental body mentions.
        doc_tokens_list: list[list[str]] = []
        doc_freqs: Counter[str] = Counter()
        for chunk in chunks:
            tokens = tokenize_bm25(chunk.title) * 3 + tokenize_bm25(chunk.text)
            doc_tokens_list.append(tokens)
            for term in set(tokens):
                doc_freqs[term] += 1

        n_docs = len(chunks)
        avg_len = sum(len(t) for t in doc_tokens_list) / max(n_docs, 1)
        unique_query_terms = list(dict.fromkeys(query_tokens))

        scored: list[ChunkRecord] = []
        for chunk, doc_tokens in zip(chunks, doc_tokens_list):
            if not doc_tokens:
                continue
            tf_counts = Counter(doc_tokens)
            doc_len = len(doc_tokens)
            score = 0.0
            for term in unique_query_terms:
                tf = tf_counts.get(term, 0)
                if tf == 0:
                    continue
                df = doc_freqs.get(term, 0)
                idf = math.log(((n_docs - df + 0.5) / (df + 0.5)) + 1.0)
                denom = tf + k1 * (1.0 - b + b * (doc_len / avg_len))
                score += idf * ((tf * (k1 + 1.0)) / denom)
            if score > 0.0:
                scored.append(chunk.model_copy(update={"score": round(score, 6)}))

        scored.sort(key=lambda item: (-float(item.score or 0.0), item.chunk_id))
        return scored[:top_k]

    def upsert_documents(self, docs: list[DocumentInput]) -> int:
        """Atomically insert or update documents/chunks and increment kb_revision."""
        if not docs:
            return self.get_revision()

        now = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            for doc in docs:
                _insert_document_and_chunks(self.conn, doc, now)
            self.conn.execute(
                "UPDATE kb_state SET kb_revision = kb_revision + 1, updated_at = ? WHERE id = 1;",
                (now,),
            )
            row = self.conn.execute("SELECT kb_revision FROM kb_state WHERE id = 1;").fetchone()
            self.conn.execute("COMMIT;")
            return int(row["kb_revision"])
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

    def delete_document(self, doc_id: str, tenant_id: str) -> tuple[int, int]:
        """Revoke all versions of (tenant_id, doc_id) from active retrieval and bump kb_revision."""
        now = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            cur = self.conn.execute(
                """
                UPDATE documents
                SET status = 'deleted', updated_at = ?
                WHERE tenant_id = ? AND doc_id = ? AND status != 'deleted';
                """,
                (now, tenant_id, doc_id),
            )
            affected = cur.rowcount
            self.conn.execute(
                """
                UPDATE chunks
                SET status = 'deleted'
                WHERE tenant_id = ? AND doc_id = ?;
                """,
                (tenant_id, doc_id),
            )
            if affected > 0:
                self.conn.execute(
                    "UPDATE kb_state SET kb_revision = kb_revision + 1, updated_at = ? WHERE id = 1;",
                    (now,),
                )
            row = self.conn.execute("SELECT kb_revision FROM kb_state WHERE id = 1;").fetchone()
            self.conn.execute("COMMIT;")
            return affected, int(row["kb_revision"])
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise
