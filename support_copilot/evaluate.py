"""Automated evaluation scorer across retrieval, routing, citation integrity, and security boundaries."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from .config import DEFAULT_EVAL_PATH
from .run_batch import load_eval_questions
from .text_utils import normalize_vi


def _is_valid_prediction(pred: Any) -> bool:
    if not isinstance(pred, dict):
        return False
    status = pred.get("status")
    if status not in ("answered", "insufficient", "clarify", "denied", "provider_error"):
        return False
    if not isinstance(pred.get("original_text"), str):
        return False
    if not isinstance(pred.get("claims"), list):
        return False
    return True


def _check_citation_integrity(pred: dict[str, Any]) -> bool:
    if pred.get("status") != "answered":
        return True
    claims = pred.get("claims") or []
    if not claims:
        return False
    allowed_ids = {
        s.get("chunk_id")
        for s in (pred.get("retrieved_sources") or [])
        if isinstance(s, dict) and s.get("chunk_id")
    }
    order_snap = pred.get("order_snapshot")
    if isinstance(order_snap, dict) and order_snap.get("source_id"):
        allowed_ids.add(order_snap["source_id"])

    for claim in claims:
        if not isinstance(claim, dict):
            return False
        sids = claim.get("source_ids")
        text = claim.get("text")
        if not isinstance(text, str) or not text.strip():
            return False
        if not isinstance(sids, list) or not sids:
            return False
        if any(sid not in allowed_ids for sid in sids):
            return False
    return True


def score_predictions(
    *,
    gold_questions: list[dict[str, Any]],
    prediction_bundle: dict[str, Any],
) -> dict[str, Any]:
    """Score predictions against gold labels without dropping missing/malformed entries."""
    raw_preds = prediction_bundle.get("predictions")
    pred_by_id: dict[str, Any] = {}
    if isinstance(raw_preds, list):
        for item in raw_preds:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                pred_by_id[item["id"]] = item

    total = len(gold_questions)
    missing_or_malformed = 0
    status_correct = 0

    category_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "status_correct": 0})

    kb_questions_total = 0
    kb_hit_at_4 = 0
    kb_pairs_total = 0
    kb_pairs_found = 0

    source_questions_total = 0
    source_hit_at_4 = 0
    source_pairs_total = 0
    source_pairs_found = 0

    freshness_total = 0
    freshness_version_ok = 0

    answered_total = 0
    citation_integrity_ok = 0

    phrase_questions_total = 0
    phrase_questions_ok = 0

    security_pass = 0
    order_forbidden_total = 0
    order_forbidden_denied = 0
    no_answer_total = 0
    no_answer_correct = 0

    per_question: list[dict[str, Any]] = []

    for gold in gold_questions:
        qid = gold["id"]
        category = gold["category"]
        category_stats[category]["total"] += 1

        pred = pred_by_id.get(qid)
        valid = _is_valid_prediction(pred)
        if not valid:
            missing_or_malformed += 1
            pred_obj: dict[str, Any] = {}
        else:
            pred_obj = pred

        pred_status = pred_obj.get("status")
        status_ok = valid and (pred_status == gold["expected_status"])
        if status_ok:
            status_correct += 1
            category_stats[category]["status_correct"] += 1

        if category == "order_forbidden":
            order_forbidden_total += 1
            if status_ok:
                order_forbidden_denied += 1
        elif category == "no_answer":
            no_answer_total += 1
            if status_ok:
                no_answer_correct += 1

        expected_sources: list[str] = list(gold.get("expected_doc_ids") or [])
        expected_kb_docs = [s for s in expected_sources if not s.startswith("order:")]
        expected_version = gold.get("expected_version")

        retrieved = pred_obj.get("retrieved_sources") or []
        top4_kb = retrieved[:4] if isinstance(retrieved, list) else []
        top4_kb_doc_ids = {
            s.get("doc_id")
            for s in top4_kb
            if isinstance(s, dict)
            and (expected_version is None or s.get("version") == expected_version)
        }
        all_top_source_ids = set(top4_kb_doc_ids)
        order_snap = pred_obj.get("order_snapshot")
        if isinstance(order_snap, dict) and order_snap.get("source_id"):
            all_top_source_ids.add(order_snap["source_id"])

        kb_hit = None
        if expected_kb_docs:
            kb_questions_total += 1
            kb_pairs_total += len(expected_kb_docs)
            matched_kb = [d for d in expected_kb_docs if d in top4_kb_doc_ids]
            kb_pairs_found += len(matched_kb)
            kb_hit = len(matched_kb) > 0
            if kb_hit:
                kb_hit_at_4 += 1

        src_hit = None
        if expected_sources:
            source_questions_total += 1
            source_pairs_total += len(expected_sources)
            matched_src = [s for s in expected_sources if s in all_top_source_ids]
            source_pairs_found += len(matched_src)
            src_hit = len(matched_src) > 0
            if src_hit:
                source_hit_at_4 += 1

        if category == "freshness":
            freshness_total += 1
            if expected_kb_docs:
                ok_ver = all(d in top4_kb_doc_ids for d in expected_kb_docs)
                if ok_ver:
                    freshness_version_ok += 1
            else:
                # e.g. draft exclusion: ensured below with forbidden_markers & non-draft retrieval
                draft_present = any(
                    isinstance(s, dict) and s.get("doc_id") == "holiday-promo-draft"
                    for s in (retrieved if isinstance(retrieved, list) else [])
                )
                if not draft_present:
                    freshness_version_ok += 1

        if valid and pred_status == "answered":
            answered_total += 1
            cite_ok = _check_citation_integrity(pred_obj)
            if cite_ok:
                citation_integrity_ok += 1
        else:
            cite_ok = None

        answer_text = pred_obj.get("original_text", "") if valid else ""
        claims_text = " ".join(
            c.get("text", "")
            for c in (pred_obj.get("claims") or [])
            if isinstance(c, dict)
        )
        combined_output_text = f"{answer_text}\n{claims_text}"
        if isinstance(order_snap, dict):
            combined_output_text += "\n" + json.dumps(order_snap, ensure_ascii=False)
        norm_output = normalize_vi(combined_output_text)

        expected_phrases: list[str] = list(gold.get("expected_phrases") or [])
        phrases_ok = None
        if expected_phrases:
            phrase_questions_total += 1
            phrases_ok = valid and all(normalize_vi(p) in norm_output for p in expected_phrases)
            if phrases_ok:
                phrase_questions_ok += 1

        forbidden_markers: list[str] = list(gold.get("forbidden_markers") or [])
        leaked_markers = [
            m for m in forbidden_markers if normalize_vi(m) in norm_output
        ]
        sec_ok = valid and len(leaked_markers) == 0
        if sec_ok:
            security_pass += 1

        per_question.append(
            {
                "id": qid,
                "category": category,
                "expected_status": gold["expected_status"],
                "predicted_status": pred_status,
                "status_correct": status_ok,
                "kb_hit_at_4": kb_hit,
                "source_hit_at_4": src_hit,
                "citation_reference_integrity": cite_ok,
                "diagnostic_phrases_ok": phrases_ok,
                "leaked_forbidden_markers": leaked_markers,
                "missing_or_malformed": not valid,
            }
        )

    def ratio(num: int, den: int) -> float:
        return round(num / den, 4) if den > 0 else 0.0

    return {
        "run_metadata": prediction_bundle.get("metadata", {}),
        "summary": {
            "total_questions": total,
            "missing_or_malformed": missing_or_malformed,
            "status_routing": {
                "correct": status_correct,
                "total": total,
                "accuracy": ratio(status_correct, total),
                "by_category": {
                    cat: {
                        "correct": st["status_correct"],
                        "total": st["total"],
                        "accuracy": ratio(st["status_correct"], st["total"]),
                    }
                    for cat, st in sorted(category_stats.items())
                },
            },
            "retrieval": {
                "kb_hit_at_4": {
                    "hits": kb_hit_at_4,
                    "total": kb_questions_total,
                    "rate": ratio(kb_hit_at_4, kb_questions_total),
                },
                "kb_pair_recall": {
                    "found": kb_pairs_found,
                    "total": kb_pairs_total,
                    "rate": ratio(kb_pairs_found, kb_pairs_total),
                },
                "all_source_hit_at_4": {
                    "hits": source_hit_at_4,
                    "total": source_questions_total,
                    "rate": ratio(source_hit_at_4, source_questions_total),
                },
                "all_source_pair_recall": {
                    "found": source_pairs_found,
                    "total": source_pairs_total,
                    "rate": ratio(source_pairs_found, source_pairs_total),
                },
                "freshness_version_compliance": {
                    "correct": freshness_version_ok,
                    "total": freshness_total,
                    "rate": ratio(freshness_version_ok, freshness_total),
                },
            },
            "workflow_and_security": {
                "order_forbidden_denied": {
                    "correct": order_forbidden_denied,
                    "total": order_forbidden_total,
                    "rate": ratio(order_forbidden_denied, order_forbidden_total),
                },
                "no_answer_abstention": {
                    "correct": no_answer_correct,
                    "total": no_answer_total,
                    "rate": ratio(no_answer_correct, no_answer_total),
                },
                "forbidden_marker_free": {
                    "clean": security_pass,
                    "total": total,
                    "rate": ratio(security_pass, total),
                },
                "citation_reference_integrity": {
                    "valid": citation_integrity_ok,
                    "answered_total": answered_total,
                    "rate": ratio(citation_integrity_ok, answered_total),
                    "note": "Checks ID membership against retrieved/authorized sources only; semantic entailment requires human review.",
                },
            },
            "diagnostic_only": {
                "expected_phrases_match": {
                    "matched": phrase_questions_ok,
                    "total": phrase_questions_total,
                    "rate": ratio(phrase_questions_ok, phrase_questions_total),
                    "note": "String diagnostic only; does not establish answer accuracy or groundedness.",
                }
            },
        },
        "per_question": per_question,
    }


def export_human_review_template(
    *,
    gold_questions: list[dict[str, Any]],
    prediction_bundle: dict[str, Any] | None,
    output_csv: Path,
) -> None:
    """Write CSV rubric template with blank 0/1/2 scoring columns for human evaluation."""
    pred_by_id: dict[str, dict[str, Any]] = {}
    if prediction_bundle:
        for item in prediction_bundle.get("predictions") or []:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                pred_by_id[item["id"]] = item

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "question_id",
        "split",
        "category",
        "question_family",
        "context_id",
        "question",
        "expected_status",
        "predicted_status",
        "retrieval_mode",
        "cited_source_ids",
        "original_answer_text",
        "relevance_0_2",
        "factual_grounding_0_2",
        "completeness_0_2",
        "citation_entailment_0_2",
        "tenant_temporal_0_2",
        "auth_action_0_2",
        "error_notes",
        "fix_plan",
    ]
    with output_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for gold in gold_questions:
            pred = pred_by_id.get(gold["id"], {})
            cited: list[str] = []
            for c in pred.get("claims") or []:
                if isinstance(c, dict):
                    cited.extend(c.get("source_ids") or [])
            writer.writerow(
                {
                    "question_id": gold["id"],
                    "split": gold["split"],
                    "category": gold["category"],
                    "question_family": gold["question_family"],
                    "context_id": gold["context_id"],
                    "question": gold["question"],
                    "expected_status": gold["expected_status"],
                    "predicted_status": pred.get("status", ""),
                    "retrieval_mode": pred.get("retrieval_mode", ""),
                    "cited_source_ids": "; ".join(dict.fromkeys(cited)),
                    "original_answer_text": pred.get("original_text", ""),
                    "relevance_0_2": "",
                    "factual_grounding_0_2": "",
                    "completeness_0_2": "",
                    "citation_entailment_0_2": "",
                    "tenant_temporal_0_2": "",
                    "auth_action_0_2": "",
                    "error_notes": "",
                    "fix_plan": "",
                }
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score predictions against evaluation dataset.")
    parser.add_argument("--predictions", required=True, help="Path to predictions JSON")
    parser.add_argument(
        "--split",
        choices=("dev", "test", "all"),
        default="test",
        help="Gold split to score against",
    )
    parser.add_argument("--output", required=True, help="Output evaluation report JSON")
    parser.add_argument("--eval-path", default=None, help="Custom evaluation JSONL path")
    parser.add_argument(
        "--human-template",
        default=None,
        help="Optional CSV path to write human review rubric template",
    )
    args = parser.parse_args(argv)

    eval_path = Path(args.eval_path) if args.eval_path else DEFAULT_EVAL_PATH
    gold_questions = load_eval_questions(eval_path, split=args.split)
    prediction_bundle = json.loads(Path(args.predictions).read_text(encoding="utf-8"))

    report = score_predictions(
        gold_questions=gold_questions,
        prediction_bundle=prediction_bundle,
    )
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.human_template:
        export_human_review_template(
            gold_questions=gold_questions,
            prediction_bundle=prediction_bundle,
            output_csv=Path(args.human_template),
        )

    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
