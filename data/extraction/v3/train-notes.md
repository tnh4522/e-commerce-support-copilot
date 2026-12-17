# Tin huấn luyện cho ranh giới tên sản phẩm

Phần bổ sung có **384 tin CSKH tiếng Việt tự tạo** thuộc 32 nhóm, chia đều bốn ý định. Mỗi nhóm có sáu khung câu, mỗi khung có hai biến thể. Có 64 tin viết hoàn toàn bằng ký tự ASCII. Tất cả các tin được đưa vào tập train. [Dữ liệu JSONL](train-extra.jsonl) · [Quy ước gán nhãn chung](../README.md)

| Ý định | Số tin | Mã đơn | Sản phẩm | Lý do |
|---|---:|---:|---:|---:|
| Theo dõi giao hàng | 96 | 40 | 88 | 26 |
| Đổi/trả | 96 | 32 | 102 | 80 |
| Hoàn tiền | 96 | 34 | 72 | 68 |
| Khác/cần xem lại | 96 | 12 | 94 | 22 |
| **Tổng đoạn có nhãn** | **384** | **118** | **356** | **196** |

Để dạy điểm bắt đầu, dữ liệu đặt tên món sau động từ giao nhận, mua/thuê, sử dụng, vệ sinh hoặc sau đơn vị đóng gói. Để dạy điểm kết thúc, nhiều tên chứa chất liệu, dung tích, công dụng hoặc phụ kiện. Động từ hoặc lý do xử lý có thể đứng sát ngay sau tên. Ví dụ, vi3-tr-148 tách “móc gắn tường hút chân không” khỏi “không bám được dù tường đã lau sạch”. Một số tin chứa nhiều món hoặc chỉ có ý định để model học cả trường hợp không có tên cần trích.

Người soạn dùng phân loại lỗi tổng hợp. Các câu test và dự đoán trên test không được dùng làm mẫu để viết lại. Trong lượt rà soát độc lập, mỗi nhóm được lấy một tin để kiểm tra. Bốn tin thuộc hai cặp 095–096 và 125–126 được sửa cách diễn đạt cho rõ bao bì và đối tượng mà khách đang yêu cầu đổi. Kiểm tra tự động sau khi sửa xác nhận các đoạn không chồng lấn và khớp nguyên văn theo chỉ số ký tự. SHA-256 của tệp cuối là `070f1d1b3b9a632dbd20af5028d8f577822bc206c4decbbe776cb4c0984ed282`.

Khi ghép với 120 tin ban đầu và 320 tin bổ sung của v2, tập train có **824 tin**, 703 đoạn sản phẩm và 468 đoạn lý do. Đã kiểm tra ID, nhóm và văn bản giữa các tập. Sau khi thay thực thể bằng tên trường, bỏ dấu và dấu câu rồi chuẩn hóa khoảng trắng, số khung test trùng nguyên khung train bằng 0 ở cả ba tập test. Dữ liệu được tạo theo khung và chưa có đánh giá trên tin nhắn thực tế của shop.
