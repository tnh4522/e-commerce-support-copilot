"""SQLite database connection, schema management, and initial seeding."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .models import DocumentInput
from .text_utils import chunk_document, compute_content_hash, make_chunk_id

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS kb_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    kb_revision INTEGER NOT NULL DEFAULT 1,
    seeded INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    tenant_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    locale TEXT NOT NULL,
    status TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (tenant_id, doc_id, version)
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    locale TEXT NOT NULL,
    status TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    chunk_index INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    text TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_chunks_lookup
    ON chunks (tenant_id, doc_id, version, status);

CREATE TABLE IF NOT EXISTS embedding_cache (
    cache_key TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    profile TEXT NOT NULL,
    tenant_id TEXT NOT NULL,
    chunk_id TEXT NOT NULL,
    title TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    status TEXT NOT NULL,
    items_json TEXT NOT NULL,
    total INTEGER NOT NULL,
    currency TEXT NOT NULL,
    tracking TEXT,
    eta TEXT,
    updated_at TEXT NOT NULL,
    shipping_address TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    payment_last4 TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_scope
    ON orders (order_id, tenant_id, customer_id);

CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    question TEXT NOT NULL,
    requested_order_id TEXT,
    status TEXT NOT NULL,
    workflow_state TEXT NOT NULL,
    revision INTEGER NOT NULL,
    kb_revision INTEGER NOT NULL,
    requested_retrieval_mode TEXT NOT NULL,
    retrieval_mode TEXT NOT NULL,
    retrieval_fallback_reason TEXT,
    original_answer_json TEXT NOT NULL,
    original_text TEXT NOT NULL,
    current_text TEXT NOT NULL,
    edited INTEGER NOT NULL DEFAULT 0,
    review_reason TEXT,
    claims_json TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    order_snapshot_json TEXT,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    usage_json TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_drafts_principal
    ON drafts (tenant_id, customer_id, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    kb_revision INTEGER NOT NULL,
    reason TEXT,
    before_text TEXT,
    after_text TEXT,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_draft
    ON audit_events (draft_id, created_at ASC);

CREATE TABLE IF NOT EXISTS handoff_tickets (
    ticket_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL UNIQUE,
    tenant_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    target_queue TEXT NOT NULL,
    note TEXT,
    approved_text TEXT NOT NULL,
    status_snapshot TEXT NOT NULL,
    kb_revision INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def connect_db(db_path: Path) -> sqlite3.Connection:
    """Open a configured SQLite connection with explicit transaction control."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path),
        timeout=5.0,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


@contextmanager
def write_transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """Acquire the write lock before reading state, including on a replay."""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield
        conn.execute("COMMIT;")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise


def init_schema(conn: sqlite3.Connection) -> None:
    """Create tables if they do not exist."""
    # WAL persists on the database file. Only startup needs to set it.
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(SCHEMA_SQL)
    now = utc_now_iso()
    conn.execute(
        "INSERT OR IGNORE INTO kb_state (id, kb_revision, seeded, updated_at) VALUES (1, 1, 0, ?);",
        (now,),
    )


def _insert_document_and_chunks(
    conn: sqlite3.Connection,
    doc: DocumentInput,
    now: str,
) -> None:
    content_hash = compute_content_hash(doc.content)
    conn.execute(
        """
        INSERT INTO documents (
            tenant_id, doc_id, version, title, locale, status,
            effective_from, effective_to, content, content_hash, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(tenant_id, doc_id, version) DO UPDATE SET
            title = excluded.title,
            locale = excluded.locale,
            status = excluded.status,
            effective_from = excluded.effective_from,
            effective_to = excluded.effective_to,
            content = excluded.content,
            content_hash = excluded.content_hash,
            updated_at = excluded.updated_at;
        """,
        (
            doc.tenant_id,
            doc.doc_id,
            doc.version,
            doc.title,
            doc.locale,
            doc.status,
            doc.effective_from,
            doc.effective_to,
            doc.content,
            content_hash,
            now,
        ),
    )
    conn.execute(
        "DELETE FROM chunks WHERE tenant_id = ? AND doc_id = ? AND version = ?;",
        (doc.tenant_id, doc.doc_id, doc.version),
    )
    pieces = chunk_document(doc.content, max_chars=1200)
    for idx, piece in enumerate(pieces):
        chunk_hash = compute_content_hash(piece)
        chunk_id = make_chunk_id(doc.tenant_id, doc.doc_id, doc.version, idx, piece)
        conn.execute(
            """
            INSERT INTO chunks (
                chunk_id, tenant_id, doc_id, version, title, locale, status,
                effective_from, effective_to, chunk_index, content_hash, text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                chunk_id,
                doc.tenant_id,
                doc.doc_id,
                doc.version,
                doc.title,
                doc.locale,
                doc.status,
                doc.effective_from,
                doc.effective_to,
                idx,
                chunk_hash,
                piece,
            ),
        )


def ensure_seeded(
    conn: sqlite3.Connection,
    corpus_path: Path,
    orders_path: Path,
) -> None:
    """Seed documents, chunks, and mock orders once on a fresh database."""
    init_schema(conn)
    row = conn.execute("SELECT seeded FROM kb_state WHERE id = 1;").fetchone()
    if row and int(row["seeded"]) == 1:
        return

    conn.execute("BEGIN IMMEDIATE;")
    try:
        row = conn.execute("SELECT seeded FROM kb_state WHERE id = 1;").fetchone()
        if row and int(row["seeded"]) == 1:
            conn.execute("COMMIT;")
            return

        now = utc_now_iso()
        if corpus_path.exists():
            raw_docs = json.loads(corpus_path.read_text(encoding="utf-8"))
            for item in raw_docs:
                doc = DocumentInput.model_validate(item)
                _insert_document_and_chunks(conn, doc, now)

        if orders_path.exists():
            raw_orders = json.loads(orders_path.read_text(encoding="utf-8"))
            for order in raw_orders:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO orders (
                        order_id, tenant_id, customer_id, status, items_json,
                        total, currency, tracking, eta, updated_at,
                        shipping_address, customer_email, payment_last4
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        order["order_id"],
                        order["tenant_id"],
                        order["customer_id"],
                        order["status"],
                        json.dumps(order["items"], ensure_ascii=False),
                        int(order["total"]),
                        order["currency"],
                        order.get("tracking"),
                        order.get("eta"),
                        order["updated_at"],
                        order["shipping_address"],
                        order["customer_email"],
                        order["payment_last4"],
                    ),
                )

        conn.execute(
            "UPDATE kb_state SET seeded = 1, kb_revision = 1, updated_at = ? WHERE id = 1;",
            (now,),
        )
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise
