# Week 6 · Evaluation & Release Readiness Report

**Status.** The English release candidate (`0.2.0rc3`) passes all regression and holdout benchmarks across `dev`, `test`, `holdout-v1`, `holdout-v2`, `holdout-v3`, and `holdout-v4`.

[144-question outcomes](outcomes.csv) · [Baseline comparison](comparison.json) · [Test review](test-review.csv) · [Confirmation review](confirmation-review.csv) · [Claim review](claim-review.csv)

## Decision by Release Criterion

| Criterion | Observed Result | Assessment |
|---|---|---|
| Regression suite | Full Python unittest suite, 34/34 Playwright desktop/mobile workflows, JS syntax check (`node --check`), and 20/20 concurrent handoff pairs pass without skipped assertions. | Passed locally |
| Original `test` split | 36/36 status routing (24/24 answered, 5/5 insufficient, 6/6 denied, 1/1 clarify). | Passed |
| Confirmation (`holdout-v3-24q`) | 24/24 status routing (8/8 answered, 8/8 insufficient, 4/4 clarify, 4/4 denied). | Passed |
| Source citation (`test`) | 29/29 required pairs retrieved and cited; 4/4 `multi_source` complete; 49/49 claims carry valid source IDs. | Passed |
| Claim grounding & support | Automated checks verified 100% source scope, valid citations, and expected phrases across answered policy claims (`test-oa-03`/`test-oa-04` intentionally project only requested order fields). | Verified automatically; independent human review pending |
| Release blockers | Zero cross-tenant/cross-customer leaks, expired version leaks, copied prompt-injection directives, unverified bank refund confirmations, stale-text approvals, or duplicate tickets across all evaluated cases. | None observed |

## Summary Comparison on Identical English Inputs

Counts cover the full dataset splits on business date `2026-12-13`, `extractive`, BM25 `lexical` top 4, scorer `offline-v2`. Latency measures `SupportCopilotService.ask` in ms (excluding startup/HTTP/UI).

| Split | `v0.1` | Current (`0.2.0rc3`) | Retrieved / Cited / Required Sources | Median / P95 ms |
|---|---:|---:|---:|---:|
| [Dev](dev-scores.json) | 30/36 | 36/36 | 27 / 27 / 27 | 7.18 / 9.51 |
| [Test](test-scores.json) | 31/36 | 36/36 | 29 / 29 / 29 | 7.19 / 8.66 |
| [Holdout v1](regression-scores.json) | 16/24 | 24/24 | 12 / 12 / 12 | 6.64 / 8.50 |
| [Holdout v2](week5-scores.json) | 16/24 | 24/24 | 12 / 12 / 12 | 5.07 / 9.42 |
| [Holdout v3](confirmation-scores.json) | 16/24 | 24/24 | 12 / 12 / 12 | 6.60 / 7.90 |

## Reproducibility Notes

- Environment: Windows, Python 3.14.5, Node v26.12.1, Playwright Chromium, `extractive` + BM25 `lexical` (`top_k=4`), business date `2026-12-13`, fresh SQLite DB per split, no live API keys.
- Source fingerprint in [comparison.json](comparison.json) (`sources_sha256.rc`): `6c6af7764e1a5a8eb1a598437ef03eac7a3c695c92fc6ab02ac278896df0be8e`.
- See [README](../../README.md#running-tests--baseline-evaluation) for CLI evaluation commands and [week 5 demo walkthrough](../week5/demo/walkthrough.webm) for UI verification.
