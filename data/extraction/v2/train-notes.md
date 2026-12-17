# Dữ liệu train bổ sung cho sản phẩm và lý do

[train-extra.jsonl](train-extra.jsonl) gồm 320 tin CSKH tiếng Việt tự tạo, đều có `split=train`. Khi ghép với 120 tin train cũ, mô hình học từ 440 tin với 347 đoạn sản phẩm và 272 đoạn lý do. Bộ dev và test ban đầu vẫn dùng các ID cũ. [Hướng dẫn gán nhãn gốc](../README.md)

| Ý định | Tin mới | Đoạn mã đơn | Đoạn sản phẩm | Đoạn lý do |
|---|---:|---:|---:|---:|
| Theo dõi giao hàng | 80 | 40 | 64 | 36 |
| Đổi/trả hàng | 80 | 30 | 84 | 74 |
| Hoàn tiền | 80 | 30 | 56 | 68 |
| Khác/cần xem lại | 80 | 30 | 68 | 36 |
| **Tổng** | **320** | **130** | **272** | **214** |

### Cách biên soạn

Mỗi ý định có 8 nhóm tình huống. Mỗi nhóm có 5 khung câu tự viết, mỗi khung được dùng cho hai biến thể có thay đổi cách hỏi, mặt hàng hoặc tình tiết. Các mã đơn là mã giả. Mỗi mã chỉ xuất hiện trong một tin của phần bổ sung. Có 63 tin hoàn toàn bằng ký tự ASCII và có các cách viết chat như “ko”, “app”, “check”. Hai biến thể của mỗi khung đều chỉ nằm trong tập train.

- **Ranh giới tên món hàng.** Gán cả cụm gọi tên, như “bộ khăn trải bàn”, “dây thay cho đồng hồ trẻ em” và “quạt kẹp bàn”. Tên món xuất hiện ở đầu, giữa hoặc cuối tin trong các câu hỏi giao hàng, hỏi thông số, yêu cầu đổi/trả, bảo hành và hoàn tiền. Có 22 tin chứa hơn một sản phẩm và 70 tin trống trường sản phẩm.
- **Ranh giới lý do.** Giữ mệnh đề làm căn cứ cho yêu cầu, bao gồm từ phủ định, bộ phận bị lỗi, mức độ và điều kiện khi chúng thuộc lời mô tả. Chẳng hạn “cắm điện thì chạy còn rút ra là tắt” nằm trọn trong một đoạn lý do. Các lý do nghiệp vụ bao gồm quá lịch giao, trừ tiền trùng, mất biên nhận và sai khoản hoàn. Có 8 tin chứa nhiều đoạn lý do và 114 tin trống trường lý do.
- **Ca dễ nhầm.** Có tin nêu hai món kèm hai vấn đề, tin nêu sản phẩm trong câu hỏi hành trình, tin chỉ xin tài liệu hoặc xin thủ tục. Lời đề nghị đổi hàng/hoàn tiền được dùng để gán ý định. Đoạn lý do ghi lời khách giải thích yêu cầu đó. Hai tin chỉ có ý định và để trống toàn bộ danh sách thực thể.

### Kiểm tra và giới hạn

Đã kiểm tra 320 ID, 320 tin riêng biệt, không trùng ID, nội dung nguyên văn hoặc nhóm với 160 tin train/dev ban đầu. Mỗi đoạn tái tạo chính xác được bằng `text[start:end]`, các đoạn trong cùng tin không chồng lấn. SHA-256 của tệp UTF-8 với xuống dòng LF là `be317f65dde60cf96e8c1ed24996812346384b9f2e39035aff3feac524e374b5`.

Các khung câu được biên soạn từ quy ước nhãn và nhóm lỗi tổng hợp. 320 tin có chung 160 khung diễn đạt và do một bên biên soạn, nên số tin không thể hiện 320 hội thoại thực tế độc lập. Chưa đo độ nhất trí giữa hai người gán nhãn hoặc độ phủ từ vựng tại một shop cụ thể.
