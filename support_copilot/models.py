"""Pydantic domain and API models."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

GenerationStatus = Literal["answered", "insufficient", "clarify", "denied", "provider_error"]
WorkflowState = Literal["draft", "approved", "handed_off"]
EmbeddingProfile = Literal["prefix", "task_type"]


class Principal(BaseModel):
    """Authenticated support session identity derived by the server."""

    context_id: str
    actor_id: str
    tenant_id: str
    customer_id: str
    display_name: str


class DocumentInput(BaseModel):
    """Input document metadata + content for KB ingestion/upsert."""

    doc_id: str
    version: int = Field(ge=1)
    tenant_id: str
    title: str
    locale: str = "en"
    status: Literal["published", "draft", "deleted"] = "published"
    effective_from: str
    effective_to: str | None = None
    content: str


class DocumentMeta(BaseModel):
    """Public metadata for an active knowledge base document."""

    doc_id: str
    version: int
    tenant_id: str
    title: str
    locale: str
    status: str
    effective_from: str
    effective_to: str | None = None
    content_hash: str


class ChunkRecord(BaseModel):
    """A single indexed text chunk from a versioned document."""

    chunk_id: str
    doc_id: str
    version: int
    tenant_id: str
    title: str
    locale: str
    status: str
    effective_from: str
    effective_to: str | None = None
    chunk_index: int
    content_hash: str
    text: str
    score: float | None = None
    is_excerpt: bool = False


class RetrievalOutcome(BaseModel):
    """Result of policy retrieval including mode and fallback audit info."""

    chunks: list[ChunkRecord]
    requested_mode: str
    retrieval_mode: str
    fallback_reason: str | None = None


class OrderItem(BaseModel):
    """Line item in a scoped order snapshot."""

    sku: str
    name: str
    qty: int
    unit_price: int


class OrderSnapshot(BaseModel):
    """Allowlisted read-only order fields returned to caller/model."""

    source_id: str
    order_id: str
    status: str
    items: list[OrderItem]
    total: int
    currency: str
    tracking: str | None = None
    eta: str | None = None
    eta_is_estimate: bool = True
    updated_at: str
    observed_at: str


class OrderLookupResult(BaseModel):
    """Outcome of scoped order tool execution."""

    found: bool
    snapshot: OrderSnapshot | None = None
    error_message: str | None = None


class Claim(BaseModel):
    """A grounded answer statement linked to allowed source IDs."""

    text: str
    source_ids: list[str] = Field(min_length=1)
    # Filled by the server from the exact passages supplied to the provider.
    excerpts: dict[str, str] = Field(default_factory=dict)


class GenerationOutput(BaseModel):
    """Structured output returned by a generation provider."""

    status: GenerationStatus
    claims: list[Claim] = Field(default_factory=list)
    message: str = ""
    provider: str = "extractive"
    model: str = "extractive-baseline"
    prompt_version: str = "extractive-v1"
    usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float = 0.0
    error_detail: str | None = None
    reason_code: str | None = None


class AuditEvent(BaseModel):
    """Immutable audit log entry for draft lifecycle actions."""

    event_id: str
    draft_id: str
    event_type: str
    actor_id: str
    revision: int
    kb_revision: int
    reason: str | None = None
    before_text: str | None = None
    after_text: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class HandoffTicket(BaseModel):
    """Local idempotent handoff ticket created after draft approval."""

    ticket_id: str
    draft_id: str
    tenant_id: str
    customer_id: str
    actor_id: str
    target_queue: str
    note: str | None = None
    approved_text: str
    status_snapshot: str
    kb_revision: int
    created_at: str
    idempotent_replay: bool = False


class DraftRecord(BaseModel):
    """Full support copilot draft record with sources, audit, and ticket."""

    draft_id: str
    tenant_id: str
    actor_id: str
    customer_id: str
    question: str
    requested_order_id: str | None = None
    status: GenerationStatus
    reason_code: str | None = None
    workflow_state: WorkflowState
    revision: int
    kb_revision: int
    requested_retrieval_mode: str
    retrieval_mode: str
    retrieval_fallback_reason: str | None = None
    original_answer: dict[str, Any]
    original_text: str
    current_text: str
    edited: bool
    review_reason: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    sources: list[ChunkRecord] = Field(default_factory=list)
    order_snapshot: OrderSnapshot | None = None
    provider: str
    model: str
    prompt_version: str
    usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float = 0.0
    created_at: str
    updated_at: str
    audit_trail: list[AuditEvent] = Field(default_factory=list)
    ticket: HandoffTicket | None = None


class AskRequest(BaseModel):
    """Request payload for /api/ask. Rejects client-injected tenant/customer fields."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=4000)
    order_id: str | None = Field(default=None, max_length=64)
    retrieval_mode: Literal["lexical", "hybrid"] | None = None


class ReviewRequest(BaseModel):
    """Request payload for human review edit."""

    model_config = ConfigDict(extra="forbid")

    edited_text: str = Field(min_length=1, max_length=12000)
    reason: str = Field(min_length=1, max_length=1000)
    expected_revision: int = Field(ge=1)


class ApproveRequest(BaseModel):
    """Request payload for approving a draft."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    # Older API clients only send a revision. The editor also sends exactly what is visible.
    expected_text: str | None = None


class HandoffRequest(BaseModel):
    """Request payload for idempotent local handoff ticket creation."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    target_queue: str = Field(default="tier2-support", min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=1000)
