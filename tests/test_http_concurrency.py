"""Concurrent requests must use the same app and database as the HTTP entry point."""

from __future__ import annotations

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from typing import TYPE_CHECKING
from unittest.mock import patch

from fastapi.testclient import TestClient

from support_copilot.app import create_app
from support_copilot.config import Settings
from support_copilot.db import connect_db

if TYPE_CHECKING:
    from httpx2 import Response


class TestHTTPConcurrency(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(TemporaryDirectory(prefix="copilot_http_"))
        settings = Settings(data_dir=Path(directory))
        self.client = self.enterContext(TestClient(create_app(settings)))
        self.pool = self.enterContext(ThreadPoolExecutor(max_workers=2))

    def new_draft_path(self) -> str:
        response = self.client.post("/api/ask", json={"question": "Check order ORD-1001"})
        self.assertEqual(response.status_code, 200)
        return f"/api/drafts/{response.json()['draft_id']}"

    def post_pair(self, path: str, revision: int) -> list[Response]:
        start = Barrier(2, timeout=10)

        def post() -> Response:
            start.wait()
            return self.client.post(path, json={"expected_revision": revision})

        futures = [self.pool.submit(post) for _ in range(2)]
        return [future.result(timeout=20) for future in futures]

    def test_request_connections_close_on_success_and_error(self) -> None:
        connections = []

        def track_connection(path: Path) -> sqlite3.Connection:
            conn = connect_db(path)
            connections.append(conn)
            return conn

        with patch("support_copilot.app.connect_db", side_effect=track_connection):
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            self.assertEqual(self.client.get("/api/drafts/missing").status_code, 404)
        self.assertEqual(len(connections), 2)
        self.assertIsNot(connections[0], connections[1])
        for conn in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                conn.execute("SELECT 1")

    def test_twenty_concurrent_handoff_pairs_create_one_ticket_and_event_each(self) -> None:
        ticket_ids = set()
        for _ in range(20):
            path = self.new_draft_path()
            approved = self.client.post(f"{path}/approve", json={"expected_revision": 1})
            self.assertEqual(approved.status_code, 200)
            responses = self.post_pair(f"{path}/handoff", revision=2)
            self.assertEqual([r.status_code for r in responses], [200, 200])
            tickets = [r.json()["ticket"] for r in responses]
            self.assertCountEqual([t["idempotent_replay"] for t in tickets], [False, True])
            self.assertEqual(tickets[0]["ticket_id"], tickets[1]["ticket_id"])
            ticket_ids.add(tickets[0]["ticket_id"])

            saved = self.client.get(path).json()
            self.assertEqual(saved["workflow_state"], "handed_off")
            self.assertEqual(saved["revision"], 3)
            self.assertEqual(saved["ticket"]["ticket_id"], tickets[0]["ticket_id"])
            self.assertEqual(saved["ticket"]["approved_text"], approved.json()["current_text"])
            self.assertEqual(
                [event["event_type"] for event in saved["audit_trail"]],
                ["draft_created", "draft_approved", "draft_handed_off"],
            )
        self.assertEqual(len(ticket_ids), 20)

    def test_concurrent_approve_returns_one_success_and_one_conflict(self) -> None:
        path = self.new_draft_path()
        responses = self.post_pair(f"{path}/approve", revision=1)
        self.assertCountEqual([r.status_code for r in responses], [200, 409])
        saved = self.client.get(path).json()
        self.assertEqual(saved["workflow_state"], "approved")
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(
            [event["event_type"] for event in saved["audit_trail"]],
            ["draft_created", "draft_approved"],
        )
