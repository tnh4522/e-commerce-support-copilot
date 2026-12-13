"""Core copilot service: orchestration, post-generation checks, review, approve, and idempotent handoff."""

from __future__ import annotations

import json
import sqlite3
import uuid

from .config import Settings
from .db import utc_now_iso
from .embeddings import GeminiEmbeddingClient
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
from .providers import DraftProvider, ExtractiveProvider, GeminiProvider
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
            original_answer=json.loads(row["original_answer_json"]),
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
        initial_kb_revision: int,
        principal: Principal,
        chunks: list[ChunkRecord],
        order_snapshot: OrderSnapshot | None,
    ) -> GenerationOutput:
        """Enforce post-generation citation validity, active source permission, and KB freshness."""
        current_kb_rev = self.kb.get_revision()
        if current_kb_rev != initial_kb_revision:
            return gen_out.model_copy(
                update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "Kho kiến thức đã thay đổi trong khi tạo bản nháp. Các claim đã bị hủy, vui lòng tạo bản nháp mới.",
                    "error_detail": f"KB_CHANGED_DURING_GENERATION ({initial_kb_revision} -> {current_kb_rev})",
                }
            )

        if gen_out.status != "answered":
            return gen_out

        allowed_ids = {c.chunk_id for c in chunks}
        if order_snapshot is not None:
            allowed_ids.add(order_snapshot.source_id)

        if not gen_out.claims:
            return gen_out.model_copy(
                update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "Đầu ra 'answered' không chứa claim hợp lệ nào; đã chặn bản nháp.",
                    "error_detail": "EMPTY_CLAIMS_ON_ANSWERED",
                }
            )

        valid_claims: list[Claim] = []
        rejected_ids: list[str] = []
        for claim in gen_out.claims:
            if not claim.text.strip() or not claim.source_ids:
                rejected_ids.append("<empty>")
                continue
            bad = [sid for sid in claim.source_ids if sid not in allowed_ids]
            if bad:
                rejected_ids.extend(bad)
                continue
            valid_claims.append(claim)

        if rejected_ids or not valid_claims:
            return gen_out.model_copy(
                update={
                    "status": "provider_error",
                    "claims": [],
                    "message": "Phát hiện nguồn trích dẫn không thuộc tập cho phép; đã chặn claim và yêu cầu tạo lại bản nháp.",
                    "error_detail": f"UNALLOWED_SOURCE_IDS: {rejected_ids}",
                }
            )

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
                    "message": "Nguồn trích dẫn không còn hiệu lực hoặc quyền xem đã thay đổi. Vui lòng tạo bản nháp mới.",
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
        initial_kb_revision = self.kb.get_revision()

        action, target_order_id, clarify_msg = resolve_order_routing(
            question=question,
            explicit_order_id=explicit_order_id,
        )

        order_snapshot: OrderSnapshot | None = None
        chunks: list[ChunkRecord] = []
        actual_retrieval_mode = "none"
        fallback_reason: str | None = None

        if action == "clarify":
            gen_out = GenerationOutput(
                status="clarify",
                claims=[],
                message=clarify_msg or "Vui lòng làm rõ thông tin đơn hàng.",
                provider=self.settings.provider,
                model="router-clarify",
                prompt_version="router-v1",
            )
        elif action == "lookup":
            assert target_order_id is not None
            lookup = self.orders.read_order(principal, target_order_id)
            if not lookup.found:
                gen_out = GenerationOutput(
                    status="denied",
                    claims=[],
                    message=lookup.error_message or "Không tìm thấy đơn hàng được phép xem trong ngữ cảnh hiện tại.",
                    provider=self.settings.provider,
                    model="router-acl",
                    prompt_version="router-v1",
                )
            else:
                order_snapshot = lookup.snapshot
                outcome = self.retriever.retrieve(
                    query=question,
                    tenant_id=principal.tenant_id,
                    business_date=self.settings.business_date,
                    mode=requested_mode,
                    top_k=self.settings.top_k,
                )
                chunks = outcome.chunks
                actual_retrieval_mode = outcome.retrieval_mode
                fallback_reason = outcome.fallback_reason
                raw_out = self.provider.generate(
                    question=question,
                    principal=principal,
                    chunks=chunks,
                    order_snapshot=order_snapshot,
                    business_date=self.settings.business_date,
                )
                gen_out = self._post_verify_generation(
                    gen_out=raw_out,
                    initial_kb_revision=initial_kb_revision,
                    principal=principal,
                    chunks=chunks,
                    order_snapshot=order_snapshot,
                )
        else:
            outcome = self.retriever.retrieve(
                query=question,
                tenant_id=principal.tenant_id,
                business_date=self.settings.business_date,
                mode=requested_mode,
                top_k=self.settings.top_k,
            )
            chunks = outcome.chunks
            actual_retrieval_mode = outcome.retrieval_mode
            fallback_reason = outcome.fallback_reason
            raw_out = self.provider.generate(
                question=question,
                principal=principal,
                chunks=chunks,
                order_snapshot=None,
                business_date=self.settings.business_date,
            )
            gen_out = self._post_verify_generation(
                gen_out=raw_out,
                initial_kb_revision=initial_kb_revision,
                principal=principal,
                chunks=chunks,
                order_snapshot=None,
            )

        now = utc_now_iso()
        draft_id = f"drf-{uuid.uuid4().hex[:12]}"
        original_answer = {
            "status": gen_out.status,
            "claims": [c.model_dump(mode="json") for c in gen_out.claims],
            "message": gen_out.message,
            "error_detail": gen_out.error_detail,
        }
        original_text = gen_out.message
        kb_rev_to_store = self.kb.get_revision()

        self.conn.execute("BEGIN IMMEDIATE;")
        try:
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
                    json.dumps([c.model_dump(mode="json") for c in gen_out.claims], ensure_ascii=False),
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
                    "retrieval_mode": actual_retrieval_mode,
                    "provider": gen_out.provider,
                    "model": gen_out.model,
                },
                created_at=now,
            )
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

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
            raise ValidationError("Nội dung chỉnh sửa không được để trống.")
        if not cleaned_reason:
            raise ValidationError("Bắt buộc nhập lý do chỉnh sửa bản nháp.")

        now = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            row = self._load_draft_row(principal, draft_id)
            if row["workflow_state"] != "draft":
                raise ConflictError(
                    "IMMUTABLE_AFTER_APPROVAL",
                    "Không thể chỉnh sửa bản nháp sau khi đã duyệt hoặc đã chuyển xử lý.",
                )
            current_rev = int(row["revision"])
            if expected_revision != current_rev:
                raise ConflictError(
                    "REVISION_CONFLICT",
                    f"Revision không khớp (kỳ vọng {expected_revision}, hiện tại {current_rev}).",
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
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return self.get_draft(principal=principal, draft_id=draft_id)

    def approve_draft(
        self,
        *,
        principal: Principal,
        draft_id: str,
        expected_revision: int,
    ) -> DraftRecord:
        now = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            row = self._load_draft_row(principal, draft_id)
            if row["workflow_state"] != "draft":
                raise ConflictError(
                    "INVALID_STATE",
                    f"Bản nháp đang ở trạng thái '{row['workflow_state']}', không thể duyệt lại.",
                )
            if row["status"] == "provider_error":
                raise ConflictError(
                    "INVALID_DRAFT_STATUS",
                    "Không thể duyệt bản nháp đang ở trạng thái provider_error; vui lòng tạo lại bản nháp.",
                )
            current_rev = int(row["revision"])
            if expected_revision != current_rev:
                raise ConflictError(
                    "REVISION_CONFLICT",
                    f"Revision không khớp (kỳ vọng {expected_revision}, hiện tại {current_rev}).",
                )

            # Hold short KB write lock across revision verification and state commit.
            current_kb_rev = self.kb.get_revision()
            draft_kb_rev = int(row["kb_revision"])
            if current_kb_rev != draft_kb_rev:
                raise ConflictError(
                    "KB_CHANGED",
                    f"Kho kiến thức đã cập nhật (revision {draft_kb_rev} -> {current_kb_rev}). Vui lòng tạo bản nháp mới trước khi duyệt.",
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
                    f"Nguồn trích dẫn ({missing_sid}) không còn hiệu lực. Vui lòng tạo bản nháp mới.",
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
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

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
        now = utc_now_iso()
        self.conn.execute("BEGIN IMMEDIATE;")
        try:
            row = self._load_draft_row(principal, draft_id)

            # Idempotent replay: return existing ticket even if client retried with stale revision.
            existing_ticket = self.conn.execute(
                "SELECT * FROM handoff_tickets WHERE draft_id = ?;",
                (draft_id,),
            ).fetchone()
            if existing_ticket is not None:
                self.conn.execute("COMMIT;")
                hydrated = self._hydrate_draft(row, ticket_replay=True)
                return hydrated

            if row["workflow_state"] != "approved":
                raise ConflictError(
                    "MUST_APPROVE_FIRST",
                    "Chỉ được tạo phiếu chuyển xử lý sau khi bản nháp đã được duyệt (approved).",
                )
            current_rev = int(row["revision"])
            if expected_revision != current_rev:
                raise ConflictError(
                    "REVISION_CONFLICT",
                    f"Revision không khớp (kỳ vọng {expected_revision}, hiện tại {current_rev}).",
                )

            current_kb_rev = self.kb.get_revision()
            draft_kb_rev = int(row["kb_revision"])
            if current_kb_rev != draft_kb_rev:
                raise ConflictError(
                    "KB_CHANGED",
                    f"Kho kiến thức đã cập nhật (revision {draft_kb_rev} -> {current_kb_rev}). Vui lòng tạo bản nháp mới.",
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
                    f"Nguồn trích dẫn ({missing_sid}) không còn hiệu lực. Vui lòng tạo bản nháp mới.",
                )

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
            self.conn.execute("COMMIT;")
        except Exception:
            self.conn.execute("ROLLBACK;")
            raise

        return self.get_draft(principal=principal, draft_id=draft_id)
