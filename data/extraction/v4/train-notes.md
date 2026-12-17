# Tin huấn luyện v4 cho hai ranh giới tên sản phẩm

320 tin nhắn CSKH tiếng Việt tự tạo được bổ sung vào tập train. Mỗi ý định có tám nhóm với năm khung câu mỗi nhóm và hai biến thể mỗi khung. Các mã đơn đều là mã giả. [Dữ liệu JSONL](train-extra.jsonl) · [Quy ước gán nhãn](../README.md)

| Ý định | Tin nhắn | Đoạn mã đơn | Đoạn sản phẩm | Đoạn lý do | Tin viết hoàn toàn bằng ASCII |
|---|---:|---:|---:|---:|---:|
| Theo dõi giao hàng | 80 | 32 | 74 | 18 | 26 |
| Đổi/trả | 80 | 26 | 76 | 64 | 27 |
| Hoàn tiền | 80 | 26 | 72 | 50 | 27 |
| Khác/cần xem lại | 80 | 4 | 76 | 10 | 26 |
| **Tổng** | **320** | **88** | **298** | **142** | **106** |

**Điểm bắt đầu và điểm kết thúc.** Nhiều tin đặt lời nhờ, động từ nhận hàng, thao tác chăm sóc hoặc đơn vị đóng gói ngay trước danh từ. Tên sản phẩm có thể kéo dài qua chất liệu, công dụng, mùa dùng hoặc thiết bị tương thích. Ở vi4-tr-272, “khui kiện” đứng ngoài tên “cọc đỡ cây bằng sợi thủy tinh”. Cặp vi4-tr-282 và vi4-tr-284 dùng cùng động từ “lau”. Trong câu thứ nhất “bằng đồng” chỉ chất liệu của khung treo đồ và nằm trong tên. Trong câu thứ hai “bằng khăn mềm” mô tả cách lau và nằm ngoài tên.

**Ý định và các trường khác.** Cùng một món có thể xuất hiện trong yêu cầu theo dõi, hoàn tiền, đổi hàng hoặc hỏi cách sử dụng. Địa điểm, đường đi và tình trạng của kiện được đặt ở nhiều vị trí. Chẳng hạn, vi4-tr-216 mở đầu bằng lý do “Tài xế báo làm mất gói”, sau đó mới yêu cầu hoàn tiền “mũ len che tai cho bé”. Có 22 tin nhắc hai sản phẩm, 44 tin không nêu tên món và hai tin không chứa thực thể. Các tin khác diễn đạt nguyên nhân khiếu nại bằng một cụm ngắn sát tên món hoặc một mệnh đề riêng.

**Kiểm tra.** Có 320 ID và 320 nội dung riêng biệt, 32 nhóm dành cho train, 88 mã đơn khác nhau. Một lượt rà độc lập đọc một tin mỗi nhóm. Sau khi rà, hai tin 043–044 được sửa để làm rõ giờ khách ở nhà và hai tin 229–230 được bổ sung lý do về số tiền hoàn. Toàn bộ đoạn ở bản cuối khớp nguyên văn với chỉ số Unicode tính từ 0, điểm cuối mở, và không chồng lấn trong cùng một tin. Tổng train sau khi ghép 824 tin v3 là 1.144 tin với 1.001 đoạn sản phẩm và 610 đoạn lý do. SHA-256 của JSONL UTF-8 là `7df236feb6ed0c7bac0f27293afc6513d5fef92239de26ecd8dcfd24e22790bc`.

Lượt kiểm tra độc lập trên bản cuối không thấy tin nào trùng ID, trùng văn bản hay trùng cả khung câu sau khi che thực thể và chuẩn hóa với train cũ, dev, test gốc hoặc các tập blind v2–v4.

Người soạn nhận mô tả tổng hợp về nhóm lỗi và dùng quy ước nhãn trên train. Các ví dụ ở trên lấy từ phần train bổ sung. Các biến thể dùng khung được soạn trước nên mức đa dạng trong 320 tin thấp hơn 320 cuộc trao đổi độc lập tại shop.
