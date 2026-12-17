# E-commerce Support Copilot

E-commerce Support Copilot giúp nhân viên chăm sóc khách hàng của shop online chuyển tin nhắn tiếng Việt thành **phiếu xử lý có thể kiểm tra lại**. Mục tiêu là giảm số trường phải nhập tay ở khâu tiếp nhận yêu cầu giao hàng, đổi trả và hoàn tiền. Người dùng dán tin từ kênh bán hàng vào ứng dụng, xem đoạn văn bản làm căn cứ, sửa các trường rồi xác nhận trước khi chuyển phiếu vào hàng đợi nội bộ.

Ví dụ, với tin “Đơn DH6354 có áo khoác bị rách, mình muốn đổi hàng”, phiếu mong đợi có ý định **đổi/trả**, mã đơn **DH6354**, sản phẩm **áo khoác** và lý do **bị rách**.

## Mô hình và ứng dụng

- **Mô hình v5** dùng DistilBERT đa ngôn ngữ với hai đầu dự đoán. Một đầu phân loại ý định thành tra cứu giao hàng, đổi/trả, hoàn tiền hoặc khác/cần xem lại. Đầu còn lại gán nhãn từng token để xác định mã đơn, tên sản phẩm và lý do, kèm vị trí từng đoạn trong tin gốc.
- **Fine-tune trên CPU.** Từ bộ thí điểm 200 tin, dự án mở rộng phần huấn luyện lên 1.464 tin CSKH tiếng Việt tự tạo. 40 tin dev riêng dùng để chọn checkpoint. Dữ liệu gồm cách nói có dấu, không dấu, tin thiếu trường và tin nhắc nhiều sản phẩm. [Quy ước gán nhãn](data/extraction/README.md) · [Dữ liệu bổ sung v5](data/extraction/v5/train-notes.md)
- **Duyệt và lưu phiếu.** FastAPI chạy suy luận cục bộ trên CPU. Giao diện tô sáng các đoạn được trích. SQLite lưu cả dự đoán ban đầu và nội dung nhân viên đã xác nhận. Sau khi cài thư viện và checkpoint, ứng dụng có thể trích xuất khi ngắt mạng. [API trích xuất và xác nhận](support_copilot/extraction_api.py)

## Kết quả extraction

F1 của từng trường yêu cầu đúng nhãn **và** đúng cả hai ranh giới ký tự. Một phiếu đúng toàn bộ khi đúng ý định và khớp tất cả các đoạn mã đơn, sản phẩm, lý do, kể cả các trường phải để trống. Hai phiên bản được chấm trên cùng tin nhắn của từng tập.

| Tập đánh giá | F1 lý do, v4 → v5 | F1 sản phẩm, v4 → v5 | Phiếu đúng toàn bộ, v4 → v5 |
|---|---:|---:|---:|
| 64 tin mốc dùng phân tích lỗi | 28,57% → 24,10% | 43,86% → 40,00% | 9 → 8 |
| 64 tin mới, khóa trước khi chấm v5 | 30,77% → 59,38% | 23,08% → 38,36% | 16 → 24 |
| 64 tin độc lập của vòng v4 | 39,22% → 50,79% | 45,45% → 48,10% | 13 → 18 |

Trên tập mới, v5 điền đúng toàn bộ **24/64 phiếu (37,5%)**, tăng 8 phiếu so với v4. F1 mã đơn đạt 94,74% và macro-F1 của bốn ý định đạt 74,89%. Trên tập mốc, v5 khôi phục 3/6 lý do mà v4 từng mất, nhưng số đoạn lý do dự đoán sai tăng từ 17 lên 36 và số phiếu đúng giảm 1. Tất cả tập đánh giá đều là tin giả lập. [Báo cáo đầy đủ](reports/extraction/v5/README.md) · [Dự đoán từng tin mới](reports/extraction/v5/blind_v5-paired.csv) · [Dự đoán từng tin mốc](reports/extraction/v5/blind_v3-paired.csv)

## Chạy extraction v5 trên Windows

Từ thư mục gốc, cài môi trường bằng PowerShell và Python 3.12.

~~~powershell
py -3.12 -m venv .venv-ml
.\.venv-ml\Scripts\python.exe -m pip install -r requirements.txt -r requirements-extraction.txt
.\.venv-ml\Scripts\python.exe -m tools.prepare_extraction
~~~

Repo chứa tokenizer, manifest và 36 tensor đã fine-tune trong `artifacts/extraction/v5/fine-tuned.safetensors` (56,7 MB). Trên bản clone mới, lệnh `prepare_extraction` tải đúng phiên bản DistilBERT nền trong lần đầu rồi ghép thành checkpoint đầy đủ tại `artifacts/extraction/v5/model`. Nếu đã có trọng số nền ở máy, chạy `.\.venv-ml\Scripts\python.exe -m tools.prepare_extraction --base data/runtime/distilmbert` thay cho lệnh tải ở trên. Tệp `model.safetensors` hoàn chỉnh có SHA-256 `7a62383e74dccd8d1a6909ad445cf8b7863a2ebd5401190dc32f9e3d6da13914`, khớp checkpoint dùng để lập báo cáo. [Nguồn và giấy phép mô hình nền](artifacts/extraction/README.md) · [Manifest của v5](artifacts/extraction/v5/model/extraction.json)

Ứng dụng mặc định dùng checkpoint v5. Khi đã có thư viện và checkpoint đầy đủ, khởi động máy chủ ở chế độ offline.

~~~powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv-ml\Scripts\python.exe -m support_copilot --host 127.0.0.1 --port 8001
~~~

Mở [màn hình trích xuất phiếu](http://127.0.0.1:8001/extraction). API tạo bản nháp qua `POST /api/extraction`, nhận bản duyệt qua `POST /api/extraction/{id}/confirm` và liệt kê phiếu đã xác nhận qua `GET /api/extraction/queue`.

### Đánh giá, huấn luyện lại và kiểm thử

Để đo lại v5 trên tập 64 tin mới, chạy lệnh dưới đây từ một cửa sổ PowerShell khác tại thư mục gốc. Xem mục `model` trong `data/runtime/eval-v5/test-scores.json` để đọc số phiếu khớp toàn bộ và F1 của từng trường. Các lệnh tiếp theo chạy bộ kiểm thử Python, HTTP và trình duyệt với checkpoint thật. Bộ test giao diện mặc định dùng Chrome đã cài trên máy.

~~~powershell
$env:COPILOT_EXTRACTION_MODEL = (Resolve-Path artifacts/extraction/v5/model).Path
.\.venv-ml\Scripts\python.exe -m support_copilot.eval_extraction --model $env:COPILOT_EXTRACTION_MODEL --data data/extraction/v5/blind.jsonl --split test --output data/runtime/eval-v5
.\.venv-ml\Scripts\python.exe -m pip install -r requirements-ci.txt
$env:RUN_OFFLINE_EXTRACTION = "1"
.\.venv-ml\Scripts\python.exe -m unittest discover -s tests -v
.\.venv-ml\Scripts\python.exe -m unittest discover -s browser_tests -v
~~~

Mã huấn luyện, tập dữ liệu, cấu hình và báo cáo của từng phiên bản được lưu cùng repo. Để tự huấn luyện, chạy v1 từ mô hình nền, sau đó fine-tune nối tiếp v2, v3, v4 và v5 bằng trọng số của phiên bản trước. Để đối chiếu lại hai checkpoint gốc bằng `tools.compare_extraction --candidate v5`, cần có thêm bộ trọng số v4 gốc. Có thể đọc kết quả so sánh lưu sẵn theo từng phiếu ngay sau khi clone. [Huấn luyện v1](artifacts/extraction/README.md) · [v2](artifacts/extraction/v2/README.md) · [v3](artifacts/extraction/v3/README.md) · [v4](artifacts/extraction/v4/README.md) · [v5](artifacts/extraction/v5/README.md) · [CSV đối chiếu v4 và v5](reports/extraction/v5/blind_v5-paired.csv)

### Thông tin dự án cho CV

Xây dựng ứng dụng NLP chuyển tin nhắn CSKH tiếng Việt thành phiếu xử lý cho shop online. Fine-tune DistilBERT trên CPU với 1.464 tin tự tạo để phân loại ý định và trích xuất mã đơn, sản phẩm, lý do. Tích hợp mô hình vào API FastAPI và giao diện duyệt phiếu, lưu kết quả bằng SQLite và đánh giá bằng F1 từng trường cùng tỷ lệ phiếu đúng toàn bộ.

## English policy and order workbench

The English demo helps support staff review cited replies and hand off customer questions. The [roadmap](ROADMAP.md) describes its release criteria.

See [release notes and demo checks](RELEASE.md) for setup, startup and recovery.

**v0.2.0 is prepared for an internal offline demo in English.** Across four revised replies the draft text is 48.8% shorter than RC4. The final build passed all 288 regression cases. The last unseen round scored 23/24 before follow-up fixes. See the [week 8 review](reports/week8/README.md), [earlier walkthrough](reports/week5/demo/walkthrough.webm) and [setup instructions](#quickstart-windows-powershell).

## Key Capabilities & Boundaries

- **Versioned, Tenant-Scoped Knowledge Base (`support_copilot/kb.py`)**:
  - Seed corpus (`data/corpus.json`): 28 document/version records (22 active published Shop A records as of fixed demo business date `2026-12-13`, plus Shop A expired `returns` v1, future `returns` v3, superseded `shipping` v1, unpublished `draft`, and 2 Shop B records).
  - Pre-filtering before ranking and in `GET /api/sources/{chunk_id}` enforces: `tenant_id`, `status == 'published'`, `effective_from <= business_date <= effective_to`, and highest active `version`.
  - Chunk IDs include tenant, document, version, index, and content hash (`{tenant}__{doc}__v{ver}__c{idx}__{hash}`). Updating a document in-place via `manage_kb` changes the chunk hash, invalidates old source URLs, and increments `kb_revision`.
- **Local BM25 retrieval (`support_copilot/retrieval.py`)**
  - Offline BM25 in pure Python with case/diacritic folding (`normalize_text`) and unigram + adjacent-bigram indexing.
- **Server-Scoped Order Tool (`support_copilot/orders.py`)**:
  - Principal (`actor_id`, `tenant_id`, `customer_id`) is derived on the server from `X-Demo-Context` (`alice`, `bob`, `carol`); `/api/ask` rejects body-supplied identity fields.
  - Parameterized SQLite lookup returns allowlisted fields only (`order_id`, `status`, `items`, `total`, `currency`, `tracking`, `eta`, `updated_at`, `observed_at`), keeping `shipping_address`, `customer_email`, and `payment_last4` out of responses and model prompts.
  - Unauthorized cross-tenant/cross-customer orders and nonexistent orders return identical `denied` / `404` responses.
  - Missing, multiple, incomplete, or conflicting order IDs trigger `clarify`.
- **Grounded Generation & Human Review Workflow (`support_copilot/providers.py`, `support_copilot/service.py`)**:
  - [Evidence selection](support_copilot/evidence.py) keeps complete paragraphs before a suspicious note. An inseparable top hit leads to `insufficient` and manual review.
  - After order authorization, [answer planning](support_copilot/answering.py) checks each requested topic against active passages. Missing evidence skips generation. A refund timeline does not establish that the bank credited an account. The UI uses `reason_code` to guide follow-up.
  - The offline `extractive-v4` provider selects relevant sentences and requested order facts. It can shorten known compound statements about rerouting and water resistance while keeping the conditions and warnings. Reviewers can inspect the cited source for each claim.
  - Excerpts carry `is_excerpt` and the original ID and hash. The source viewer explicitly opens the original unfiltered document with a warning. The checks on generated text, edits and handoff notes are heuristic and can miss novel instructions or flag legitimate text.
  - The editor blocks approval until edits are saved with a reason or discarded. It sends `expected_text` alongside `expected_revision`. The API checks both under the write lock and returns HTTP 409 on a mismatch. Revision-only clients remain supported.
  - Switching contexts clears customer-specific fields and invalidates pending responses. Manual order lookups are displayed separately from draft evidence. A conflicting edit can be compared with the saved version, and a KB change offers regeneration from the original question.
  - Verification rejects missing or fabricated citations, numbers absent from the cited passages, and order ETA dates without estimate wording. The save transaction rechecks `kb_revision` and discards stale claims and sources.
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
.\.venv\Scripts\python.exe -m support_copilot --host 127.0.0.1 --port 8001
```

Open `http://127.0.0.1:8001`.

## Running Tests & Baseline Evaluation

For a clean CI-style run, create a fresh virtual environment with Python 3.12 or 3.14 and use Node 24+. The locked test environment includes Starlette's `httpx2` client.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -W error -c "import fastapi.testclient"
$env:PYTHONUTF8 = "1"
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

The 21 English workflows run at 1366×900 and 390×844. Together with the Vietnamese extraction workflow, the suite contains 43 browser tests. Failed workbench tests save traces under `data/runtime/browser-failures`. Inspect a trace with `.\.venv\Scripts\python.exe -m playwright show-trace <path-to-zip>`. Use synthetic data only.

## Updating & Deleting Knowledge Base Documents

```powershell
.\.venv\Scripts\python.exe -m support_copilot.manage_kb info --tenant shop-a
.\.venv\Scripts\python.exe -m support_copilot.manage_kb upsert examples/returns-v2-updated.json
.\.venv\Scripts\python.exe -m support_copilot.manage_kb delete returns --tenant shop-a
```

## Verification Scope & Limitations

- [Offline CI](.github/workflows/offline.yml) runs Python, browser, JS syntax and dev checks. In the [week 8 local evaluation](reports/week8/README.md), the final build retrieved and cited all 164 required question-source pairs.
- The [blank review template](reports/human-review-template.csv) remains available for an independent reviewer. The [week 7 per-claim notes](reports/week7/claim-review.csv) record an AI self-review of the test and confirmation splits.
- No live external ERP, Commerce Data Hub, payment gateway, email, or helpdesk adapters are connected.
