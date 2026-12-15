"""Scoped read-only order lookup and order ID routing."""

from __future__ import annotations

import json
import re
import sqlite3

from .db import utc_now_iso
from .models import OrderItem, OrderLookupResult, OrderSnapshot, Principal
from .text_utils import normalize_text

# Scan the whole pasted token before accepting any digits. A trailing question
# mark is punctuation only after a complete demo identifier (e.g. ORD-1001?).
_ORDER_TOKEN = re.compile(r"\bORD-[\w?*#•…-]*", re.IGNORECASE)
_ORDER_ID_RE = re.compile(r"ORD-[0-9]{4,}", re.IGNORECASE)

_ORDER_INTENT_HINTS = (
    "my order",
    "check order",
    "check the order",
    "look up order",
    "look up the order",
    "where is my order",
    "where my order is",
    "track my order",
    "status of my order",
    "my delivery date",
)

# Allowlisted read-only columns ONLY — never selects shipping_address, customer_email, payment_last4.
_SCOPED_ORDER_SQL = """
SELECT order_id, status, items_json, total, currency, tracking, eta, updated_at
FROM orders
WHERE order_id = ?
  AND tenant_id = ?
  AND customer_id = ?;
"""


def _parse_order_ids(text: str) -> tuple[list[str], bool]:
    seen: list[str] = []
    incomplete = False
    for token in _ORDER_TOKEN.findall(text):
        code = token.removesuffix("?").upper()
        if not _ORDER_ID_RE.fullmatch(code):
            incomplete = True
        elif code not in seen:
            seen.append(code)
    return seen, incomplete


def extract_order_ids(text: str) -> list[str]:
    """Extract unique complete identifiers in order of appearance."""
    return _parse_order_ids(text)[0]


def has_order_intent(question: str) -> bool:
    """Detect whether a question asks about a customer order even without an ID."""
    norm = normalize_text(question)
    # Do not treat policy/account-data references like "my order data" as an order lookup.
    cleaned = re.sub(r"\bmy order (?:data|history|records)\b", " ", norm)
    return any(hint in cleaned for hint in _ORDER_INTENT_HINTS)


def resolve_order_routing(
    question: str,
    explicit_order_id: str | None = None,
) -> tuple[str, str | None, str | None]:
    """Decide whether to skip order lookup, clarify ambiguity, or look up one order ID.

    Returns (action, order_id, clarify_message) where action is 'none', 'clarify', or 'lookup'.
    """
    explicit = explicit_order_id.strip().upper() if explicit_order_id and explicit_order_id.strip() else None
    text_ids, incomplete = _parse_order_ids(question)

    if incomplete or (explicit and not _ORDER_ID_RE.fullmatch(explicit)):
        return (
            "clarify",
            None,
            "The order ID format is invalid or incomplete. Please provide a single complete order ID.",
        )

    if len(text_ids) > 1:
        return (
            "clarify",
            None,
            f"Multiple order IDs were found ({', '.join(text_ids)}). Please choose a single order ID to look up.",
        )

    if explicit and text_ids and text_ids[0] != explicit:
        return (
            "clarify",
            None,
            f"The order ID in the input field ({explicit}) differs from the order ID in the question ({text_ids[0]}). Please specify one consistent order ID.",
        )

    target_id = explicit or (text_ids[0] if text_ids else None)
    if target_id:
        return ("lookup", target_id, None)

    if has_order_intent(question):
        return (
            "clarify",
            None,
            "Please provide a specific order ID (for example: ORD-1001) so the system can look up your order.",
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
                error_message="No accessible order was found in the current support context.",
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
