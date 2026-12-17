"""Vietnamese extraction spans, reviewed field persistence and offline inference."""

import json
import os
import socket
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from support_copilot.app import create_app
from support_copilot.config import PROJECT_ROOT, Settings
from support_copilot.db import connect_db
from support_copilot.eval_extraction import INTENTS, LexicalBaseline, evaluate, read_data


class ExtractionEvaluationTests(unittest.TestCase):
    def test_dataset_is_balanced_and_spans_reproduce_text(self):
        rows = read_data(PROJECT_ROOT / "data/extraction/messages.jsonl")
        self.assertEqual(Counter(r["split"] for r in rows), {"train": 120, "dev": 40, "test": 40})
        for split, per_label in (("train", 30), ("dev", 10), ("test", 10)):
            self.assertEqual(Counter(r["intent"] for r in rows if r["split"] == split),
                             {label: per_label for label in INTENTS})

    def test_strict_span_scoring_and_wrong_intent(self):
        row = {"id": "a", "group": "sample", "text": "Đổi DH800 vì rách", "intent": "return_exchange",
               "entities": [{"label": "order_id", "start": 4, "end": 9, "text": "DH800"},
                            {"label": "reason", "start": 13, "end": 17, "text": "rách"}]}
        result = {"intent": "other_review", "entities": [row["entities"][0],
                  {"label": "reason", "start": 14, "end": 17, "text": "ách"}]}
        metrics, _ = evaluate([row], Mock(predict=lambda _: result))
        self.assertEqual(metrics["fields"]["micro"]["f1"], 0.5)
        self.assertEqual(metrics["fields"]["reason"]["fp"], 1)
        self.assertEqual(metrics["fields"]["reason"]["fn"], 1)
        self.assertEqual(metrics["exact"], 0)
        self.assertEqual(metrics["direct_route_count"], 0)

    def test_baseline_preserves_unicode_offsets(self):
        text = "📦 tra mã DH1234."
        entity, = LexicalBaseline([]).predict(text)["entities"]
        self.assertEqual(entity["text"], text[entity["start"]:entity["end"]])
        self.assertEqual(LexicalBaseline([]).predict("Theo dõi đơn DH1234 giúp mình")["intent"], "tracking")


class ExtractionWorkflowTests(unittest.TestCase):
    def test_confirm_is_scoped_and_idempotent_and_retains_model_fields(self):
        prediction = {"intent": "refund", "entities": []}
        module = SimpleNamespace(load_extractor=Mock(return_value=Mock(predict=lambda _: prediction)))
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules, {"support_copilot.extraction_model": module}):
            settings = Settings(data_dir=Path(temp))
            with TestClient(create_app(settings)) as client:
                self.assertEqual(client.get("/extraction").status_code, 200)
                self.assertEqual(client.post("/api/extraction", json={"text": " \n"}).status_code, 422)
                draft = client.post("/api/extraction", json={"text": "Đơn nào vậy?"})
                self.assertEqual(draft.status_code, 201)
                path = f"/api/extraction/{draft.json()['id']}/confirm"
                body = {"intent": "other_review", "order_id": [], "product": [], "reason": []}
                self.assertEqual(client.post(path, json=body, headers={"X-Demo-Context": "bob"}).status_code, 404)
                expected = client.post(path, json=body)
                self.assertEqual(expected.status_code, 200)
                self.assertEqual(client.post(path, json=body).json(), expected.json())
                self.assertEqual(client.post(path, json={**body, "intent": "tracking"}).status_code, 409)
                listed = client.get("/api/extraction/queue").json()
                self.assertEqual([r["reviewed"] for r in listed], [body])
                self.assertEqual(client.get("/api/extraction/queue", headers={"X-Demo-Context": "bob"}).json(), [])
                with closing(connect_db(settings.db_path)) as conn:
                    record = conn.execute("SELECT * FROM extraction_tickets").fetchone()
                self.assertEqual(json.loads(record["prediction"]), prediction)
                self.assertEqual(json.loads(record["reviewed"]), body)

    def test_missing_checkpoint_reports_unavailable(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"COPILOT_EXTRACTION_MODEL": temp}):
            with TestClient(create_app(Settings(data_dir=Path(temp)))) as client:
                self.assertEqual(client.post("/api/extraction", json={"text": "Tra đơn"}).status_code, 503)

    @unittest.skipUnless(os.environ.get("RUN_OFFLINE_EXTRACTION") == "1", "enable when local ML checkpoint is installed")
    def test_real_checkpoint_with_outbound_connections_blocked(self):
        text = "📦 Shop ơi, đơn DH5087 có áo khoác bị rách. Mình muốn đổi."
        def block(*args, **kwargs):
            raise AssertionError("Network connection attempted during offline extraction")

        with tempfile.TemporaryDirectory() as temp, TestClient(create_app(Settings(data_dir=Path(temp)))) as client:
            # The Windows event loop needs its local socketpair at startup. Block all
            # connects and DNS during the requests, including the lazy checkpoint load.
            with patch.object(socket.socket, "connect", block), patch.object(socket.socket, "connect_ex", block), \
                    patch.object(socket, "getaddrinfo", block):
                response = client.post("/api/extraction", json={"text": text})
                self.assertEqual(response.status_code, 201, response.text)
                draft = response.json()
                pred = draft["prediction"]
                self.assertIn(pred["intent"], INTENTS)
                fields = {"order_id": [], "product": [], "reason": []}
                for e in pred["entities"]:
                    self.assertEqual(e["text"], text[e["start"]:e["end"]])
                    fields[e["label"]].append(e["text"])
                confirmed = client.post(f"/api/extraction/{draft['id']}/confirm",
                                        json={"intent": pred["intent"], **fields})
                self.assertEqual(confirmed.status_code, 200)
