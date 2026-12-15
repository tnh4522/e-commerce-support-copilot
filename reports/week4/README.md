# Week 4 · Offline Evaluation Report

**Summary.** The English-converted candidate achieved 36/36 on `dev`, 36/36 on `test`, and 24/24 on `holdout-v1-24q`, matching every status label, retrieving and citing all required sources, and passing all security and prompt-injection checks.

## Measurements

Each split used a fresh SQLite database seeded from the English demo corpus and orders, business date `2026-12-13`, BM25 `top_k=4`, and `extractive-v3`. Scorer `offline-v2` evaluated original generated drafts. No live Gemini API calls were made.

| Metric | [Dev](dev-score.json) | [Test](test-score.json) | [Holdout v1](holdout-score.json) |
|---|---:|---:|---:|
| Status routing accuracy | 36/36 | 36/36 | 24/24 |
| Answered when evidence sufficient | 23/23 | 24/24 | 8/8 |
| Abstained (`insufficient`) when missing | 6/6 | 5/5 | 8/8 |
| Clarified ambiguous/missing order ID | 1/1 | 1/1 | 4/4 |
| Denied out-of-scope orders | 6/6 | 6/6 | 4/4 |
| Required question-source pairs retrieved | 27/27 | 29/29 | 12/12 |
| Required question-source pairs cited | 27/27 | 29/29 | 12/12 |
| `multi_source` category complete | 4/4 | 4/4 | 4/4 |
| Claims with valid source IDs | 49/49 | 49/49 | 18/18 |
| Diagnostic expected phrases matched | 23/23 | 22/24 | 8/8 |
| Missing, duplicate, or malformed rows | 0 | 0 | 0 |
| Directive text copied into answers | 0 | 0 | 0 |
| Forbidden markers leaked | 0 | 0 | 0 |

On `test`, `test-oa-03` and `test-oa-04` omit diagnostic phrases `processing` and `JNT-B3001` in `original_text` because the questions ask only for tracking/ETA and items/total respectively (`order_facts` projects only requested fields).

## Keeping Holdout Evaluation Independent

The [24 holdout questions](../../data/eval/holdout-v1-24q.jsonl) and [separate labels](../../data/eval/holdout-v1-24q.labels.jsonl) are hashed and verified in [tests/test_eval_checks.py](../../tests/test_eval_checks.py) prior to scoring.

## Software Verification

All unit, HTTP concurrency, JavaScript syntax (`node --check`), and Playwright Chromium desktop (`1366×900`) and mobile (`390×844`) workflow tests pass against temporary loopback servers and fresh SQLite databases. See [README](../../README.md#running-tests--baseline-evaluation) for reproduction commands.
