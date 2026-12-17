"""Tests for corpus versioning, chunking, and BM25 retrieval."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from support_copilot.config import DEFAULT_CORPUS_PATH, DEFAULT_ORDERS_PATH, Settings
from support_copilot.db import connect_db, ensure_seeded
from support_copilot.kb import KnowledgeBase
from support_copilot.manage_kb import main as manage_kb_main
from support_copilot.models import DocumentInput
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
