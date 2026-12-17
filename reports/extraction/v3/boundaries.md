# Ranh giới tên sản phẩm ở 21 phiếu của v2

Trên 64 tin tự tạo của lần kiểm tra trước, v2 khớp trọn 18/57 tên sản phẩm, lấy lệch ranh giới 21, bỏ sót 12 và gán loại khác lên vùng tên ở 6 trường hợp. **21 đoạn lệch ranh giới nằm trên 21 tin riêng biệt.** Mỗi đoạn chuẩn trong nhóm này chồng lên đúng một đoạn mà v2 gán là sản phẩm. [Dự đoán và nhãn chuẩn từng tin](../v2/blind-paired.csv) · [Số đếm gốc](../v2/comparison.json)

**10 tên bị cắt ngắn**, gồm 3 tên thiếu đầu và 7 tên thiếu cuối. **7 tên lẫn thêm ngữ cảnh**, gồm 3 tên thừa đầu, 3 tên thừa cuối và 1 tên thừa hai đầu. **4 tên bị lệch sang trái**, lấy cả từ đứng trước nhưng bỏ mất phần sau của tên. Cả bốn ý định đều có ví dụ trong nhóm lỗi này. Năm tin được viết hoàn toàn bằng ký tự ASCII.

## Đối chiếu từng đoạn

Cột tên chuẩn và dự đoán giữ nguyên chữ hoa, dấu và cách gõ của khách. Sai khác được xác định theo khoảng ký tự trong từng tin. Với ca 058, một từ “bộ” là toàn bộ dự đoán cho tên đó. Trong cả 21 ca, không có tên nào bị tách thành nhiều đoạn cùng nhãn sản phẩm.

| ID | Tên chuẩn | V2 dự đoán | Sai khác quan sát được |
|---|---|---|---|
| blind2-001 | ống nhòm bỏ túi | túi | Thiếu đầu. Chỉ giữ từ cuối chỉ quy cách, mất tên vật “ống nhòm”. |
| blind2-003 | bo ngoi but may | Cho hoi bo ngoi | Lệch trái. Lấy lời mở đầu “Cho hoi”, bỏ “but may” chỉ loại ngòi. |
| blind2-004 | đĩa nhạc vinyl | lô đĩa nhạc | Lệch trái. Lấy đơn vị lô hàng, bỏ định dạng “vinyl”. |
| blind2-007 | cap sach chong nuoc | lay cap sach chong | Lệch trái. Lấy động từ “lay”, cắt giữa đặc tính “chong nuoc”. |
| blind2-009 | Men làm sữa chua | sữa chua | Thiếu đầu. Bỏ “Men làm”, khiến đoạn còn lại gọi tên thành phẩm. |
| blind2-011 | pho mai tuoi | pho mai | Thiếu cuối. Bỏ từ “tuoi” chỉ loại phô mai. |
| blind2-012 | bánh kem sinh nhật | bánh kem | Thiếu cuối. Bỏ cụm “sinh nhật” xác định loại bánh. |
| blind2-020 | đèn pin đội đầu | đèn pin đội đầu ra | Thừa cuối. “ra” thuộc cụm chỉ hướng “ra cửa hàng”. |
| blind2-023 | găng tập tạ | Vừa thử găng tập tạ thì | Thừa hai đầu. Lấy động từ trước tên và từ nối “thì” trước phần mô tả. |
| blind2-024 | khuyên tai bạc | khuyên tai bạc mua | Thừa cuối. “mua” mở đầu thông tin về đơn hàng. |
| blind2-028 | bình chia vạch pha sữa | vạch pha sữa | Thiếu đầu. Bỏ danh từ “bình” và cắt cụm “chia vạch”. |
| blind2-030 | chuông cửa có camera | chuông cửa | Thiếu cuối. Bỏ đặc tính “có camera”. |
| blind2-034 | máy chiếu mini | cọc thuê máy chiếu mini | Thừa đầu. Gộp cụm giao dịch “cọc thuê” vào tên. |
| blind2-049 | túi chườm hạt | giặt túi chườm hạt | Thừa đầu. Gộp động từ “giặt” trong câu hỏi cách vệ sinh. |
| blind2-051 | ao choang mua dong | giat tay ao choang | Lệch trái. Lấy thao tác “giat tay”, bỏ quy cách “mua dong”. |
| blind2-057 | Lọ mực bút máy | Lọ mực bút máy này | Thừa cuối. Lấy cả từ chỉ định “này”. |
| blind2-058 | bộ cọ trang điểm | bộ | Thiếu cuối. Chỉ giữ từ chỉ bộ, bỏ tên món và công dụng. |
| blind2-059 | vang tay bac | tren vang tay bac | Thừa đầu. Lấy giới từ “tren” trong câu hỏi vị trí mã seri. |
| blind2-061 | bộ thìa ăn dặm | bộ thìa ăn | Thiếu cuối. Cắt giữa cụm công dụng “ăn dặm”. |
| blind2-063 | bút lông xóa được | bút lông xóa | Thiếu cuối. Bỏ “được”, làm mất một phần đặc tính sản phẩm. |
| blind2-064 | cốc giấy có nắp | cốc giấy | Thiếu cuối. Bỏ “có nắp”, chi tiết phân biệt quy cách. |

## Hàm ý cho dữ liệu train v3

**Sửa đúng ranh giới của cả 21 tên sẽ làm đúng thêm 5 phiếu** nếu mọi dự đoán khác của v2 giữ nguyên. Để đo con số này, thay đúng đoạn dự đoán đang chồng lên tên bằng đoạn chuẩn trong mỗi tin, rồi chấm lại toàn phiếu. Trong 16 phiếu còn sai, 3 phiếu chỉ sai ý định, 6 phiếu chỉ sai các đoạn khác và 7 phiếu sai cả hai. Đây là phép thay nhãn trên đầu ra v2 để phân tích lỗi.

- Với dạng cắt ngắn, bổ sung danh từ nhiều thành phần, gồm tên vật, công dụng, chất liệu hoặc phụ kiện đi cùng. Nhãn cần giữ trọn cụm mô tả nếu đó là phần định danh mặt hàng.
- Với dạng lẫn ngữ cảnh, đặt tên món sau lời hỏi, thao tác sử dụng, động từ mua bán hoặc giới từ. Đặt mệnh đề giao nhận hay mô tả sự cố ngay sau tên. Gán riêng lý do khi có căn cứ trong tin.
- Với dạng lệch trái, kết hợp cả hai đặc điểm trong một câu và thay đổi vị trí tên món. Đưa vào cả các tin viết không dấu và các yêu cầu ngoài đổi trả. Các ví dụ test ở bảng trên dùng để giải thích kết quả v2.
