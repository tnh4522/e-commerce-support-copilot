"""Runtime configuration and demo principal contexts."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .models import Principal

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CORPUS_PATH = PROJECT_ROOT / "data" / "corpus.json"
DEFAULT_ORDERS_PATH = PROJECT_ROOT / "data" / "orders.json"
DEFAULT_EVAL_PATH = PROJECT_ROOT / "data" / "eval" / "questions.jsonl"
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "runtime"

DEMO_PRINCIPALS: dict[str, Principal] = {
    "alice": Principal(
        context_id="alice",
        actor_id="agent-alice",
        tenant_id="shop-a",
        customer_id="cust-alice",
        display_name="Alice — Shop A (cust-alice)",
    ),
    "bob": Principal(
        context_id="bob",
        actor_id="agent-bob",
        tenant_id="shop-a",
        customer_id="cust-bob",
        display_name="Bob — Shop A (cust-bob)",
    ),
    "carol": Principal(
        context_id="carol",
        actor_id="agent-carol",
        tenant_id="shop-b",
        customer_id="cust-carol",
        display_name="Carol — Shop B (cust-carol)",
    ),
}


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment or overrides."""

    data_dir: Path = DEFAULT_DATA_DIR
    corpus_path: Path = DEFAULT_CORPUS_PATH
    orders_path: Path = DEFAULT_ORDERS_PATH
    eval_path: Path = DEFAULT_EVAL_PATH
    business_date: str = "2026-12-13"
    provider: str = "extractive"
    retrieval_mode: str = "lexical"
    top_k: int = 4
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    gemini_embedding_model: str | None = None
    gemini_embedding_profile: str = "prefix"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    request_timeout_s: float = 30.0
    host: str = "127.0.0.1"
    port: int = 8001

    @property
    def db_path(self) -> Path:
        return self.data_dir / "copilot.sqlite"

    @classmethod
    def from_env(cls, data_dir: str | Path | None = None) -> "Settings":
        resolved_dir = Path(
            data_dir
            or os.environ.get("COPILOT_DATA_DIR")
            or DEFAULT_DATA_DIR
        )
        return cls(
            data_dir=resolved_dir,
            business_date=os.environ.get("COPILOT_BUSINESS_DATE", "2026-12-13"),
            provider=os.environ.get("COPILOT_PROVIDER", "extractive").strip().lower(),
            retrieval_mode=os.environ.get("COPILOT_RETRIEVAL", "lexical").strip().lower(),
            top_k=int(os.environ.get("COPILOT_TOP_K", "4")),
            gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
            gemini_model=os.environ.get("GEMINI_MODEL") or None,
            gemini_embedding_model=os.environ.get("GEMINI_EMBEDDING_MODEL") or None,
            gemini_embedding_profile=os.environ.get("GEMINI_EMBEDDING_PROFILE", "prefix").strip().lower(),
            gemini_base_url=os.environ.get(
                "GEMINI_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta",
            ).rstrip("/"),
            request_timeout_s=float(os.environ.get("COPILOT_TIMEOUT_S", "30.0")),
            host=os.environ.get("COPILOT_HOST", "127.0.0.1"),
            port=int(os.environ.get("COPILOT_PORT", "8001")),
        )


def resolve_principal(context_id: str | None) -> Principal:
    """Resolve a demo context identifier into a server-trusted Principal."""
    key = (context_id or "alice").strip().lower()
    if key not in DEMO_PRINCIPALS:
        raise KeyError(f"Unknown demo context: {context_id}")
    return DEMO_PRINCIPALS[key]
