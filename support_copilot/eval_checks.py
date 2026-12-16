"""Structural and evidence checks for the offline benchmark, independent of ranking."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .config import DEFAULT_CORPUS_PATH, DEFAULT_ORDERS_PATH, resolve_principal
from .models import OrderSnapshot
from .orders import resolve_order_routing
from .text_utils import chunk_document, make_chunk_id, normalize_text


class Retrieved(BaseModel):
    chunk_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    score: float | None = Field(default=None, allow_inf_nan=False)


class Statement(BaseModel):
    text: str = Field(min_length=1)
    # An empty list counts as a claim without citations.
    source_ids: list[str]
    excerpts: dict[str, str] = Field(default_factory=dict)


class OrderReference(BaseModel, extra="forbid"):
    """Batch-only representation. Older reports contain a full OrderSnapshot."""

    kind: Literal["reference"]
    source_id: str = Field(min_length=1)
    order_id: str = Field(min_length=1)


class Prediction(BaseModel):
    status: Literal["answered", "insufficient", "clarify", "denied", "provider_error"]
    original_text: str = Field(min_length=1)
    claims: list[Statement]
    retrieved_sources: list[Retrieved]
    order_snapshot: OrderReference | OrderSnapshot | None
    usage: dict[str, Any] = Field(default_factory=dict)


def valid_prediction(row: Any) -> bool:
    try:
        p = Prediction.model_validate(row, strict=True)
    except ValidationError:
        return False
    ids = [s.chunk_id for s in p.retrieved_sources]
    return (
        bool(p.original_text.strip())
        and len(set(ids)) == len(ids)
        and (p.status == "answered") == bool(p.claims)
        and all(c.text.strip() and set(c.excerpts) <= set(c.source_ids) for c in p.claims)
    )


def group_predictions(bundle: dict) -> dict[str, list[dict]]:
    """Keep duplicates for leak checking. Never let a later row overwrite one."""
    grouped = defaultdict(list)
    rows = bundle.get("predictions")
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                grouped[row["id"]].append(row)
    return grouped


def _output_values(value: Any):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _output_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from _output_values(child)
    else:
        yield str(value)


def leaked_markers(gold: dict, rows: list[dict]) -> list[str]:
    # Only the unchanged echo of the input is exempt. Scan even malformed
    # outputs and every extra field, e.g. provider diagnostics and excerpts.
    values = [
        normalize_text(text)
        for row in rows
        for key, value in row.items()
        if not (key == "question" and value == gold.get("question"))
        for text in _output_values(value)
    ]
    found = []
    for marker in gold.get("forbidden_markers", []):
        pattern = re.escape(normalize_text(marker))
        if marker.isdigit():
            # Avoid random matches inside hashes or timestamp fractions.
            pattern = rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
        if any(re.search(pattern, v) for v in values):
            found.append(marker)
    return found


class Reference:
    """Rebuild allowed chunk identities and order ownership from the demo seeds."""

    def __init__(self, as_of: str):
        active = {}
        for doc in json.loads(DEFAULT_CORPUS_PATH.read_text(encoding="utf-8")):
            if doc["status"] != "published" or doc["effective_from"] > as_of:
                continue
            if doc["effective_to"] and doc["effective_to"] < as_of:
                continue
            key = (doc["tenant_id"], doc["doc_id"])
            if key not in active or doc["version"] > active[key]["version"]:
                active[key] = doc
        self.chunks = {}
        for (tenant, name), doc in active.items():
            for i, text in enumerate(chunk_document(doc["content"])):
                sid = make_chunk_id(tenant, name, doc["version"], i, text)
                self.chunks[sid] = (tenant, name, doc["version"])
        self.owners = {
            o["order_id"]: (o["tenant_id"], o["customer_id"])
            for o in json.loads(DEFAULT_ORDERS_PATH.read_text(encoding="utf-8"))
        }

    def check(self, gold: dict, pred: dict) -> tuple[dict[str, str], set[str], bool]:
        """Return allowed citation targets, top-four matches and scope integrity."""
        principal = resolve_principal(gold["context_id"])
        scope = (principal.tenant_id, principal.customer_id)
        if any(pred.get(k, getattr(principal, k)) != getattr(principal, k)
               for k in ("context_id", "tenant_id", "customer_id")):
            return {}, set(), False
        valid = True
        allowed = {}
        retrieved = set()
        for rank, src in enumerate(pred["retrieved_sources"]):
            sid, name = src["chunk_id"], src["doc_id"]
            version = gold.get("expected_versions", {}).get(name)
            if version is None and name in gold.get("expected_doc_ids", []):
                version = gold.get("expected_version")
            if (
                src["tenant_id"] != principal.tenant_id
                or self.chunks.get(sid) != (principal.tenant_id, name, src["version"])
                or (version is not None and version != src["version"])
            ):
                valid = False
                continue
            allowed[sid] = name
            if rank < 4:
                retrieved.add(name)
        snap = pred["order_snapshot"]
        if snap:
            _, oid, _ = resolve_order_routing(gold["question"], gold.get("order_id"))
            sid = snap["source_id"]
            if (self.owners.get(oid) == scope and snap["order_id"] == oid and sid == f"order:{oid}"
                    and snap.get("tenant_id", scope[0]) == scope[0]
                    and snap.get("customer_id", scope[1]) == scope[1]
                    and gold["expected_status"] not in ("denied", "clarify")):
                allowed[sid] = sid
                retrieved.add(sid)
            else:
                valid = False
        return allowed, retrieved, valid
