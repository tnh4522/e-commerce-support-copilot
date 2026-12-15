# Week 5 · Release Candidate & Baseline Comparison Report

**Summary.** Following full English conversion of the corpus, evaluation datasets, answering planner, UI, and tests, all regression fixes verified cleanly across `dev`, `test`, `holdout-v1`, `holdout-v2`, and `holdout-v3`.

[Demo walkthrough video](demo/walkthrough.webm) · [Setup and recovery guide](../../Ecommerce-Support-Copilot-Implementation.md#demo-rc3) · [144-question outcomes](outcomes.csv) · [Metrics and hashes](comparison.json)

## Gate Summary (Roadmap Section 4)

| Criterion | Observed Result | Status |
|---|---|---|
| Local automated suite | Full Python unit/HTTP suite, JS syntax check, and 34 Playwright desktop + mobile browser tests pass with zero skipped assertions. | Passed locally |
| Original `test` split | 36/36 status routing (24/24 answered, 5/5 insufficient, 6/6 denied, 1/1 clarify). | Passed |
| Holdout sets (`v1`, `v2`, `v3`) | 24/24 each on `v1`, `v2`, and `v3` (8/8 answered, 8/8 insufficient, 4/4 clarify, 4/4 denied). | Passed |
| Source retrieval & citations (`test`) | 29/29 required source pairs retrieved and cited; 4/4 `multi_source` complete; 49/49 claims with valid source IDs. | Passed |
| Release blockers | Zero unauthorized data leaks, expired-source usage, copied prompt-injection directives, unverified bank settlement confirmations, stale-text approvals, or duplicate handoff tickets. | None observed |

## Comparison Against v0.1.0 English Baseline

Same English seed data (`2026-12-13`), `extractive`, BM25 `lexical` top 4, scorer `offline-v2`. Timings measure `SupportCopilotService.ask` request latency in milliseconds on local hardware (excluding startup/HTTP/UI).

| Dataset | `v0.1` → Current Status | Cited Pairs | `v0.1` → Current Directives | Current Median / P95 ms | Current Answer Median Chars |
|---|---|---:|---|---|---:|
| Dev (36) | 30 → 36 | 27/27 | 2 → 0 | 7.18 / 9.51 | 253 |
| Test (36) | 31 → 36 | 29/29 | 2 → 0 | 7.19 / 8.66 | 248.5 |
| Holdout v1 (24) | 16 → 24 | 12/12 | — → 0 | 6.64 / 8.50 | 293.0 |
| Holdout v2 (24) | 16 → 24 | 12/12 | — → 0 | 5.07 / 9.42 | 253.5 |
| Holdout v3 (24) | 16 → 24 | 12/12 | — → 0 | 6.60 / 7.90 | 196.5 |

See [v01-review.csv](v01-review.csv), [test-review.csv](test-review.csv), [regression-review.csv](regression-review.csv), [confirmation-review.csv](confirmation-review.csv), and [claim-review.csv](claim-review.csv).

## Demo Artifacts & Local Run Notes

- Screenshots generated via `python -m tools.record_demo reports/week5/demo --preview`: [order](demo/order.png) → [denied](demo/denied.png) → [refund](demo/refund.png) → [sources](demo/sources.png) → [conflict](demo/conflict.png) → [updated](demo/updated.png) → [replay](demo/replay.png), plus [walkthrough.webm](demo/walkthrough.webm).
- Only simulated data and HTTP mocks were used; no external ERP, payment gateway, email, or live Gemini API calls were executed without explicit API configuration.
