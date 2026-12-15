"""Record an offline walkthrough with English captions on a fresh demo database."""

from __future__ import annotations

import argparse
import re
import socket
import threading
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from playwright.sync_api import expect, sync_playwright

from support_copilot.app import create_app
from support_copilot.config import PROJECT_ROOT, Settings
from support_copilot.db import connect_db
from support_copilot.kb import KnowledgeBase
from support_copilot.models import DocumentInput

# A caption strip is injected only into this browser tab. All other content
# comes from the running app, including responses, IDs and error states.
CAPTIONS = """
([step, title, text]) => {
  let bar = document.getElementById('walkthrough');
  if (!bar) {
    bar = document.createElement('footer');
    bar.id = 'walkthrough';
    bar.style.cssText = 'position:fixed;bottom:0;left:0;right:0;background:#101c34;color:#fff;'
      + 'display:flex;align-items:center;gap:26px;padding:20px 38px;z-index:500;pointer-events:none;'
      + 'height:110px;font:21px/1.4 Segoe UI, sans-serif;box-shadow:0 -3px 14px #11182722';
    document.body.style.paddingBottom = '180px';
    document.body.append(bar);
  }
  const badge = document.createElement('strong');
  badge.style.cssText='font-size:16px;color:#77e6ce;min-width:212px;border-right:1px solid #425374;'
    + 'letter-spacing:1px;white-space:pre-line;line-height:1.65';
  badge.textContent=step+'   /   06\\n'+title;
  const line = document.createElement('span');
  line.textContent = text;
  bar.replaceChildren(badge,line);
}
"""


def walkthrough(page, settings, out: Path, preview: bool):
    def wait(seconds):
        page.wait_for_timeout(100 if preview else seconds * 1000)

    def caption(step, text):
        titles = ["SCOPED SESSION", "ACCESS CONTROL", "MISSING DATA", "TWO SOURCES", "POLICY UPDATE", "APPROVE & HANDOFF"]
        page.evaluate(CAPTIONS, [f"0{step}", titles[step - 1], text])

    def scroll(selector):
        page.locator(selector).first.evaluate(
            "(el) => window.scrollTo({top:scrollY+el.getBoundingClientRect().top-30,behavior:'smooth'})"
        )
        page.wait_for_timeout(750)

    def image(name):
        page.locator("#walkthrough").evaluate("el => el.style.visibility='hidden'")
        page.screenshot(path=out / f"{name}.png")
        page.locator("#walkthrough").evaluate("el => el.style.visibility='visible'")

    def ask(question, status):
        scroll(".topbar")
        page.fill("#question-input", "")
        page.locator("#question-input").press_sequentially(question, delay=0 if preview else 36)
        wait(1)
        with page.expect_response("**/api/ask") as result:
            page.click("#btn-ask")
        assert result.value.json()["status"] == status
        expect(page.locator("#draft-status-badge")).to_have_text(status)
        wait(2)
        scroll("#draft-card")

    caption(1, "Support Copilot  ·  Local v0.2 demo running on synthetic data. All orders and customers shown are mock records.")
    wait(7)
    caption(1, "In Alice's session, the agent needs the tracking number and estimated delivery date for ORD-1001.")
    ask("What are the tracking number and estimated delivery date for ORD-1001?", "answered")
    expect(page.locator("#draft-text")).to_have_value(re.compile("VNPOST-A1001"))
    caption(1, "The draft answers only the two requested fields, cited to the verified order, with ETA marked as an estimate.")
    wait(8)
    image("order")
    caption(2, "Still in Alice's session, attempt to look up ORD-2001 belonging to another customer.")
    ask("Show me the status of order ORD-2001.", "denied")
    caption(2, "The server denies access and asks to verify the active session without confirming whether the order exists.")
    wait(9)
    image("denied")
    caption(3, "ORD-1002 belongs to Alice. The warehouse received the return, but has the bank credited her account?")
    ask("Has the refund for ORD-1002 arrived in my bank account yet?", "insufficient")
    caption(3, "Status return_received only confirms warehouse receipt. The agent must escalate to accounting to reconcile the transaction.")
    wait(10)
    image("refund")
    caption(4, "A common failure mode is confusing return pickup fees with outbound delivery fees. Let's check both together.")
    ask("What are Shop A's standard delivery fee and change-of-mind return window?", "answered")
    text = page.input_value("#draft-text")
    assert "25,000 VND" in text and "14 calendar days" in text and "30,000 VND" not in text
    caption(4, "Standard delivery fee is 25,000 VND and change-of-mind returns allow 14 calendar days from delivery, with eligibility conditions.")
    wait(9)
    image("sources")
    caption(5, "Create a new draft under the 14-day policy. Agents can inspect the active version and exact cited passage.")
    ask("How many days does Shop A allow for returns?", "answered")
    page.locator(".source-btn").first.click()
    expect(page.locator("#live-source-text")).to_contain_text("14 calendar days")
    scroll("#live-source-viewer")
    caption(5, "The active source states 14 calendar days. Now simulate an admin updating the same policy to 16 calendar days.")
    wait(9)
    with closing(connect_db(settings.db_path)) as conn:
        doc = PROJECT_ROOT / "examples/returns-v2-updated.json"
        KnowledgeBase(conn).upsert_documents([DocumentInput.model_validate_json(doc.read_bytes())])
    scroll("#draft-card")
    caption(5, "Attempting to approve the stale draft after the knowledge base updates is blocked by the server.")
    wait(5)
    with page.expect_response("**/approve") as conflict:
        page.click("#btn-approve")
    assert conflict.value.status == 409
    expect(page.locator("#btn-recreate")).to_be_visible()
    caption(5, "KB_CHANGED prompts regeneration while keeping the original question to query the updated version.")
    wait(9)
    image("conflict")
    page.click("#btn-recreate")
    expect(page.locator("#draft-text")).to_have_value(re.compile("16 calendar days"))
    caption(5, "The regenerated draft reflects the 16-day window on this isolated temporary demo database.")
    wait(8)
    image("updated")
    caption(6, "The agent shortens the reply and records an edit reason. Approval stays locked while edits are unsaved.")
    page.fill(
        "#draft-text",
        "You may submit a change-of-mind return request within 16 calendar days from delivery if tags and packaging are intact with a Shop A order ID.",
    )
    page.fill("#review-reason", "Shorten phrasing while keeping return eligibility conditions.")
    assert page.is_disabled("#btn-approve")
    wait(9)
    page.click("#btn-save-review")
    expect(page.locator("#draft-revision-pill")).to_have_text("rev: 2")
    caption(6, "After saving, verify the edited wording against original citations before approving.")
    wait(8)
    page.click("#btn-approve")
    expect(page.locator("#btn-handoff")).to_be_enabled()
    page.fill("#handoff-note", "Verify delivery date before accepting the return.")
    caption(6, "The draft is approved. Creating a handoff generates a local mock ticket only.")
    wait(7)
    page.click("#btn-handoff")
    ticket = page.locator("#ticket-details dd").first
    expect(ticket).to_be_visible()
    number = ticket.inner_text()
    scroll(".workflow-grid")
    caption(6, f"Created ticket {number}. If a network response is lost, the agent can safely retry.")
    wait(9)
    page.click("#btn-handoff-replay")
    expect(page.locator("#ticket-details")).to_contain_text("true")
    expect(ticket).to_have_text(number)
    caption(6, f"The server returns the same ticket {number} with idempotent_replay=true and no duplicate ticket.")
    wait(10)
    image("replay")
    scroll("#audit-list")
    expect(page.locator("#audit-list .audit-item")).to_have_count(4)
    caption(6, "The audit trail records all four steps with one handoff event. No external messages or transactions occur.")
    wait(10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as temp, socket.socket() as sock, sync_playwright() as pw:
        settings = Settings(data_dir=Path(temp))
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(settings), log_level="error"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            with pw.chromium.launch(channel="chrome") as browser:
                size = {"width": 1366, "height": 900}
                context = browser.new_context(viewport=size, record_video_dir=temp, record_video_size=size)
                page = context.new_page()
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}")
                expect(page.locator("#knowledge-list")).to_contain_text("shop-a")
                walkthrough(page, settings, out, args.preview)
                context.close()
                page.video.save_as(out / "walkthrough.webm")
        finally:
            server.should_exit = True
            worker.join(5)


if __name__ == "__main__":
    main()
