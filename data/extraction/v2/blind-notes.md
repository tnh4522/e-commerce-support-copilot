# Tập kiểm tra độc lập cho lần fine-tune thứ hai

[blind.jsonl](blind.jsonl) gồm 64 tin tiếng Việt do một tác nhân AI biên soạn cho một shop giả tưởng. Mục đích là so hai checkpoint trên các tin chưa từng dùng để chẩn đoán lỗi, chọn cấu hình hoặc huấn luyện. Cách gán nhãn ý định và ranh giới ký tự theo [quy ước ban đầu](../README.md).

Tác nhân biên soạn tham khảo quy ước và tên nhóm tình huống train/dev gốc, tự đặt 16 tình huống rồi viết bốn tin cho mỗi tình huống. Nhóm theo dõi có các tin về thông quan và đường giao bị chặn. Nhóm đổi trả có tình huống thu hồi lô hoặc kích ứng khi sử dụng. Nhóm hoàn tiền gồm hoàn cọc, chênh lệch giá, phí dịch vụ và quyền truy cập nội dung số. Nhóm khác có các câu hỏi về bảo quản, cá nhân hóa, xác minh chính hãng và báo giá sỉ. Hội thoại trước đó có tóm tắt kết quả và một số ví dụ của lần chấm cũ. Khi viết tập này, tác nhân không tra cứu file dự đoán, văn bản test cũ hay train bổ sung. Tập mới được khóa trước khi chạy suy luận trên các tin này.

| Thành phần | Số lượng |
|---|---:|
| Tin cho mỗi ý định trong bốn ý định | 16 |
| Mã đơn / tên sản phẩm / lý do | 32 / 57 / 45 đoạn |
| Tin có cả sản phẩm và lý do | 40 |
| Tin có hai sản phẩm | 2 |
| Tin thiếu sản phẩm / thiếu lý do | 9 / 19 |
| Tin có danh sách thực thể rỗng | 2 |
| Tin viết hoàn toàn bằng ký tự ASCII | 16 |

Đã kiểm tra 64 ID và văn bản riêng biệt. Các đoạn gán nhãn được sắp xếp theo thứ tự xuất hiện, không chồng lấn, khớp chính xác với lát cắt trên văn bản. SHA-256 của JSONL ở thời điểm khóa, UTF-8 và xuống dòng LF, là `570f2af90bf0663585846144120061c3eceede3bd951b64352c85cc08c082bdf`.

Mỗi ý định có bốn nhóm tình huống. Tỷ lệ ý định cân bằng và số tin không dấu được chủ động chọn. Các kết quả đo được phản ánh phạm vi mẫu tự tạo. Bộ nhãn chưa được hai người gán nhãn độc lập và cần tập thực tế của shop để ước lượng hiệu quả vận hành.
