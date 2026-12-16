# E-commerce Support Copilot — Versioned Knowledge, Scoped Order Lookup & Human Review

This local prototype helps support staff review cited replies and hand off customer questions. The [roadmap](ROADMAP.md) describes the release criteria.

See [release notes and demo checks](RELEASE.md) for setup, startup and recovery.

**v0.2.0 is prepared for an internal offline demo in English.** Across four revised replies the draft text is 48.8% shorter than RC4. The final build passed all 288 regression cases. The last unseen round scored 23/24 before follow-up fixes. See the [week 8 review](reports/week8/README.md), [earlier walkthrough](reports/week5/demo/walkthrough.webm) and [setup instructions](#quickstart-windows-powershell).

## Key Capabilities & Boundaries

- **Versioned, Tenant-Scoped Knowledge Base (`support_copilot/kb.py`)**:
  - Seed corpus (`data/corpus.json`): 28 document/version records (22 active published Shop A records as of fixed demo business date `2026-12-13`, plus Shop A expired `returns` v1, future `returns` v3, superseded `shipping` v1, unpublished `draft`, and 2 Shop B records).
  - Pre-filtering before ranking and in `GET /api/sources/{chunk_id}` enforces: `tenant_id`, `status == 'published'`, `effective_from <= business_date <= effective_to`, and highest active `version`.
  - Chunk IDs include tenant, document, version, index, and content hash (`{tenant}__{doc}__v{ver}__c{idx}__{hash}`). Updating a document in-place via `manage_kb` changes the chunk hash, invalidates old source URLs, and increments `kb_revision`.
- **Offline Lexical & Optional Hybrid Retrieval (`support_copilot/retrieval.py`, `support_copilot/embeddings.py`)**:
  - Offline BM25 in pure Python with case/diacritic folding (`normalize_text`) and unigram + adjacent-bigram indexing.
  - Optional Gemini `embedContent` client supporting `prefix` and `task_type` profiles, validated vectors, and SQLite embedding cache keyed by `(model, profile, tenant_id, chunk_id, title, text)`.
  - Hybrid mode merges BM25 and cosine similarity over active permitted chunks via Reciprocal Rank Fusion (`k = 60`), explicitly falling back to `lexical_fallback` if vectors are missing or the API fails.
- **Server-Scoped Order Tool (`support_copilot/orders.py`)**:
  - Principal (`actor_id`, `tenant_id`, `customer_id`) is derived on the server from `X-Demo-Context` (`alice`, `bob`, `carol`); `/api/ask` rejects body-supplied identity fields.
  - Parameterized SQLite lookup returns allowlisted fields only (`order_id`, `status`, `items`, `total`, `currency`, `tracking`, `eta`, `updated_at`, `observed_at`), keeping `shipping_address`, `customer_email`, and `payment_last4` out of responses and model prompts.
  - Unauthorized cross-tenant/cross-customer orders and nonexistent orders return identical `denied` / `404` responses.
  - Missing, multiple, incomplete, or conflicting order IDs trigger `clarify`.
- **Grounded Generation & Human Review Workflow (`support_copilot/providers.py`, `support_copilot/service.py`)**:
  - [Evidence selection](support_copilot/evidence.py) keeps complete paragraphs before a suspicious note for both providers. An inseparable top hit leads to `insufficient` and manual review.
  - After order authorization, [answer planning](support_copilot/answering.py) checks each requested topic against active passages. Missing evidence skips generation. A refund timeline does not establish that the bank credited an account. The UI uses `reason_code` to guide follow-up.
  - The offline `extractive-v4` provider selects relevant sentences and requested order facts. It can shorten known compound statements about rerouting and water resistance while keeping the conditions and warnings. Reviewers can inspect the cited source for each claim.
  - Excerpts carry `is_excerpt` and the original ID and hash. The source viewer explicitly opens the original unfiltered document with a warning. The checks on generated text, edits and handoff notes are heuristic and can miss novel instructions or flag legitimate text.
  - The editor blocks approval until edits are saved with a reason or discarded. It sends `expected_text` alongside `expected_revision`. The API checks both under the write lock and returns HTTP 409 on a mismatch. Revision-only clients remain supported.
  - Switching contexts clears customer-specific fields and invalidates pending responses. Manual order lookups are displayed separately from draft evidence. A conflicting edit can be compared with the saved version, and a KB change offers regeneration from the original question.
  - Optional `gemini` provider calls `/v1beta/models/{model}:generateContent` with JSON Schema structured outputs, untrusted-data framing, and `usageMetadata` tracking.
  - Strict validation checks the Gemini response envelope, usage counters and generated JSON. Verification rejects missing or fabricated citations, numbers absent from the cited passages, and order ETA dates without estimate wording. The save transaction rechecks `kb_revision` and discards stale claims and sources.
  - FastAPI seeds the database on startup and closes each request's SQLite connection after use. Concurrent handoffs for one approved draft return one ticket and one audit event.
  - State machine `draft -> approved -> handed_off` preserves `original_answer` / `original_text`, requires edit reason, records audit trails, enforces `expected_revision` + `KB_CHANGED` under SQLite write locks, and creates idempotent local mock tickets (`UNIQUE(draft_id)`, including stale-revision replay).

## Quickstart (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
$env:COPILOT_DATA_DIR = Join-Path (Get-Location) ("data/runtime/demo-" + [guid]::NewGuid().ToString("N"))
$env:COPILOT_PROVIDER = "extractive"
$env:COPILOT_RETRIEVAL = "lexical"
$env:COPILOT_BUSINESS_DATE = "2026-12-13"
$env:COPILOT_TOP_K = "4"
$env:GEMINI_API_KEY = ""
.\.venv\Scripts\python.exe -m support_copilot --host 127.0.0.1 --port 8001
```

Open `http://127.0.0.1:8001`.

## Running Tests & Baseline Evaluation

For a clean CI-style run, create a fresh virtual environment with Python 3.12 or 3.14 and use Node 24+. The locked test environment includes Starlette's `httpx2` client alongside the provider adapters' `httpx`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -W error -c "import fastapi.testclient"
$env:PYTHONUTF8 = "1"
$env:GEMINI_API_KEY = ""
# Regression includes 72 original questions and the previous 24-case sets.
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --check support_copilot/static/app.js

# Optional local reports. Use a fresh database per split to isolate the benchmark.
$env:COPILOT_BUSINESS_DATE = "2026-12-13"
$env:COPILOT_TOP_K = "4"
$run = Join-Path "data/runtime" ("eval-" + [guid]::NewGuid().ToString("N"))
foreach ($split in @("dev", "test")) {
    .\.venv\Scripts\python.exe -m support_copilot.run_batch --provider extractive --retrieval lexical --split $split --data-dir "$run/$split" --output "$run/$split.json"
    .\.venv\Scripts\python.exe -m support_copilot.evaluate --split $split --predictions "$run/$split.json" --output "$run/$split-score.json" --human-template "$run/$split-review.csv"
}

# Evaluation on a 24-question holdout file.
$questions = "data/eval/holdout-v9-24q.jsonl"
.\.venv\Scripts\python.exe -m support_copilot.run_batch --eval-path $questions --split all --provider extractive --retrieval lexical --data-dir "$run/holdout" --output "$run/holdout.json"
.\.venv\Scripts\python.exe -m support_copilot.evaluate --eval-path $questions --split all --predictions "$run/holdout.json" --output "$run/holdout-score.json" --human-template "$run/holdout-review.csv"
```

The [v0.1.0 baseline](reports/baselines/v0.1.0.json) records the configuration and scores for both splits. Each two-number metric is `[count, total]`. The CLI protects the baseline directory, original test predictions, evaluation and review template from overwrite.

Batch metadata includes Git HEAD and local source/data changes when Git is available, plus SHA-256 hashes of the UTF-8 question, corpus and order files with LF line endings. The corpus and order hashes describe seed files. Existing databases can contain later KB edits. The scorer checks the dataset hash when present and still accepts the original v0.1.0 predictions. Compare scores and per-question results across runs. IDs, timestamps and latency vary.

The original 72 questions retain their inline v1 labels. New runs use [two reviewed phrase checks](data/eval/questions.phrases-v2.jsonl) for `eval-v2-72q`. Archived `eval-v1-72q` predictions still use the original labels. Holdouts have separate [labels](data/eval/holdout-v9-24q.labels.jsonl). The runner records the hashes, and scoring checks them before joining by ID. Use a fresh seed database. `request_latency_ms` measures the service call and `latency_ms` measures generation.

In batch JSON, a populated `order_snapshot` contains only `kind="reference"`, `order_id` and `source_id`. Requested values appear in the cited claims. The scorer still accepts older full snapshots and verifies lookup scope for both forms. The interactive order review API retains its authorized snapshot.

`offline-v2` separates retrieved documents from actual citations. `multi_source_complete` covers the named category. `all_mixed_questions_complete` also includes mixed order and policy questions. A valid reference alone cannot establish factual support. Expected phrases are checked only in the original answer. Forbidden markers are scanned across prediction fields except for an unchanged echo of the question. Missing, malformed and duplicate predictions lose credit against the original question count.

### Browser regression tests

Run the [Playwright suite](browser_tests/test_review.py) against a temporary loopback server and fresh SQLite databases. The CI environment uses the matching Chromium headless shell. Local alternatives are installed Chrome (default) or Edge (`$env:COPILOT_BROWSER = "msedge"`).

```powershell
.\.venv\Scripts\python.exe -m playwright install --only-shell chromium
$env:COPILOT_BROWSER = "bundled"
.\.venv\Scripts\python.exe -m unittest discover -s browser_tests -v
```

All 21 workflows run at 1366×900 and 390×844 (42 browser tests total). Failed tests save traces under `data/runtime/browser-failures`. Inspect a trace with `.\.venv\Scripts\python.exe -m playwright show-trace <path-to-zip>`. Use synthetic data only.

## Updating & Deleting Knowledge Base Documents

```powershell
.\.venv\Scripts\python.exe -m support_copilot.manage_kb info --tenant shop-a
.\.venv\Scripts\python.exe -m support_copilot.manage_kb upsert examples/returns-v2-updated.json
.\.venv\Scripts\python.exe -m support_copilot.manage_kb delete returns --tenant shop-a
```

## Optional Live Gemini & Embeddings Mode

Model IDs are configured via environment variables (never hardcoded):

```powershell
$env:COPILOT_PROVIDER = "gemini"
$env:GEMINI_API_KEY = "<your-api-key>"
$env:GEMINI_MODEL = "<your-gemini-model>"
$env:GEMINI_EMBEDDING_MODEL = "<your-embedding-model>"
$env:GEMINI_EMBEDDING_PROFILE = "prefix" # or "task_type"

.\.venv\Scripts\python.exe -m support_copilot.embeddings --tenant shop-a
.\.venv\Scripts\python.exe -m support_copilot.embeddings --tenant shop-b
.\.venv\Scripts\python.exe -m support_copilot.run_batch --provider gemini --retrieval lexical --split dev --output reports/live-dev-lexical.json
.\.venv\Scripts\python.exe -m support_copilot.run_batch --provider gemini --retrieval hybrid --split dev --output reports/live-dev-hybrid.json
```

## Verification Scope & Limitations

- [Offline CI](.github/workflows/offline.yml) runs Python, browser, JS syntax and dev checks. In the [week 8 local evaluation](reports/week8/README.md), the final build retrieved and cited all 164 required question-source pairs.
- Gemini `generateContent` and `embedContent` integrations are verified with `httpx.MockTransport`; live Gemini API calls require setting `GEMINI_API_KEY` and model env vars.
- The [blank review template](reports/human-review-template.csv) remains available for an independent reviewer. The [week 7 per-claim notes](reports/week7/claim-review.csv) record an AI self-review of the test and confirmation splits.
- No live external ERP, Commerce Data Hub, payment gateway, email, or helpdesk adapters are connected.
