# Vì sao F1 lý do giảm và ba phiếu bị sai lại ở v4

Trên cùng 64 tin từng đạt 9/64, v4 dự đoán ít đoạn lý do hơn v3 (26 so với 35). Trong 14 đoạn v3 lấy đúng, v4 giữ được 8 và mất 6. V4 cũng sửa đúng 1 đoạn v3 từng gán nhầm. Kết quả là số đoạn đúng giảm ròng 5, từ 14 xuống 9 trên **37 đoạn lý do chuẩn**. [CSV các tin đã đối chiếu](../v4/blind_v3-paired.csv)

| Chỉ số lý do | V3 | V4 |
|---|---:|---:|
| Đúng chính xác nhãn, đầu và cuối (TP) | 14 | 9 |
| Đoạn dự đoán sai (FP) | 21 | 17 |
| Đoạn chuẩn chưa lấy đúng (FN) | 23 | 28 |
| Precision | 40,00% | 34,62% |
| Recall | 37,84% | 24,32% |
| F1 | 38,89% | 28,57% |

Với cách chấm đoạn chính xác, cắt thiếu một tiếng tạo ra một FP cho đoạn dự đoán và một FN cho đoạn chuẩn. Hai phiên bản lần lượt có F1 bằng `2 × 14 / (35 + 37)` và `2 × 9 / (26 + 37)`, chênh **−10,32 điểm phần trăm**. Cả precision lẫn recall đều giảm dù số FP tuyệt đối ít hơn. [Điểm đã lưu theo trường](../v4/comparison.json)

## Sáu lý do bị mất và một lý do được sửa

| Phiếu | Lý do chuẩn | Thay đổi từ v3 sang v4 |
|---|---|---|
| b3-010 | `còn hẹn đội lắp rạp` | V3 đúng. V4 gán `hẹn đội lắp rạp` thành sản phẩm. Đây là mục đích khách hỏi ngày giao. |
| b3-015 | `hinh chup khong phai nha minh` | V3 đúng. V4 kết thúc ở `hinh chup khong`, bỏ phần bổ ngữ cho biết ảnh giao hàng không phải nhà khách. |
| b3-020 | `Hai đầu đều là đầu cái nên em không lắp được` | V3 đúng. V4 lấy đến `lắp`, mất tiếng `được` cuối mệnh đề hệ quả. |
| b3-022 | `om khong vua tay trai` | V3 lấy đúng lý do không vừa tay. V4 bỏ hẳn đoạn này. V3 từng gán thêm câu yêu cầu đổi là lý do, vì vậy cả hai phiên bản đều sai toàn phiếu. |
| b3-036 | `còn thiếu tiền cọc giữ suất` | V3 đúng. V4 gán `cọc giữ suất` thành sản phẩm và bỏ phần nói thiếu tiền. |
| b3-039 | `be goc luc mo hop` | V3 đúng. Ở v4, sản phẩm liền trước ăn sang `be`, lý do chỉ còn `goc luc mo hop`. |
| b3-050 | `nó bám bụi quá` | V4 sửa đúng. V3 từng gán `bám bụi` thành sản phẩm và lấy nhầm phần hỏi cách giặt làm lý do. |

Sáu đoạn mất gồm **3 sai ranh giới, 2 đổi nhãn thành sản phẩm, 1 bỏ hẳn**. Theo ý định chuẩn, theo dõi giao hàng mất ròng 2 đoạn đúng (3 → 1), đổi/trả mất 2 (4 → 2), hoàn tiền mất 2 (4 → 2), nhóm khác tăng 1 (3 → 4).

### Phân loại toàn bộ đoạn

Với từng đoạn chuẩn, kiểm tra theo thứ tự khớp chính xác, có đoạn lý do chồng lấn, chỉ có đoạn nhãn khác chồng lấn, rồi đến không có đoạn nào chồng lấn. Mỗi đoạn thuộc đúng một loại.

| Kết quả của 37 đoạn chuẩn | V3 | V4 |
|---|---:|---:|
| Đúng hoàn toàn | 14 | 9 |
| Đúng nhãn nhưng sai ranh giới | 8 | 8 |
| Chỉ chồng lấn dự đoán nhãn khác | 7 | 9 |
| Không có dự đoán chồng lấn | 8 | 11 |

Nhìn ngược từ **các đoạn dự đoán lý do sai**, v3 → v4 có 8 → 9 đoạn chồng lấn một lý do chuẩn nhưng lệch ranh giới, 3 → 3 đoạn chỉ chồng lấn nhãn khác và 10 → 5 đoạn xuất hiện ở chỗ hoàn toàn không có thực thể chuẩn. Ví dụ, v4 từng lấy cả cụm chỉ màu khách muốn thành lý do ở b3-059. Số đoạn dự đoán và số đoạn chuẩn lệch ranh giới được đếm riêng vì nhiều dự đoán có thể chồng lên cùng một đoạn chuẩn.

## Ba phiếu v3 từng đúng toàn bộ

| Phiếu | Trường đúng ở cả hai bản | Trường bị sai ở v4 |
|---|---|---|
| b3-015 | Ý định theo dõi giao hàng, mã `KG7782`, sản phẩm trống | Chỉ lý do sai. V4 ngắt sau từ phủ định và bỏ `phai nha minh`. |
| b3-023 | Ý định đổi/trả, không có mã đơn, lý do `chọn ngược bên tay` | Chỉ sản phẩm sai. V3 lấy đúng `găng đánh golf`. V4 lấy `găng đánh golf cho ba`, gồm cả người nhận quà. |
| b3-036 | Ý định hoàn tiền, không có mã đơn | Hai trường sai. Lý do thiếu khoản cọc biến mất. Trường sản phẩm vốn trống lại có `cọc giữ suất`. |

Có 6 phiếu cả v3 lẫn v4 đều đúng. V4 sửa 3 phiếu khác và làm sai lại 3 phiếu trên, giữ nguyên tổng **9/64**. Trong ba phiếu sai lại, hai phiếu liên quan đến lý do. Phiếu còn lại chỉ sai ở ranh giới tên sản phẩm.

## Hàm ý cho dữ liệu v5

Để tách ảnh hưởng của bước giải mã, đã hoán đổi bộ giải mã BIO giữa hai checkpoint đã khóa trên đúng 64 tin này. Giữ bộ giải mã v3 và thay trọng số v3 bằng v4 làm số lý do đúng giảm từ 14 xuống 9, F1 từ 38,89% xuống 27,69%. Với trọng số v4, dùng lại bộ giải mã v4 vẫn đúng 9 đoạn và F1 là 28,57%. Hoán đổi theo chiều còn lại (trọng số v3, bộ giải mã v4) vẫn đúng 13 đoạn, F1 36,62%. Như vậy phần lớn mức giảm quan sát được trên tập này đi cùng thay đổi trọng số mô hình. Phép thử này không xác định riêng ảnh hưởng của từng nhóm tin huấn luyện. [Kết quả bốn tổ hợp](v3-v4-decoder-check.json)

Các ví dụ mới cần thay đổi cả vị trí cụm nguyên nhân và cụm đứng sát nó. Một nhóm đặt phần phủ định cạnh bổ ngữ, hoặc nối lỗi kỹ thuật với hệ quả ở cuối câu. Một nhóm đặt tên món sát từ mô tả tình trạng và tách lời yêu cầu xử lý khỏi phần lý do. Các cặp tương phản cho trường sản phẩm gồm người nhận quà so với thuộc tính của món, tiền phí hoặc tên dịch vụ so với hàng hóa thật. Thêm tin tra cứu có lý do sắp xếp lịch và tin thuần yêu cầu không có lý do. Cả câu có dấu và không dấu đều cần đại diện.

Phần train bổ sung của v4 có 298 đoạn sản phẩm và 142 đoạn lý do. Trên tập 64 tin này, v4 tăng số sản phẩm dự đoán từ 46 lên 58, đồng thời giảm số lý do từ 35 xuống 26. Hai lần chuyển lý do đúng thành sản phẩm cho thấy hai trường cạnh tranh trong những ngữ cảnh cụ thể. Các số đếm mô tả thay đổi đầu ra giữa hai checkpoint. Muốn quy kết riêng cho tỷ lệ nhãn train cần một thí nghiệm kiểm soát giữ cố định các yếu tố còn lại. [Dữ liệu bổ sung v4](../../../data/extraction/v4/train-notes.md)
