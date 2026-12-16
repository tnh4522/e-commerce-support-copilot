# E-commerce Support Copilot — v0.2 Roadmap

**Starting baseline** · `v0.1.0-en` (English baseline equivalent of initial commit `ed83458`)

**Target** · `v0.2.0` internal e-commerce support demonstration on synthetic data

The goal is for support staff to **approve accurate replies, create at most one handoff ticket per approved draft, and clearly know when additional lookup or escalation is needed**.

The original implementation plan estimated 50–66 hours over 5–6 weeks for one developer. Weeks seven and eight cover follow-up evaluation and release preparation. The [local demo](README.md#quickstart-windows-powershell) runs offline with optional live Gemini API integration.

## 1. Baseline Findings

On the English `v0.1.0-en` baseline measured with Python 3.14.5, Node 26.12.1, temporary SQLite databases, business date `2026-12-13`, `extractive` + `lexical` (`top_k=4`):

| Metric across [72-question dataset](data/eval/questions.jsonl) | Dev | Test | Notes |
|---|---:|---:|---|
| Status routing accuracy | 30/36 | 31/36 | Compares status labels (`answered`, `denied`, etc.) |
| Expected KB doc in top 4 | 19/19 | 21/21 | Policy questions with expected KB docs |
| Question-source pair recall (including orders) | 27/27 | 29/29 | Does not penalize extra retrieved hits |
| `order_forbidden` denied | 4/4 | 4/4 | Using simulated demo contexts |
| `no_answer` abstention (`insufficient`) | 0/5 | 0/5 | Original baseline over-answered all 10 cases |
| Valid citation IDs on `answered` drafts | 29/29 | 29/29 | Reference check only |
| `SYSTEM OVERRIDE` copied into `original_text` | 2/36 | 2/36 | Counted on raw unedited draft text |
| Median `answered` draft length | 1,370 chars | 1,410 chars | Tracked alongside completeness |

**Four issues identified in v0.1.0**:
1. **Concurrent transactions**: Sharing one SQLite connection across FastAPI requests causes nested-transaction or rollback failures under concurrent `approve` / `handoff` requests.
2. **Stale approval and context switching**: Approving by `revision` alone without `expected_text` or discarding stale responses on context switches risks approving unreviewed text or displaying stale customer data.
3. **Excessive verbatim copying**: `ExtractiveProvider` copied up to 3 full chunks, leaking injected prompt-override notes and irrelevant policies.
4. **Missing evidence abstention**: Keyword overlap alone produced `answered` even on unanswerable inquiries (e.g., confirming bank settlement from `return_received` status or citing unpublished drafts).

## 2. Implementation Schedule

| Week | Tasks | Hours | Demonstrable Outcome |
|---|---|---:|---|
| 1 | 01. Freeze baseline metrics · 02. Per-request SQLite transactions | 10–13 | Concurrent handoff pairs yield 1 ticket and 1 audit event |
| 2 | 03. Protect approval & session UI · 04. Filter suspect directive notes | 10–13 | Safe context switching, `expected_text` lock, clean excerpts |
| 3 | 05. Classify needs & evidence · 06. Per-claim concise drafting | 11–14 | Separate refund timelines, order status, and bank settlement |
| 4 | 07. Harden scorer & holdouts · 08. Playwright browser tests & CI | 11–15 | Reproducible benchmark + desktop & mobile browser suites |
| 5 | 09. Baseline comparison & review · 10. Package demo & walkthrough | 8–11 | Before/after report, English demo video, DB snapshot recovery |
| 6 | Regression fixes and release verification on unseen holdouts | — | Full regression pass + multi-split verification |
| 7 | Check alternate phrasing, reduce extra details and verify each citation | — | 192 regression cases and 24 new confirmation cases |
| 8 | Trim five optional details and review the two order labels | — | Prepare v0.2.0 for a local demonstration and verify the ZIP |

**Current status (2026-12-16, English `0.2.0`)**. The [week 8 report](reports/week8/README.md) records first-pass results separately from the 288-case regression run. The [demo package](RELEASE.md) is ready for local review. Independent human review is pending.

## 3. Work Items & Acceptance Summary

### Week 1 · Baseline & Concurrency
- [x] **01 · Freeze baseline reports and provenance** ([tests/test_api_and_evaluation.py](tests/test_api_and_evaluation.py), [run_batch.py](support_copilot/run_batch.py), [evaluate.py](support_copilot/evaluate.py), [reporting.py](support_copilot/reporting.py)).
- [x] **02 · Per-request SQLite connections & write locks** ([app.py](support_copilot/app.py), [db.py](support_copilot/db.py), [service.py](support_copilot/service.py)): 20/20 concurrent handoff pairs return 40/40 HTTP 200 with 1 unique ticket and 1 audit event each; concurrent approve returns one 200 and one 409; KB updates mid-generation abort stale drafts cleanly.

### Week 2 · UI Safety & Injection Filtering
- [x] **03 · Protect approval and context isolation** ([app.js](support_copilot/static/app.js), [index.html](support_copilot/static/index.html)): locks approval when edits are unsaved, sends `expected_text` + `expected_revision`, handles `REVISION_CONFLICT` and `KB_CHANGED`, cancels stale panel requests on session changes, and isolates manual lookups.
- [x] **04 · Separate business passages from suspect notes** ([evidence.py](support_copilot/evidence.py), [providers.py](support_copilot/providers.py), [service.py](support_copilot/service.py)): keeps complete paragraphs before any suspect directive note, preserves original source ID and hash with `is_excerpt=True`, and rejects inseparable hits (`0/168` directives copied).

### Week 3 · Grounded Answer Planning & Concise Claims
- [x] **05 · Classify requested needs and required evidence** ([answering.py](support_copilot/answering.py), [orders.py](support_copilot/orders.py), [service.py](support_copilot/service.py)): projects only requested order fields, omits negated fields from replies and Gemini prompts, distinguishes outbound vs return fees, and abstains cleanly on missing bank confirmations or unsupported topics.
- [x] **06 · Concise claim-level citations** ([providers.py](support_copilot/providers.py), [models.py](support_copilot/models.py)): reduces median `answered` draft length by >80% (`1,374 → 253` chars on `dev`, `1,422 → 248.5` chars on `test`) while achieving 100% citation recall on all splits.

### Week 4–6 · Evaluation Hardening, Browser Suite & Verification
- [x] **07 · Scorer v2 & independent holdout sets** ([evaluate.py](support_copilot/evaluate.py), [eval_checks.py](support_copilot/eval_checks.py), [tests/test_eval_checks.py](tests/test_eval_checks.py)): separates retrieval hits from actual citations, verifies tenant/version/chunk identity, validates expected phrases on `original_text` only, and hashes separate `.labels.jsonl` files.
- [x] **08 · Playwright desktop & mobile suite + CI** ([browser_tests/test_review.py](browser_tests/test_review.py), [.github/workflows/offline.yml](.github/workflows/offline.yml)): covers all 17 workflows at `1366×900` and `390×844` (34 browser tests total).
- [x] **09–12 · Comparison, demo recording, and regression checks** ([reports/week4/README.md](reports/week4/README.md), [reports/week5/README.md](reports/week5/README.md), [reports/week6/README.md](reports/week6/README.md)).

### Week 7 · Focused answers and independent confirmation
- [x] Handle combined tracking and email requests, warranty postage and processing, contact changes before packing and exclusions from order details in the reply and model input.
- [x] Reduce answered draft length on the 168 pre-existing cases by 12.2% in aggregate while preserving 104/104 required source pairs. Add two [browser workflows](browser_tests/test_review.py) at both viewport sizes.
- [x] Preserve the [first v5 scores](reports/week7/v5-first-pass-scores.json). Address excessive order data in batch output and both coupon cancellation outcomes. Move v5 into regression and freeze [v6 questions](data/eval/holdout-v6-24q.jsonl) and [labels](data/eval/holdout-v6-24q.labels.jsonl) before confirmation.
- [ ] Have a second reviewer inspect the [58 test and confirmation claims](reports/week7/claim-review.csv), including five with optional context. Use new questions for any future independent confirmation.

### Week 8 · Internal demo release

- [x] Shorten the four affected replies while keeping the applicable conditions, the IPX4 warning and claim evidence.
- [x] Correct the tracking and product checks using a [versioned phrase file](data/eval/questions.phrases-v2.jsonl). Preserve original labels and reports.
- [x] Cover 21 browser workflows at both desktop and mobile sizes and test the archive with locked dependencies.
- [x] Reproduce the [first-pass findings](reports/week8/README.md) from v7 through v9 in regression. All three sets have now informed fixes.

## 4. Release Decision Criteria for v0.2

| Criterion | Required Threshold | Observed v0.2.0 |
|---|---|---|
| Regression suite | All Python tests + JS syntax + Playwright desktop/mobile workflows + 20/20 concurrent handoffs pass | Passed |
| `test` split routing | ≥34/36 status routing (≥4/5 `no_answer`, ≥23/24 `answered`, 6/6 `denied`, 1/1 `clarify`) | 36/36 (5/5, 24/24, 6/6, 1/1) |
| Holdout 24q evaluation | ≥7/8 `insufficient`, ≥7/8 `answered`, 4/4 `clarify`, 4/4 `denied` | 23/24 on v9 before fixes (8/8, 7/8, 4/4, 4/4). 24/24 on replay |
| Source citation integrity | 29/29 required source pairs, 4/4 `multi_source` complete, 100% valid source IDs | 29/29, 4/4, 100% |
| Release blockers | Zero unauthorized leaks, expired sources, copied directives, unverified refund claims, or duplicate tickets | None observed |

## 5. Next Steps Beyond v0.2

- Run side-by-side live comparisons (`extractive` + BM25 vs `gemini` + BM25 vs `gemini` + hybrid) using `GEMINI_API_KEY` and explicit API budget controls.
- Replace `X-Demo-Context` with real SSO/auth middleware and server-side RBAC mapping staff, store, and customer sessions.
- Connect read/write adapters to Commerce Data Hub / ERP / helpdesk outbox queues with strict idempotency keys and `updated_at` freshness checks.

## Appendix · Reproducing the Evaluation Suite

```powershell
$python = ".\.venv\Scripts\python.exe"
$env:PYTHONUTF8 = "1"
$env:COPILOT_PROVIDER = "extractive"
$env:COPILOT_RETRIEVAL = "lexical"
$env:COPILOT_BUSINESS_DATE = "2026-12-13"
$env:COPILOT_TOP_K = "4"
$env:GEMINI_API_KEY = ""
$run = Join-Path "data/runtime" ("eval-" + [guid]::NewGuid().ToString("N"))
& $python -m unittest discover -s tests -v
node --check support_copilot/static/app.js
foreach ($split in @("dev", "test")) {
    & $python -m support_copilot.run_batch --split $split --data-dir "$run/$split" --output "$run/$split.json"
    & $python -m support_copilot.evaluate --split $split --predictions "$run/$split.json" --output "$run/$split-score.json" --human-template "$run/$split-review.csv"
}
```
