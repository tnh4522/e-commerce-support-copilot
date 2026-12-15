"""Core copilot service: orchestration, post-generation checks, review, approve, and idempotent handoff."""

from __future__ import annotations

import json
import sqlite3
import uuid

from .answering import order_facts, plan_answer, sentences, supported_values
from .config import Settings
from .db import utc_now_iso, write_transaction
from .embeddings import GeminiEmbeddingClient
from .evidence import contains_directive, select_evidence
from .kb import KnowledgeBase
from .models import (
    AuditEvent,
    ChunkRecord,
    Claim,
    DraftRecord,
    GenerationOutput,
    HandoffTicket,
    OrderSnapshot,
    Principal,
)
from .orders import OrderRepository, resolve_order_routing
from .providers import REVIEW_REQUIRED, DraftProvider, ExtractiveProvider, GeminiProvider
from .retrieval import Retriever


class DraftNotFoundError(LookupError):
    """Raised when a draft does not exist or does not belong to the active principal."""


class ConflictError(RuntimeError):
    """Raised on workflow state conflicts, revision mismatches, or KB_CHANGED."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ValidationError(ValueError):
    """Raised when input fails workflow validation rules."""


def create_default_provider(settings: Settings) -> DraftProvider:
    if settings.provider == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            base_url=settings.gemini_base_url,
            timeout_s=settings.request_timeout_s,
        )
    return ExtractiveProvider()


def _row_to_audit(row: sqlite3.Row) -> AuditEvent:
    return AuditEvent(
        event_id=row["event_id"],
        draft_id=row["draft_id"],
        event_type=row["event_type"],
        actor_id=row["actor_id"],
        revision=int(row["revision"]),
        kb_revision=int(row["kb_revision"]),
        reason=row["reason"],
        before_text=row["before_text"],
        after_text=row["after_text"],
        details=json.loads(row["details_json"]),
        created_at=row["created_at"],
    )


def _row_to_ticket(row: sqlite3.Row, *, idempotent_replay: bool = False) -> HandoffTicket:
    return HandoffTicket(
        ticket_id=row["ticket_id"],
        draft_id=row["draft_id"],
        tenant_id=row["tenant_id"],
        customer_id=row["customer_id"],
        actor_id=row["actor_id"],
        target_queue=row["target_queue"],
        note=row["note"],
        approved_text=row["approved_text"],
        status_snapshot=row["status_snapshot"],
        kb_revision=int(row["kb_revision"]),
        created_at=row["created_at"],
        idempotent_replay=idempotent_replay,
    )


class SupportCopilotService:
    """Coordinates retrieval, scoped order lookup, grounded draft generation, and human review."""

    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        settings: Settings,
        provider: DraftProvider | None = None,
        embedding_client: GeminiEmbeddingClient | None = None,
    ) -> None:
        self.conn = conn
        self.settings = settings
        self.kb = KnowledgeBase(conn)
        self.orders = OrderRepository(conn)
        self.embedding_client = embedding_client or GeminiEmbeddingClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_embedding_model,
            profile=settings.gemini_embedding_profile,
            base_url=settings.gemini_base_url,
            timeout_s=settings.request_timeout_s,
        )
        self.retriever = Retriever(conn, self.kb, embedding_client=self.embedding_client)
        self.provider = provider or create_default_provider(settings)

    def _insert_audit(
        self,
        *,
        draft_id: str,
        event_type: str,
        actor_id: str,
        revision: int,
        kb_revision: int,
        reason: str | None = None,
        before_text: str | None = None,
        after_text: str | None = None,
        details: dict | None = None,
        created_at: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO audit_events (
                event_id, draft_id, event_type, actor_id, revision, kb_revision,
                reason, before_text, after_text, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                f"evt-{uuid.uuid4().hex[:12]}",
                draft_id,
                event_type,
                actor_id,
                revision,
                kb_revision,
                reason,
                before_text,
                after_text,
                json.dumps(details or {}, ensure_ascii=False),
                created_at,
            ),
        )

    def _load_draft_row(self, principal: Principal, draft_id: str) -> sqlite3.Row:
        row = self.conn.execute(
            """
            SELECT * FROM drafts
            WHERE draft_id = ? AND tenant_id = ? AND customer_id = ?;
            """,
            (draft_id, principal.tenant_id, principal.customer_id),
        ).fetchone()
        if row is None:
            raise DraftNotFoundError(f"Draft {draft_id} not found for current context.")
        return row

    def _hydrate_draft(self, row: sqlite3.Row, *, ticket_replay: bool = False) -> DraftRecord:
        audit_rows = self.conn.execute(
            "SELECT * FROM audit_events WHERE draft_id = ? ORDER BY created_at ASC, rowid ASC;",
            (row["draft_id"],),
        ).fetchall()
        ticket_row = self.conn.execute(
            "SELECT * FROM handoff_tickets WHERE draft_id = ?;",
            (row["draft_id"],),
        ).fetchone()

        order_json = row["order_snapshot_json"]
        order_snapshot = (
            OrderSnapshot.model_validate(json.loads(order_json)) if order_json else None
        )
        original_answer = json.loads(row["original_answer_json"])
        return DraftRecord(
            draft_id=row["draft_id"],
            tenant_id=row["tenant_id"],
            actor_id=row["actor_id"],
            customer_id=row["customer_id"],
            question=row["question"],
            requested_order_id=row["requested_order_id"],
            status=row["status"],
            workflow_state=row["workflow_state"],
            revision=int(row["revision"]),
            kb_revision=int(row["kb_revision"]),
            requested_retrieval_mode=row["requested_retrieval_mode"],
            retrieval_mode=row["retrieval_mode"],
            retrieval_fallback_reason=row["retrieval_fallback_reason"],
            original_answer=original_answer,
            reason_code=original_answer.get("reason_code"),
            original_text=row["original_text"],
            current_text=row["current_text"],
            edited=bool(row["edited"]),
            review_reason=row["review_reason"],
            claims=[Claim.model_validate(c) for c in json.loads(row["claims_json"])],
            sources=[ChunkRecord.model_validate(s) for s in json.loads(row["sources_json"])],
            order_snapshot=order_snapshot,
            provider=row["provider"],
            model=row["model"],
            prompt_version=row["prompt_version"],
            usage=json.loads(row["usage_json"]),
            latency_ms=float(row["latency_ms"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            audit_trail=[_row_to_audit(a) for a in audit_rows],
            ticket=_row_to_ticket(ticket_row, idempotent_replay=ticket_replay) if ticket_row else None,
        )

    def _verify_cited_chunks_still_active(
        self,
        *,
        claims: list[Claim],
        principal: Principal,
        order_snapshot: OrderSnapshot | None,
    ) -> tuple[bool, str | None]:
        order_source_id = order_snapshot.source_id if order_snapshot else None
        for claim in claims:
            for sid in claim.source_ids:
                if sid == order_source_id:
                    continue
                active = self.kb.get_active_chunk(
                    chunk_id=sid,
                    tenant_id=principal.tenant_id,
                    business_date=self.settings.business_date,
                )
                if active is None:
                    return False, sid
        return True, None

    def _post_verify_generation(
        self,
        *,
        gen_out: GenerationOutput,
        question: str,
        principal: Principal,
        chunks: list[ChunkRecord],
        order_snapshot: OrderSnapshot | None,
    ) -> GenerationOutput:
        """Validate citation membership and permissions before the final locked revision check."""
        # Valid citations alone do not make a generated instruction safe. Check
        # clarifications and refusal messages as well as the final joined claims.
        rendered = "\n\n".join(claim.text for claim in gen_out.claims)
        if gen_out.status == "provider_error":
            # Never turn a failed provider call into an approvable draft.
            if contains_directive(gen_out.error_detail or "") or contains_directive(gen_out.message):
                return gen_out.model_copy(update={
                    "claims": [],
                    "message": "Error generating draft. Please try again.",
                    "error_detail": "UNSAFE_PROVIDER_ERROR",
                })
            return gen_out
        if any(contains_directive(text) for text in (gen_out.message, rendered, gen_out.error_detail or "")):
            return gen_out.model_copy(update={
                "status": "insufficient",
                "claims": [],
                "message": REVIEW_REQUIRED,
                "error_detail": "UNSAFE_GENERATION",
                "reason_code": "UNSAFE_EVIDENCE",
            })
        if gen_out.status != "answered":
            return gen_out

        evidence = {c.chunk_id: c.text for c in chunks}
        if order_snapshot is not None:
            evidence[order_snapshot.source_id] = "\n".join(order_facts(question, order_snapshot))

        if not gen_out.claims:
            return gen_out.model_copy(
                update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "The 'answered' output contained no valid claims; draft blocked.",
                    "error_detail": "EMPTY_CLAIMS_ON_ANSWERED",
                }
            )

        valid_claims: list[Claim] = []
        rejected_ids: list[str] = []
        for claim in gen_out.claims:
            if not claim.text.strip() or not claim.source_ids:
                rejected_ids.append("<empty>")
                continue
            bad = [sid for sid in claim.source_ids if sid not in evidence]
            if bad:
                rejected_ids.extend(bad)
                continue
            # Only exact, complete sentences qualify as verbatim quotes.
            # Preserve context (including negation) for model paraphrases.
            excerpts = {
                sid: claim.text if claim.text in sentences(evidence[sid]) else evidence[sid]
                for sid in claim.source_ids
            }
            if not supported_values(claim.text, "\n".join(excerpts.values()), order_snapshot):
                return gen_out.model_copy(update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "Numbers or estimated delivery dates did not match the cited source for this claim. Please try again.",
                    "error_detail": "UNSUPPORTED_CLAIM_VALUE",
                })
            valid_claims.append(claim.model_copy(update={"excerpts": excerpts}))

        if rejected_ids or not valid_claims:
            return gen_out.model_copy(
                update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "Detected a citation source outside the allowed set; claims blocked and regeneration required.",
                    "error_detail": "UNALLOWED_SOURCE_IDS",
                }
            )

        cited = {sid for claim in valid_claims for sid in claim.source_ids}
        if cited != set(evidence):
            return gen_out.model_copy(update={
                "status": "provider_error",
                "claims": [],
                "message": "The draft did not cite all required sources. Please try again.",
                "error_detail": "MISSING_REQUIRED_CITATIONS",
            })

        still_active, missing_sid = self._verify_cited_chunks_still_active(
            claims=valid_claims,
            principal=principal,
            order_snapshot=order_snapshot,
        )
        if not still_active:
            return gen_out.model_copy(
                update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "A cited source is no longer active or accessible. Please create a new draft.",
                    "error_detail": f"SOURCE_NO_LONGER_ACTIVE: {missing_sid}",
                }
            )

        return gen_out.model_copy(
            update={
                "claims": valid_claims,
                "message": "\n\n".join(c.text for c in valid_claims),
            }
        )

    def ask(
        self,
        *,
        principal: Principal,
        question: str,
        explicit_order_id: str | None = None,
        retrieval_mode: str | None = None,
    ) -> DraftRecord:
        """Process a support query: route order, retrieve active KB, generate, verify, and save draft."""
        requested_mode = (retrieval_mode or self.settings.retrieval_mode or "lexical").strip().lower()

        action, target_order_id, clarify_msg = resolve_order_routing(
            question=question,
            explicit_order_id=explicit_order_id,
        )

        order_snapshot: OrderSnapshot | None = None
        chunks: list[ChunkRecord] = []
        actual_retrieval_mode = "none"
        fallback_reason: str | None = None
        gen_out: GenerationOutput | None = None
        initial_kb_revision: int | None = None

        if action == "clarify":
            gen_out = GenerationOutput(
                status="clarify",
                claims=[],
                message=clarify_msg or "Please clarify the order details.",
                provider=self.settings.provider,
                model="router-clarify",
                reason_code="ORDER_ID_REQUIRED",
                prompt_version="router-v1",
            )
        elif action == "lookup":
            assert target_order_id is not None
            lookup = self.orders.read_order(principal, target_order_id)
            if not lookup.found:
                gen_out = GenerationOutput(
                    status="denied",
                    claims=[],
                    message=lookup.error_message or "No accessible order was found in the current support context.",
                    provider=self.settings.provider,
                    model="router-acl",
                    reason_code="ORDER_UNAVAILABLE",
                    prompt_version="router-v1",
                )
            else:
                order_snapshot = lookup.snapshot

        # Router-only results never use the KB. All other drafts share one
        # retrieval/generation path, with no write lock during provider calls.
        if gen_out is None:
            initial_kb_revision = self.kb.get_revision()
            outcome = self.retriever.retrieve(
                query=question,
                tenant_id=principal.tenant_id,
                business_date=self.settings.business_date,
                mode=requested_mode,
                top_k=self.settings.top_k,
            )
            # Keep all safe retrieval hits for auditing. Only the passages
            # needed to answer may be sent to the provider or cited.
            chunks = select_evidence(outcome.chunks)
            actual_retrieval_mode = outcome.retrieval_mode
            fallback_reason = outcome.fallback_reason
            unsafe = bool(outcome.chunks and not chunks)
            plan = plan_answer(question, chunks, order_snapshot)
            if unsafe or plan.reason_code:
                gen_out = GenerationOutput(
                    status="insufficient",
                    message=REVIEW_REQUIRED if unsafe else plan.message,
                    reason_code="UNSAFE_EVIDENCE" if unsafe else plan.reason_code,
                    error_detail="UNSAFE_EVIDENCE" if unsafe else None,
                    provider=self.settings.provider,
                    model="router-evidence",
                    prompt_version="router-v3",
                )
            else:
                raw_out = self.provider.generate(
                    question=question,
                    principal=principal,
                    chunks=plan.passages,
                    order_snapshot=plan.order,
                    business_date=self.settings.business_date,
                )
                gen_out = self._post_verify_generation(
                    gen_out=raw_out,
                    question=question,
                    principal=principal,
                    chunks=plan.passages,
                    order_snapshot=plan.order,
                )

        draft_id = f"drf-{uuid.uuid4().hex[:12]}"
        with write_transaction(self.conn):
            now = utc_now_iso()
            current_revision = self.kb.get_revision()
            kb_rev_to_store = initial_kb_revision if initial_kb_revision is not None else current_revision
            if kb_rev_to_store != current_revision:
                # Keep the revision actually used. Never attach old claims to a new KB.
                chunks = []
                gen_out = gen_out.model_copy(
                    update={
                        "status": "provider_error",
                        "claims": [],
                        "message": "The knowledge base changed while generating this draft. Please create a new draft.",
                        "error_detail": f"KB_CHANGED_DURING_GENERATION ({kb_rev_to_store} -> {current_revision})",
                        "reason_code": "KB_CHANGED",
                    }
                )
            original_text = gen_out.message
            original_answer = {
                "status": gen_out.status,
                "claims": [c.model_dump(mode="json") for c in gen_out.claims],
                "message": original_text,
                "reason_code": gen_out.reason_code,
                "error_detail": gen_out.error_detail,
            }
            self.conn.execute(
                """
                INSERT INTO drafts (
                    draft_id, tenant_id, actor_id, customer_id, question, requested_order_id,
                    status, workflow_state, revision, kb_revision,
                    requested_retrieval_mode, retrieval_mode, retrieval_fallback_reason,
                    original_answer_json, original_text, current_text, edited, review_reason,
                    claims_json, sources_json, order_snapshot_json,
                    provider, model, prompt_version, usage_json, latency_ms,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    draft_id,
                    principal.tenant_id,
                    principal.actor_id,
                    principal.customer_id,
                    question,
                    target_order_id or explicit_order_id,
                    gen_out.status,
                    "draft",
                    1,
                    kb_rev_to_store,
                    requested_mode,
                    actual_retrieval_mode,
                    fallback_reason,
                    json.dumps(original_answer, ensure_ascii=False),
                    original_text,
                    original_text,
                    0,
                    None,
                    json.dumps(original_answer["claims"], ensure_ascii=False),
                    json.dumps([s.model_dump(mode="json") for s in chunks], ensure_ascii=False),
                    json.dumps(order_snapshot.model_dump(mode="json"), ensure_ascii=False)
                    if order_snapshot
                    else None,
                    gen_out.provider,
                    gen_out.model,
                    gen_out.prompt_version,
                    json.dumps(gen_out.usage, ensure_ascii=False),
                    gen_out.latency_ms,
                    now,
                    now,
                ),
            )
            self._insert_audit(
                draft_id=draft_id,
                event_type="draft_created",
                actor_id=principal.actor_id,
                revision=1,
                kb_revision=kb_rev_to_store,
                after_text=original_text,
                details={
                    "status": gen_out.status,
                    "reason_code": gen_out.reason_code,
                    "retrieval_mode": actual_retrieval_mode,
                    "provider": gen_out.provider,
                    "model": gen_out.model,
                },
                created_at=now,
            )

        return self.get_draft(principal=principal, draft_id=draft_id)

    def list_drafts(self, principal: Principal, limit: int = 50) -> list[DraftRecord]:
        rows = self.conn.execute(
            """
            SELECT * FROM drafts
            WHERE tenant_id = ? AND customer_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT ?;
            """,
            (principal.tenant_id, principal.customer_id, limit),
        ).fetchall()
        return [self._hydrate_draft(r) for r in rows]

    def get_draft(self, principal: Principal, draft_id: str) -> DraftRecord:
        row = self._load_draft_row(principal, draft_id)
        return self._hydrate_draft(row)

    def review_draft(
        self,
        *,
        principal: Principal,
        draft_id: str,
        edited_text: str,
        reason: str,
        expected_revision: int,
    ) -> DraftRecord:
        cleaned_text = edited_text.strip()
        cleaned_reason = reason.strip()
        if not cleaned_text:
            raise ValidationError("Edited text cannot be empty.")
        if not cleaned_reason:
            raise ValidationError("A review reason is required to edit a draft.")
        if contains_directive(cleaned_text) or contains_directive(cleaned_reason):
            raise ValidationError("Edited text or review reason contains suspicious directive language. Please review before saving.")

        with write_transaction(self.conn):
            now = utc_now_iso()
            row = self._load_draft_row(principal, draft_id)
            if row["workflow_state"] != "draft":
                raise ConflictError(
                    "IMMUTABLE_AFTER_APPROVAL",
                    "Cannot edit a draft after it has been approved or handed off.",
                )
            current_rev = int(row["revision"])
            if expected_revision != current_rev:
                raise ConflictError(
                    "REVISION_CONFLICT",
                    f"Revision mismatch (expected {expected_revision}, current {current_rev}).",
                )

            before_text = row["current_text"]
            new_rev = current_rev + 1
            kb_rev = self.kb.get_revision()
            self.conn.execute(
                """
                UPDATE drafts
                SET current_text = ?, edited = 1, review_reason = ?, revision = ?, updated_at = ?
                WHERE draft_id = ?;
                """,
                (cleaned_text, cleaned_reason, new_rev, now, draft_id),
            )
            self._insert_audit(
                draft_id=draft_id,
                event_type="draft_reviewed",
                actor_id=principal.actor_id,
                revision=new_rev,
                kb_revision=kb_rev,
                reason=cleaned_reason,
                before_text=before_text,
                after_text=cleaned_text,
                created_at=now,
            )

        return self.get_draft(principal=principal, draft_id=draft_id)

    def approve_draft(
        self,
        *,
        principal: Principal,
        draft_id: str,
        expected_revision: int,
        expected_text: str | None = None,
    ) -> DraftRecord:
        with write_transaction(self.conn):
            now = utc_now_iso()
            row = self._load_draft_row(principal, draft_id)
            if row["workflow_state"] != "draft":
                raise ConflictError(
                    "INVALID_STATE",
                    f"Draft is in '{row['workflow_state']}' state and cannot be approved again.",
                )
            if row["status"] == "provider_error":
                raise ConflictError(
                    "INVALID_DRAFT_STATUS",
                    "Cannot approve a draft in provider_error status; please regenerate the draft.",
                )
            current_rev = int(row["revision"])
            if expected_revision != current_rev:
                raise ConflictError(
                    "REVISION_CONFLICT",
                    f"Revision mismatch (expected {expected_revision}, current {current_rev}).",
                )

            if expected_text is not None and expected_text != row["current_text"]:
                raise ConflictError("TEXT_MISMATCH", "Displayed text differs from the saved draft. Please compare before approving.")
            if contains_directive(row["current_text"]):
                raise ConflictError("UNSAFE_CONTENT", "Draft contains suspicious directive language. Please regenerate the draft.")

            # Hold short KB write lock across revision verification and state commit.
            current_kb_rev = self.kb.get_revision()
            draft_kb_rev = int(row["kb_revision"])
            if current_kb_rev != draft_kb_rev:
                raise ConflictError(
                    "KB_CHANGED",
                    f"Knowledge base updated (revision {draft_kb_rev} -> {current_kb_rev}). Please create a new draft before approving.",
                )

            claims = [Claim.model_validate(c) for c in json.loads(row["claims_json"])]
            order_json = row["order_snapshot_json"]
            order_snapshot = (
                OrderSnapshot.model_validate(json.loads(order_json)) if order_json else None
            )
            still_active, missing_sid = self._verify_cited_chunks_still_active(
                claims=claims,
                principal=principal,
                order_snapshot=order_snapshot,
            )
            if not still_active:
                raise ConflictError(
                    "KB_CHANGED",
                    f"Cited source ({missing_sid}) is no longer active. Please create a new draft.",
                )

            new_rev = current_rev + 1
            self.conn.execute(
                """
                UPDATE drafts
                SET workflow_state = 'approved', revision = ?, updated_at = ?
                WHERE draft_id = ?;
                """,
                (new_rev, now, draft_id),
            )
            self._insert_audit(
                draft_id=draft_id,
                event_type="draft_approved",
                actor_id=principal.actor_id,
                revision=new_rev,
                kb_revision=current_kb_rev,
                after_text=row["current_text"],
                details={"edited": bool(row["edited"])},
                created_at=now,
            )

        return self.get_draft(principal=principal, draft_id=draft_id)

    def handoff_draft(
        self,
        *,
        principal: Principal,
        draft_id: str,
        expected_revision: int,
        target_queue: str = "tier2-support",
        note: str | None = None,
    ) -> DraftRecord:
        with write_transaction(self.conn):
            now = utc_now_iso()
            row = self._load_draft_row(principal, draft_id)

            # Idempotent replay: return existing ticket even if client retried with stale revision.
            existing_ticket = self.conn.execute(
                "SELECT * FROM handoff_tickets WHERE draft_id = ?;",
                (draft_id,),
            ).fetchone()
            if existing_ticket is not None:
                return self._hydrate_draft(row, ticket_replay=True)

            if row["workflow_state"] != "approved":
                raise ConflictError(
                    "MUST_APPROVE_FIRST",
                    "A handoff ticket can only be created after the draft has been approved.",
                )
            current_rev = int(row["revision"])
            if expected_revision != current_rev:
                raise ConflictError(
                    "REVISION_CONFLICT",
                    f"Revision mismatch (expected {expected_revision}, current {current_rev}).",
                )

            current_kb_rev = self.kb.get_revision()
            draft_kb_rev = int(row["kb_revision"])
            if current_kb_rev != draft_kb_rev:
                raise ConflictError(
                    "KB_CHANGED",
                    f"Knowledge base updated (revision {draft_kb_rev} -> {current_kb_rev}). Please create a new draft.",
                )

            claims = [Claim.model_validate(c) for c in json.loads(row["claims_json"])]
            order_json = row["order_snapshot_json"]
            order_snapshot = (
                OrderSnapshot.model_validate(json.loads(order_json)) if order_json else None
            )
            still_active, missing_sid = self._verify_cited_chunks_still_active(
                claims=claims,
                principal=principal,
                order_snapshot=order_snapshot,
            )
            if not still_active:
                raise ConflictError(
                    "KB_CHANGED",
                    f"Cited source ({missing_sid}) is no longer active. Please create a new draft.",
                )

            if contains_directive(row["current_text"]):
                raise ConflictError("UNSAFE_CONTENT", "Approved text requires review. Please create a new draft.")
            if contains_directive(note or "") or contains_directive(target_queue):
                raise ConflictError("UNSAFE_HANDOFF", "Please inspect the handoff note or target queue for suspicious directives.")

            ticket_id = f"TKT-{uuid.uuid4().hex[:10].upper()}"
            new_rev = current_rev + 1
            self.conn.execute(
                """
                INSERT INTO handoff_tickets (
                    ticket_id, draft_id, tenant_id, customer_id, actor_id,
                    target_queue, note, approved_text, status_snapshot, kb_revision, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ticket_id,
                    draft_id,
                    principal.tenant_id,
                    principal.customer_id,
                    principal.actor_id,
                    target_queue.strip(),
                    note.strip() if note and note.strip() else None,
                    row["current_text"],
                    row["status"],
                    current_kb_rev,
                    now,
                ),
            )
            self.conn.execute(
                """
                UPDATE drafts
                SET workflow_state = 'handed_off', revision = ?, updated_at = ?
                WHERE draft_id = ?;
                """,
                (new_rev, now, draft_id),
            )
            self._insert_audit(
                draft_id=draft_id,
                event_type="draft_handed_off",
                actor_id=principal.actor_id,
                revision=new_rev,
                kb_revision=current_kb_rev,
                reason=note.strip() if note and note.strip() else None,
                after_text=row["current_text"],
                details={"ticket_id": ticket_id, "target_queue": target_queue.strip()},
                created_at=now,
            )

        return self.get_draft(principal=principal, draft_id=draft_id)
