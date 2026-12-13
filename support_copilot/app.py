"""FastAPI server exposing the E-commerce Support Copilot REST API and UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import DEMO_PRINCIPALS, Settings, resolve_principal
from .db import connect_db, ensure_seeded
from .embeddings import GeminiEmbeddingClient
from .models import (
    ApproveRequest,
    AskRequest,
    ChunkRecord,
    DocumentMeta,
    DraftRecord,
    HandoffRequest,
    OrderSnapshot,
    Principal,
    ReviewRequest,
)
from .providers import DraftProvider
from .service import (
    ConflictError,
    DraftNotFoundError,
    SupportCopilotService,
    ValidationError,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


class _AppContainer:
    def __init__(
        self,
        settings: Settings,
        provider: DraftProvider | None,
        embedding_client: GeminiEmbeddingClient | None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.embedding_client = embedding_client
        self.conn: sqlite3.Connection | None = None
        self.service: SupportCopilotService | None = None

    def get_service(self) -> SupportCopilotService:
        if self.conn is None or self.service is None:
            self.conn = connect_db(self.settings.db_path)
            ensure_seeded(self.conn, self.settings.corpus_path, self.settings.orders_path)
            self.service = SupportCopilotService(
                conn=self.conn,
                settings=self.settings,
                provider=self.provider,
                embedding_client=self.embedding_client,
            )
        return self.service

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
            self.service = None


def create_app(
    settings: Settings | None = None,
    *,
    provider: DraftProvider | None = None,
    embedding_client: GeminiEmbeddingClient | None = None,
) -> FastAPI:
    """Create a configured FastAPI application instance."""
    resolved_settings = settings or Settings.from_env()
    container = _AppContainer(resolved_settings, provider, embedding_client)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        container.get_service()
        try:
            yield
        finally:
            container.close()

    api = FastAPI(
        title="E-commerce Support Copilot",
        version="0.1.0",
        lifespan=lifespan,
    )
    api.state.container = container

    if STATIC_DIR.exists():
        api.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def get_svc() -> SupportCopilotService:
        return container.get_service()

    def get_principal(
        x_demo_context: str | None = Header(default="alice", alias="X-Demo-Context"),
    ) -> Principal:
        try:
            return resolve_principal(x_demo_context)
        except KeyError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": "INVALID_CONTEXT", "message": str(exc)},
            ) from exc

    @api.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @api.get("/api/health")
    def health(svc: SupportCopilotService = Depends(get_svc)) -> dict:
        return {
            "status": "ok",
            "business_date": svc.settings.business_date,
            "kb_revision": svc.kb.get_revision(),
            "provider": svc.settings.provider,
            "retrieval_mode": svc.settings.retrieval_mode,
        }

    @api.get("/api/demo-contexts", response_model=list[Principal])
    def list_demo_contexts() -> list[Principal]:
        return list(DEMO_PRINCIPALS.values())

    @api.get("/api/knowledge", response_model=list[DocumentMeta])
    def list_knowledge(
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> list[DocumentMeta]:
        return svc.kb.list_active_documents(
            tenant_id=principal.tenant_id,
            business_date=svc.settings.business_date,
        )

    @api.get("/api/sources/{chunk_id}", response_model=ChunkRecord)
    def get_source_chunk(
        chunk_id: str,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> ChunkRecord:
        chunk = svc.kb.get_active_chunk(
            chunk_id=chunk_id,
            tenant_id=principal.tenant_id,
            business_date=svc.settings.business_date,
        )
        if chunk is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "SOURCE_NOT_FOUND",
                    "message": "Không tìm thấy đoạn nguồn còn hiệu lực trong phạm vi cửa hàng hiện tại.",
                },
            )
        return chunk

    @api.get("/api/orders/{order_id}", response_model=OrderSnapshot)
    def get_order(
        order_id: str,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> OrderSnapshot:
        res = svc.orders.read_order(principal=principal, order_id=order_id)
        if not res.found or res.snapshot is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "ORDER_NOT_FOUND",
                    "message": res.error_message
                    or "Không tìm thấy đơn hàng được phép xem trong ngữ cảnh hiện tại.",
                },
            )
        return res.snapshot

    @api.post("/api/ask", response_model=DraftRecord)
    def ask_copilot(
        body: AskRequest,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> DraftRecord:
        return svc.ask(
            principal=principal,
            question=body.question,
            explicit_order_id=body.order_id,
            retrieval_mode=body.retrieval_mode,
        )

    @api.get("/api/drafts", response_model=list[DraftRecord])
    def list_drafts(
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> list[DraftRecord]:
        return svc.list_drafts(principal=principal)

    @api.get("/api/drafts/{draft_id}", response_model=DraftRecord)
    def get_draft(
        draft_id: str,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> DraftRecord:
        try:
            return svc.get_draft(principal=principal, draft_id=draft_id)
        except DraftNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "DRAFT_NOT_FOUND", "message": str(exc)},
            ) from exc

    @api.patch("/api/drafts/{draft_id}/review", response_model=DraftRecord)
    def review_draft(
        draft_id: str,
        body: ReviewRequest,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> DraftRecord:
        try:
            return svc.review_draft(
                principal=principal,
                draft_id=draft_id,
                edited_text=body.edited_text,
                reason=body.reason,
                expected_revision=body.expected_revision,
            )
        except DraftNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "DRAFT_NOT_FOUND", "message": str(exc)},
            ) from exc
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail={"error": "VALIDATION_ERROR", "message": str(exc)},
            ) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": {"error": exc.code, "message": exc.message}},
            )

    @api.post("/api/drafts/{draft_id}/approve", response_model=DraftRecord)
    def approve_draft(
        draft_id: str,
        body: ApproveRequest,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> DraftRecord:
        try:
            return svc.approve_draft(
                principal=principal,
                draft_id=draft_id,
                expected_revision=body.expected_revision,
            )
        except DraftNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "DRAFT_NOT_FOUND", "message": str(exc)},
            ) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": {"error": exc.code, "message": exc.message}},
            )

    @api.post("/api/drafts/{draft_id}/handoff", response_model=DraftRecord)
    def handoff_draft(
        draft_id: str,
        body: HandoffRequest,
        principal: Principal = Depends(get_principal),
        svc: SupportCopilotService = Depends(get_svc),
    ) -> DraftRecord:
        try:
            return svc.handoff_draft(
                principal=principal,
                draft_id=draft_id,
                expected_revision=body.expected_revision,
                target_queue=body.target_queue,
                note=body.note,
            )
        except DraftNotFoundError as exc:
            raise HTTPException(
                status_code=404,
                detail={"error": "DRAFT_NOT_FOUND", "message": str(exc)},
            ) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": {"error": exc.code, "message": exc.message}},
            )

    return api


app = create_app()
