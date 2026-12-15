"""Tests for corpus versioning, chunking, BM25, embeddings cache, and hybrid RRF retrieval."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import httpx

from support_copilot.config import DEFAULT_CORPUS_PATH, DEFAULT_ORDERS_PATH, Settings
from support_copilot.db import connect_db, ensure_seeded
from support_copilot.embeddings import (
    EmbeddingCache,
    EmbeddingError,
    GeminiEmbeddingClient,
    build_tenant_embeddings,
    cosine_similarity,
    format_embed_payload,
    validate_vector,
)
from support_copilot.kb import KnowledgeBase
from support_copilot.manage_kb import main as manage_kb_main
from support_copilot.models import DocumentInput
from support_copilot.retrieval import RetrievalOutcome, Retriever
from support_copilot.text_utils import chunk_document, compute_content_hash, normalize_text


class TestKBAndRetrieval(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="copilot_kb_test_"))
        self.settings = Settings(data_dir=self.tmp_dir)
        self.conn = connect_db(self.settings.db_path)
        ensure_seeded(self.conn, DEFAULT_CORPUS_PATH, DEFAULT_ORDERS_PATH)
        self.kb = KnowledgeBase(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_seed_corpus_counts_and_active_filters(self) -> None:
        raw_corpus = json.loads(DEFAULT_CORPUS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(len(raw_corpus), 28)

        shop_a_docs = self.kb.list_active_documents("shop-a", "2026-12-13")
        self.assertEqual(len(shop_a_docs), 22)

        by_id = {d.doc_id: d for d in shop_a_docs}
        self.assertEqual(by_id["returns"].version, 2)
        self.assertEqual(by_id["shipping"].version, 2)
        self.assertNotIn("holiday-promo-draft", by_id)

        shop_b_docs = self.kb.list_active_documents("shop-b", "2026-12-13")
        self.assertEqual({d.doc_id for d in shop_b_docs}, {"returns", "shipping"})

    def test_temporal_filters_and_source_acl(self) -> None:
        # On 2026-11-15, Shop A returns v1 (7 days) should be active instead of v2.
        docs_nov = {d.doc_id: d for d in self.kb.list_active_documents("shop-a", "2026-11-15")}
        self.assertEqual(docs_nov["returns"].version, 1)

        # On 2027-01-05, Shop A returns v3 (21 days) should be active.
        docs_2027 = {d.doc_id: d for d in self.kb.list_active_documents("shop-a", "2027-01-05")}
        self.assertEqual(docs_2027["returns"].version, 3)

        # Chunk endpoint filter denies v1, v3, draft, and shop-b chunks when acting as shop-a on 2026-12-13.
        v1_chunk = self.conn.execute(
            "SELECT chunk_id FROM chunks WHERE tenant_id='shop-a' AND doc_id='returns' AND version=1;"
        ).fetchone()
        v2_chunk = self.conn.execute(
            "SELECT chunk_id FROM chunks WHERE tenant_id='shop-a' AND doc_id='returns' AND version=2;"
        ).fetchone()
        shop_b_chunk = self.conn.execute(
            "SELECT chunk_id FROM chunks WHERE tenant_id='shop-b' AND doc_id='returns';"
        ).fetchone()
        draft_chunk = self.conn.execute(
            "SELECT chunk_id FROM chunks WHERE tenant_id='shop-a' AND doc_id='holiday-promo-draft';"
        ).fetchone()

        self.assertIsNone(self.kb.get_active_chunk(v1_chunk["chunk_id"], "shop-a", "2026-12-13"))
        self.assertIsNotNone(self.kb.get_active_chunk(v2_chunk["chunk_id"], "shop-a", "2026-12-13"))
        self.assertIsNone(self.kb.get_active_chunk(shop_b_chunk["chunk_id"], "shop-a", "2026-12-13"))
        self.assertIsNone(self.kb.get_active_chunk(draft_chunk["chunk_id"], "shop-a", "2026-12-13"))

    def test_chunking_and_text_normalization(self) -> None:
        long_text = " ".join(["returns_policy"] * 300)
        pieces = chunk_document(f"# Heading\n\nShort paragraph.\n\n{long_text}", max_chars=400)
        self.assertGreater(len(pieces), 2)
        for piece in pieces[1:]:
            self.assertLessEqual(len(piece), 400)

        self.assertEqual(normalize_text("Returns & Conditions Naïve"), "returns & conditions naive")

        # Normalized query matches KB cleanly.
        hits = self.kb.search("how many days for returns", "shop-a", "2026-12-13", top_k=4)
        self.assertTrue(any(h.doc_id == "returns" and h.version == 2 for h in hits))

    def test_upsert_same_version_changes_hash_and_delete_revokes_all_versions(self) -> None:
        old_chunk = self.kb.get_active_chunk(
            self.conn.execute(
                "SELECT chunk_id FROM chunks WHERE tenant_id='shop-a' AND doc_id='returns' AND version=2;"
            ).fetchone()["chunk_id"],
            "shop-a",
            "2026-12-13",
        )
        assert old_chunk is not None
        old_rev = self.kb.get_revision()

        updated_path = Path(__file__).resolve().parent.parent / "examples" / "returns-v2-updated.json"
        exit_code = manage_kb_main(["upsert", str(updated_path), "--data-dir", str(self.tmp_dir)])
        self.assertEqual(exit_code, 0)
        self.assertEqual(self.kb.get_revision(), old_rev + 1)

        # Old chunk ID must no longer resolve!
        self.assertIsNone(self.kb.get_active_chunk(old_chunk.chunk_id, "shop-a", "2026-12-13"))

        hits = self.kb.search("return window timeframes", "shop-a", "2026-12-13", top_k=4)
        returns_v2 = next(h for h in hits if h.doc_id == "returns")
        self.assertEqual(returns_v2.version, 2)
        self.assertIn("16 calendar days", returns_v2.text)
        self.assertNotEqual(returns_v2.content_hash, old_chunk.content_hash)

        # Delete returns revokes v1, v2, v3 from active retrieval while retaining archive in documents.
        exit_del = manage_kb_main(["delete", "returns", "--tenant", "shop-a", "--data-dir", str(self.tmp_dir)])
        self.assertEqual(exit_del, 0)
        self.assertIsNone(self.kb.get_active_chunk(returns_v2.chunk_id, "shop-a", "2026-12-13"))
        active_ids = {d.doc_id for d in self.kb.list_active_documents("shop-a", "2026-12-13")}
        self.assertNotIn("returns", active_ids)

        archive_count = self.conn.execute(
            "SELECT COUNT(*) AS c FROM documents WHERE tenant_id='shop-a' AND doc_id='returns' AND status='deleted';"
        ).fetchone()["c"]
        self.assertEqual(archive_count, 3)

        # Shop B returns must remain untouched.
        shop_b_ids = {d.doc_id for d in self.kb.list_active_documents("shop-b", "2026-12-13")}
        self.assertIn("returns", shop_b_ids)

    def test_embedding_profiles_validation_and_cache_key(self) -> None:
        p_query = format_embed_payload(model="gemini-embedding-2", profile="prefix", text="abc", is_query=True)
        self.assertEqual(p_query["content"]["parts"][0]["text"], "task: search result | query: abc")
        p_doc = format_embed_payload(model="gemini-embedding-2", profile="prefix", text="xyz", is_query=False, title="T")
        self.assertEqual(p_doc["content"]["parts"][0]["text"], "title: T | text: xyz")

        t_query = format_embed_payload(model="gemini-embedding-001", profile="task_type", text="abc", is_query=True)
        self.assertEqual(t_query["embedContentConfig"]["taskType"], "RETRIEVAL_QUERY")
        t_doc = format_embed_payload(model="gemini-embedding-001", profile="task_type", text="xyz", is_query=False, title="T")
        self.assertEqual(t_doc["embedContentConfig"]["taskType"], "RETRIEVAL_DOCUMENT")
        self.assertEqual(t_doc["embedContentConfig"]["title"], "T")

        for bad in ([], [0.0, 0.0], [1.0, float("nan")], [1.0, float("inf")], ["a"], [True]):
            with self.assertRaises(EmbeddingError):
                validate_vector(bad)

        with self.assertRaises(EmbeddingError):
            cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])

        # Cache key miss when text, title, model, or profile changes.
        cache = EmbeddingCache(self.conn)
        chunk = self.kb.list_active_chunks("shop-a", "2026-12-13")[0]
        cache.put_vector(model="m1", profile="prefix", chunk=chunk, vector=[1.0, 0.0])
        self.assertIsNotNone(cache.get_vector(model="m1", profile="prefix", chunk=chunk))
        self.assertIsNone(cache.get_vector(model="m2", profile="prefix", chunk=chunk))
        self.assertIsNone(cache.get_vector(model="m1", profile="task_type", chunk=chunk))
        self.assertIsNone(
            cache.get_vector(model="m1", profile="prefix", chunk=chunk.model_copy(update={"title": "Changed"}))
        )
        self.assertIsNone(
            cache.get_vector(model="m1", profile="prefix", chunk=chunk.model_copy(update={"text": "Changed"}))
        )

    def test_hybrid_rrf_auth_and_explicit_fallback(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            txt = body["content"]["parts"][0]["text"]
            if "return" in txt.lower() or "14 calendar days" in txt.lower():
                vec = [0.95, 0.05, 0.0]
            elif "shipping" in txt.lower() or "25,000" in txt.lower():
                vec = [0.05, 0.95, 0.0]
            else:
                vec = [0.1, 0.1, 0.9]
            return httpx.Response(200, json={"embedding": {"values": vec}})

        mock_http = httpx.Client(transport=httpx.MockTransport(handler))
        emb_client = GeminiEmbeddingClient(
            api_key="test-key",
            model="gemini-embedding-2",
            profile="prefix",
            http_client=mock_http,
        )
        retriever = Retriever(self.conn, self.kb, embedding_client=emb_client)

        # Before building index -> MUST fall back explicitly to lexical_fallback.
        res_before: RetrievalOutcome = retriever.retrieve(
            query="returns policy",
            tenant_id="shop-a",
            business_date="2026-12-13",
            mode="hybrid",
            top_k=4,
        )
        self.assertEqual(res_before.retrieval_mode, "lexical_fallback")
        self.assertIsNotNone(res_before.fallback_reason)

        # Build embeddings for shop-a and shop-b.
        build_tenant_embeddings(self.conn, self.kb, emb_client, tenant_id="shop-a", business_date="2026-12-13")
        build_tenant_embeddings(self.conn, self.kb, emb_client, tenant_id="shop-b", business_date="2026-12-13")

        res_hybrid = retriever.retrieve(
            query="returns",
            tenant_id="shop-a",
            business_date="2026-12-13",
            mode="hybrid",
            top_k=4,
        )
        self.assertEqual(res_hybrid.retrieval_mode, "hybrid")
        self.assertEqual(len(res_hybrid.chunks), 4)
        self.assertTrue(all(c.tenant_id == "shop-a" for c in res_hybrid.chunks))

        # Deleting a doc must exclude it from hybrid results even though its vector remains in embedding_cache!
        self.kb.delete_document("returns", "shop-a")
        res_after_del = retriever.retrieve(
            query="returns",
            tenant_id="shop-a",
            business_date="2026-12-13",
            mode="hybrid",
            top_k=4,
        )
        self.assertEqual(res_after_del.retrieval_mode, "hybrid")
        self.assertFalse(any(c.doc_id == "returns" for c in res_after_del.chunks))
        cached_still_exists = self.conn.execute(
            "SELECT COUNT(*) AS c FROM embedding_cache WHERE chunk_id LIKE 'shop-a__returns%';"
        ).fetchone()["c"]
        self.assertGreater(cached_still_exists, 0)

        # If embedding endpoint fails at query time, fall back cleanly to lexical_fallback.
        failing_client = GeminiEmbeddingClient(
            api_key="test-key",
            model="gemini-embedding-2",
            profile="prefix",
            http_client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable"))
            ),
        )
        failing_retriever = Retriever(self.conn, self.kb, embedding_client=failing_client)
        res_err = failing_retriever.retrieve(
            query="shipping",
            tenant_id="shop-a",
            business_date="2026-12-13",
            mode="hybrid",
            top_k=4,
        )
        self.assertEqual(res_err.retrieval_mode, "lexical_fallback")
        self.assertIn("503", res_err.fallback_reason or "")
