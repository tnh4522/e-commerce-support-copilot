"""End-to-end CLI entrypoint tests (run_batch, evaluate, manage_kb, embeddings)."""

from __future__ import annotations

import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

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
        self.assertTrue(csv_path.exists())
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 36)
        self.assertEqual(rows[0]["relevance_0_2"], "")
        self.assertEqual(rows[0]["citation_entailment_0_2"], "")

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
