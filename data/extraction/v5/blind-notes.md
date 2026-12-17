# Tập kiểm tra độc lập v5

Tệp `blind.jsonl` chứa 64 tin CSKH giả lập bằng tiếng Việt, thuộc 16 nhóm tình huống, mỗi nhóm bốn tin. Tất cả có `split=test`. Người biên soạn chỉ đọc quy ước tại `data/extraction/README.md` và viết các tin mới trước khi xem bất kỳ dự đoán nào. Người biên soạn không dùng các tin ở những tập trước, dữ liệu huấn luyện v5 hoặc báo cáo mô hình. Nhãn và các đoạn trích do cùng người biên soạn rà soát.

| Ý định | Tin | Đoạn mã đơn | Đoạn sản phẩm | Đoạn lý do | Tin ASCII | Tin không có thực thể |
|---|---:|---:|---:|---:|---:|---:|
| tracking | 16 | 11 | 8 | 7 | 3 | 0 |
| return_exchange | 16 | 9 | 13 | 10 | 4 | 0 |
| refund | 16 | 9 | 7 | 10 | 4 | 1 |
| other_review | 16 | 9 | 10 | 4 | 4 | 1 |
| Tổng | 64 | 38 | 38 | 31 | 15 | 2 |

Đã kiểm tra 64 ID và 64 nội dung riêng biệt trong tệp, 38 mã đơn giả khác nhau, bốn ý định cân bằng, ba loại thực thể hợp lệ và thứ tự các đoạn trích không chồng lấn. Mỗi cặp chỉ số tính theo ký tự Unicode, bắt đầu từ 0 và kết thúc ngay sau ký tự cuối của đoạn trích. Đã kiểm tra từng đoạn trích trên văn bản lưu trong tệp.

SHA-256 của `blind.jsonl` đã chốt trước khi đánh giá, tính trên toàn bộ byte UTF-8 không BOM với xuống dòng LF và một LF cuối tệp.

```text
692fac0da6790984cd098d873696460891a01bedb7eee6d13b00a8b7b6d71230
```
