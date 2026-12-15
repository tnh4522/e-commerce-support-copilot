"""Tests for Gemini structured generation, post-checks, human review, KB_CHANGED, and idempotent handoff."""

from __future__ import annotations

import concurrent.futures
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from support_copilot.config import DEFAULT_CORPUS_PATH, DEFAULT_ORDERS_PATH, Settings, resolve_principal
from support_copilot.db import connect_db, ensure_seeded
from support_copilot.kb import KnowledgeBase
from support_copilot.manage_kb import main as manage_kb_main
from support_copilot.models import ChunkRecord, DocumentInput, OrderSnapshot, Principal
from support_copilot.providers import DraftProvider, GeminiProvider
from support_copilot.service import ConflictError, DraftNotFoundError, SupportCopilotService, ValidationError


class _MutatingDuringGenerateProvider(DraftProvider):
    """Test double that modifies the KB mid-generation to verify post-generation KB check."""

    def __init__(self, kb) -> None:
        self.kb = kb

    def generate(
        self,
        *,
        question: str,
        principal: Principal,
        chunks: list[ChunkRecord],
        order_snapshot: OrderSnapshot | None,
        business_date: str,
    ):
        from support_copilot.models import Claim, GenerationOutput

        target = chunks[0]
        self.kb.upsert_documents(
            [
                DocumentInput(
                    doc_id=target.doc_id,
                    version=target.version,
                    tenant_id=target.tenant_id,
                    title=target.title,
                    locale=target.locale,
                    status="published",
                    effective_from=target.effective_from,
                    effective_to=target.effective_to,
                    content="Content changed while the model was generating a reply.",
                )
            ]
        )
        return GenerationOutput(
            status="answered",
            claims=[Claim(text="Old claim", source_ids=[target.chunk_id])],
            message="Old claim",
            provider="mock",
            model="mock-v1",
            prompt_version="mock",
        )


class TestGenerationAndWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="copilot_wf_test_"))
        self.settings = Settings(data_dir=self.tmp_dir)
        self.conn = connect_db(self.settings.db_path)
        ensure_seeded(self.conn, DEFAULT_CORPUS_PATH, DEFAULT_ORDERS_PATH)
        self.svc = SupportCopilotService(conn=self.conn, settings=self.settings)

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_gemini_provider_structured_output_and_usage(self) -> None:
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["api_key"] = request.headers.get("x-goog-api-key")
            body = json.loads(request.content.decode("utf-8"))
            captured["body"] = body

            user_txt = body["contents"][0]["parts"][0]["text"]
            # Pull first chunk_id from ALLOWED_SOURCE_IDS
            line = next(l for l in user_txt.splitlines() if l.startswith("ALLOWED_SOURCE_IDS:"))
            allowed = json.loads(line.split("ALLOWED_SOURCE_IDS:", 1)[1].strip())
            ans = {
                "status": "answered",
                "claims": [
                    {
                        "text": "You can submit a return request within 14 calendar days.",
                        "source_ids": [allowed[0]],
                    }
                ],
            }
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": json.dumps(ans, ensure_ascii=False)}]}}],
                    "usageMetadata": {
                        "promptTokenCount": 320,
                        "candidatesTokenCount": 42,
                        "totalTokenCount": 362,
                    },
                },
            )

        gem = GeminiProvider(
            api_key="fake-key",
            model="gemini-4-hydrogen",
            http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        )
        svc = SupportCopilotService(conn=self.conn, settings=self.settings, provider=gem)
        alice = resolve_principal("alice")
        draft = svc.ask(principal=alice, question="How many days does Shop A allow for returns?")

        self.assertIn("/models/gemini-4-hydrogen:generateContent", captured["url"])
        self.assertEqual(captured["api_key"], "fake-key")
        self.assertEqual(
            captured["body"]["generationConfig"]["responseMimeType"],
            "application/json",
        )
        self.assertEqual(draft.status, "answered")
        self.assertEqual(draft.usage["totalTokenCount"], 362)
        self.assertEqual(len(draft.claims), 1)
        claim = draft.claims[0]
        excerpt = claim.excerpts[claim.source_ids[0]]
        self.assertIn("from the delivery date", excerpt)
        self.assertIn("tags and labels", excerpt)
        self.assertNotEqual(claim.text, excerpt)

    def test_gemini_rejects_fabricated_source_id_and_handles_http_errors(self) -> None:
        def bad_cite_handler(_: httpx.Request) -> httpx.Response:
            ans = {
                "status": "answered",
                "claims": [{"text": "Fabricated source", "source_ids": ["fabricated__chunk_id"]}],
            }
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": json.dumps(ans)}]}}]},
            )

        gem_bad = GeminiProvider(
            api_key="fake-key",
            model="gemini-4-hydrogen",
            http_client=httpx.Client(transport=httpx.MockTransport(bad_cite_handler)),
        )
        svc_bad = SupportCopilotService(conn=self.conn, settings=self.settings, provider=gem_bad)
        draft = svc_bad.ask(principal=resolve_principal("alice"), question="How many days for returns?")
        self.assertEqual(draft.status, "provider_error")
        self.assertEqual(draft.claims, [])

        gem_err = GeminiProvider(
            api_key="fake-key",
            model="gemini-4-hydrogen",
            http_client=httpx.Client(
                transport=httpx.MockTransport(lambda req: httpx.Response(500, text="server error"))
            ),
        )
        svc_err = SupportCopilotService(conn=self.conn, settings=self.settings, provider=gem_err)
        draft_err = svc_err.ask(principal=resolve_principal("alice"), question="How many days for returns?")
        self.assertEqual(draft_err.status, "provider_error")

    def test_post_check_aborts_if_kb_mutates_during_generation(self) -> None:
        svc = SupportCopilotService(
            conn=self.conn,
            settings=self.settings,
            provider=_MutatingDuringGenerateProvider(self.svc.kb),
        )
        draft = svc.ask(principal=resolve_principal("alice"), question="How many days for returns?")
        self.assertEqual(draft.status, "provider_error")
        self.assertEqual(draft.claims, [])

    def test_kb_change_just_before_save_invalidates_generated_draft(self) -> None:
        # A second connection commits after generation, immediately before SQLite
        # acquires the write lock. A check only before BEGIN misses this change.
        writer = connect_db(self.settings.db_path)
        initial = self.svc.kb.get_revision()
        changes = []

        def update_before_lock(sql: str) -> None:
            if sql.startswith("BEGIN IMMEDIATE") and not changes:
                changes.append(KnowledgeBase(writer).delete_document("returns", "shop-a"))

        alice = resolve_principal("alice")
        self.conn.set_trace_callback(update_before_lock)
        try:
            draft = self.svc.ask(principal=alice, question="How many days for returns?")
        finally:
            self.conn.set_trace_callback(None)
            writer.close()

        self.assertEqual(changes, [(3, initial + 1)])
        self.assertEqual(draft.kb_revision, initial)
        self.assertEqual(draft.status, "provider_error")
        self.assertEqual(draft.claims, [])
        self.assertEqual(draft.sources, [])
        self.assertEqual(draft.original_answer["claims"], [])
        self.assertIn("KB_CHANGED", draft.original_answer["error_detail"])
        self.assertEqual(draft.audit_trail[0].after_text, draft.original_text)
        with self.assertRaises(ConflictError):
            self.svc.approve_draft(principal=alice, draft_id=draft.draft_id, expected_revision=1)

    def test_failed_handoff_audit_rolls_back_ticket_and_draft_before_retry(self) -> None:
        alice = resolve_principal("alice")
        draft = self.svc.ask(principal=alice, question="Status of ORD-1001?")
        approved = self.svc.approve_draft(
            principal=alice, draft_id=draft.draft_id, expected_revision=draft.revision
        )
        with patch.object(self.svc, "_insert_audit", side_effect=RuntimeError("audit failed")):
            with self.assertRaisesRegex(RuntimeError, "audit failed"):
                self.svc.handoff_draft(
                    principal=alice, draft_id=draft.draft_id, expected_revision=approved.revision
                )
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.svc.get_draft(alice, draft.draft_id), approved)
        retry = self.svc.handoff_draft(
            principal=alice, draft_id=draft.draft_id, expected_revision=approved.revision
        )
        self.assertFalse(retry.ticket.idempotent_replay)
        self.assertEqual(retry.revision, approved.revision + 1)
        self.assertEqual([e.event_type for e in retry.audit_trail].count("draft_handed_off"), 1)

    def test_review_approve_handoff_idempotency_and_kb_changed(self) -> None:
        alice = resolve_principal("alice")
        bob = resolve_principal("bob")

        draft = self.svc.ask(
            principal=alice,
            question="How many days does Shop A allow for change-of-mind returns?",
        )
        self.assertEqual(draft.workflow_state, "draft")
        self.assertEqual(draft.revision, 1)
        self.assertIn("14 calendar days", draft.original_text)

        # Bob cannot view or modify Alice's draft.
        with self.assertRaises(DraftNotFoundError):
            self.svc.get_draft(bob, draft.draft_id)
        with self.assertRaises(DraftNotFoundError):
            self.svc.review_draft(
                principal=bob,
                draft_id=draft.draft_id,
                edited_text="hack",
                reason="hack",
                expected_revision=1,
            )

        # Cannot handoff before approve.
        with self.assertRaises(ConflictError) as ctx_unapproved:
            self.svc.handoff_draft(
                principal=alice,
                draft_id=draft.draft_id,
                expected_revision=1,
            )
        self.assertEqual(ctx_unapproved.exception.code, "MUST_APPROVE_FIRST")

        # Review requires non-empty reason and preserves original_text/original_answer.
        with self.assertRaises(ValidationError):
            self.svc.review_draft(
                principal=alice,
                draft_id=draft.draft_id,
                edited_text="Edited",
                reason="   ",
                expected_revision=1,
            )

        reviewed = self.svc.review_draft(
            principal=alice,
            draft_id=draft.draft_id,
            edited_text="Shop A supports change-of-mind returns within 14 calendar days (agent verified delivery date).",
            reason="Add note to verify actual delivery date",
            expected_revision=1,
        )
        self.assertEqual(reviewed.revision, 2)
        self.assertTrue(reviewed.edited)
        self.assertIn("14 calendar days", reviewed.original_text)
        self.assertEqual(reviewed.original_answer["claims"][0]["text"], draft.claims[0].text)

        # Wrong expected_revision fails.
        with self.assertRaises(ConflictError) as ctx_rev:
            self.svc.approve_draft(principal=alice, draft_id=draft.draft_id, expected_revision=1)
        self.assertEqual(ctx_rev.exception.code, "REVISION_CONFLICT")

        # Section 11 scenario: create a second draft BEFORE KB update, then upsert returns-v2-updated.json -> KB_CHANGED blocks approve!
        stale_draft = self.svc.ask(principal=alice, question="Shop A return window days?")
        updated_path = Path(__file__).resolve().parent.parent / "examples" / "returns-v2-updated.json"
        manage_kb_main(["upsert", str(updated_path), "--data-dir", str(self.tmp_dir)])

        with self.assertRaises(ConflictError) as ctx_kb:
            self.svc.approve_draft(principal=alice, draft_id=stale_draft.draft_id, expected_revision=1)
        self.assertEqual(ctx_kb.exception.code, "KB_CHANGED")
        with self.assertRaises(ConflictError) as ctx_kb_old:
            self.svc.approve_draft(principal=alice, draft_id=reviewed.draft_id, expected_revision=2)
        self.assertEqual(ctx_kb_old.exception.code, "KB_CHANGED")

        # Fresh draft after KB update sees 16 calendar days and passes review -> approve -> handoff + replay!
        fresh = self.svc.ask(principal=alice, question="Shop A return window days?")
        self.assertIn("16 calendar days", fresh.original_text)
        approved = self.svc.approve_draft(principal=alice, draft_id=fresh.draft_id, expected_revision=1)
        self.assertEqual(approved.workflow_state, "approved")
        self.assertEqual(approved.revision, 2)

        # Cannot review after approval.
        with self.assertRaises(ConflictError) as ctx_imm:
            self.svc.review_draft(
                principal=alice,
                draft_id=fresh.draft_id,
                edited_text="Edit after approval",
                reason="test",
                expected_revision=2,
            )
        self.assertEqual(ctx_imm.exception.code, "IMMUTABLE_AFTER_APPROVAL")

        # Concurrent handoff requests must create only ONE ticket.
        def do_handoff(_: int):
            conn_worker = connect_db(self.settings.db_path)
            try:
                svc_worker = SupportCopilotService(conn=conn_worker, settings=self.settings)
                return svc_worker.handoff_draft(
                    principal=alice,
                    draft_id=fresh.draft_id,
                    expected_revision=2,
                    target_queue="returns-desk",
                    note="Escalate for ticket check",
                )
            finally:
                conn_worker.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(do_handoff, range(4)))

        ticket_ids = {r.ticket.ticket_id for r in results if r.ticket}
        self.assertEqual(len(ticket_ids), 1)
        replay_flags = [r.ticket.idempotent_replay for r in results if r.ticket]
        self.assertEqual(replay_flags.count(False), 1)
        self.assertEqual(replay_flags.count(True), 3)

        # Replay with stale pre-handoff expected_revision=2 still returns the same ticket!
        replayed = self.svc.handoff_draft(
            principal=alice,
            draft_id=fresh.draft_id,
            expected_revision=2,
            target_queue="returns-desk",
        )
        assert replayed.ticket is not None
        self.assertEqual(replayed.ticket.ticket_id, next(iter(ticket_ids)))
        self.assertTrue(replayed.ticket.idempotent_replay)
        self.assertEqual(
            [e.event_type for e in replayed.audit_trail],
            ["draft_created", "draft_approved", "draft_handed_off"],
        )
