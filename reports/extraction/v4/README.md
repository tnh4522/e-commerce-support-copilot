# Fine-tune v4 cho hai ranh giới tên sản phẩm

**Trên cùng 64 tin từng đạt 9/64, v4 vẫn đúng toàn bộ 9 phiếu.** V4 lấy đúng 25/56 tên sản phẩm, tăng từ 17 của v3. Số lý do lấy đúng giảm từ 14 xuống 9 trên 37 nhãn chuẩn. Trên 64 tin viết mới và khóa trước khi đánh giá, F1 sản phẩm cũng tăng, còn số phiếu đúng toàn bộ giảm từ 14 xuống 13.

## So sánh trên cùng tin nhắn

Mỗi ô ghi v3 → v4. Số trong ngoặc là chênh lệch tính trước khi làm tròn. F1 tính theo nhãn và vị trí đầu, cuối chính xác của từng đoạn. Một phiếu chỉ đúng khi đúng ý định và khớp tất cả các đoạn mã đơn, sản phẩm, lý do, kể cả việc để trống trường khi tin nhắn không nêu.

| Tập | F1 sản phẩm | F1 lý do | Phiếu đúng toàn bộ | Sửa được / làm sai lại |
|---|---:|---:|---:|---:|
| 64 tin từng đạt 9/64 | 33,33% → 43,86% (+10,53 điểm) | 38,89% → 28,57% (−10,32 điểm) | 9 → 9 (0) | 3 / 3 |
| 64 tin mới của v4 | 35,71% → 45,45% (+9,74 điểm) | 46,43% → 39,22% (−7,21 điểm) | 14 → 13 (−1) | 3 / 4 |
| 64 tin chứa bốn ca đã phân tích | 42,59% → 38,02% (−4,58 điểm) | 42,50% → 42,67% (+0,17 điểm) | 12 → 15 (+3) | 4 / 1 |
| 40 tin test ban đầu | 42,55% → 44,00% (+1,45 điểm) | 70,27% → 61,11% (−9,16 điểm) | 16 → 17 (+1) | 3 / 2 |

Trên tập mốc 9/64, có 6 phiếu cả hai phiên bản cùng đúng. Trong 3 phiếu v4 làm sai lại, `b3-015` sai riêng lý do, `b3-023` sai riêng sản phẩm và `b3-036` sai cả hai. Trong 55 phiếu v4 còn sai, có 35 phiếu sai trường sản phẩm, 35 sai lý do, 17 sai ý định và 2 sai mã đơn. Một phiếu có thể nằm trong nhiều nhóm. [Dự đoán từng phiếu trên tập mốc](blind_v3-paired.csv) · [64 tin mới](blind_v4-paired.csv) · [Tập bốn ca](blind-paired.csv) · [Test ban đầu](test-paired.csv)

## Bốn ca v3 còn sai

Bốn phiếu đến từ tập đã dùng chẩn đoán v2. V2 lấy thừa đầu và mất đuôi ở cả bốn. V3 còn sai cả hai đầu ở 007 và 051, chỉ sai đuôi ở 003 và chỉ sai đầu ở 004. Khi chạy lại v3, điểm nhãn ở động từ hoặc từ chỉ lô đã nghiêng về sản phẩm. Ở một số tiếng cuối tên, mô hình lại nghiêng về một thực thể mới, lý do hoặc phần ngoài thực thể. Bộ giải mã đôi khi nối nhầm cụm phía trước hoặc bỏ phần cuối tên. Ba ca viết không dấu và cả bốn đều được tokenizer biểu diễn đầy đủ. [Đối chiếu điểm mô hình và nhãn sau giải mã](four-cases.md)

| Ca | Tên chuẩn | Dự đoán sản phẩm đang xét của v4 | Vì sao phiếu v4 vẫn sai |
|---|---|---|---|
| 003 | `bo ngoi but may` | `bo ngoi but may` ✓ | Gán thêm `tu nuoc ngoai` là sản phẩm. |
| 004 | `đĩa nhạc vinyl` | `lô đĩa nhạc vinyl` | V4 đã nhận đúng ý định tra cứu, còn thừa đơn vị `lô`. |
| 007 | `cap sach chong nuoc` | `cap sach chong nuoc` ✓ | Nhận nhầm đoạn nói về đường ngập là sản phẩm, thiếu lý do và nhầm ý định tra cứu thành đổi/trả. |
| 051 | `ao choang mua dong` | `giat kho hay giat tay ao choang` | V4 đã nhận đúng ý định hỏi cách chăm sóc, nhưng lấy thêm cả thao tác giặt và vẫn bỏ `mua dong`. |

Số tên mục tiêu đúng tăng **0/4 → 2/4**. Số phiếu đúng toàn bộ trong nhóm vẫn **0/4**. Trên cả tập 64 tin chứa nhóm này, hai phiên bản đều trích đúng 23/57 tên sản phẩm, trong khi số đoạn dự đoán sản phẩm sai tăng từ 28 lên 41. Điều này giải thích vì sao sửa được hai tên cụ thể mà F1 sản phẩm của cả tập vẫn giảm. [CSV theo dõi bốn tên qua ba phiên bản](four-case-followup.csv)

## Dữ liệu và checkpoint

Bổ sung 320 tin CSKH tiếng Việt, chia đều bốn ý định, gồm 106 tin viết không dấu. Có 298 đoạn sản phẩm, 142 đoạn lý do và 88 mã đơn. Các cặp ví dụ đặt động từ hay đơn vị đóng gói ngay trước tên, thay đổi chất liệu, công dụng và mùa dùng ở cuối. Ví dụ, sau động từ “lau”, cụm “bằng đồng” là chất liệu của khung treo đồ, còn “bằng khăn mềm” ở tin khác là cách lau. Rà thủ công một tin ở mỗi nhóm trong 32 nhóm, kiểm toàn bộ vị trí nhãn và đối chiếu khung câu che thực thể với các tập đánh giá. [Quy ước, ví dụ và thống kê tập train](../../../data/extraction/v4/train-notes.md)

Fine-tune tiếp từ v3 trên 1.144 tin, 8 epoch, CPU 4 luồng, batch 8, seed 42. Epoch 6 được chọn trên 40 tin dev bằng trung bình F1 sản phẩm, F1 lý do và tỷ lệ phiếu đúng toàn bộ. Trên dev, v3 → v4 lần lượt là 62,50% → 48,98%, 27,78% → 40,00% và 11/40 → 12/40 phiếu. Khóa checkpoint rồi chấm hai mô hình trên cùng đầu vào. Trọng số, tập dữ liệu và các chỉ số gốc của v3 trên các tập cũ đã được đối chiếu với bản lưu. [Cấu hình và lệnh tái lập](../../../artifacts/extraction/v4/README.md) · [Manifest và lịch sử epoch](../../../artifacts/extraction/v4/model/extraction.json)

Các tập đều là tin tự tạo. Tập mốc và tập bốn ca đã xuất hiện ở vòng trước. Tập 64 tin mới được soạn và gán nhãn độc lập với tập train. Trên tập mới, v4 trích đúng 20/48 tên và 10/31 lý do. Mức 13/64 phiếu đúng (20,3%) là kết quả trên mẫu giả lập này. [Biên bản khóa tập mới](../../../data/extraction/v4/blind-notes.md) · [Chỉ số đầy đủ và SHA-256](comparison.json)

## Kiểm thử

103/103 kiểm thử Python và HTTP đã qua trong 18,6 giây, gồm nạp checkpoint v4 thật và trích xuất khi chặn kết nối ra ngoài. 43/43 kiểm thử trình duyệt đã qua trên Chrome trong 48,6 giây, gồm tô sáng đoạn trích, sửa và xác nhận phiếu. Đã tính lại TP, FP, FN, F1, số phiếu khớp hoàn toàn, số phiếu sửa được và làm sai lại từ CSV của cả năm tập, rồi đối chiếu với JSON và bốn ID chẩn đoán.
