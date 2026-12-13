"""Scoped read-only order lookup and order ID routing."""

from __future__ import annotations

import json
import re
import sqlite3

from .db import utc_now_iso
from .models import OrderItem, OrderLookupResult, OrderSnapshot, Principal
from .text_utils import normalize_vi

_ORDER_ID_RE = re.compile(r"\bORD-\d+\b", re.IGNORECASE)

_ORDER_INTENT_HINTS = (
    "don cua toi",
    "don hang cua toi",
    "don hang cua em",
    "don hang cua khach",
    "don toi",
    "kiem tra don",
    "tra cuu don",
    "tra don",
    "giao den dau",
    "cho toi xem ma van don",
    "my order",
    "check order",
)

# Allowlisted read-only columns ONLY — never selects shipping_address, customer_email, payment_last4.
_SCOPED_ORDER_SQL = """
SELECT order_id, status, items_json, total, currency, tracking, eta, updated_at
FROM orders
WHERE order_id = ?
  AND tenant_id = ?
  AND customer_id = ?;
"""


def extract_order_ids(text: str) -> list[str]:
    """Extract unique normalized ORD-xxxx identifiers in order of appearance."""
    seen: list[str] = []
    for match in _ORDER_ID_RE.findall(text):
        upper = match.upper()
        if upper not in seen:
            seen.append(upper)
    return seen


def has_order_intent(question: str) -> bool:
    """Detect whether a question asks about a customer order even without an ID."""
    norm = normalize_vi(question)
    return any(hint in norm for hint in _ORDER_INTENT_HINTS)


def resolve_order_routing(
    question: str,
    explicit_order_id: str | None = None,
) -> tuple[str, str | None, str | None]:
    """Decide whether to skip order lookup, clarify ambiguity, or look up one order ID.

    Returns (action, order_id, clarify_message) where action is 'none', 'clarify', or 'lookup'.
    """
    explicit = explicit_order_id.strip().upper() if explicit_order_id and explicit_order_id.strip() else None
    text_ids = extract_order_ids(question)

    if explicit and not _ORDER_ID_RE.fullmatch(explicit):
        return (
            "clarify",
            None,
            "Mã đơn hàng không đúng định dạng (ví dụ hợp lệ: ORD-1001). Vui lòng kiểm tra và nhập một mã đơn cụ thể.",
        )

    if len(text_ids) > 1:
        return (
            "clarify",
            None,
            f"Câu hỏi có nhiều mã đơn hàng ({', '.join(text_ids)}). Vui lòng chọn một mã đơn duy nhất để tra cứu.",
        )

    if explicit and text_ids and text_ids[0] != explicit:
        return (
            "clarify",
            None,
            f"Mã đơn trong ô nhập ({explicit}) khác với mã đơn trong câu hỏi ({text_ids[0]}). Vui lòng chọn một mã đơn thống nhất.",
        )

    target_id = explicit or (text_ids[0] if text_ids else None)
    if target_id:
        return ("lookup", target_id, None)

    if has_order_intent(question):
        return (
            "clarify",
            None,
            "Vui lòng cung cấp mã đơn hàng cụ thể (ví dụ: ORD-1001) để hệ thống tra cứu đúng đơn của bạn.",
        )

    return ("none", None, None)


class OrderRepository:
    """Read-only order tool strictly scoped to the server-derived Principal."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def read_order(self, principal: Principal, order_id: str) -> OrderLookupResult:
        """Query an order using server-trusted (tenant_id, customer_id).

        Unauthorized orders and nonexistent orders return the exact same error message
        so callers cannot enumerate order IDs across customers or tenants.
        """
        normalized_id = order_id.strip().upper()
        row = self.conn.execute(
            _SCOPED_ORDER_SQL,
            (normalized_id, principal.tenant_id, principal.customer_id),
        ).fetchone()
        if row is None:
            return OrderLookupResult(
                found=False,
                snapshot=None,
                error_message="Không tìm thấy đơn hàng được phép xem trong ngữ cảnh hiện tại.",
            )

        items = [OrderItem.model_validate(item) for item in json.loads(row["items_json"])]
        snapshot = OrderSnapshot(
            source_id=f"order:{row['order_id']}",
            order_id=row["order_id"],
            status=row["status"],
            items=items,
            total=int(row["total"]),
            currency=row["currency"],
            tracking=row["tracking"],
            eta=row["eta"],
            eta_is_estimate=True,
            updated_at=row["updated_at"],
            observed_at=utc_now_iso(),
        )
        return OrderLookupResult(found=True, snapshot=snapshot, error_message=None)
