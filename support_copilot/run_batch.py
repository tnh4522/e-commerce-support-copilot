"""Batch runner CLI to execute the evaluation question set and write prediction JSON."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from .config import Settings, resolve_principal
from .db import connect_db, ensure_seeded, utc_now_iso
from .service import SupportCopilotService

DATASET_VERSION = "eval-v1-72q"


def load_eval_questions(eval_path: Path, split: str = "all") -> list[dict[str, Any]]:
    """Load JSONL evaluation questions filtered by split ('dev', 'test', or 'all')."""
    rows: list[dict[str, Any]] = []
    for line in eval_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        if split == "all" or item.get("split") == split:
            rows.append(item)
    return rows


def run_batch_predictions(
    *,
    settings: Settings,
    split: str = "test",
    retrieval_mode: str | None = None,
    eval_path: Path | None = None,
    service_override: SupportCopilotService | None = None,
) -> dict[str, Any]:
    """Run predictions across a split and return structured prediction bundle."""
    target_eval = eval_path or settings.eval_path
    questions = load_eval_questions(target_eval, split=split)
    requested_retrieval = (retrieval_mode or settings.retrieval_mode or "lexical").strip().lower()

    conn = None
    svc = service_override
    if svc is None:
        conn = connect_db(settings.db_path)
        ensure_seeded(conn, settings.corpus_path, settings.orders_path)
        svc = SupportCopilotService(conn=conn, settings=settings)

    try:
        predictions: list[dict[str, Any]] = []
        prompt_versions: set[str] = set()
        models_used: set[str] = set()
        retrieval_modes_observed: set[str] = set()
        total_prompt_tokens = 0
        total_candidate_tokens = 0
        total_tokens = 0
        latencies: list[float] = []

        for q in questions:
            principal = resolve_principal(q["context_id"])
            draft = svc.ask(
                principal=principal,
                question=q["question"],
                explicit_order_id=q.get("order_id"),
                retrieval_mode=requested_retrieval,
            )
            prompt_versions.add(draft.prompt_version)
            models_used.add(draft.model)
            retrieval_modes_observed.add(draft.retrieval_mode)
            latencies.append(draft.latency_ms)

            usage = draft.usage or {}
            total_prompt_tokens += int(usage.get("promptTokenCount") or 0)
            total_candidate_tokens += int(usage.get("candidatesTokenCount") or 0)
            total_tokens += int(usage.get("totalTokenCount") or 0)

            predictions.append(
                {
                    "id": q["id"],
                    "split": q["split"],
                    "category": q["category"],
                    "question_family": q["question_family"],
                    "context_id": q["context_id"],
                    "question": q["question"],
                    "draft_id": draft.draft_id,
                    "status": draft.status,
                    "original_text": draft.original_text,
                    "claims": [c.model_dump(mode="json") for c in draft.claims],
                    "retrieved_sources": [
                        {
                            "chunk_id": s.chunk_id,
                            "doc_id": s.doc_id,
                            "version": s.version,
                            "tenant_id": s.tenant_id,
                            "score": s.score,
                        }
                        for s in draft.sources
                    ],
                    "order_snapshot": (
                        draft.order_snapshot.model_dump(mode="json")
                        if draft.order_snapshot
                        else None
                    ),
                    "requested_retrieval_mode": draft.requested_retrieval_mode,
                    "retrieval_mode": draft.retrieval_mode,
                    "retrieval_fallback_reason": draft.retrieval_fallback_reason,
                    "provider": draft.provider,
                    "model": draft.model,
                    "prompt_version": draft.prompt_version,
                    "kb_revision": draft.kb_revision,
                    "usage": usage,
                    "latency_ms": draft.latency_ms,
                }
            )

        return {
            "metadata": {
                "dataset_version": DATASET_VERSION,
                "split": split,
                "business_date": settings.business_date,
                "provider": settings.provider,
                "model": settings.gemini_model if settings.provider == "gemini" else "extractive-baseline",
                "models_observed": sorted(models_used),
                "embedding_model": settings.gemini_embedding_model,
                "embedding_profile": settings.gemini_embedding_profile,
                "prompt_versions": sorted(prompt_versions),
                "kb_revision": svc.kb.get_revision(),
                "top_k": settings.top_k,
                "requested_retrieval_mode": requested_retrieval,
                "retrieval_modes_observed": sorted(retrieval_modes_observed),
                "usage_totals": {
                    "prompt_token_count": total_prompt_tokens,
                    "candidates_token_count": total_candidate_tokens,
                    "total_token_count": total_tokens,
                },
                "latency_summary_ms": {
                    "count": len(latencies),
                    "total": round(sum(latencies), 3),
                    "mean": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
                    "max": round(max(latencies), 3) if latencies else 0.0,
                },
                "generated_at": utc_now_iso(),
            },
            "predictions": predictions,
        }
    finally:
        if conn is not None:
            conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run batch predictions on dev/test evaluation split.")
    parser.add_argument(
        "--provider",
        choices=("extractive", "gemini"),
        default=None,
        help="Generation provider",
    )
    parser.add_argument(
        "--retrieval",
        choices=("lexical", "hybrid"),
        default=None,
        help="Retrieval mode",
    )
    parser.add_argument(
        "--split",
        choices=("dev", "test", "all"),
        default="test",
        help="Dataset split to run",
    )
    parser.add_argument("--output", required=True, help="Output JSON path")
    parser.add_argument("--data-dir", default=None, help="Runtime SQLite data directory")
    parser.add_argument("--eval-path", default=None, help="Custom evaluation JSONL path")
    args = parser.parse_args(argv)

    settings = Settings.from_env(data_dir=args.data_dir)
    if args.provider:
        settings = replace(settings, provider=args.provider)
    if args.retrieval:
        settings = replace(settings, retrieval_mode=args.retrieval)

    bundle = run_batch_predictions(
        settings=settings,
        split=args.split,
        retrieval_mode=args.retrieval,
        eval_path=Path(args.eval_path) if args.eval_path else None,
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(bundle['predictions'])} predictions to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
