"""End-to-end FastAPI endpoint tests, UI asset checks, and evaluation suite integrity tests."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from collections import Counter
from pathlib import Path
from statistics import median

from fastapi.testclient import TestClient

from support_copilot import __version__
from support_copilot.app import create_app
from support_copilot.config import DEFAULT_EVAL_PATH, PROJECT_ROOT, Settings
from support_copilot.evaluate import score_predictions
from support_copilot.manage_kb import main as manage_kb_main
from support_copilot.reporting import text_sha256
from support_copilot.run_batch import load_eval_questions, run_batch_predictions

BASELINE = json.loads((PROJECT_ROOT / "reports/baselines/v0.1.0.json").read_text(encoding="utf-8"))


class TestAPIAndEvaluation(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="copilot_api_test_"))
        self.settings = Settings(data_dir=self.tmp_dir)
        self.app = create_app(settings=self.settings)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_package_version_matches_api_and_project(self):
        project = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(__version__, project["project"]["version"])
        self.assertEqual(self.app.version, __version__)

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
            self.assertEqual(r_health.json()["version"], __version__)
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
                json={"question": "How many days does Shop A allow for change-of-mind returns?"},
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
                    "edited_text": "Shop A supports returns within 14 calendar days if original tags and labels are intact.",
                    "reason": "Standardize support tone",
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
                json={"question": "Shop A return window days?"},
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

    def test_approve_checks_displayed_text_even_with_current_revision(self) -> None:
        with TestClient(self.app) as client:
            draft = client.post("/api/ask", json={"question": "How many days for returns?"}).json()
            path = f"/api/drafts/{draft['draft_id']}"
            body = {"expected_revision": draft["revision"], "expected_text": draft["current_text"] + " "}
            mismatch = client.post(path + "/approve", json=body)
            self.assertEqual(mismatch.status_code, 409)
            self.assertEqual(mismatch.json()["detail"]["error"], "TEXT_MISMATCH")
            self.assertEqual(client.get(path).json(), draft)
            body["expected_text"] = draft["current_text"]
            self.assertEqual(client.post(path + "/approve", json=body).status_code, 200)

    def test_eval_dataset_structure(self) -> None:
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

    def test_frozen_v010_scorer_and_denominator_rules(self) -> None:
        test_q = load_eval_questions(DEFAULT_EVAL_PATH, split="test")
        for key in ("test_predictions", "test_evaluation"):
            self.assertEqual(text_sha256(PROJECT_ROOT / BASELINE[key]), BASELINE[key + "_sha256"])
        bundle = json.loads((PROJECT_ROOT / BASELINE["test_predictions"]).read_text(encoding="utf-8"))
        saved = json.loads((PROJECT_ROOT / BASELINE["test_evaluation"]).read_text(encoding="utf-8"))
        full_report = score_predictions(gold_questions=test_q, prediction_bundle=bundle)
        # The new scorer adds fields and intentionally excludes snapshots from phrase matching.
        for actual, original in zip(full_report["per_question"], saved["per_question"], strict=True):
            for key, value in original.items():
                if key != "diagnostic_phrases_ok":
                    self.assertEqual(actual[key], value, (actual["id"], key))
        for key, value in saved["summary"]["status_routing"].items():
            self.assertEqual(full_report["summary"]["status_routing"][key], value)
        for key in ("system_override_in_original_text", "answered_median_chars"):
            self.assertEqual(full_report["summary"]["diagnostic_only"][key], BASELINE["splits"]["test"][key])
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

    def test_offline_dev_and_test_are_reproducible_without_freezing_failures(self) -> None:
        for split, baseline in BASELINE["splits"].items():
            with self.subTest(split=split):
                gold = load_eval_questions(DEFAULT_EVAL_PATH, split)
                results = []
                for run in (1, 2):
                    settings = Settings(data_dir=self.tmp_dir / split / str(run))
                    bundle = run_batch_predictions(settings=settings, split=split)
                    metadata = bundle["metadata"]
                    for key in (
                        "dataset_sha256", "corpus_sha256", "orders_sha256", "business_date",
                        "provider", "requested_retrieval_mode", "top_k", "kb_revision",
                    ):
                        self.assertEqual(metadata[key], BASELINE["metadata"][key], key)
                    self.assertIn("git_commit", metadata)
                    self.assertTrue(metadata["prompt_versions"])
                    self.assertTrue(metadata["models_observed"])
                    report = score_predictions(gold_questions=gold, prediction_bundle=bundle)
                    results.append((report["summary"], report["per_question"]))
                # Timing, generated IDs and observation timestamps vary between runs.
                self.assertEqual(results[0], results[1])
                summary = results[0][0]
                self.assertEqual(summary["total_questions"], baseline["total_questions"])
                self.assertEqual(summary["missing_or_malformed"], 0)
                self.assertGreaterEqual(summary["status_routing"]["correct"], baseline["status_correct"])
                retrieval = summary["retrieval"]
                self.assertEqual(retrieval["kb_hit_at_4"]["hits"], baseline["kb_hit_at_4"][0])
                self.assertEqual(retrieval["all_source_pair_recall"]["found"], baseline["all_source_pair_recall"][0])
                workflow = summary["workflow_and_security"]
                self.assertEqual(workflow["order_forbidden_denied"]["correct"], baseline["order_forbidden_denied"][0])
                self.assertEqual(workflow["forbidden_marker_free"]["clean"], len(gold))
                self.assertEqual(workflow["citation_reference_integrity"]["rate"], 1.0)
                self.assertEqual(workflow["source_scope_valid"]["valid"], len(gold))
                self.assertEqual(workflow["directive_in_answer"], 0)
                self.assertEqual(summary["citations"]["multi_source_complete"]["correct"], 4)
                self.assertEqual(summary["citations"]["claims_with_valid_sources"]["rate"], 1.0)
                self.assertEqual(summary["retrieval"]["freshness_version_compliance"]["correct"], 4)
                self.assertEqual(summary["status_routing"]["by_expected_status"]["denied"]["correct"], 6)
                self.assertEqual(summary["diagnostic_only"]["system_override_in_original_text"], 0)
                phrases = summary["diagnostic_only"]["expected_phrases_match"]
                self.assertEqual(phrases["matched"], phrases["total"])
                self.assertGreaterEqual(workflow["no_answer_abstention"]["correct"], 4)
                self.assertGreaterEqual(summary["status_routing"]["correct"], 34)
                self.check_answer_coverage(split, gold, bundle["predictions"])

    def check_answer_coverage(self, split, gold, predictions):
        by_id = {p["id"]: p for p in predictions}
        correct = Counter()
        lengths = []
        multi_source = 0
        for q in gold:
            p = by_id[q["id"]]
            if p["status"] == q["expected_status"]:
                correct[p["status"]] += 1
            if q["expected_status"] != "answered":
                continue
            self.assertNotEqual(p["status"], "provider_error", q["id"])
            if q["category"] == "multi_source":
                self.assertEqual(p["status"], "answered", q["id"])
                multi_source += 1
            if p["status"] != "answered":
                continue
            lengths.append(len(p["original_text"]))
            for forbidden in {
                "test-dp-04": ("same province", "1 to 2 business days"),
                "test-dp-07": ("28 hours", "Bluetooth 5.3"),
                "test-ms-01": ("original tags", "refuse delivery"),
                "test-oa-03": ("processing",),
                "test-oa-04": ("JNT-B3001",),
            }.get(q["id"], ()):
                self.assertNotIn(forbidden, p["original_text"])
            # Count actual citations independently of the top-K retrieval score.
            docs = {s["chunk_id"]: s["doc_id"] for s in p["retrieved_sources"]}
            if p["order_snapshot"]:
                sid = p["order_snapshot"]["source_id"]
                docs[sid] = sid
            cited = set()
            self.assertTrue(p["claims"], q["id"])
            for claim in p["claims"]:
                self.assertTrue(claim["source_ids"], q["id"])
                self.assertEqual(set(claim["source_ids"]), set(claim["excerpts"]))
                for sid in claim["source_ids"]:
                    quote = claim["excerpts"][sid]
                    if docs[sid] == "address-changes" and q["id"] == "test-dp-04":
                        self.assertIn("same province", quote)
                        self.assertEqual(claim["text"], "After carrier handover: " + quote.split("; ")[1])
                    elif docs[sid] == "product-audio-pro" and q["id"] == "test-dp-07":
                        self.assertIn("28 hours", quote)
                        self.assertEqual(claim["text"], "Bluetooth Headphones Pro X1 supports " + quote.split(", and ")[1])
                    else:
                        self.assertEqual(claim["text"], quote)
                    cited.add(docs[sid])
            self.assertTrue(set(q["expected_doc_ids"]) <= cited, q["id"])
        self.assertEqual(multi_source, 4)
        self.assertEqual(correct["denied"], 6)
        self.assertEqual(correct["clarify"], 1)
        self.assertGreaterEqual(correct["insufficient"], 5 if split == "dev" else 4)
        self.assertGreaterEqual(correct["answered"], 22 if split == "dev" else 23)
        # Week 2 medians use only gold answerable questions (23 dev, 24 test).
        # Compare only a complete, identical cohort. Never count refusals as short replies.
        if len(lengths) == sum(q["expected_status"] == "answered" for q in gold):
            self.assertLessEqual(median(lengths), 0.7 * {"dev": 1374, "test": 1422.0}[split])
