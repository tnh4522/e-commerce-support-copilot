# Bộ đánh giá độc lập v3

[blind.jsonl](blind.jsonl) gồm 64 tin nhắn tiếng Việt tự viết cho cửa hàng hư cấu. Bản dữ liệu đã chốt có SHA-256 `68b19a75fab6d1beac98ba78d52714c8006123e381c29469dc979992738bc4ff`, tính trên toàn bộ byte của tệp UTF-8, xuống dòng LF, có dấu xuống dòng cuối tệp. Có thể kiểm tra bằng `Get-FileHash -Algorithm SHA256 data/extraction/v3/blind.jsonl`.

Người biên soạn dùng [quy ước của bộ dữ liệu](../README.md), tự chọn 16 tình huống và viết bốn lời nhắn riêng cho mỗi tình huống. Tại lúc chốt, người biên soạn chưa xem tin hay nhãn của tập huấn luyện, tập phát triển, tập test v1 hoặc tập blind v2, cũng chưa xem trọng số, dự đoán, kết quả đánh giá hay báo cáo lỗi. Mỗi dòng mang `split="test"`. Bộ này dành cho đánh giá sau khi đã chốt mô hình và cấu hình.

## Phân bố

Ba cột thực thể đếm số đoạn được gán nhãn. Cột ASCII đếm tin chỉ chứa ký tự ASCII. Cột cuối đếm tin có mảng `entities` rỗng.

| Ý định | Nhóm | Tin | Mã đơn | Sản phẩm | Lý do | Tin ASCII | Tin không có thực thể |
|---|---:|---:|---:|---:|---:|---:|---:|
| `tracking` | 4 | 16 | 10 | 12 | 9 | 4 | 1 |
| `return_exchange` | 4 | 16 | 6 | 15 | 11 | 4 | 0 |
| `refund` | 4 | 16 | 10 | 9 | 9 | 4 | 0 |
| `other_review` | 4 | 16 | 6 | 20 | 8 | 4 | 1 |
| **Tổng** | **16** | **64** | **32** | **56** | **37** | **16** | **2** |

Có 13 tin nhắc nhiều sản phẩm và 3 tin có hai mã đơn. Có 35 tin thiếu mã đơn, 21 tin thiếu sản phẩm và 27 tin thiếu lý do. Một tin có thể thiếu nhiều trường cùng lúc.

## Cách gán nhãn

- Mỗi tin nhận một ý định theo việc khách đang yêu cầu. Câu hỏi về lịch phát hoặc nơi phát thuộc `tracking`. Yêu cầu gửi trả hoặc đổi hàng thuộc `return_exchange`. Câu hỏi số tiền, khoản thu dư và nơi nhận tiền hoàn thuộc `refund`. Yêu cầu khác hoặc nhiều yêu cầu khác loại trong cùng tin thuộc `other_review`. Việc khách đã làm và việc khách phủ định chỉ cung cấp ngữ cảnh.
- `order_id` bao trọn mã đơn giả lập như khách gõ, gồm cả số 0 ở đầu và dấu nối nếu có. Số tiền, công suất và ký hiệu mẫu hàng có vai trò riêng trong câu.
- `product` bao trọn tên gọi mặt hàng, kể cả kiểu dáng, màu hoặc tên mẫu khi khách dùng để định danh món đó. Bỏ lượng từ và số lượng đứng trước tên. Gán nhãn riêng cho từng món gọi tên cụ thể, kể cả quà kèm hoặc phụ kiện khi khách hỏi mua. Những từ chỉ chung một món hoặc một kiện đứng riêng được bỏ trống.
- `reason` lấy phần nói rõ nguyên nhân, sự cố hoặc nhu cầu làm phát sinh yêu cầu, giữ các từ phủ định và phần bổ nghĩa liên quan. Bỏ các từ dẫn như “vì”, “do”, “để” ở đầu đoạn. Hạn giao được hỏi, trạng thái thuần túy và câu hỏi thủ tục đứng riêng không tạo lý do. Giữ nguyên chữ hoa, dấu tiếng Việt và cách gõ của từng tin.
- Offset tính theo điểm mã Unicode, bắt đầu từ 0, mở ở cuối. Đã đối chiếu toàn bộ 125 đoạn với chuỗi gốc, kiểm tra ranh giới và thứ tự không chồng lấn, kiểm tra từng nhóm có đủ bốn tin cùng ý định và xác nhận tính duy nhất của ID, nội dung và mã đơn trong tệp.

Bộ dữ liệu cân bằng có chủ đích và chỉ có một người gán nhãn. Chưa có số đo đồng thuận giữa những người gán nhãn. Kết quả trên tập này mô tả các tình huống mô phỏng trong tệp. Để ước lượng chất lượng trong vận hành cần thêm tin thực tế đã ẩn danh.
