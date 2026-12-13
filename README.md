# E-commerce Support Copilot — Versioned Knowledge, Scoped Order Lookup & Human Review

Local prototype of an internal e-commerce customer support copilot built according to [Ecommerce-Support-Copilot-Implementation-VI.md](Ecommerce-Support-Copilot-Implementation-VI.md).

## Key Capabilities & Boundaries

- **Versioned, Tenant-Scoped Knowledge Base (`support_copilot/kb.py`)**:
  - Seed corpus (`data/corpus.json`): 28 document/version records (22 active published Shop A records as of fixed demo business date `2026-12-13`, plus Shop A expired `returns` v1, future `returns` v3, superseded `shipping` v1, unpublished `draft`, and 2 Shop B records).
  - Pre-filtering before ranking and in `GET /api/sources/{chunk_id}` enforces: `tenant_id`, `status == 'published'`, `effective_from <= business_date <= effective_to`, and highest active `version`.
  - Chunk IDs include tenant, document, version, index, and content hash (`{tenant}__{doc}__v{ver}__c{idx}__{hash}`). Updating a document in-place via `manage_kb` changes the chunk hash, invalidates old source URLs, and increments `kb_revision`.
- **Offline Lexical & Optional Hybrid Retrieval (`support_copilot/retrieval.py`, `support_copilot/embeddings.py`)**:
  - Offline BM25 in pure Python with Vietnamese case/diacritic normalization and unigram + adjacent-bigram indexing.
  - Optional Gemini `embedContent` client supporting `prefix` and `task_type` profiles, validated vectors, and SQLite embedding cache keyed by `(model, profile, tenant_id, chunk_id, title, text)`.
  - Hybrid mode merges BM25 and cosine similarity over active permitted chunks via Reciprocal Rank Fusion (`k = 60`), explicitly falling back to `lexical_fallback` if vectors are missing or the API fails.
- **Server-Scoped Order Tool (`support_copilot/orders.py`)**:
  - Principal (`actor_id`, `tenant_id`, `customer_id`) is derived on the server from `X-Demo-Context` (`alice`, `bob`, `carol`); `/api/ask` rejects body-supplied identity fields.
  - Parameterized SQLite lookup returns allowlisted fields only (`order_id`, `status`, `items`, `total`, `currency`, `tracking`, `eta`, `updated_at`, `observed_at`), keeping `shipping_address`, `customer_email`, and `payment_last4` out of responses and model prompts.
  - Unauthorized cross-tenant/cross-customer orders and nonexistent orders return identical `denied` / `404` responses.
  - Missing, multiple, or conflicting order IDs trigger `clarify`.
- **Grounded Generation & Human Review Workflow (`support_copilot/providers.py`, `support_copilot/service.py`)**:
  - Offline `extractive` baseline quotes up to 3 retrieved chunks and scoped order summary.
  - Optional `gemini` provider calls `/v1beta/models/{model}:generateContent` with JSON Schema structured outputs, untrusted-data framing, and `usageMetadata` tracking.
  - Post-generation verification rejects fabricated citation IDs, re-checks active permissions, and drops claims if `kb_revision` changed mid-generation.
  - State machine `draft -> approved -> handed_off` preserves `original_answer` / `original_text`, requires edit reason, records audit trails, enforces `expected_revision` + `KB_CHANGED` under SQLite write locks, and creates idempotent local mock tickets (`UNIQUE(draft_id)`, including stale-revision replay).

## Quickstart (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m support_copilot
```

Open `http://127.0.0.1:8001`.

## Running Tests & Baseline Evaluation

```powershell
# Automated unit & integration tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Baseline offline batch run & scoring (36 test questions)
.\.venv\Scripts\python.exe -m support_copilot.run_batch --provider extractive --split test --output reports/baseline-test.json
.\.venv\Scripts\python.exe -m support_copilot.evaluate --predictions reports/baseline-test.json --split test --output reports/baseline-test-evaluation.json --human-template reports/human-review-template.csv
```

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

- Offline unit/integration suite (`tests/`), HTTP `TestClient` workflow/ACL tests, JS syntax check (`node --check`), and 36-question `extractive` baseline evaluation (`reports/baseline-test-evaluation.json`) run locally without API keys.
- Gemini `generateContent` and `embedContent` integrations are verified with `httpx.MockTransport`; live Gemini API calls require setting `GEMINI_API_KEY` and model env vars.
- `reports/human-review-template.csv` contains blank `0/1/2` scoring columns pending manual human rubric review.
- No live external ERP, Commerce Data Hub, payment gateway, email, or helpdesk adapters are connected.
