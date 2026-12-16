"""Batch runner CLI to execute the evaluation question set and write prediction JSON."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import __version__
from .config import DEFAULT_EVAL_PATH, Settings, resolve_principal
from .db import connect_db, ensure_seeded, utc_now_iso
from .reporting import git_metadata, report_destination, text_sha256
from .service import SupportCopilotService

DATASET_VERSION = "eval-v2-72q"
PHRASES_PATH = DEFAULT_EVAL_PATH.with_suffix(".phrases-v2.jsonl")
HOLDOUT_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v1-24q.jsonl")
WEEK5_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v2-24q.jsonl")
WEEK6_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v3-24q.jsonl")
RC3_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v4-24q.jsonl")
WEEK7_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v5-24q.jsonl")
RC4_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v6-24q.jsonl")
WEEK8_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v7-24q.jsonl")
RECHECK_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v8-24q.jsonl")
CONFIRMATION_PATH = DEFAULT_EVAL_PATH.with_name("holdout-v9-24q.jsonl")
REGRESSION_PATHS = (HOLDOUT_PATH, WEEK5_PATH, WEEK6_PATH, RC3_PATH, WEEK7_PATH, RC4_PATH, WEEK8_PATH, RECHECK_PATH)


def _read_unique(path: Path) -> dict[str, dict[str, Any]]:
    rows = {}
    for line_num, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            item = json.loads(line)
            key = item.get("id") if isinstance(item, dict) else None
            if not isinstance(key, str) or not key.strip() or key in rows:
                raise ValueError(f"{path}:{line_num}: missing or duplicate id")
            rows[key] = item
    return rows


def evaluation_labels(eval_path: Path) -> Path | None:
    if eval_path.resolve() == DEFAULT_EVAL_PATH.resolve():
        return PHRASES_PATH
    labels = eval_path.with_suffix(".labels.jsonl")
    return labels if labels.is_file() else None


def load_eval_questions(eval_path: Path, split: str = "all", *, with_labels: bool = True) -> list[dict[str, Any]]:
    """Only scoring joins a separate label file. Original inline datasets still work."""
    rows = _read_unique(eval_path)
    label_path = evaluation_labels(eval_path) if with_labels else None
    if label_path == PHRASES_PATH:
        # The original inline v1 labels remain available for archived predictions.
        # Only the phrase diagnostic can change, never inputs, routing or scope.
        for key, patch in _read_unique(label_path).items():
            phrases = patch.get("expected_phrases")
            if (set(patch) != {"id", "replaces", "expected_phrases"}
                    or key not in rows or rows[key].get("expected_phrases") != patch["replaces"]
                    or not isinstance(phrases, list) or not phrases
                    or not all(isinstance(p, str) and p.strip() for p in phrases)):
                raise ValueError(f"Invalid phrase correction: {key}")
            rows[key]["expected_phrases"] = phrases
    elif label_path:
        labels = _read_unique(label_path)
        if labels.keys() != rows.keys():
            raise ValueError("Question and label IDs must match exactly")
        for key, row in rows.items():
            if (row.keys() & labels[key].keys()) - {"id"}:
                raise ValueError(f"Labels cannot override input fields: {key}")
            row.update(labels[key])
    selected = [q for q in rows.values() if split == "all" or q["split"] == split]
    if not selected:
        raise ValueError(f"No questions for split {split!r}. Check --eval-path and --split.")
    return selected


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
    questions = load_eval_questions(target_eval, split=split, with_labels=False)
    dataset_hash = text_sha256(target_eval)
    label_path = evaluation_labels(target_eval)
    versions = {DEFAULT_EVAL_PATH.resolve(): DATASET_VERSION}
    versions.update({p.resolve(): p.stem for p in (*REGRESSION_PATHS, CONFIRMATION_PATH)})
    provenance = {
        **git_metadata(),
        "app_version": __version__,
        "dataset_version": versions.get(target_eval.resolve(), f"custom-{dataset_hash[:12]}"),
        "dataset_sha256": dataset_hash,
        "labels_sha256": text_sha256(label_path) if label_path else None,
        "corpus_sha256": text_sha256(settings.corpus_path) if settings.corpus_path.is_file() else None,
        "orders_sha256": text_sha256(settings.orders_path) if settings.orders_path.is_file() else None,
    }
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
            started = time.perf_counter()
            draft = svc.ask(
                principal=principal,
                question=q["question"],
                explicit_order_id=q.get("order_id"),
                retrieval_mode=requested_retrieval,
            )
            elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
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
                    "category": q.get("category"),
                    "question_family": q.get("question_family"),
                    "context_id": q["context_id"],
                    "tenant_id": draft.tenant_id,
                    "customer_id": draft.customer_id,
                    "question": q["question"],
                    "draft_id": draft.draft_id,
                    "status": draft.status,
                    "reason_code": draft.reason_code,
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
                    # The scorer needs the identity of the scoped lookup. Actual
                    # order facts are already present in the cited claim excerpts.
                    "order_snapshot": (
                        {"kind": "reference", "source_id": draft.order_snapshot.source_id,
                         "order_id": draft.order_snapshot.order_id}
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
                    "request_latency_ms": elapsed_ms,
                }
            )

        return {
            "metadata": {
                **provenance,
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
    parser.add_argument("--output", type=report_destination, required=True, help="Output JSON path")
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
    out_path = args.output
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(bundle['predictions'])} predictions to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
