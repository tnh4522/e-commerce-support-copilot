# Fine-tune v5 cho lý do xử lý phiếu CSKH

**V5 đạt 8/64 phiếu đúng toàn bộ trên tập mốc, giảm 1 phiếu so với v4.** Mô hình khôi phục 3/6 đoạn lý do từng mất từ v3 sang v4, nhưng phát sinh thêm nhiều đoạn dự đoán sai. Trên 64 tin mới được soạn độc lập và khóa trước huấn luyện, v5 đạt 24/64 so với 16/64 của v4.

## So sánh trên cùng tin nhắn

Mỗi ô ghi v4 → v5 và chênh lệch tính trước khi làm tròn. Một đoạn đúng khi khớp cả nhãn lẫn hai vị trí đầu, cuối. Phiếu đúng toàn bộ khi đúng ý định, đúng tất cả đoạn mã đơn, sản phẩm, lý do và không có đoạn thừa.

| Tập | F1 lý do | F1 sản phẩm | Phiếu đúng toàn bộ | Phiếu sửa được / sai lại |
|---|---:|---:|---:|---:|
| 64 tin từng đạt 9/64 | 28,57% → 24,10% (−4,48 điểm) | 43,86% → 40,00% (−3,86 điểm) | 9 → 8 (−1) | 2 / 3 |
| 64 tin mới của v5 | 30,77% → 59,38% (+28,61 điểm) | 23,08% → 38,36% (+15,28 điểm) | 16 → 24 (+8) | 10 / 2 |
| 64 tin độc lập của vòng v4 | 39,22% → 50,79% (+11,58 điểm) | 45,45% → 48,10% (+2,65 điểm) | 13 → 18 (+5) | 6 / 1 |
| 64 tin của vòng v2 | 42,67% → 50,55% (+7,88 điểm) | 38,02% → 42,86% (+4,84 điểm) | 15 → 17 (+2) | 4 / 2 |
| 40 tin test ban đầu | 61,11% → 73,68% (+12,57 điểm) | 44,00% → 37,50% (−6,50 điểm) | 17 → 16 (−1) | 1 / 2 |

Các tập đều là tin nhắn giả lập. Tập mốc được dùng phân tích các dạng lỗi để biên soạn dữ liệu train. Tập mới của v5 gồm 16 tin mỗi ý định, do một lượt biên soạn độc lập viết và gán nhãn. Trên tập mới, số lý do lấy đúng tăng từ 8 lên 19 trên 31 đoạn chuẩn, số sản phẩm đúng tăng từ 9 lên 14 trên 38 đoạn chuẩn. Vẫn còn 40/64 phiếu mới cần sửa ít nhất một trường. [Tập mốc](blind_v3-paired.csv) · [Tập mới v5](blind_v5-paired.csv) · [Biên bản khóa tập mới](../../../data/extraction/v5/blind-notes.md) · [Toàn bộ chỉ số và SHA-256](comparison.json)

## Vì sao F1 lý do giảm

**V3 → v4, giảm 10,32 điểm.** Trên 37 lý do chuẩn, v3 lấy đúng 14. V4 giữ được 8, mất 6 và sửa đúng 1 đoạn khác, còn 9. Trong sáu đoạn mất, ba đoạn sai ranh giới, hai đoạn bị gán thành sản phẩm và một đoạn bị bỏ hẳn. Số dự đoán lý do giảm từ 35 xuống 26, precision giảm từ 40,00% xuống 34,62% và recall giảm từ 37,84% xuống 24,32%. Hoán đổi bộ giải mã cho thấy khi dùng trọng số v4, cả hai bộ giải mã đều chỉ lấy đúng 9 đoạn. [Phân tích từng lỗi và đối chứng bộ giải mã](reason-errors.md)

**V4 → v5, giảm thêm 4,48 điểm trên tập mốc.** V5 trích 46 đoạn lý do so với 26 của v4. Số đúng tăng 9 → 10, nhưng số sai tăng 17 → 36. Trong 36 dự đoán sai, 16 đoạn chồng lên lý do chuẩn nhưng lệch ranh giới, 5 chỉ chồng lên nhãn khác và 15 không chồng lên thực thể chuẩn nào. Các số tương ứng ở v4 là 9, 3 và 5. Recall tăng lên 27,03% trong khi precision giảm còn 21,74%. Ví dụ ở `b3-008`, v5 gán “App cứ hiện ở kho” thành lý do dù nhãn chuẩn để trống. [Dự đoán hai checkpoint trên từng tin](blind_v3-paired.csv)

Trong 6 lý do v4 từng mất, v5 khôi phục trọn vẹn `b3-015`, `b3-020` và `b3-039`. Ba đoạn còn lại đều được nhận đúng loại lý do nhưng thiếu từ đầu tiên, lần lượt là `còn` (010), `om` (022) và `còn` (036). Trong 9 lý do v4 từng lấy đúng, v5 giữ 7, làm sai 2. Do đó mức tăng ròng chỉ là 1 đoạn. [Đối chiếu cả 37 đoạn chuẩn qua ba phiên bản](reason-followup.csv)

## Ba phiếu v3 từng đúng và v4 làm sai

| Phiếu | Lỗi ở v4 | Kết quả của v5 |
|---|---|---|
| b3-015, tra đơn giao sai nhà | Lý do bị cắt ngay sau `hinh chup khong`. | **Đúng toàn phiếu.** Lấy đủ `hinh chup khong phai nha minh`, giữ đúng mã đơn và ý định. |
| b3-023, đổi găng | Gộp người nhận `cho ba` vào tên `găng đánh golf`. | Vẫn lấy `găng đánh golf cho ba`. Lý do đổi và ý định đều đúng. |
| b3-036, hoàn khoản cọc | Gán `cọc giữ suất` thành sản phẩm và bỏ lý do. | Đã để trống sản phẩm và lấy `thiếu tiền cọc giữ suất`. Nhãn chuẩn còn có từ `còn` ở đầu. |

V5 khôi phục **1/3 phiếu** nói trên. Tính cả 64 tin mốc, v5 sửa đúng `b3-005` và `b3-015`, đồng thời làm sai lại ba phiếu v4 từng đúng. Ở `b3-008` v5 thêm lý do thừa. Ở `b3-043` v5 thêm lý do thừa và lấy cả tiền tố “Don” vào mã đơn. Ở `b3-057` v5 gán một phần lý do tặng quà thành sản phẩm. Cả ba vẫn đúng ý định. [CSV đối chiếu từng phiếu](blind_v3-paired.csv)

## Dữ liệu và huấn luyện

Bổ sung 320 tin mới, 80 tin mỗi ý định, gồm 107 tin không dấu, 230 đoạn lý do, 216 đoạn sản phẩm và 124 mã đơn. Các cặp ví dụ phân biệt người nhận quà với thuộc tính sản phẩm, khoản tiền chưa hoàn với hàng hóa, sự cố với yêu cầu xử lý đứng ngay sau. Có 30 lý do ngắn 2–4 tiếng, 112 lý do dài từ 10 tiếng, và 90 tin để trống lý do. Bản cuối đã được kiểm toàn bộ vị trí nhãn, đối chiếu trùng lặp và rà thủ công. [Thống kê và ví dụ train](../../../data/extraction/v5/train-notes.md)

Fine-tune từ v4 trên 1.464 tin bằng CPU, 8 epoch, 4 luồng, batch 8, seed 42. Tăng hệ số của hai nhãn token lý do lên 1,35. Trong 8 epoch, epoch 2 có điểm trung bình ba chỉ số cao nhất trên 40 tin dev. Sau hiệu chuẩn, dev đạt F1 lý do 40,00% (v4 40,00%), F1 sản phẩm 54,17% (v4 48,98%) và 12/40 phiếu đúng ở cả hai phiên bản. Tác động của dữ liệu mới và hệ số 1,35 được đo chung trong lượt này. [Checkpoint và lệnh tái lập](../../../artifacts/extraction/v5/README.md) · [Lịch sử epoch](../../../artifacts/extraction/v5/model/extraction.json)

## Kiểm thử và kiểm chứng

104/104 kiểm thử Python và HTTP đã qua trong 15,9 giây, gồm kiểm thử nạp v5 và trích xuất khi chặn kết nối ra ngoài. 43/43 kiểm thử Chrome đã qua trong 50,2 giây, gồm tô sáng, sửa và xác nhận phiếu với v5 thật. Đã tính lại TP, FP, FN, F1, số phiếu đúng và số phiếu sửa được hoặc sai lại từ sáu CSV. Kết quả khớp báo cáo JSON và đối chiếu đúng cả sáu lý do lẫn ba phiếu được chọn từ lịch sử v3/v4.
