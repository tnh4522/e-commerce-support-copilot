# Bộ đánh giá độc lập v4

[blind.jsonl](blind.jsonl) gồm 64 tin nhắn tiếng Việt viết mới cho một cửa hàng hư cấu. Người biên soạn chỉ đọc quy ước ở [README](../README.md) và hoàn tất các nhãn trước khi chạy suy luận. Mỗi ý định có bốn nhóm tình huống, mỗi nhóm có bốn tin. Thứ tự các dòng đã được xáo trộn. Dùng duy nhất trường `text` làm đầu vào khi đánh giá.

| Ý định | Tin | Đoạn mã đơn | Đoạn sản phẩm | Đoạn lý do |
|---|---:|---:|---:|---:|
| tracking | 16 | 11 | 10 | 7 |
| return_exchange | 16 | 8 | 14 | 11 |
| refund | 16 | 12 | 10 | 9 |
| other_review | 16 | 9 | 14 | 4 |
| Tổng | 64 | 40 | 48 | 31 |

Có 16 tin viết hoàn toàn bằng ASCII, hai tin không có thực thể, sáu tin nhắc nhiều sản phẩm và ba tin nhắc nhiều mã đơn. Trong 48 đoạn sản phẩm, 12 đoạn gồm một từ viết cách, 36 đoạn gồm từ hai đến bốn từ viết cách. Có 13 đoạn sản phẩm đứng đầu tin.

Đã kiểm tra cấu trúc từng dòng, tính duy nhất của ID, nội dung và mã đơn, số lượng nhóm và số tin từng ý định. Mọi đoạn thực thể đều khớp văn bản tại khoảng `[start, end)` tính theo điểm mã Unicode và không chồng lên nhau. Bộ tin được một người biên soạn và gán nhãn trong cùng lượt. Phân bố đã được cân bằng theo thiết kế, vì vậy kết quả áp dụng cho mẫu giả lập này.

SHA-256 của `blind.jsonl` đã khóa, tính trên byte UTF-8 với xuống dòng LF, là `55434f9b780299076466b22e001d6d02854c58e5e30025fb14778bb7a465dd7d`.
