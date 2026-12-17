# Báo cáo trích xuất phiếu CSKH tiếng Việt

**Lần chấm test đầu tiên · 17/12/2026.** Model trích đúng cả 25 mã đơn, tìm đúng 7 trong 27 tên sản phẩm và 6 trong 20 lý do. Có **8/40 phiếu đúng hoàn toàn**, so với 5/40 khi dùng bộ quy tắc. Với chất lượng này, nhân viên có thể dùng phiếu điền sẵn và cần đối chiếu sản phẩm, lý do và nhóm tiếp nhận với tin gốc trước khi xác nhận.

## Kết quả trên 40 tin giữ riêng

| Trường | Số đoạn chuẩn | Precision model | Recall model | F1 model | F1 bộ quy tắc |
|---|---:|---:|---:|---:|---:|
| Mã đơn | 25 | 100,0% | 100,0% | 100,0% | 100,0% |
| Sản phẩm | 27 | 31,8% | 25,9% | 28,6% | 0,0% |
| Lý do | 20 | 37,5% | 30,0% | 33,3% | 0,0% |
| **Gộp các trường** | **72** | **60,3%** | **52,8%** | **56,3%** | **50,5%** |

Model thu hồi thêm 13 đoạn đúng so với bộ quy tắc. Đổi lại, model trả 25 đoạn thừa hoặc sai ranh giới, so với 2 đoạn của bộ quy tắc. Chấm khớp chính xác theo loại trường, ký tự đầu và ký tự cuối. Đoạn bị lệch ranh giới được tính một dự đoán sai và một nhãn chuẩn bị sót.

| Chỉ số | Bộ quy tắc | Model |
|---|---:|---:|
| Macro-F1 phân loại ý định | 51,2% | 58,9% |
| Phiếu đúng ý định và toàn bộ trường | 5/40 (12,5%) | 8/40 (20,0%) |
| Độ trễ p50 / p95 cho một tin | 0,05 / 0,08 ms | 24,65 / 30,49 ms |

Model phân loại đúng ý định ở 24/40 tin. Mỗi nhóm theo dõi giao hàng, đổi/trả và hoàn tiền có 7/10 tin được phân loại đúng. Chỉ 3/10 tin nhóm “khác/cần xem lại” được nhận diện đúng. Trong 8 tin viết không dấu, một phiếu đúng toàn bộ. Tập test chỉ có một tin chứa nhiều mã đơn. [Ma trận ý định và số đếm](test.md) · [Kết quả máy đọc](test-scores.json) · [Dự đoán của hai hệ thống theo từng tin](test-predictions.csv)

## Ba ca cho thấy nhân viên cần kiểm tra gì

| Ca | Nhãn chuẩn | Model trả về | Ảnh hưởng đến phiếu |
|---|---|---|---|
| vi-167 | Sản phẩm “bộ ấm trà”, ý định theo dõi giao hàng | “ấm trà”, chuyển tiếp nhận thủ công | Thiếu từ “bộ” và giao sai nhóm |
| vi-171 | “Giá sách”, mã DH4325, lý do “thiếu hai con vít”, yêu cầu đổi | Đúng mã, lý do và ý định, bỏ trống sản phẩm | Nhân viên phải điền lại tên món hàng |
| vi-173 | Sản phẩm “máy xay cầm tay”, lý do “hộp không có lưỡi dao” | Gán tên sản phẩm vào trường lý do và trích thêm “lưỡi” | Hai trường cần sửa dù mã đơn và nhóm đổi/trả đúng |

Ngưỡng cảnh báo được chọn trên dev. Để bỏ cờ “cần kiểm tra kỹ”, nhóm tin đủ tự tin phải có ít nhất 5 ca và phân loại ý định đúng ít nhất 90%. Không có ngưỡng nào đạt tiêu chí, nên cả 40/40 phiếu test được gắn cờ. Thời gian tiết kiệm khi điền phiếu và tỷ lệ nhân viên thực tế phải sửa vẫn cần đo tại shop.

## Dữ liệu và huấn luyện

- **200 tin tự viết** gồm 40 nhóm tình huống, mỗi nhóm 5 tin. Phân chia theo nhóm thành 120 train, 40 dev và 40 test. Tập test có 8 nhóm, mỗi ý định có 10 tin. Dữ liệu được chủ động cân bằng và chưa có lượt gán nhãn độc lập thứ hai. Kết quả áp dụng cho bộ tin tự tạo này. [Quy tắc và phân bố nhãn](../../data/extraction/README.md)
- **DistilBERT đa ngôn ngữ** dùng chung encoder cho phân loại ý định và gán nhãn đoạn trích. Fine-tune 14.184.203 tham số ở hai tầng encoder trên cùng và hai đầu ra. Train 8 epoch trên Intel Core i5-10300H với 4 luồng, batch 4, seed 42. Tổng thời gian các lượt cập nhật trọng số là 118,6 giây. Thời gian lượt chạy train có chấm từng epoch và lưu checkpoint là 151,7 giây, chưa gồm bước chọn bộ giải mã sau đó. Mức bộ nhớ làm việc cao nhất mà tiến trình ghi nhận là 814 MB.
- **Chọn cấu hình trên dev.** Epoch 7 đạt điểm chọn checkpoint cao nhất theo trung bình micro-F1 đoạn trích và macro-F1 ý định. Sau đó, bộ giải mã Viterbi dùng xác suất chuyển nhãn học từ train và ràng buộc các mảnh của một từ đã nâng micro-F1 dev từ 35,6% lên 62,0%. Cấu hình, trọng số và ngưỡng cảnh báo được khóa trước lần chấm test. [Kết quả dev](dev.md) · [Cấu hình, lịch sử train và mã SHA-256](../../artifacts/extraction/model/extraction.json)
- **Bộ quy tắc đối chứng** dùng biểu thức chính quy cho mã đơn, danh sách sản phẩm và cụm lý do lấy từ train, cùng các từ khóa ý định. Hai hệ thống nhận cùng văn bản và được chấm bằng cùng một hàm. Độ trễ đo sau khởi động, batch 1, chỉ tính bước dự đoán. [Mã chấm điểm](../../support_copilot/eval_extraction.py)

## Kiểm thử và cách dùng

99/99 test Python và HTTP đã qua, bao gồm nạp checkpoint thật, trích xuất và xác nhận phiếu khi chặn kết nối mạng cùng DNS. Kiểm thử Chrome headless với model thật đã xác nhận đoạn tô sáng, thao tác sửa và dữ liệu lưu vào SQLite. Luồng hỏi đáp cũ vượt qua 42 kiểm thử trình duyệt desktop/mobile và định tuyến đúng 288/288 ca hồi quy.

Ứng dụng chạy cục bộ qua FastAPI. Nhân viên mở màn hình trích xuất, dán tin nhắn, xem lại các đoạn tô sáng và xác nhận nhóm tiếp nhận. Điểm F1 tổng hợp vượt bộ quy tắc 5,8 điểm phần trăm và precision mã đơn bằng bộ quy tắc trên tập test. Bản này phù hợp cho thử nghiệm có người duyệt. [Hướng dẫn chạy và tái lập](../../README.md) · [Checkpoint và giấy phép mô hình nền](../../artifacts/extraction/README.md)
