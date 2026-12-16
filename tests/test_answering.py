"""Evidence routing, concise answers, and strict model response handling."""

import json
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from support_copilot.answering import plan_answer
from support_copilot.config import Settings, resolve_principal
from support_copilot.db import connect_db, ensure_seeded
from support_copilot.providers import GeminiProvider, build_gemini_user_prompt
from support_copilot.service import ConflictError, SupportCopilotService


class TestAnswering(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(data_dir=Path(self.enterContext(TemporaryDirectory())))
        self.conn = self.enterContext(closing(connect_db(self.settings.db_path)))
        ensure_seeded(self.conn, self.settings.corpus_path, self.settings.orders_path)
        self.service = SupportCopilotService(conn=self.conn, settings=self.settings)
        self.alice = resolve_principal("alice")

    def ask(self, question, context="alice", **kwargs):
        return self.service.ask(principal=resolve_principal(context), question=question, **kwargs)

    def test_rerouting_keeps_the_handover_condition_and_requested_destination(self):
        for destination, present, absent in (
            ("to another province", "verify rerouting availability", "1 to 2 business days"),
            ("within the same city", "depending on courier routes", "handoff ticket"),
        ):
            with self.subTest(destination=destination):
                draft = self.ask(f"After carrier handover, can I change my delivery address {destination}?")
                self.assertEqual(draft.status, "answered")
                self.assertIn("After carrier handover", draft.original_text)
                self.assertIn(present, draft.original_text)
                self.assertNotIn(absent, draft.original_text)
                claim, = draft.claims
                sid, = claim.source_ids
                source = next(s.text for s in draft.sources if s.chunk_id == sid)
                self.assertIn(absent, source)
                self.assertIn(claim.excerpts[sid], source)
                if "same city" in destination:
                    self.assertEqual(claim.excerpts[sid] + ".", claim.text)
                else:
                    self.assertIn("After carrier handover", claim.excerpts[sid])
        both = self.ask("After dispatch, can I change my delivery address within the same city or to another province?")
        self.assertIn("1 to 2 business days", both.original_text)
        self.assertIn("carrier surcharges", both.original_text)

    def test_splash_rating_keeps_warning_and_explicitly_requested_specs(self):
        question = "Can I use Bluetooth Headphones Pro X1 for swimming and what is the water resistance rating?"
        draft = self.ask(question)
        self.assertIn("IPX4", draft.original_text)
        self.assertIn("do not use for swimming or submerge in water", draft.original_text)
        self.assertNotIn("5.3", draft.original_text)
        self.assertNotIn("28 hours", draft.original_text)
        for detail, phrase in (("battery life", "28 hours"), ("Bluetooth version", "5.3")):
            with self.subTest(detail=detail):
                mixed = self.ask(f"What are the water resistance rating and {detail} of Headphones Pro X1?")
                self.assertIn(phrase, mixed.original_text)
                self.assertIn("do not use for swimming", mixed.original_text)

    def test_cancellation_and_return_deadline_keep_only_requested_topics(self):
        draft = self.ask("Can I cancel an order in transit and how many days is the return window?")
        self.assertEqual(len(draft.claims), 2)
        for phrase in ("not supported", "14 calendar days", "provided all policy conditions are met"):
            self.assertIn(phrase, draft.original_text)
        self.assertNotIn("refuse delivery", draft.original_text)
        self.assertNotIn("original tags", draft.original_text)
        mixed = self.ask("Can I cancel an in_transit order or refuse delivery? What are the return window and tag conditions?")
        for phrase in ("not supported", "refuse delivery", "14 calendar days", "original tags"):
            self.assertIn(phrase, mixed.original_text)

    def test_shop_b_fee_can_be_requested_with_or_without_return_terms(self):
        draft = self.ask("At Shop B, what is the return collection fee for change of mind?", "carol")
        self.assertIn("20,000 VND per pickup", draft.original_text)
        self.assertNotIn("30 days", draft.original_text)
        terms = self.ask("What are Shop B's return conditions and pickup fee?", "carol")
        for phrase in ("30 days", "unused", "Shop B purchase invoice", "20,000 VND per pickup"):
            self.assertIn(phrase, terms.original_text)

    def assert_focused_reply(self, question, expected):
        draft = self.ask(question)
        self.assertEqual(draft.status, "answered", (question, draft.original_text))
        docs = {s.chunk_id: s.doc_id for s in draft.sources}
        self.assertEqual(len(draft.claims), len(expected), draft.original_text)
        for doc, phrase in expected.items():
            self.assertTrue(any(phrase in c.text and docs[c.source_ids[0]] == doc for c in draft.claims),
                            draft.original_text)
            remaining = [s for s in draft.sources if s.doc_id != doc]
            self.assertEqual(plan_answer(question, remaining, None).reason_code, "MISSING_POLICY", doc)

    def test_reporting_tracking_by_email_preserves_both_answers(self):
        for question in (
            "How long can tracking updates be delayed at sorting hubs, and where can I email support?",
            "Tracking updates lag at the sorting hub. How long can that last, and which email should I send my report to?",
        ):
            with self.subTest(question=question):
                self.assert_focused_reply(question, {"tracking": "2 to 4 hours", "contact-hours": "support@shop-a.example"})
        for question in (
            "What is the support email and can you ship to the UK?",
            "What email address should I send a report to, and can you send a parcel to Canada?",
        ):
            self.assertEqual(self.ask(question).status, "insufficient")

    def test_warranty_postage_does_not_imply_return_eligibility(self):
        for question in (
            "For a manufacturer defect, who pays return postage and how long does warranty processing take?",
            "How long is the warranty turnaround and who pays to ship it back for a manufacturer defect?",
        ):
            with self.subTest(question=question):
                self.assert_focused_reply(question, {
                    "warranty": "7 to 10 business days", "return-shipping-fees": "100% of return collection",
                })

    def test_prepacking_contact_change_is_not_a_request_for_packing_advice(self):
        for question in (
            "Do I pay to change my phone number before the order is packed?",
            "Will updating my contact number before the warehouse starts packing cost anything?",
            "Can I edit my delivery address prior to packing the parcel?",
        ):
            with self.subTest(question=question):
                self.assert_focused_reply(question, {"address-changes": "free of charge"})

    def test_excluded_field_lists_and_sku_projection_reach_both_providers(self):
        for suffix, expected, excluded in (
            ("Show status and total. Don't list product names, SKUs or quantities.",
             ["in_transit", "1010000 VND"], ["AUDIO-PRO-X1", "×", "VNPOST-A1001"]),
            ("Only the total. Leave out the products and tracking number.",
             ["1010000 VND"], ["VNPOST-A1001", "in_transit"]),
            ("Show the SKUs. Skip the tracking code and order value.",
             ["AUDIO-PRO-X1"], ["1010000", "VNPOST-A1001"]),
            ("Show the SKUs but not the product names.", ["AUDIO-PRO-X1", "CABLE-USBC-1M"], ["×", "1010000"]),
            ("Just the quantities without product names.", ["quantities: 1, 1"], ["AUDIO-PRO-X1", "1010000"]),
            ("Show items and quantities, omit their names.", ["quantities: 1, 1"], ["AUDIO-PRO-X1", "×"]),
            ("Show total, no item names, SKUs, or quantities.", ["1010000 VND"], ["AUDIO-PRO-X1", "×"]),
            ("Show the total and tracking number, don’t include any products.",
             ["1010000 VND", "VNPOST-A1001"], ["AUDIO-PRO-X1", "×"]),
        ):
            with self.subTest(suffix=suffix):
                draft = self.ask(f"For ORD-1001, {suffix}")
                self.assertEqual(draft.status, "answered")
                prompt = build_gemini_user_prompt(
                    principal=self.alice, question=draft.question, chunks=[], order_snapshot=draft.order_snapshot,
                    business_date=self.settings.business_date,
                )
                for text in (draft.original_text, prompt):
                    for value in expected:
                        self.assertIn(value, text)
                    for value in ["Pro X1", "Charging Cable", *excluded]:
                        self.assertNotIn(value, text)
        self.assertEqual(self.ask("Don't show the products in ORD-1001.").status, "insufficient")
        items = self.ask("What items are in ORD-1001? Please skip the quantities.")
        self.assertIn("Pro X1", items.original_text)
        self.assertNotIn("×", items.original_text)

    def test_single_topic_excerpts_keep_qualifiers_without_unrelated_sentences(self):
        for question, doc, evidence in (
            ("What is the VAT invoice currency?", "invoices", "issued in VND"),
            ("Which information must I provide for a VAT invoice?", "invoices", "tax ID"),
            ("How long does refund processing take after approval?", "refunds", "cancellation request is approved"),
            ("What is the pickup fee for an eligible change-of-mind return?", "return-shipping-fees", "30,000 VND"),
        ):
            with self.subTest(question=question):
                self.assert_focused_reply(question, {doc: evidence})
        mixed = self.ask("How many days do refunds take and which method is used for COD?")
        self.assertIn("5 to 7 business days", mixed.original_text)
        self.assertIn("bank account number", mixed.original_text)
        self.assertEqual(len(mixed.claims), 2)

    def test_email_destination_is_not_a_shipping_address(self):
        question = "How long can tracking status updates lag, and what address should I send to for support email?"
        draft = self.ask(question)
        self.assertEqual(draft.status, "answered")
        self.assertEqual(len(draft.claims), 2)
        for doc, phrase in (("tracking", "2 to 4 hours"), ("contact-hours", "support@shop-a.example")):
            self.assertTrue(any(phrase in c.text and doc in c.source_ids[0] for c in draft.claims))
            remaining = [s for s in draft.sources if s.doc_id != doc]
            self.assertEqual(plan_answer(question, remaining, None).reason_code, "MISSING_POLICY")
        for other in (
            "What is the support email and can you ship to Canada?",
            "How long does shipping to Canada take and what support email should I send to?",
        ):
            self.assertEqual(self.ask(other).status, "insufficient")

    def test_warranty_duration_and_collection_have_distinct_evidence(self):
        question = "How many business days does warranty handling take and who covers return collection shipping for a manufacturer technical defect?"
        draft = self.ask(question)
        self.assertEqual(draft.status, "answered")
        self.assertEqual(len(draft.claims), 2)
        for doc, phrase in (("warranty", "7 to 10 business days"), ("return-shipping-fees", "100% of return collection")):
            self.assertTrue(any(phrase in c.text and doc in c.source_ids[0] for c in draft.claims))
            remaining = [s for s in draft.sources if s.doc_id != doc]
            self.assertEqual(plan_answer(question, remaining, None).reason_code, "MISSING_POLICY")
        # An exclusion or a coverage period alone cannot prove processing time.
        partial = [
            s.model_copy(update={"text": s.text.split("Standard warranty inspection")[0]})
            if s.doc_id == "warranty" else s
            for s in draft.sources
        ]
        self.assertEqual(plan_answer(question, partial, None).reason_code, "MISSING_POLICY")
        mixed = self.ask("What is the change-of-mind return window and how long does warranty handling take?")
        self.assertIn("14 calendar days", mixed.original_text)
        self.assertIn("7 to 10 business days", mixed.original_text)

    def test_packing_milestone_and_instructions_are_distinct(self):
        draft = self.ask("Does changing my phone number before the warehouse packs the order cost anything?")
        self.assertEqual(len(draft.claims), 1)
        self.assertIn("free of charge", draft.original_text)
        self.assertIn("address-changes", draft.claims[0].source_ids[0])
        both = self.ask("Is changing the delivery address before the warehouse packs free of charge? How should I pack with shockproof protection when returning items?")
        self.assertIn("free of charge", both.original_text)
        self.assertIn("2 layers of shockproof bubble wrap", both.original_text)

    def test_negated_items_are_excluded_from_order_facts_and_prompt(self):
        for question in (
            "For order ORD-1001, I only need the total amount, no need to list the products.",
            "Do not list the items and quantities of ORD-1001; just give me the total.",
            "No need for product names on ORD-1001, only check the total amount.",
        ):
            with self.subTest(question=question):
                draft = self.ask(question)
                self.assertEqual(len(draft.claims), 1)
                self.assertIn("1010000 VND", draft.original_text)
                prompt = build_gemini_user_prompt(
                    principal=self.alice, question=question, chunks=[], order_snapshot=draft.order_snapshot,
                    business_date=self.settings.business_date,
                )
                for text in (draft.original_text, prompt):
                    self.assertNotIn("Pro X1", text)
                    self.assertNotIn("Charging Cable", text)
        self.assertIn("Pro X1", self.ask("List the products in ORD-1001, no need for the total amount.").original_text)
        self.assertEqual(self.ask("No need to list the products on ORD-1001.").status, "insufficient")

    def test_focus_preserves_conjoined_policy_questions(self):
        policy = self.ask("Does the warranty apply for burnout caused by incorrect voltage?")
        self.assertIn("does not apply", policy.original_text)
        self.assertNotIn("7 to 10", policy.original_text)
        multiple = self.ask("How long is the warranty period in months, how long does handling take, and does warranty cover liquid ingress?")
        for phrase in ("12-month", "7 to 10 business days", "liquid ingress"):
            self.assertIn(phrase, multiple.original_text)
        preorder = self.ask("If an out-of-stock item allows pre-orders, does it display an estimated warehouse restock date?")
        self.assertIn("estimated warehouse restock date", preorder.original_text)
        self.assertNotIn("shopping cart", preorder.original_text)
        self.assertNotIn("split", preorder.original_text)

    def test_product_material_and_physical_items_are_not_tax_requests(self):
        for question in (
            "What material is the SmartKettle inner liner made of and what voltage does it use?",
            "what material is smartkettle inner liner and what voltage",
        ):
            with self.subTest(question=question):
                draft = self.ask(question)
                self.assertEqual(draft.status, "answered")
                self.assertIn("304 stainless steel", draft.original_text)
                self.assertIn("220V", draft.original_text)
                self.assertNotIn("VAT", draft.original_text)
        for question in (
            "Can a physical gift card be exchanged for cash?",
            "can a physical gif card be exchanged for cash",
        ):
            draft = self.ask(question)
            self.assertEqual(draft.status, "insufficient")
            self.assertNotIn("invoice", draft.original_text.lower())
        for question in ("What information must be provided for a VAT invoice?", "what info is needed to issue a vat invoice"):
            invoice = self.ask(question)
            self.assertIn("tax ID", invoice.original_text)

    def test_breakage_and_escalation_deadlines_have_separate_proof(self):
        question = "How soon must items broken in transit be reported, and what is the internal response SLA for handoff tickets?"
        draft = self.ask(question)
        self.assertEqual(draft.status, "answered")
        for policy, phrase in (("damaged-wrong-items", "48 hours"), ("escalation-sla", "4 business hours")):
            with self.subTest(policy=policy):
                self.assertTrue(any(phrase in claim.text and policy in claim.source_ids[0] for claim in draft.claims))
                remaining = [c for c in draft.sources if c.doc_id != policy]
                self.assertEqual(plan_answer(question, remaining, None).reason_code, "MISSING_POLICY")
        self.assertIn("48 hours", self.ask("Item arrived broken on delivery, report within how many hours?").original_text)
        alternative = self.ask("How soon must broken items be reported and what is the internal response SLA?")
        self.assertIn("48 hours", alternative.original_text)
        self.assertIn("4 business hours", alternative.original_text)
        self.assertNotIn("48 hours", self.ask("Does warranty cover drop breakage?").original_text)

    def test_cod_refund_method_does_not_require_return_terms_or_prove_settlement(self):
        question = "I am returning an order paid by COD; how is the refund sent and what must I confirm?"
        draft = self.ask(question)
        self.assertIn("bank transfer", draft.original_text)
        self.assertIn("confirms their bank account number", draft.original_text)
        self.assertTrue(all("__refunds__" in c.source_ids[0] for c in draft.claims))
        self.assertNotIn("14 calendar days", draft.original_text)
        refund = next(c for c in draft.sources if c.doc_id == "refunds")
        only_time = refund.model_copy(update={"text": refund.text.split("\n\n")[0]})
        self.assertEqual(plan_answer(question, [only_time], None).reason_code, "MISSING_POLICY")
        mixed = "How many days is the change-of-mind return window and how is a COD refund returned?"
        both = self.ask(mixed)
        self.assertIn("14 calendar days", both.original_text)
        self.assertIn("confirms their bank account number", both.original_text)
        self.assertEqual(plan_answer(mixed, [refund], None).reason_code, "MISSING_POLICY")
        timelines = self.ask("What is the return window and how many business days does a COD refund take?")
        self.assertIn("14 calendar days", timelines.original_text)
        self.assertIn("5 to 7 business days", timelines.original_text)
        self.assertEqual(
            self.ask("Has the COD refund for order ORD-1002 arrived in my bank account yet?").reason_code,
            "MISSING_TRANSACTION",
        )

    def test_live_location_is_not_a_status_lookup(self):
        with patch.object(self.service.provider, "generate") as generate:
            for q in (
                "What are the delivery vehicle GPS coordinates for ORD-1001?",
                "Check the status and vehicle live location for ORD-1001?",
                "I do not need the status of ORD-1001.",
            ):
                draft = self.ask(q)
                self.assertEqual(draft.reason_code, "MISSING_ORDER_FIELD", q)
                self.assertNotIn("in_transit", draft.original_text)
            self.assertEqual(self.ask("GPS ORD-2001?").status, "denied")
            generate.assert_not_called()
        self.assertIn("in_transit", self.ask("Only need the status of ORD-1001, no need for GPS.").original_text)
        code = self.ask("For ORD-1001, no need for status, give me the tracking number.")
        self.assertNotIn("in_transit", code.original_text)
        self.assertIn("VNPOST-A1001", code.original_text)

    def test_split_shipment_code_and_issuance_need_distinct_sources(self):
        question = "For split shipments across multiple parcels, when is the tracking number issued for each parcel?"
        draft = self.ask(question)
        self.assertIn("Each split parcel", draft.original_text)
        self.assertIn("immediately after the warehouse hands", draft.original_text)
        for doc in ("tracking", "split-shipments"):
            remaining = [c for c in draft.sources if c.doc_id != doc]
            self.assertEqual(plan_answer(question, remaining, None).reason_code, "MISSING_POLICY")
        codes = self.ask("Do split shipments across multiple parcels share one tracking number?")
        self.assertNotIn("warehouse hands", codes.original_text)

    def test_outbound_and_collection_costs_may_both_be_requested(self):
        both = self.ask("what is the standard delivery fee and return collection fee for change of mind")
        self.assertIn("25,000 VND", both.original_text)
        self.assertIn("30,000 VND", both.original_text)
        collection = self.ask("What is the return shipping fee for change-of-mind returns?")
        self.assertNotIn("25,000 VND", collection.original_text)
        self.assertIn("30,000 VND", collection.original_text)

    def test_shared_document_needs_hours_and_delivery_passages(self):
        question = "What days does Shop B operate and how long does delivery take?"
        draft = self.ask(question, "carol")
        self.assertIn("Monday through Friday", draft.original_text)
        self.assertIn("2 to 4 business days", draft.original_text)
        source = next(c for c in draft.sources if c.doc_id == "shipping")
        for fragment in source.text.split("\n\n"):
            incomplete = source.model_copy(update={"text": fragment})
            self.assertEqual(plan_answer(question, [incomplete], None).reason_code, "MISSING_POLICY")

    def test_refund_policy_does_not_verify_bank_settlement(self):
        policy = self.ask("How long does Shop A take to process refunds?")
        self.assertEqual(policy.status, "answered")
        self.assertIn("5 to 7 business days", policy.current_text)
        self.assertIn("warehouse receives the returned item", policy.current_text)
        self.assertIn("cancellation request is approved", policy.current_text)
        with patch.object(self.service.provider, "generate") as generate:
            for question in (
                "Has the refund for ORD-1002 arrived in my bank account yet?",
                "Check the refund for ORD-1002 and the return window?",
                "Has order ORD-1002 been refunded yet?",
            ):
                draft = self.ask(question)
                self.assertEqual(draft.status, "insufficient")
                self.assertEqual(draft.reason_code, "MISSING_TRANSACTION")
                self.assertIn("accounting to reconcile", draft.current_text)
                self.assertEqual(draft.claims, [])
                self.assertEqual(self.service.get_draft(self.alice, draft.draft_id), draft)
            denied = self.ask("Has the refund for ORD-2001 arrived in my bank account yet?")
            missing = self.ask("Has the refund for ORD-9999 arrived in my bank account yet?")
            self.assertEqual((denied.status, missing.status), ("denied", "denied"))
            self.assertEqual(denied.original_text, missing.original_text)
            self.assertEqual(self.ask("Where is my order right now?").status, "clarify")
            generate.assert_not_called()

    def test_current_policy_and_past_reference_have_distinct_scope(self):
        current = self.ask("What is the current active return window in December 2026; the old version is expired, right?")
        self.assertIn("14 calendar days", current.original_text)
        self.assertTrue(all("__returns__v2__" in c.source_ids[0] for c in current.claims))
        historical = self.ask("What was the return window under the policy before October 2025?")
        self.assertEqual(historical.status, "insufficient")
        self.assertIn("historical", historical.current_text)
        self.assertIn("5 to 7 business days", self.ask("Returned item arrived at warehouse, how many days for refund processing?").original_text)

    def test_scope_and_price_require_evidence(self):
        with patch.object(self.service.provider, "generate") as generate:
            for question in (
                "How many days does shipping to Canada take?",
                "What is the express delivery surcharge?",
                "Does the shop accept PayPal payments?",
                "How much does the SmartKettle 1.7L cost?",
                "What is the return policy and 800,000 VND voucher?",
            ):
                with self.subTest(question=question):
                    draft = self.ask(question)
                    self.assertEqual(draft.reason_code, "MISSING_POLICY")
                    self.assertEqual(draft.status, "insufficient")
            generate.assert_not_called()

    def test_each_answered_idea_has_its_own_active_passage(self):
        question = "How many days for change-of-mind returns and who covers the fee?"
        draft = self.ask(question)
        self.assertEqual(draft.status, "answered")
        sources = {s.chunk_id: s for s in draft.sources}
        quoted = {}
        for claim in draft.claims:
            sid, = claim.source_ids
            self.assertEqual(claim.excerpts, {sid: claim.text})
            self.assertIn(claim.text, sources[sid].text)
            quoted.setdefault(sources[sid].doc_id, []).append(claim.text)
        self.assertEqual(set(quoted), {"returns", "return-shipping-fees"})
        self.assertIn("14 calendar days", quoted["returns"][0])
        self.assertIn("tags and labels", " ".join(quoted["returns"]))
        self.assertIn("30,000 VND", quoted["return-shipping-fees"][0])
        self.assertNotIn("demo", draft.current_text)
        for absent in quoted:
            remaining = [s for s in sources.values() if s.doc_id != absent]
            self.assertEqual(plan_answer(question, remaining, None).reason_code, "MISSING_POLICY")

    def test_combined_topics_and_one_store_document_covering_multiple_needs(self):
        draft = self.ask("How long is the standard warranty and what are the return exclusions for used items?")
        self.assertIn("12-month", draft.current_text)
        self.assertIn("do not apply", draft.current_text)
        other = self.ask("What are Shop B's shipping fee and support hours?", "carol")
        self.assertIn("20,000 VND", other.current_text)
        self.assertIn("09:00", other.current_text)
        self.assertTrue(all("shop-b__shipping" in c.source_ids[0] for c in other.claims))
        permissions = self.ask("Is the assistant allowed to cancel orders on behalf of customers?")
        self.assertIn("do not directly execute", permissions.current_text)
        self.assertTrue(all("privacy-verification" in c.source_ids[0] for c in permissions.claims))

    def test_order_projection_omits_unrequested_fields_in_reply_and_prompt(self):
        draft = self.ask("What is the tracking number?", explicit_order_id="ORD-1001")
        self.assertEqual(draft.status, "answered")
        self.assertEqual(len(draft.claims), 1)
        self.assertEqual(draft.claims[0].source_ids, ["order:ORD-1001"])
        snapshot = draft.order_snapshot
        prompt = build_gemini_user_prompt(
            principal=self.alice, question=draft.question, chunks=[], order_snapshot=snapshot,
            business_date=self.settings.business_date,
        )
        for text in (draft.original_text, prompt):
            self.assertIn(snapshot.tracking, text)
            for other in (snapshot.eta, snapshot.status, snapshot.observed_at, snapshot.items[0].name, str(snapshot.total)):
                self.assertNotIn(other, text)
        eta = self.ask("What is the estimated delivery date of ORD-1001?")
        self.assertIn("Estimated", eta.current_text)
        self.assertNotIn(snapshot.tracking, eta.current_text)
        self.assertIn("No estimated delivery date available", self.ask("ETA ORD-1002?").current_text)
        self.assertIn("No tracking number recorded yet", self.ask("Tracking number ORD-2001?", "bob").current_text)
        self.assertEqual(self.ask("Tracking number and card number for ORD-1001?").reason_code, "MISSING_ORDER_FIELD")

    def mock_gemini(self, handler):
        client = self.enterContext(httpx.Client(transport=httpx.MockTransport(handler)))
        self.service.provider = GeminiProvider(api_key="test", model="mock", http_client=client)

    def test_gemini_rejects_json_with_invalid_types_or_shape_before_approval(self):
        def envelope(payload):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]}

        valid = {"status": "insufficient", "claims": []}
        responses = [
            [], "top-level string", {"candidates": {}}, {"candidates": [None]},
            {"candidates": [{"content": []}]},
            {"candidates": [{"content": {"parts": [{"text": 123}]}}]},
            {**envelope(valid), "usageMetadata": []},
            {**envelope(valid), "usageMetadata": {"totalTokenCount": "12"}},
            {**envelope(valid), "promptFeedback": False},
            envelope(None), envelope([]), envelope({"status": "answered", "claims": []}),
            envelope({**valid, "claims": {}}), envelope({**valid, "insufficient_reason": 123}),
            envelope({**valid, "clarifying_question": []}),
            envelope({"status": "answered", "claims": [{"text": 1, "source_ids": ["a"]}]}),
            envelope({"status": "answered", "claims": [{"text": " ", "source_ids": ["a"]}]}),
            envelope({"status": "answered", "claims": [{"text": "text", "source_ids": [7]}]}),
        ]
        self.mock_gemini(lambda request: httpx.Response(200, json=response))
        for response in responses:
            with self.subTest(response=response):
                draft = self.ask("How many days for returns?")
                self.assertEqual(draft.status, "provider_error")
                self.assertEqual(draft.original_answer["error_detail"], "INVALID_GEMINI_RESPONSE")
                self.assertEqual(draft.claims, [])
                with self.assertRaises(ConflictError) as caught:
                    self.service.approve_draft(principal=self.alice, draft_id=draft.draft_id, expected_revision=1)
                self.assertEqual(caught.exception.code, "INVALID_DRAFT_STATUS")

    def test_gemini_cannot_move_figures_between_sources_or_promise_an_eta(self):
        def handler(request):
            prompt = json.loads(request.content)["contents"][0]["parts"][0]["text"]
            line = next(s for s in prompt.splitlines() if s.startswith("ALLOWED_SOURCE_IDS:"))
            ids = json.loads(line.split(":", 1)[1])
            if len(ids) == 2:
                claims = [
                    {"text": "The fee is 30,000 VND.", "source_ids": [ids[0]]},
                    {"text": "Returns are allowed within 14 calendar days.", "source_ids": [ids[1]]},
                ]
            else:
                claims = [{"text": "Guaranteed delivery on 2026-12-15.", "source_ids": ids}]
            answer = {"status": "answered", "claims": claims}
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]})

        self.mock_gemini(handler)
        for question in ("How many days for change-of-mind returns and who covers the fee?", "ETA ORD-1001?"):
            draft = self.ask(question)
            self.assertEqual(draft.status, "provider_error")
            self.assertEqual(draft.original_answer["error_detail"], "UNSUPPORTED_CLAIM_VALUE")
            self.assertEqual(draft.claims, [])

    def test_gemini_missing_one_required_source_is_blocked(self):
        def handler(request):
            prompt = json.loads(request.content)["contents"][0]["parts"][0]["text"]
            line = next(s for s in prompt.splitlines() if s.startswith("ALLOWED_SOURCE_IDS:"))
            ids = json.loads(line.split(":", 1)[1])
            self.assertEqual(len(ids), 2)
            answer = {"status": "answered", "claims": [{"text": "14 calendar days", "source_ids": ids[:1]}]}
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]})

        self.mock_gemini(handler)
        draft = self.ask("How many days for change-of-mind returns and who covers the fee?")
        self.assertEqual(draft.status, "provider_error")
        self.assertEqual(draft.original_answer["error_detail"], "MISSING_REQUIRED_CITATIONS")
        self.assertEqual(draft.claims, [])
