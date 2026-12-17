# Kế hoạch xây lại E-commerce Support Copilot

**Mục tiêu** là giúp nhân viên chăm sóc khách hàng của shop online điền phiếu xử lý nhanh hơn. Từ tin nhắn của khách, mô hình do dự án fine-tune sẽ nhận diện yêu cầu, trích các trường có bằng chứng trong văn bản và điền bản nháp vào phiếu. Nhân viên xem lại, sửa và xác nhận trước khi chuyển cho nhóm phụ trách.

**Phạm vi đã chốt** gồm tin nhắn CSKH tiếng Việt, dữ liệu tự tạo, fine-tune mô hình có sẵn trên CPU và tự triển khai cục bộ. Dự án chịu trách nhiệm về bộ nhãn, dữ liệu, checkpoint sau fine-tune và báo cáo đánh giá. Bản mới xử lý tin nhắn ngay trên máy của shop.

## 1. Người dùng và đầu ra

Điểm áp dụng đầu tiên là màn hình tạo ticket sau khi shop nhận chat hoặc email. Ba nhu cầu khởi đầu là theo dõi giao hàng, đổi/trả hàng và hoàn tiền. Bản demo cho phép nhân viên dán một tin nhắn. Bước thử nghiệm tại shop mới đo được tác động lên thời gian xử lý.

Ví dụ đầu vào tự tạo là “Đơn DH0187 của mình có áo khoác bị rách. Mình muốn đổi hàng.”

| Trường trên phiếu | Đầu ra mong đợi | Căn cứ trong tin nhắn |
|---|---|---|
| Ý định | Đổi/trả hàng | “muốn đổi hàng” |
| Mã đơn | DH0187 | “DH0187” |
| Sản phẩm | áo khoác | “áo khoác” |
| Lý do khách nêu | bị rách | “bị rách” |

Ý định là nhãn phân loại. Mỗi giá trị trích nguyên văn kèm vị trí ký tự đầu và cuối để giao diện tô sáng. Mã đơn, sản phẩm và lý do có thể xuất hiện nhiều lần. Trường vắng mặt trả danh sách rỗng. Với nhiều mã đơn, nhiều yêu cầu hoặc nội dung chưa rõ, giao diện giữ các đoạn tìm thấy và yêu cầu nhân viên chọn cách xử lý. Thông tin khách kể và dữ liệu đã xác minh từ hệ thống đơn hàng có nguồn riêng. Quyết định hoàn tiền thuộc quy trình của shop.

## 2. Điểm xuất phát trong repo

Bản v0.2.0 có FastAPI, SQLite, giao diện duyệt, tra đơn theo phạm vi người dùng và luồng chuyển ticket nội bộ. Có thể tái sử dụng những phần này cho demo. Tài liệu và bộ ca hiện tại phục vụ hỏi đáp tiếng Anh. Con số 288/288 là kết quả hồi quy sau sửa của luồng cũ. [Mô tả ứng dụng](README.md) · [Báo cáo tuần 8](reports/week8/README.md)

Phiên bản cũ có hai client Gemini để sinh câu trả lời và tạo embedding. Bản xây lại gỡ cả hai khỏi mã chạy, cấu hình, giao diện, CLI, bài test và hướng dẫn khởi động. Luồng trích xuất dùng checkpoint cục bộ. Giao diện báo lỗi khi thiếu checkpoint. [API trích xuất](support_copilot/extraction_api.py)

## 3. Dữ liệu và cách huấn luyện

1. **Khóa quy tắc gán nhãn.** Ba loại ý định trên có thêm nhãn “khác/cần xem lại”. Ghi các trường nguyên văn theo khoảng ký tự `[start, end)` trên chuỗi gốc. Chốt cách xử lý dấu tiếng Việt, lỗi gõ, nhiều mã, câu phủ định và lý do do khách thuật lại. Dùng ví dụ đúng/sai để hai người có thể gán nhãn nhất quán.
2. **Làm bộ thí điểm.** Tự viết khoảng 200 tin có dấu, không dấu, có viết tắt, lỗi gõ, nhiều sản phẩm và tin thiếu thông tin. Ghi nguồn là dữ liệu tự tạo và đánh dấu nhóm mẫu câu gốc. Rà soát thủ công nội dung và đoạn gán nhãn. Nếu có người thứ hai, gán nhãn độc lập một phần để đo mức nhất trí. Tăng dữ liệu dựa trên kết quả dev và số mẫu của từng trường, nhất là trường hiếm.
3. **Chia tập trước khi huấn luyện.** Giữ cùng hội thoại, mẫu câu gốc và các bản diễn đạt lại trong cùng một tập. Lưu danh sách ID train/dev/test, phiên bản dữ liệu và số ví dụ theo từng nhãn. Khóa test trước khi chọn cấu hình. Khi chỉ có dữ liệu tự tạo, phạm vi kết luận là dữ liệu tự tạo. Muốn đánh giá khả năng dùng tại shop cần thêm tập tin nhắn thực tế độc lập.
4. **Dựng mốc so sánh.** Regex cho mã đơn, từ điển sản phẩm và từ khóa cho lý do/ý định. Chấm cùng bộ nhãn và quy tắc như model. Qua đó thấy được loại trường nào thực sự hưởng lợi từ việc huấn luyện.
5. **Fine-tune trên CPU.** Ứng viên đầu tiên là `distilbert/distilbert-base-multilingual-cased`, một encoder đa ngôn ngữ 6 tầng. Tải checkpoint gốc một lần và ghi mã phiên bản. Dùng chung encoder cho hai đầu ra. Một đầu gán nhãn BIO cho từng token để xác định ranh giới trường. Đầu còn lại phân loại ý định ở cấp tin nhắn, kể cả “khác/cần xem lại” cho tin mơ hồ hoặc có nhiều yêu cầu. Dùng tokenizer có ánh xạ về chuỗi gốc và kiểm tra vị trí tô sáng trên văn bản tiếng Việt. [Model card của DistilBERT](https://huggingface.co/distilbert/distilbert-base-multilingual-cased) · [Tài liệu tokenizer](https://huggingface.co/docs/transformers/main_classes/tokenizer)
6. **Đo rồi mới mở rộng lượt train.** Thử một epoch trên bộ thí điểm với batch 4, độ dài 128 token, giữ cố định bốn tầng dưới và cập nhật hai tầng trên cùng các đầu ra. Đây là cấu hình khởi điểm để đo thời gian, RAM và F1 trên dev. Tin dài cần được chia cửa sổ và ghép kết quả theo vị trí gốc. Chọn cấu hình, checkpoint và ngưỡng chuyển duyệt trên dev. Đóng gói tokenizer, bộ nhãn, trọng số, cấu hình, seed và lệnh train/eval để có thể chạy lại trên CPU.

## 4. Các mốc bàn giao

| Mốc | Việc làm | Điều kiện hoàn thành |
|---|---|---|
| 1 · Định nghĩa phiếu | Viết hướng dẫn gán nhãn cho tin nhắn CSKH tiếng Việt | Có ví dụ đúng/sai cho từng trường, cả trường hợp mơ hồ và nhiều yêu cầu |
| 2 · Dữ liệu và baseline | Gán nhãn thí điểm, kiểm tra ranh giới ký tự, chia tập, chạy baseline | Có bộ dữ liệu có phiên bản, số mẫu từng trường và báo cáo baseline trên dev |
| 3 · Fine-tune và phân tích | Đo thử trên CPU, xem lỗi trên dev, bổ sung mẫu khó vào train | Có checkpoint đã fine-tune, lệnh tái lập, số đo RAM/thời gian và cấu hình được chọn trước khi mở test |
| 4 · Demo offline | Thêm API trích xuất, nối giao diện duyệt, gỡ hai client Gemini | Dán tin nhắn → xem phiếu và đoạn tô sáng → sửa → xác nhận. Smoke test chạy trên máy đích đã ngắt mạng |
| 5 · Đánh giá | Chạy baseline và model đã khóa trên cùng test, ghi kết quả lần đầu | Xuất báo cáo tổng hợp, dự đoán từng tin đã ẩn danh và phân tích lỗi. Nếu có người dùng, đo thêm thời gian điền phiếu |

## 5. Báo cáo kết quả extraction

Mỗi lần đánh giá xuất một báo cáo Markdown để đọc, một tệp JSON lưu chỉ số/cấu hình và một bảng CSV để so từng dự đoán với nhãn chuẩn. Ghi phiên bản dữ liệu, checkpoint, commit, phần cứng, cỡ mẫu và số trường hợp cho từng phép đo. Báo cáo đầu tiên có số liệu sau khi có dữ liệu gán nhãn và chạy đánh giá.

| Câu hỏi | Phép đo |
|---|---|
| Mô hình hay trích thừa hoặc bỏ sót trường nào? | Precision, recall và F1 riêng cho mã đơn, sản phẩm, lý do, kèm TP/FP/FN và số nhãn chuẩn. Một thực thể đúng khi loại trường và hai ranh giới ký tự đều khớp. Tính thêm micro-F1 trên toàn bộ thực thể |
| Có nhận đúng yêu cầu và điền đúng cả phiếu? | Macro-F1 theo ý định và ma trận nhầm lẫn. Tỷ lệ đúng toàn phiếu yêu cầu đúng ý định và toàn bộ thực thể, bao gồm trường rỗng |
| Trường hợp nào cần nhân viên can thiệp? | Tỷ lệ phiếu chuyển duyệt vì mơ hồ, tỷ lệ đúng toàn phiếu trong nhóm model đủ tự tin và lỗi với tin thiếu mã, mã gõ sai, nhiều mã, phủ định |
| Có giúp được nhân viên trên máy thực tế? | Độ trễ p50/p95 theo tin với batch 1. Trong thử nghiệm có nhân viên, so thời gian hoàn thiện thủ công và có model trên các ca tương đương, hoán đổi thứ tự, ghi tỷ lệ phiếu phải sửa |

Ở mỗi chỉ số chất lượng, đặt baseline cạnh model và báo số chênh lệch. Một dòng phân tích lỗi gồm ID đã ẩn danh, đoạn đúng, đoạn dự đoán, loại lỗi và ảnh hưởng lên phiếu. Tiêu chí đề xuất để chuyển sang thử tại shop là model cải thiện F1 thực thể tổng hợp so với baseline, precision mã đơn ít nhất bằng baseline và demo offline chạy được trên máy đích. Chốt ngưỡng nghiệp vụ với shop trên dev trước khi mở test.
