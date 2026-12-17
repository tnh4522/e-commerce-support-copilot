"""Local extraction and staff confirmation of Vietnamese support tickets."""

import json
import os
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import PROJECT_ROOT
from .db import connect_db, utc_now_iso, write_transaction
from .models import Principal


class IncomingMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def require_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Tin nhắn trống.")
        return value


FieldValue = Annotated[str, Field(min_length=1, max_length=4000)]


class ReviewedTicket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["tracking", "return_exchange", "refund", "other_review"]
    order_id: list[FieldValue] = Field(max_length=4000)
    product: list[FieldValue] = Field(max_length=4000)
    reason: list[FieldValue] = Field(max_length=4000)


def extraction_router(db_path: Path, get_principal: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/extraction")
    checkpoint = Path(os.environ.get("COPILOT_EXTRACTION_MODEL") or PROJECT_ROOT / "artifacts/extraction/v5/model")
    extractor = None
    load_lock = Lock()

    def model():
        nonlocal extractor
        with load_lock:
            if extractor is None:
                try:
                    from .extraction_model import load_extractor

                    extractor = load_extractor(checkpoint)
                except (ImportError, OSError, ValueError, RuntimeError) as exc:
                    raise HTTPException(503, "Không thể nạp model cục bộ. Kiểm tra checkpoint và thư viện extraction.") from exc
        return extractor

    @router.post("", status_code=201)
    def extract(body: IncomingMessage, principal: Principal = Depends(get_principal)) -> dict:
        prediction = model().predict(body.text)
        ticket_id = str(uuid4())
        with closing(connect_db(db_path)) as conn:
            conn.execute(
                """INSERT INTO extraction_tickets
                   (id, tenant_id, customer_id, actor_id, message, prediction, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (ticket_id, principal.tenant_id, principal.customer_id, principal.actor_id,
                 body.text, json.dumps(prediction, ensure_ascii=False), utc_now_iso()),
            )
        return {"id": ticket_id, "prediction": prediction}

    @router.get("/queue")
    def confirmed_queue(principal: Principal = Depends(get_principal)) -> list[dict]:
        with closing(connect_db(db_path)) as conn:
            rows = conn.execute(
                """SELECT id, reviewed, confirmed_at FROM extraction_tickets
                   WHERE tenant_id=? AND customer_id=? AND actor_id=? AND confirmed_at IS NOT NULL
                   ORDER BY confirmed_at DESC LIMIT 30""",
                (principal.tenant_id, principal.customer_id, principal.actor_id),
            ).fetchall()
        return [{"id": r["id"], "reviewed": json.loads(r["reviewed"]), "confirmed_at": r["confirmed_at"]} for r in rows]

    @router.post("/{ticket_id}/confirm")
    def confirm(ticket_id: str, body: ReviewedTicket, principal: Principal = Depends(get_principal)) -> dict:
        reviewed = body.model_dump()
        with closing(connect_db(db_path)) as conn, write_transaction(conn):
            row = conn.execute(
                """SELECT reviewed, confirmed_at FROM extraction_tickets
                   WHERE id=? AND tenant_id=? AND customer_id=? AND actor_id=?""",
                (ticket_id, principal.tenant_id, principal.customer_id, principal.actor_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Không tìm thấy phiếu.")
            confirmed_at = row["confirmed_at"]
            if confirmed_at is None:
                confirmed_at = utc_now_iso()
                conn.execute("UPDATE extraction_tickets SET reviewed=?, confirmed_at=? WHERE id=?",
                             (json.dumps(reviewed, ensure_ascii=False), confirmed_at, ticket_id))
            elif json.loads(row["reviewed"]) != reviewed:
                raise HTTPException(409, "Phiếu đã được xác nhận với nội dung khác.")
        return {"id": ticket_id, "queue": reviewed["intent"], "confirmed_at": confirmed_at}

    return router
