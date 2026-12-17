"""Exercise the Vietnamese ticket form, its server endpoints and the saved review."""

import json
import os
import socket
import sys
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from support_copilot.app import create_app
from support_copilot.config import Settings
from support_copilot.db import connect_db


def fixture_predict(message):
    """Exercise the same browser flow on CI, where trained weights are optional."""
    entities = []
    for label, text in (("order_id", "DH6354"), ("product", "áo khoác"), ("reason", "bị rách")):
        start = message.index(text)
        entities.append({"label": label, "start": start, "end": start + len(text), "text": text})
    return {"intent": "return_exchange", "entities": entities, "confidence": 1.0}


class TestExtractionBrowser(unittest.TestCase):
    def test_review_highlight_edit_and_confirm(self):
        # Supplying a checkpoint exercises the real CPU runtime, including model loading.
        if not os.environ.get("COPILOT_EXTRACTION_MODEL"):
            fixture = SimpleNamespace(load_extractor=lambda _: SimpleNamespace(predict=fixture_predict))
            self.enterContext(patch.dict(sys.modules, {"support_copilot.extraction_model": fixture}))

        settings = Settings(data_dir=Path(self.enterContext(TemporaryDirectory())))
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(settings), log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(setattr, server, "should_exit", True)
        deadline = time.monotonic() + 15
        while not server.started:
            self.assertTrue(thread.is_alive() and time.monotonic() < deadline, "API startup failed")
            time.sleep(0.02)

        runner = self.enterContext(sync_playwright())
        channel = os.getenv("COPILOT_BROWSER", "chrome")
        browser = runner.chromium.launch(channel=None if channel == "bundled" else channel)
        self.addCleanup(browser.close)
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/extraction")
        message = "📦 Đơn DH6354 có áo khoác bị rách, mình muốn đổi hàng."
        page.get_by_label("Tin nhắn của khách").fill(message)
        with page.expect_response("**/api/extraction", timeout=90_000) as response:
            page.get_by_role("button", name="Trích xuất phiếu").click()
        self.assertEqual(response.value.status, 201, response.value.text())
        draft = response.value.json()
        prediction = draft["prediction"]
        expect(page.locator("#evidence")).to_have_text(message)
        marks = page.locator("#evidence mark")
        self.assertTrue(prediction["entities"], "Expected at least one highlighted span")
        expect(marks).to_have_count(len(prediction["entities"]))
        for index, entity in enumerate(prediction["entities"]):
            expect(marks.nth(index)).to_have_attribute("data-label", entity["label"])
            expect(marks.nth(index)).to_have_text(message[entity["start"]:entity["end"]])
        for label in ("order_id", "product", "reason"):
            values = [e["text"] for e in prediction["entities"] if e["label"] == label]
            expect(page.locator(f"#{label}")).to_have_value("\n".join(values))
        expect(page.locator("#intent")).to_have_value(prediction["intent"])

        page.get_by_label("Chuyển đến nhóm").select_option("return_exchange")
        edits = {"order_id": ["DH6354"], "product": ["áo khoác"], "reason": ["rách ở vai áo"]}
        for label, values in edits.items():
            page.locator(f"#{label}").fill("\n".join(values))
        button = page.get_by_role("button", name="Xác nhận và chuyển phiếu")
        with page.expect_response(f"**/api/extraction/{draft['id']}/confirm") as confirmation:
            button.click()
        self.assertEqual(confirmation.value.status, 200)
        expect(page.get_by_role("status")).to_contain_text(draft["id"])
        expect(page.get_by_role("status")).to_contain_text("Đổi / trả hàng")
        expect(button).to_be_disabled()
        with closing(connect_db(settings.db_path)) as conn:
            row = conn.execute(
                "SELECT prediction, reviewed, confirmed_at FROM extraction_tickets WHERE id=?",
                (draft["id"],),
            ).fetchone()
        self.assertEqual(json.loads(row["prediction"]), prediction)
        self.assertEqual(json.loads(row["reviewed"]), {"intent": "return_exchange", **edits})
        self.assertTrue(row["confirmed_at"])
