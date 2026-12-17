# Bộ tin nhắn CSKH tiếng Việt

[messages.jsonl](messages.jsonl) chứa 200 tin do dự án tự viết cho một shop hư cấu. Tất cả mã đơn là mã giả và chỉ xuất hiện trong một tin. Bộ này dùng để fine-tune và đánh giá việc điền phiếu CSKH từ văn bản. Mức độ phổ biến của từng ý định đã được chủ động cân bằng. Muốn ước lượng chất lượng tại một shop cần đánh giá thêm trên tin thực tế đã ẩn danh của shop đó.

## Phân chia và số nhãn

Chia 40 nhóm tình huống cho ba tập trước khi viết các tin. Mỗi nhóm có năm câu viết riêng. Chẳng hạn, nhóm hỏi mã vận đơn thuộc train còn nhóm hỏi đơn đã tới điểm tự lấy chưa thuộc dev. Các tập có thể dùng chung tên mặt hàng hoặc từ vựng thông dụng. Mỗi tập có đủ bốn ý định với số lượng bằng nhau.

| Tập | Nhóm | Tin | Tin cho mỗi ý định | Mã đơn | Sản phẩm | Lý do | Tin viết hoàn toàn bằng ASCII |
|---|---:|---:|---:|---:|---:|---:|---:|
| train | 24 | 120 | 30 | 75 | 75 | 58 | 23 |
| dev | 8 | 40 | 10 | 25 | 26 | 22 | 8 |
| test | 8 | 40 | 10 | 25 | 27 | 20 | 8 |

Ba cột mã đơn, sản phẩm và lý do đếm số đoạn được gán nhãn. Một tin có thể nhắc nhiều mã hoặc nhiều sản phẩm. Có ba tin không chứa trường nào trong cả bộ. Dùng dev để chọn cấu hình. Để giữ giá trị của lần đánh giá đầu tiên, chốt model trước khi chạy test.

## Trường và quy tắc

Mỗi dòng JSON có `id`, `group`, `split`, `text`, `intent` và `entities`. Chỉ `text` là đầu vào cho model. Một thực thể có `label`, `start`, `end` và `text`. Hai chỉ số là vị trí ký tự Unicode trong tin gốc, tính từ 0 với điểm cuối mở. Vì thế `tin["text"][start:end]` trả đúng đoạn được gán nhãn trong Python.

| Ý định | Quy tắc chọn nhãn |
|---|---|
| `tracking` | Khách muốn biết vị trí, tình trạng phát, mã vận đơn hoặc thời gian nhận hàng |
| `return_exchange` | Khách yêu cầu đổi, gửi trả sản phẩm hoặc hỏi thủ tục nhận lại hàng |
| `refund` | Khách yêu cầu trả tiền hoặc hỏi về tiến độ, nơi nhận, số tiền cần hoàn. Có thể nhắc tới việc đã gửi trả sản phẩm trước đó |
| `other_review` | Yêu cầu khác, thông tin chưa đủ xác định ý định, hoặc có nhiều yêu cầu khác loại trong cùng một tin. Khi khách phủ định một yêu cầu, xét việc khách thực sự muốn làm |

| Thực thể | Quy tắc chọn đoạn |
|---|---|
| `order_id` | Toàn bộ mã định danh đơn được khách nêu, giữ chữ, số, dấu nối. Bỏ các từ dẫn như “mã” hoặc “đơn” |
| `product` | Cụm danh từ gọi tên món hàng trong tin. Lấy đủ các từ chỉ loại sản phẩm. Cụm chung như “kiện hàng” đứng một mình không được đánh dấu |
| `reason` | Cụm từ hoặc mệnh đề diễn đạt lý do khách yêu cầu xử lý, như “chật vai”, “thẻ bị quẹt hai lượt”. Giữ các từ phủ định và bổ nghĩa có liên quan. Với câu chỉ hỏi thủ tục, để trống |

Giữ nguyên cách viết gõ nhanh, viết tắt, chữ hoa và dấu tiếng Việt trong đoạn trích. Chỉ gán thực thể có mặt trong tin. Một lý do được đánh dấu thể hiện lời khách thuật lại. Khi tin có nhiều yêu cầu, vẫn đánh dấu từng thực thể xuất hiện.

Đã kiểm tra 200 ID và nội dung riêng biệt, 40 nhóm nằm trọn trong từng tập, toàn bộ đoạn trích khớp chuỗi gốc và các đoạn không chồng lấn. Bản đầu do một bên biên soạn và rà soát. Chưa đo mức thống nhất giữa hai người gán nhãn độc lập. SHA-256 của JSONL theo UTF-8, xuống dòng LF là `00d0ca7f8505c2a43dd6f4b96621b5e06c04003f2a70e840672e3f11574235b1`.
