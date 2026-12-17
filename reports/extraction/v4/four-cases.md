# Bốn tên sản phẩm còn sai từ v2 sang v3

Ở cả bốn ca, v2 bắt đầu tên sản phẩm quá sớm và kết thúc quá sớm. V3 sửa đúng điểm đầu ở một ca, đúng điểm cuối ở một ca và giữ sai cả hai điểm ở hai ca còn lại. Nếu thay riêng đoạn tên đang xét bằng tên chuẩn và giữ nguyên các dự đoán khác của v3, **vẫn có 0/4 phiếu đúng toàn bộ**. Ba phiếu sai ý định, phiếu còn lại có thêm một sản phẩm giả. [Dự đoán và nhãn gốc theo phiếu](../v3/blind-paired.csv)

| Phiếu | Tên theo nhãn chuẩn | V2 → v3 | Điều còn sai ngoài đoạn tên ở v3 |
|---|---|---|---|
| blind2-003 | `bo ngoi but may` | `Cho hoi bo ngoi` → `bo ngoi`. Đã bỏ lời mở đầu, vẫn thiếu `but may`. | Ý định tra cứu và mã đơn đúng. Cụm chỉ xuất xứ `tu nuoc ngoai` vẫn bị gán là sản phẩm thứ hai. |
| blind2-004 | `đĩa nhạc vinyl` | `lô đĩa nhạc` → `lô đĩa nhạc vinyl`. Đã giữ được `vinyl` và bỏ đoạn lý do gán nhầm ở v2, vẫn lấy thừa `lô`. | Mã đơn đúng. V3 dự đoán `other_review` cho câu hỏi tra cứu hành trình (`tracking`). |
| blind2-007 | `cap sach chong nuoc` | Cả hai dự đoán `lay cap sach chong`, lấy thừa động từ `lay` và bỏ `nuoc` ở cuối thuộc tính. | V3 gán cả đoạn từ `Duong` tới `xe` là sản phẩm, bỏ sót lý do `Duong vao hem con ngap` và dự đoán đổi trả thay cho tra cứu. |
| blind2-051 | `ao choang mua dong` | Cả hai dự đoán `giat tay ao choang`, lấy thừa thao tác `giat tay` và bỏ `mua dong`. V3 đã bỏ sản phẩm giả `giat kho` ở vị trí khác trong câu. | Mã đơn đúng. V3 dự đoán đổi trả cho câu hỏi cách chăm sóc sản phẩm, nhãn chuẩn là `other_review`. |

## Dấu hiệu tại hai đầu tên

Chạy lại checkpoint v3 trên CPU tái hiện toàn bộ các đoạn dự đoán đã lưu của bốn phiếu. Bảng dưới đối chiếu nhãn có điểm thô cao nhất tại từng token với nhãn sau khi bộ giải mã chọn cả chuỗi. `B` là bắt đầu sản phẩm, `I` là tiếp tục sản phẩm, `O` là ngoài thực thể. [Cách tính điểm và giải mã](../../../support_copilot/extraction_model.py)

| Phiếu | Tín hiệu quan sát được |
|---|---|
| blind2-003 | Ở hai tiếng cuối, điểm thô chọn `I` cho `but` và `B` cho `may`. Bộ giải mã cho cả hai là `O`. Tín hiệu sản phẩm có ở cả hai tiếng nhưng không tạo được một chuỗi tiếp nối tên. |
| blind2-004 | Hai mảnh token của `lô` mang nhãn thô `B`, `I`. Cả `đĩa`, `nhạc` và `vinyl` đều mang nhãn thô `I`. Bộ giải mã giữ nguyên cả chuỗi, nên lỗi điểm đầu đã xuất hiện ở đầu ra của mô hình. |
| blind2-007 | Cả động từ `lay` và danh từ `cap` đều có nhãn thô `B`. Bộ giải mã giữ điểm đầu ở động từ và chuyển danh từ thành `I`. Cả hai mảnh token của `nuoc` nghiêng về nhãn tiếp tục lý do và được giải mã thành `O`. |
| blind2-051 | Mô hình chọn nhãn bắt đầu sản phẩm ở cả `giat` và `ao`. Bộ giải mã nối hai cụm thành một. Ở đuôi tên, nhãn thô của `mua dong` là `O`, `I`, sau giải mã cả hai là `O`. |

Ba câu viết không dấu. Tokenizer biểu diễn được mọi tiếng trong cả bốn câu, với **0 token `[UNK]`**. Các quan sát cho thấy hai phần việc cụ thể cho dữ liệu v4. Thứ nhất, đặt những động từ, từ chỉ lô hàng và lời mở đầu ngay sát các tên khác nhau để mô hình học điểm bắt đầu thực thể theo ngữ cảnh. Thứ hai, gán toàn bộ cụm thuộc tính nhiều tiếng vào cùng tên và thay đổi phần câu ngay sau nó để mô hình có ví dụ về cả điểm tiếp tục lẫn điểm dừng. Có thể phối hợp hai dạng trong cùng câu, gồm cả cách viết không dấu, và gán rõ vai trò lý do, địa điểm, thao tác chăm sóc. Bốn trường hợp này giúp chẩn đoán lỗi đã gặp. Hiệu quả trên tin nhắn mới cần được đo riêng.
