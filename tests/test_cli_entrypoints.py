"""End-to-end CLI entrypoint tests (run_batch, evaluate, manage_kb, embeddings)."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from support_copilot.config import DEFAULT_EVAL_PATH, PROJECT_ROOT
from support_copilot.embeddings import main as embeddings_main
from support_copilot.evaluate import main as evaluate_main
from support_copilot.manage_kb import main as manage_kb_main
from support_copilot.run_batch import main as run_batch_main


class TestCLIEntrypoints(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="copilot_cli_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_run_batch_and_evaluate_cli_end_to_end(self) -> None:
        pred_path = self.tmp_dir / "preds.json"
        eval_path = self.tmp_dir / "eval.json"
        csv_path = self.tmp_dir / "human.csv"

        rc_batch = run_batch_main(
            [
                "--provider",
                "extractive",
                "--retrieval",
                "lexical",
                "--split",
                "test",
                "--data-dir",
                str(self.tmp_dir / "db"),
                "--output",
                str(pred_path),
            ]
        )
        self.assertEqual(rc_batch, 0)
        self.assertTrue(pred_path.exists())

        rc_eval = evaluate_main(
            [
                "--predictions",
                str(pred_path),
                "--split",
                "test",
                "--output",
                str(eval_path),
                "--human-template",
                str(csv_path),
            ]
        )
        self.assertEqual(rc_eval, 0)
        report = json.loads(eval_path.read_text(encoding="utf-8"))
        self.assertEqual(report["summary"]["total_questions"], 36)
        self.assertEqual(report["run_metadata"]["dataset_version"], "eval-v2-72q")
        self.assertEqual(report["summary"]["diagnostic_only"]["expected_phrases_match"]["matched"], 24)
        self.assertTrue(csv_path.exists())
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 36)
        self.assertEqual(rows[0]["relevance_0_2"], "")
        self.assertEqual(rows[0]["citation_entailment_0_2"], "")

        bundle = json.loads(pred_path.read_text(encoding="utf-8"))
        bundle["metadata"]["labels_sha256"] = None
        pred_path.write_text(json.dumps(bundle), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            evaluate_main(["--predictions", str(pred_path), "--output", str(self.tmp_dir / "blocked.json")])
        self.assertIn("labels SHA-256", errors.getvalue())

    def test_archived_v1_predictions_keep_original_phrase_checks(self):
        archived = PROJECT_ROOT / "reports/baseline-test.json"
        score = self.tmp_dir / "v1.json"
        self.assertEqual(evaluate_main(["--predictions", str(archived), "--output", str(score)]), 0)
        report = json.loads(score.read_text(encoding="utf-8"))
        self.assertEqual(report["run_metadata"]["dataset_version"], "eval-v1-72q")
        self.assertIsNone(report["run_metadata"]["labels_sha256"])
        self.assertTrue(next(r for r in report["per_question"] if r["id"] == "test-oa-04")["diagnostic_phrases_ok"])

    def test_cli_rejects_frozen_output_paths_before_running(self) -> None:
        # A future failure of the guard must not overwrite the real archive.
        root = self.tmp_dir.resolve()
        self.enterContext(patch("support_copilot.reporting.PROJECT_ROOT", root))
        reports = root / "reports"
        batch_args = ["--provider", "extractive", "--retrieval", "lexical", "--data-dir", str(root / "db")]
        eval_args = ["--predictions", str(root / "unused.json")]
        for main, args in (
            (run_batch_main, [*batch_args, "--output", str(reports / "baseline-test.json")]),
            (evaluate_main, [*eval_args, "--output", str(reports / "baseline-test-evaluation.json")]),
            (evaluate_main, [*eval_args, "--output", str(reports / "baselines/v0.1.0.json")]),
            (evaluate_main, [
                *eval_args, "--output", str(root / "score.json"),
                "--human-template", str(reports / "human-review-template.csv"),
            ]),
        ):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()) as errors:
                with self.assertRaises(SystemExit) as exc:
                    main(args)
                self.assertEqual(exc.exception.code, 2)
                self.assertIn("Frozen baseline", errors.getvalue())

    def test_custom_dataset_provenance_and_mismatch(self) -> None:
        path = self.tmp_dir / "custom.jsonl"
        path.write_text(DEFAULT_EVAL_PATH.read_text(encoding="utf-8").splitlines()[0], encoding="utf-8")
        predictions = self.tmp_dir / "custom.json"
        score = self.tmp_dir / "score.json"
        args = ["--eval-path", str(path), "--split", "all"]
        with patch("support_copilot.reporting.subprocess.check_output", side_effect=FileNotFoundError):
            run_batch_main([
                *args, "--provider", "extractive", "--retrieval", "lexical",
                "--data-dir", str(self.tmp_dir / "db"), "--output", str(predictions),
            ])
        metadata = json.loads(predictions.read_text(encoding="utf-8"))["metadata"]
        self.assertIsNone(metadata["git_commit"])
        self.assertTrue(metadata["dataset_version"].startswith("custom-"))
        path.write_text(DEFAULT_EVAL_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            evaluate_main([*args, "--predictions", str(predictions), "--output", str(score)])
        self.assertIn("SHA-256", errors.getvalue())
        self.assertFalse(score.exists())

    def test_separate_labels_do_not_enter_inference_and_hash_mismatch_blocks_scoring(self) -> None:
        path = self.tmp_dir / "independent.jsonl"
        labels = path.with_suffix(".labels.jsonl")
        path.write_text(json.dumps({
            "id": "q1", "split": "holdout", "context_id": "alice", "question": "How many days for returns?",
        }), encoding="utf-8")
        gold = {
            "id": "q1", "category": "direct_policy", "question_family": "secret_family",
            "expected_status": "answered", "expected_doc_ids": ["returns"], "expected_versions": {"returns": 2},
            "reason": "BLIND_LABEL",
        }
        labels.write_text(json.dumps(gold), encoding="utf-8")
        pred, score = self.tmp_dir / "pred.json", self.tmp_dir / "score.json"
        args = ["--eval-path", str(path), "--split", "all"]
        run_batch_main([*args, "--provider", "extractive", "--retrieval", "lexical",
                        "--output", str(pred), "--data-dir", str(self.tmp_dir / "db")])
        text = pred.read_text(encoding="utf-8")
        self.assertNotIn("BLIND_LABEL", text)
        self.assertNotIn("secret_family", text)
        self.assertIn("labels_sha256", json.loads(text)["metadata"])
        labels.write_text(json.dumps({**gold, "reason": "changed"}), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            evaluate_main([*args, "--predictions", str(pred), "--output", str(score)])
        self.assertIn("labels SHA-256", errors.getvalue())
        self.assertFalse(score.exists())

    def test_manage_kb_info_and_embeddings_cli_with_mock_http(self) -> None:
        data_dir = self.tmp_dir / "db_emb"
        self.assertEqual(manage_kb_main(["info", "--tenant", "shop-a", "--data-dir", str(data_dir)]), 0)

        def fake_post(self_client, url, json=None, headers=None):
            return httpx.Response(200, json={"embedding": {"values": [0.5, 0.5, 0.7071]}})

        with patch.dict(
            "os.environ",
            {
                "GEMINI_API_KEY": "fake-key",
                "GEMINI_EMBEDDING_MODEL": "gemini-embedding-2",
                "GEMINI_EMBEDDING_PROFILE": "prefix",
            },
        ), patch.object(httpx.Client, "post", fake_post):
            rc = embeddings_main(["--tenant", "shop-b", "--data-dir", str(data_dir)])
            self.assertEqual(rc, 0)
