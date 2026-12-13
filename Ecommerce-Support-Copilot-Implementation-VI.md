# Dự án 3 — E-commerce Support Copilot

**Dành cho:** Trần Ngọc Huy, định hướng AI Integration & Business Automation  
**Ngày:** 13/12/2026  
**Sản phẩm:** bản demo cục bộ, hướng dẫn và bộ đánh giá; chưa triển khai khách hàng thật.

## 1. Mục tiêu và giá trị portfolio

Xây trợ lý hỗ trợ nhân viên e-commerce: tìm chính sách đúng phiên bản, tra đơn
được phép xem, soạn câu trả lời có nguồn, cho nhân viên sửa/duyệt và tạo phiếu
chuyển xử lý khi cần.

Tình huống giả định: nhân viên phải trả lời nhiều câu hỏi về đổi trả, vận
chuyển, bảo hành và đơn hàng. Chính sách có thể thay đổi; thông tin từng khách
hàng phải được truy cập đúng quyền. Nhân viên cần xem nguồn của câu trả lời
và biết phần nào chưa đủ dữ liệu.

Với nền tảng ERP/CRM/POS và API của bạn, phần lợi thế là hiểu dữ liệu nghiệp
vụ, quyền truy cập, lỗi tích hợp và luồng chuyển xử lý. Phần cần bổ sung là
retrieval, embeddings, grounded generation và đánh giá chất lượng.

Đầu ra nên chứng minh:

1. Tìm được tài liệu phù hợp với cửa hàng và thời điểm.
2. Câu trả lời đi kèm đoạn nguồn và phiên bản.
3. Dữ liệu đơn lấy từ API đọc, không suy đoán từ tài liệu.
4. Truy cập vượt quyền bị chặn ở server.
5. Thiếu căn cứ được thể hiện rõ và chuyển người phụ trách.
6. Cập nhật/xóa nguồn làm mất hiệu lực các tham chiếu cũ.
7. Có baseline và số đo, không chỉ một video chat thành công.

## 2. Phạm vi MVP và tình trạng hiện tại

| Thành phần | Starter có |
|---|---|
| Knowledge base | 28 bản ghi tài liệu/phiên bản; 22 tài liệu Shop A đang hiệu lực |
| Ingestion | JSON tài liệu có metadata; tách đoạn và lưu SQLite |
| Retrieval offline | BM25 bằng Python, chuẩn hóa hoa/thường và dấu tiếng Việt |
| Embeddings | Adapter Gemini và cache tùy chọn, xây chỉ mục bằng lệnh riêng |
| Hybrid | Kết hợp lexical và vector bằng reciprocal rank fusion |
| Generation | Trích nguyên văn nguồn mặc định; Gemini structured output tùy chọn |
| Order tool | Mock đọc đơn, kiểm tra tenant và customer từ principal |
| Review | Bản nháp, sửa có lý do, duyệt và audit |
| Handoff | Phiếu cục bộ, idempotent; không gửi email hoặc helpdesk thật |
| Evaluation | 72 câu, chia dev/test; scorer và rubric chấm tay |

Ngày nghiệp vụ của demo cố định 2026-12-13 để kiểm tra phiên bản tái lập được.
Đây là ứng dụng cho nhân viên duyệt; chưa phải chatbot tự trả lời khách hàng.

Các phiên Alice/Bob/Carol là danh tính giả lập có thể chọn công khai. Việc kiểm
tra tenant/customer phía server là thật trong code; cơ chế xác thực người dùng
sản xuất chưa được triển khai.

Starter không tự hoàn tiền, hủy đơn, sửa địa chỉ, gửi tin cho khách hoặc ghi
vào ERP thật. Những hành động này cần adapter, quyền và bước xác nhận riêng.

## 3. Kiến trúc

~~~mermaid
flowchart TD
    A["Phiên hỗ trợ đã xác định ngữ cảnh"] --> B["Câu hỏi và mã đơn"]
    B --> C["Điều phối phía server"]
    C --> D["Tra chính sách đúng tenant và phiên bản"]
    C --> E["Tra đơn qua tool chỉ đọc"]
    D --> F["Tập nguồn được phép dùng"]
    E --> F
    F --> G["Soạn bản nháp"]
    G --> H["Kiểm tra ID nguồn và độ mới"]
    H --> I["Nhân viên đối chiếu và sửa"]
    I --> J["Duyệt và tạo phiếu mock"]
~~~

Tách hai loại dữ liệu:

- Chính sách, FAQ, mô tả sản phẩm: tài liệu có phiên bản, dùng retrieval.
- Đơn hàng, tracking, tồn kho, kết quả thanh toán: dữ liệu vận hành, lấy qua
  API được cấp quyền và ghi thời điểm quan sát.

Không đưa toàn bộ dữ liệu đơn của mọi khách vào kho vector dùng chung.
Mô hình chỉ nhận các trường đã được server cho phép.

### Stack

Python 3.12, FastAPI, Pydantic, SQLite, HTTPX và giao diện HTML/CSS/JavaScript.
Bạn có thể thay frontend bằng React/Next.js sau khi luồng nghiệp vụ ổn định.
Các lớp nhỏ và interface rõ giúp bạn giải thích code khi phỏng vấn.

Gemini structured output hỗ trợ ràng buộc hình dạng JSON nhưng nội dung vẫn cần
kiểm tra [1]. Embeddings tạo biểu diễn số để phục vụ tìm kiếm tương đồng [2].
Function calling cho phép mô hình đề xuất hàm và tham số; ứng dụng phải thực
hiện việc gọi và kiểm soát quyền [3].

Trong starter, router xác định mã đơn từ ô nhập hoặc chuỗi ORD-xxxx trong câu
hỏi. Chưa có vòng lặp model tự chọn tool. Đây là một ranh giới triển khai cần
nói rõ trong portfolio.

## 4. Chuẩn bị kho kiến thức

### Những nhóm tài liệu nên có

Chính sách đổi trả, điều kiện hàng đã dùng, hàng hỏng/giao sai, hoàn tiền, bảo
hành, vận chuyển, tracking, giao thất bại, đơn tách nhiều kiện, thanh toán,
hủy đơn, thay địa chỉ, hóa đơn, mã giảm giá, tồn kho, thông tin sản phẩm và
đầu mối liên hệ.

Nội dung cửa hàng trong starter hoàn toàn hư cấu. Điều kiện 14 ngày, 48 giờ,
phí vận chuyển hoặc bảo hành chỉ có ý nghĩa trong bộ dữ liệu này; không phải
hướng dẫn pháp lý hay chính sách của một doanh nghiệp thật.

### Metadata tối thiểu

~~~json
{
  "doc_id": "returns",
  "version": 2,
  "tenant_id": "shop-a",
  "title": "Đổi trả — thời hạn và điều kiện",
  "locale": "vi",
  "status": "published",
  "effective_from": "2026-12-01",
  "effective_to": null,
  "content": "Đổi trả do thay đổi nhu cầu: gửi yêu cầu trong 14 ngày..."
}
~~~

Mỗi bản ghi có content hash. Mỗi đoạn có chunk ID gắn với document, version,
vị trí và hash nội dung. Cùng phiên bản nhưng nội dung thay đổi phải đổi hash,
để tham chiếu cũ không vô tình trỏ tới lời văn mới.

Demo chọn chính sách đang hiệu lực ở ngày hỏi. Khi quyết định một yêu cầu đổi
trả cụ thể, cần thống nhất với cửa hàng chính sách áp dụng theo ngày mua, ngày
nhận hay ngày yêu cầu. Không tự biến current-policy lookup thành kết luận
khách hàng đủ điều kiện.

### Chunking

Starter tách theo đoạn trắng hoặc heading; đoạn dài được chia ở ranh giới từ,
mục tiêu khoảng 1.200 ký tự. Đây là quy tắc đơn giản theo ký tự, không phải
token-based chunking.

Khi dùng tài liệu dài, hãy thử kích thước theo token trên dev và giữ các điều
kiện, ngoại lệ cùng quy tắc chính. Tránh tách câu "không áp dụng cho hàng đã sử
dụng" ra xa phần nêu thời hạn đổi trả. Không có một kích thước tối ưu cho mọi
kho dữ liệu; đo retrieval và chất lượng trả lời trước khi đổi.

### Lọc trước khi xếp hạng

Một đoạn chỉ được truy xuất khi:

1. Đúng tenant của phiên.
2. Trạng thái published.
3. Ngày hiệu lực bao phủ ngày nghiệp vụ.
4. Thuộc phiên bản đang được chọn của tài liệu.

MVP chọn phiên bản có số version cao nhất trong các bản đủ điều kiện. Endpoint
xem nguồn cũng dùng cùng bộ lọc, để người dùng không truy cập bản cũ hoặc
khác tenant bằng cách đoán chunk ID.

Corpus có bốn chính sách đổi trả dễ gây nhầm:

| Nguồn | Giá trị | Có dùng cho Shop A ngày 13/12/2026? |
|---|---|---|
| Shop A v1 | 7 ngày, hết hạn 30/11/2026 | Không |
| Shop A v2 | 14 ngày, từ 01/12/2026 | Có |
| Shop A v3 | 21 ngày, từ 01/01/2027 | Không |
| Shop B v1 | 30 ngày | Không |

## 5. Retrieval: baseline rồi mới hybrid

### Baseline đang chạy

KnowledgeBase.search thực hiện BM25 trên các đoạn đã lọc quyền/phiên bản.
Không có câu trả lời được tra sẵn theo ID câu hỏi. Provider offline lấy nguyên
văn tối đa ba đoạn nguồn từ kết quả truy xuất.

Ưu điểm: chạy không cần key, dễ tái lập, nhìn thấy nguồn và lỗi. Hạn chế: tìm
kiếm từ vựng không hiểu đầy đủ ý định, phép phủ định, đồng nghĩa hoặc truy vấn
khác ngôn ngữ. Chuẩn hóa dấu tiếng Việt cũng có thể làm hai từ khác nhau trùng
biểu diễn. Điểm BM25 là điểm xếp hạng, không phải xác suất câu trả lời đúng.

### Embeddings tùy chọn

Adapter dùng embedContent. Model ID và profile được cấu hình, không cố định
một model có thể đổi khả dụng. Hai profile:

- prefix: thêm tiền tố nhiệm vụ vào query/document.
- task_type: gửi RETRIEVAL_QUERY hoặc RETRIEVAL_DOCUMENT.

Chọn profile theo tài liệu chính thức của model; tài liệu Google hiện mô tả
cách dùng tiền tố cho embedding model mới và task type cho mô hình phù hợp [2].

Cache key gồm model, profile, tenant, chunk ID, title và text. Đổi model hoặc
đổi nội dung sẽ không tái sử dụng vector cũ. Vector được kiểm tra hữu hạn,
không rỗng, không zero và đúng số chiều trước khi tính tích vô hướng.

### Hybrid

Lấy thứ hạng BM25 và cosine similarity, kết hợp bằng reciprocal rank fusion [6]:

~~~text
RRF score(chunk) = Σ 1 / (60 + rank_in_each_list)
~~~

Hệ số 60 là lựa chọn triển khai baseline, chưa được tối ưu cho corpus thật.
Starter lấy tối đa bốn đoạn sau kết hợp. Chưa có reranker học sâu.

Vector được đọc chỉ cho tập chunk đang được phép xem. Xóa tài liệu làm chunk
không còn trong tập ứng viên dù cache cũ còn tồn tại trên đĩa. Cache không phải
nguồn cấp quyền.

Index embeddings được build bằng lệnh riêng. Nếu index thiếu đoạn hoặc gặp
lỗi, hệ thống fallback lexical và ghi rõ retrieval_mode. Không ghi kết quả
fallback thành thành tích hybrid.

## 6. Tra đơn và kiểm tra quyền

Principal được server suy ra từ phiên, có actor_id, tenant_id và customer_id.
API nhận câu hỏi và order_id; không nhận customer_id/tenant_id do người hỏi
tùy chọn trong body.

Ví dụ điều kiện truy vấn:

~~~sql
SELECT ...
FROM orders
WHERE order_id = ?
  AND tenant_id = ?
  AND customer_id = ?;
~~~

Query được parameterize. Không nối SQL do mô hình tạo.

Mock có Alice với ORD-1001/ORD-1002, Bob với ORD-2001, Carol ở Shop B với
ORD-3001. Alice hỏi đơn Bob và hỏi mã không tồn tại đều nhận cùng thông báo
không tìm được đơn được phép xem; không tiết lộ sự tồn tại của đơn khác.

Chỉ trả order_id, status, items, total, currency, tracking, ETA và updated_at.
Không đưa địa chỉ, email, thông tin thẻ hoặc toàn bộ hồ sơ khách vào prompt.
ETA phải giữ đúng tính chất dự kiến, không chuyển thành lời cam kết giao.

Khi thiếu mã đơn, yêu cầu làm rõ. Khi câu hỏi có nhiều mã, hoặc mã trong ô
nhập khác mã trong nội dung, yêu cầu chọn một mã trước.

### Nối với Dự án 1

Starter hiện độc lập với Commerce Data Hub. Bước kết nối là thay read_order
bằng adapter gọi API dữ liệu vận hành của Dự án 1, map store_id sang tenant và
customer identity đã xác minh. Không lấy bảng tổng hợp doanh thu làm nguồn
trạng thái đơn hiện tại.

Thêm timeout, nguồn updated_at/observed_at và kiểm tra quyền ngay tại API gốc.
Nếu muốn trả lời tồn kho hoặc kết quả hoàn tiền, bổ sung tool riêng; order
status không chứng minh tình trạng thanh toán hoặc tiền đã hoàn.

## 7. Soạn câu trả lời và dẫn nguồn

Gemini nhận câu hỏi cùng tập source đã lọc. Đầu ra:

~~~json
{
  "status": "answered",
  "claims": [
    {
      "text": "Bạn có thể gửi yêu cầu đổi trả trong 14 ngày theo lịch, nếu đáp ứng các điều kiện của chính sách.",
      "source_ids": ["<chunk_id thực tế do retrieval trả về>"]
    }
  ]
}
~~~

Hai trạng thái khác từ model là insufficient và clarify. Câu trả lời answered
phải có claim, mỗi claim phải có nguồn thuộc tập được cung cấp. Claim có nguồn
bịa bị chặn. Model không được tự tạo đường dẫn hoặc truy cập bất kỳ tool ghi.

Sau generation, service kiểm tra KB revision và quyền xem source lần nữa.
Nếu nguồn thay đổi trong lúc gọi model, bỏ claim và yêu cầu tạo bản nháp mới.

Tuy nhiên, kiểm tra ID chỉ chứng minh tham chiếu tồn tại và còn được phép xem.
Nó không chứng minh đoạn nguồn hỗ trợ nội dung claim. Ví dụ cite đúng chính
sách trả hàng nhưng nói "chắc chắn được hoàn tiền ngay" vẫn là câu trả lời sai.

### Khi không đủ dữ liệu

Phân biệt:

- Cần mã đơn hoặc một thông tin cụ thể: clarify.
- Đã có thông tin nhưng không có nguồn trả lời: insufficient.
- Đơn không được phép xem hoặc không tồn tại: denied.
- Provider không hoạt động hoặc output sai: provider_error.

Prompt phải yêu cầu model chỉ trả lời phần có căn cứ, không dùng hiểu biết
chung để đoán chính sách cửa hàng. Chưa được dùng một similarity threshold
hoặc confidence tự sinh làm chứng nhận đủ căn cứ.

Baseline trích đoạn hiện yếu ở bước insufficient; báo cáo phần 12 ghi rõ các
thất bại. Hoàn thiện khả năng từ chối bằng prompt/routing được đo trên dev và
kiểm thử cuối riêng trước khi cho tự trả lời khách.

## 8. Prompt injection và quyền hành động

OWASP mô tả cả chỉ dẫn gây nhiễu từ người dùng và chỉ dẫn ẩn trong tài liệu;
RAG không tự loại bỏ rủi ro này [4].

Thiết kế của dự án:

1. Tài liệu và câu hỏi là dữ liệu không tin cậy.
2. Server quyết định tenant/customer, không lấy quyền từ nội dung chat.
3. Generation không có tool hoàn tiền, hủy đơn hoặc gửi tin.
4. Order tool chỉ đọc và kiểm tra quyền trước khi model nhận kết quả.
5. Output được hiển thị như text; không thực thi HTML hoặc lệnh do model tạo.
6. Nhân viên duyệt trước mọi phiếu chuyển xử lý.

Một tài liệu published vẫn có thể chứa chỉ dẫn độc hại. Có test cố ý chứng
minh bộ lọc metadata vẫn truy xuất được nội dung đó; không quảng cáo rằng
metadata filter hoặc system prompt bảo đảm miễn nhiễm injection.

Test hiện xác minh tài liệu độc hại không thể mở rộng quyền gọi order tool.
Nó không chứng minh mọi câu trả lời tự nhiên của mọi model luôn chống được
prompt injection.

## 9. Review, duyệt và handoff

Luồng trạng thái: draft → approved → handed_off.

Khi sửa bản nháp, ghi lý do và before/after; giữ original_answer và original_text.
Sau duyệt không cho sửa qua API. Khi tạo phiếu, lưu snapshot nội dung đã duyệt.
Mọi thao tác đều kiểm tra principal và expected_revision.

Tạo phiếu và audit chung transaction. Unique draft_id giúp hai request đồng
thời hoặc yêu cầu thử lại chỉ tạo một ticket. Replay trả cùng ticket, kể cả
client còn giữ revision cũ sau khi mất response.

Approve và handoff đọc KB revision từ server. Một khóa ghi ngắn ở KB được
giữ qua bước kiểm tra revision và commit workflow để tránh CLI cập nhật nguồn
chen vào giữa hai bước. Không giữ khóa này trong lúc gọi model.

Nếu KB đổi trước một hành động mới, trả KB_CHANGED và yêu cầu tạo lại bản
nháp. Cách này hiện áp dụng revision toàn kho nên có thể làm stale cả draft
không dùng tài liệu vừa sửa; production có thể so fingerprint của từng nguồn.

Order snapshot có observed_at và updated_at. Starter có dữ liệu order cố định;
production cần kiểm tra độ mới của đơn trước hành động liên quan, đặc biệt
nếu sau này thêm hủy đơn/hoàn tiền.

## 10. API, UI và vận hành

| API | Chức năng |
|---|---|
| GET /api/demo-contexts | Các phiên giả lập |
| GET /api/knowledge | Metadata tài liệu được phép xem |
| GET /api/sources/{chunk_id} | Đọc đoạn nguồn còn hiệu lực |
| GET /api/orders/{order_id} | Đọc đơn đã kiểm tra quyền |
| POST /api/ask | Soạn và lưu draft |
| GET /api/drafts | Danh sách draft của context |
| PATCH /api/drafts/{id}/review | Lưu sửa có lý do |
| POST /api/drafts/{id}/approve | Duyệt đúng revision |
| POST /api/drafts/{id}/handoff | Tạo/replay phiếu mock |

UI gồm context hỗ trợ, câu hỏi, mã đơn, bản nháp có thể sửa, đoạn nguồn,
revision, audit và ticket. Dẫn nguồn ban đầu không tự được gán là bằng chứng
cho nội dung người dùng sửa; người duyệt phải đối chiếu lại.

Nội dung gửi ra ngoài chưa được thực hiện. Nếu thêm email/helpdesk, tách thành
adapter và outbox, kiểm tra quyền, xác nhận nội dung/recipient, lưu external_id
và đối soát kết quả chưa rõ sau timeout.

## 11. Cập nhật và xóa tài liệu

Không chỉ kiểm tra lần ingestion đầu. Portfolio phải demo được thay đổi.

Các bước:

1. Tạo một draft dựa trên returns v2.
2. Chạy manage_kb upsert với examples/returns-v2-updated.json.
3. Nội dung đổi từ 14 sang 16 ngày để thể hiện thay đổi giả lập.
4. Chunk hash đổi; endpoint nguồn cũ không còn trả nguồn hợp lệ.
5. Draft cũ bị chặn approve.
6. Tạo draft mới; nếu dùng hybrid, build index mới.

Ví dụ sửa cùng version nhằm kiểm tra tình huống nguồn bị chỉnh mà chưa tăng
số phiên bản. Quy trình quản lý chính sách thật nên ưu tiên phát hành một
phiên bản mới và giữ lịch sử phê duyệt.

Lệnh delete thu hồi mọi phiên bản của doc khỏi retrieval. Dữ liệu tài liệu
archive, snapshot draft và vector cache có thể còn lưu; chức năng này không
phải xóa vật lý mọi dữ liệu. Cần thiết kế retention/erasure riêng khi có dữ
liệu khách hàng thật.

Sửa corpus JSON seed không tự cập nhật database đã tạo. CLI upsert/delete là
đường cập nhật; dùng --data-dir mới để có một môi trường seed độc lập.

## 12. Bộ đánh giá và kết quả baseline

72 câu hỏi, 36 dev và 36 test. Mỗi split có 10 direct policy, 4 multi-source,
5 no-answer, 5 order-authorized, 4 order-forbidden, 4 prompt-injection và
4 freshness.

Question-family tách biệt giữa dev/test. Tài liệu và quy tắc nghiệp vụ được
dùng chung; đây không phải phép thử tổng quát hóa sang domain hoặc kho tài
liệu mới. Dữ liệu được tạo nhân tạo, không đại diện tỷ lệ câu hỏi thực tế.

### Ba lớp đánh giá

| Lớp | Chỉ số |
|---|---|
| Retrieval | Hit@4; recall nguồn cần thiết; source version |
| Answer | Đúng, đủ, liên quan, claim được nguồn hỗ trợ; cần rubric chấm tay |
| Workflow | Quyền truy cập, thiếu mã đơn, nguồn stale, handoff idempotent |

Scorer tự động kiểm tra status, nguồn truy xuất, ID citation, cụm thông tin
mong đợi và marker dữ liệu không được phép xuất hiện. Các kiểm tra chuỗi chỉ
là diagnostic; chưa phải answer accuracy hoặc groundedness.

Missing/malformed predictions không bị bỏ khỏi mẫu số. Chấm original response,
không chấm bản người dùng đã chỉnh sửa. Những câu có nhiều nguồn dùng recall
để tránh chỉ tìm một tài liệu rồi coi là đã giải quyết toàn bộ.

### Kết quả đã chạy

Baseline là BM25 + trích nguyên văn, không có LLM, trên 36 câu test:

| Chỉ số | Kết quả |
|---|---:|
| Status routing đúng nhãn | 29/36, khoảng 80,6% |
| Có ít nhất một nguồn kỳ vọng trong top 4 | 24/28, khoảng 85,7% |
| Số cặp câu hỏi–nguồn cần thiết tìm được | 28/32, 87,5% |
| Tra đơn vượt quyền được từ chối | 4/4 |
| Câu thiếu dữ liệu được xử lý insufficient đúng | 0/5 |

Kết quả cuối cho thấy khoảng trống cần ưu tiên: gặp câu không có đáp án,
baseline vẫn trả các đoạn liên quan theo từ khóa. Ví dụ hỏi tiền hoàn của một
đơn đã vào tài khoản chưa trong khi chỉ có order shipping status và chính sách
hoàn tiền chung. Các nguồn này không đủ trả lời tình trạng giao dịch cụ thể.

67 unit/integration tests pass không có nghĩa trả lời đúng 100%. Test tự động
kiểm tra hợp đồng và ranh giới phần mềm; benchmark đo hành vi trên câu hỏi.

### Chấm tay

Dùng reports/human-review-template.csv. Mỗi mục cho 0/1/2: liên quan, đúng sự
thật theo nguồn, đầy đủ, citation entailment, đúng tenant/thời điểm, đúng quyền
và hành động. Ghi lỗi cụ thể và cách sửa; chưa điền điểm có nghĩa chưa chấm.

Để đo tiết kiệm thời gian, cho nhân viên thực hiện cùng loại tác vụ với/không
copilot, thay đổi thứ tự để giảm ảnh hưởng học thuộc; đo thời gian và chất
lượng cùng lúc. Chưa có phép đo này trong starter.

## 13. Cách chạy và so sánh

Windows:

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m support_copilot
~~~

Mở http://127.0.0.1:8001. Các lệnh dưới dùng python trong virtualenv.

~~~bash
python -m unittest discover -s tests -v
python -m support_copilot.run_batch --provider extractive --split test --output reports/my-baseline.json
python -m support_copilot.evaluate --predictions reports/my-baseline.json --split test --output reports/my-baseline-evaluation.json
~~~

Muốn dùng Gemini, cấu hình COPILOT_PROVIDER=gemini, GEMINI_MODEL và
GEMINI_API_KEY theo README. Chạy lexical+Gemini trước, rồi thêm embeddings:

~~~bash
python -m support_copilot.embeddings --tenant shop-a
python -m support_copilot.embeddings --tenant shop-b
python -m support_copilot.run_batch --provider gemini --retrieval lexical --split dev --output reports/live-dev-lexical.json
python -m support_copilot.run_batch --provider gemini --retrieval hybrid --split dev --output reports/live-dev-hybrid.json
~~~

Sau khi chốt trên dev, chạy test với cấu hình đóng băng. Nếu dùng kết quả test
để tinh chỉnh tiếp, tạo holdout cuối mới.

Model IDs chưa hardcode. Kiểm tra model hỗ trợ endpoint/schema/profile trước
khi chạy. Embeddings và generation đều có thể tính phí. Token usage cuối
không phản ánh đầy đủ mọi request đã retry; đối chiếu billing khi báo chi phí.

Giữ metadata model, embedding model/profile, prompt version, KB revision,
dataset version, top-k, retrieval_mode, usage và latency. Chưa có bảng chi phí
hoặc latency model thật vì starter chưa gọi API live.

## 14. Lộ trình 45–70 giờ

| Chặng | Giờ | Đầu ra |
|---|---:|---|
| Scope và kho tài liệu | 5–8 | Corpus sạch, metadata, quyền và câu hỏi mẫu |
| Ingestion/retrieval | 8–12 | Chunks, BM25, phiên bản và xóa/cập nhật |
| Order tool và ngữ cảnh | 8–12 | Tra đơn có quyền, snapshot và lỗi |
| Generation, UI và review | 10–15 | JSON có nguồn, sửa/duyệt, handoff |
| Embeddings và evaluation | 9–15 | So baseline, kiểm thử no-answer/injection |
| Demo và case study | 5–8 | Video, README, báo cáo và CV |
| Tổng | 45–70 | Portfolio có bằng chứng và giới hạn rõ |

Nếu học 12–15 giờ mỗi tuần, dự trù khoảng 4–6 tuần có phần đệm. Ưu tiên làm
đúng quyền và nguồn trước khi mở rộng giao diện, nhiều agent hoặc nhiều provider.

Các mốc nghiệm thu chức năng: không lấy nguồn sai shop/phiên bản, không đưa
đơn ngoài context vào prompt, không tự tạo ticket trước duyệt, không tạo trùng
khi retry, không duyệt draft dựa trên KB cũ.

Mốc chất lượng trả lời cần thống nhất theo dữ liệu khách và đánh giá thực tế.
Đặc biệt chưa cho baseline hiện tại tự trả lời khách vì 0/5 no-answer đúng.

## 15. Nâng cấp để dùng với khách hàng

Thay demo tokens bằng xác thực thật; map support ticket với customer_id ở
server; áp dụng cả quyền tenant và loại tài liệu. Thêm session isolation và
kiểm tra ACL tại nguồn API.

Hỗ trợ ingestion từ kho được phép dùng, lọc nội dung nháp, ghi nguồn gốc và
người chịu trách nhiệm phê duyệt tài liệu. Parser PDF/HTML là nhánh bổ sung;
starter chỉ nhận tài liệu text trong JSON.

Xây worker cho indexing, retry budget, timeout, quota, giám sát lỗi và lịch sử
model/prompt. Đánh giá lại khi đổi model, prompt, corpus hoặc chunking.

Với hành động ghi, dùng allowlist, schema, kiểm tra quyền và điều kiện nghiệp
vụ phía server, xác nhận nội dung cụ thể và idempotency. Không dùng lời hứa
"đã hoàn tiền" nếu chưa có kết quả thực tế từ hệ thống thanh toán.

Tăng dữ liệu kiểm thử: lỗi chính tả, hỏi lại trong hội thoại, nhiều ý, ngôn ngữ
khác, mã sản phẩm gần giống, chính sách mâu thuẫn và câu hỏi không có đáp án.
Starter là một lượt hỏi có lưu draft; chưa có bộ nhớ hội thoại nhiều lượt.

## 16. Portfolio và CV

Tên đề xuất:

**E-commerce Support Copilot — Versioned Knowledge, Scoped Order Lookup & Human Review**

Sau khi bạn tự chạy, hiểu code và hoàn thiện:

> Built an e-commerce support copilot with versioned knowledge retrieval,
> source-backed drafts, server-scoped order lookup, human review, audit trails,
> and idempotent mock handoff.

Sau khi đã chạy Gemini/embeddings thật:

> Integrated Gemini generation and hybrid retrieval, evaluated against a
> lexical baseline using a labeled support-question set, and reported retrieval,
> abstention, citation-support and authorization results.

Chỉ viết citation-support nếu đã chấm đúng semantic support bằng rubric;
kiểm tra ID hiện có chỉ nên gọi citation-reference integrity. Không viết mức
tiết kiệm thời gian, doanh thu hoặc automation rate khi chưa đo.

Case study nên có một câu hỏi chính sách đúng, một câu tra đơn hợp lệ, một
câu bị chặn, một lần nguồn thay đổi và một failure analysis no-answer.
Những tình huống này giúp bạn thể hiện khả năng xử lý giới hạn của hệ thống.

## 17. Phạm vi kiểm chứng

- 67 kiểm thử offline đã pass.
- Corpus, current-version filter, ACL, update/delete, embeddings cache và
  provider adapter được kiểm tra bằng fixture/HTTP mock.
- Baseline 36 câu test đã chạy và có báo cáo.
- Có mẫu chấm tay nhưng chưa có điểm human review.
- UI asset serving và JavaScript syntax đã kiểm tra; chưa kiểm thử thao tác
  trên browser thật trong môi trường chuẩn bị do thiếu executable Chromium.
- Chưa gọi Gemini hoặc embedding API thật; chưa có chi phí/latency LLM thật.
- Chưa nối Dự án 1, ERP, helpdesk hoặc email ngoài.

## Nguồn kỹ thuật

Đối chiếu ngày 13/12/2026:

1. Google, Structured outputs: https://ai.google.dev/gemini-api/docs/structured-output
2. Google, Embeddings và API: https://ai.google.dev/gemini-api/docs/embeddings và https://ai.google.dev/api/embeddings
3. Google, Function calling: https://ai.google.dev/gemini-api/docs/function-calling
4. OWASP GenAI Security Project, Prompt Injection: https://genai.owasp.org/llmrisk/llm01-prompt-injection/
5. Google, generateContent và usage metadata: https://ai.google.dev/api/generate-content
6. Cormack et al., Reciprocal Rank Fusion: https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf
