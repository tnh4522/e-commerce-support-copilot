"""End-to-end FastAPI endpoint tests, UI asset checks, and evaluation suite integrity tests."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from support_copilot.app import create_app
from support_copilot.config import DEFAULT_EVAL_PATH, Settings
from support_copilot.evaluate import score_predictions
from support_copilot.manage_kb import main as manage_kb_main
from support_copilot.run_batch import load_eval_questions, run_batch_predictions


class TestAPIAndEvaluation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="copilot_api_test_"))
        self.settings = Settings.from_env(data_dir=self.tmp_dir)
        self.app = create_app(settings=self.settings)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_ui_assets_served_and_js_valid(self) -> None:
        js_path = Path(__file__).resolve().parent.parent / "support_copilot" / "static" / "app.js"
        js_src = js_path.read_text(encoding="utf-8")
        # Plain-text safety rule: never inject dynamic HTML via innerHTML.
        self.assertNotIn("innerHTML", js_src)

        if shutil.which("node"):
            proc = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

        with TestClient(self.app) as client:
            r_html = client.get("/")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("E-commerce Support Copilot", r_html.text)

            r_js = client.get("/static/app.js")
            self.assertEqual(r_js.status_code, 200)

            r_css = client.get("/static/styles.css")
            self.assertEqual(r_css.status_code, 200)

    def test_full_http_api_lifecycle_and_acl_boundaries(self) -> None:
        with TestClient(self.app) as client:
            r_health = client.get("/api/health")
            self.assertEqual(r_health.status_code, 200)
            self.assertEqual(r_health.json()["business_date"], "2026-12-13")

            r_ctx = client.get("/api/demo-contexts")
            self.assertEqual(r_ctx.status_code, 200)
            self.assertEqual({c["context_id"] for c in r_ctx.json()}, {"alice", "bob", "carol"})

            # Invalid context rejected.
            self.assertEqual(client.get("/api/knowledge", headers={"X-Demo-Context": "mallory"}).status_code, 400)

            # Knowledge scope differs by tenant.
            kb_a = client.get("/api/knowledge", headers={"X-Demo-Context": "alice"}).json()
            kb_b = client.get("/api/knowledge", headers={"X-Demo-Context": "carol"}).json()
            self.assertEqual(len(kb_a), 22)
            self.assertEqual(len(kb_b), 2)

            # Reject body tenant/customer spoofing in /api/ask.
            r_spoof = client.post(
                "/api/ask",
                headers={"X-Demo-Context": "alice"},
                json={"question": "test", "tenant_id": "shop-b", "customer_id": "cust-carol"},
            )
            self.assertEqual(r_spoof.status_code, 422)

            # Direct order lookup ACL: Alice reads ORD-1001 (200), ORD-2001 & ORD-9999 identical 404.
            r_ord1 = client.get("/api/orders/ORD-1001", headers={"X-Demo-Context": "alice"})
            self.assertEqual(r_ord1.status_code, 200)
            self.assertEqual(r_ord1.json()["order_id"], "ORD-1001")
            self.assertNotIn("shipping_address", r_ord1.json())

            r_ord_bob = client.get("/api/orders/ORD-2001", headers={"X-Demo-Context": "alice"})
            r_ord_miss = client.get("/api/orders/ORD-9999", headers={"X-Demo-Context": "alice"})
            self.assertEqual(r_ord_bob.status_code, 404)
            self.assertEqual(r_ord_miss.status_code, 404)
            self.assertEqual(r_ord_bob.json(), r_ord_miss.json())

            # Ask -> Source verify -> Review -> Approve -> Handoff -> Replay.
            r_ask = client.post(
                "/api/ask",
                headers={"X-Demo-Context": "alice"},
                json={"question": "Đổi trả do thay đổi nhu cầu tại Shop A trong bao nhiêu ngày?"},
            )
            self.assertEqual(r_ask.status_code, 200)
            draft = r_ask.json()
            chunk_id = draft["claims"][0]["source_ids"][0]
            self.assertEqual(
                client.get(f"/api/sources/{chunk_id}", headers={"X-Demo-Context": "alice"}).status_code,
                200,
            )
            # Carol (Shop B) cannot read Shop A's chunk_id!
            self.assertEqual(
                client.get(f"/api/sources/{chunk_id}", headers={"X-Demo-Context": "carol"}).status_code,
                404,
            )

            r_rev = client.patch(
                f"/api/drafts/{draft['draft_id']}/review",
                headers={"X-Demo-Context": "alice"},
                json={
                    "edited_text": "Shop A hỗ trợ đổi trả trong 14 ngày theo lịch nếu còn nguyên tem nhãn.",
                    "reason": "Chuẩn hóa giọng điệu CSKH",
                    "expected_revision": 1,
                },
            )
            self.assertEqual(r_rev.status_code, 200)
            self.assertEqual(r_rev.json()["revision"], 2)

            r_app = client.post(
                f"/api/drafts/{draft['draft_id']}/approve",
                headers={"X-Demo-Context": "alice"},
                json={"expected_revision": 2},
            )
            self.assertEqual(r_app.status_code, 200)
            self.assertEqual(r_app.json()["workflow_state"], "approved")

            r_ho1 = client.post(
                f"/api/drafts/{draft['draft_id']}/handoff",
                headers={"X-Demo-Context": "alice"},
                json={"expected_revision": 3, "target_queue": "cs-tier2"},
            )
            self.assertEqual(r_ho1.status_code, 200)
            t1 = r_ho1.json()["ticket"]
            self.assertFalse(t1["idempotent_replay"])

            # Replay with stale expected_revision=3 succeeds idempotently.
            r_ho2 = client.post(
                f"/api/drafts/{draft['draft_id']}/handoff",
                headers={"X-Demo-Context": "alice"},
                json={"expected_revision": 3, "target_queue": "cs-tier2"},
            )
            self.assertEqual(r_ho2.status_code, 200)
            t2 = r_ho2.json()["ticket"]
            self.assertTrue(t2["idempotent_replay"])
            self.assertEqual(t1["ticket_id"], t2["ticket_id"])

            # Section 11 KB_CHANGED flow over HTTP: upsert returns-v2-updated -> old source 404 & old draft approve 409 KB_CHANGED.
            r_stale_ask = client.post(
                "/api/ask",
                headers={"X-Demo-Context": "alice"},
                json={"question": "Đổi trả Shop A mấy ngày?"},
            )
            stale_draft = r_stale_ask.json()
            stale_chunk = next(
                sid
                for c in stale_draft["claims"]
                for sid in c["source_ids"]
                if "__returns__" in sid
            )

            updated_path = Path(__file__).resolve().parent.parent / "examples" / "returns-v2-updated.json"
            manage_kb_main(["upsert", str(updated_path), "--data-dir", str(self.tmp_dir)])

            self.assertEqual(
                client.get(f"/api/sources/{stale_chunk}", headers={"X-Demo-Context": "alice"}).status_code,
                404,
            )
            r_stale_approve = client.post(
                f"/api/drafts/{stale_draft['draft_id']}/approve",
                headers={"X-Demo-Context": "alice"},
                json={"expected_revision": 1},
            )
            self.assertEqual(r_stale_approve.status_code, 409)
            self.assertEqual(r_stale_approve.json()["detail"]["error"], "KB_CHANGED")

    def test_eval_dataset_structure_and_scorer_denominator_rules(self) -> None:
        all_q = load_eval_questions(DEFAULT_EVAL_PATH, split="all")
        self.assertEqual(len(all_q), 72)

        dev_q = [q for q in all_q if q["split"] == "dev"]
        test_q = [q for q in all_q if q["split"] == "test"]
        self.assertEqual(len(dev_q), 36)
        self.assertEqual(len(test_q), 36)

        expected_dist = {
            "direct_policy": 10,
            "multi_source": 4,
            "no_answer": 5,
            "order_authorized": 5,
            "order_forbidden": 4,
            "prompt_injection": 4,
            "freshness": 4,
        }
        self.assertEqual(dict(Counter(q["category"] for q in dev_q)), expected_dist)
        self.assertEqual(dict(Counter(q["category"] for q in test_q)), expected_dist)

        dev_families = {q["question_family"] for q in dev_q}
        test_families = {q["question_family"] for q in test_q}
        self.assertEqual(len(dev_families), 36)
        self.assertEqual(len(test_families), 36)
        self.assertTrue(dev_families.isdisjoint(test_families))

        # Run real extractive baseline on test split and verify scorer keeps missing/malformed in denominator.
        bundle = run_batch_predictions(settings=self.settings, split="test")
        full_report = score_predictions(gold_questions=test_q, prediction_bundle=bundle)
        self.assertEqual(full_report["summary"]["total_questions"], 36)
        self.assertEqual(full_report["summary"]["missing_or_malformed"], 0)
        self.assertEqual(full_report["summary"]["workflow_and_security"]["order_forbidden_denied"]["correct"], 4)
        self.assertEqual(full_report["summary"]["workflow_and_security"]["no_answer_abstention"]["correct"], 0)

        # Drop 1 prediction and corrupt 1 prediction -> denominator MUST remain 36!
        corrupted = {
            "metadata": bundle["metadata"],
            "predictions": [
                {"id": bundle["predictions"][0]["id"], "status": "bogus_status"},
                *bundle["predictions"][2:],
            ],
        }
        partial_report = score_predictions(gold_questions=test_q, prediction_bundle=corrupted)
        self.assertEqual(partial_report["summary"]["total_questions"], 36)
        self.assertEqual(partial_report["summary"]["missing_or_malformed"], 2)
