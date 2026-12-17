# Tin huấn luyện v5 cho lý do và ranh giới sản phẩm

320 tin CSKH tiếng Việt tự tạo bổ sung vào tập train. Mỗi ý định có 8 nhóm, mỗi nhóm có 5 khung tin và mỗi khung có 2 biến thể. Người soạn nhận các dạng lỗi tổng hợp từ bước chẩn đoán. Tên hàng, mã đơn giả và nội dung tình huống trong bản này được viết riêng. [Tập train JSONL](train-extra.jsonl) · [Quy ước nhãn](../README.md)

| Ý định | Tin | Mã đơn | Sản phẩm | Lý do | Tin hoàn toàn ASCII | Tin để trống lý do |
|---|---:|---:|---:|---:|---:|---:|
| Theo dõi giao hàng | 80 | 40 | 46 | 58 | 27 | 22 |
| Đổi/trả | 80 | 22 | 70 | 68 | 26 | 12 |
| Hoàn tiền | 80 | 40 | 36 | 66 | 27 | 14 |
| Khác/cần xem lại | 80 | 22 | 64 | 38 | 27 | 42 |
| **Tổng** | **320** | **124** | **216** | **230** | **107** | **90** |

## Dạng lỗi được đưa vào train

- **Lý do có phủ định và bổ ngữ.** Tin 081 giữ đủ “không đứng yên khi mình nghiêng mặt bàn”. Tin 106 dùng lý do ngắn “Không vừa khe”. Trong 230 đoạn lý do, 30 đoạn dài 2–4 tiếng viết cách và 112 đoạn dài từ 10 tiếng trở lên.
- **Nguyên nhân và hệ quả nối nhau.** Tin 294 giữ đủ “Số sê ri trên tờ giấy bị in đè nên quầy bảo trì chưa nhận”. Lời nhờ xử lý ở câu khác được đặt ngoài nhãn lý do.
- **Tiền hoàn thiếu.** Tin 161 nêu tiền món chính đã về nhưng thiếu khoản giữ chỗ. Tin 162 dùng lý do rút gọn “vẫn thiếu cọc”. Tin 237 hỏi cách tính tiền hoàn giả định khi hủy và để trống lý do.
- **Bối cảnh giao hàng.** Tin 031 lấy “Đội thi đổi sân” làm lý do cần giờ giao. Các tin cho địa điểm, chỉ dẫn gọi trước, hay chỉ xin mã vận đơn có thể để trống lý do.
- **Tên hàng cạnh tình trạng, người dùng và người nhận.** Tin 127 tách “lót ghế ngồi thiền” khỏi “sổ chỉ”. Tin 111 đặt “cho anh hướng dẫn viên” ngoài tên sản phẩm, lấy cả điều kiện giơ tay và kết quả bị bó ở bắp tay làm lý do. Tin 271 giữ “cho máy lọng” trong tên “lưỡi cưa cho máy lọng”, còn người được tặng ở cuối tin nằm ngoài tên.

Có 10 tin nhắc hai sản phẩm, 114 tin không nêu tên món cụ thể và 2 tin để trống tất cả thực thể. Sau khi ghép với 1.144 tin của v4, tập train có 1.464 tin, 1.217 đoạn sản phẩm và 840 đoạn lý do. Hai biến thể cùng khung có chung cấu trúc nên 320 tin không tương đương 320 hội thoại thực tế độc lập.

Một lượt rà độc lập đã kiểm tra phân tách dữ liệu, vị trí nhãn và các ca rút ngắn lý do. Sau khi rà, hai câu hỏi hoàn tiền được viết rõ hơn, hai câu hỏi chính sách dùng cách diễn đạt giả định, hai lý do xin lại chứng từ bao gồm cả hệ quả quầy bảo trì chưa nhận. Các đoạn trong bản cuối đều khớp văn bản theo chỉ số ký tự Unicode.

SHA-256 của JSONL mã hóa UTF-8, xuống dòng LF là `821e7a38b33f65690166c39bc40f0827bd1cf40131b8bd5aeb73085cadb28df2`.
