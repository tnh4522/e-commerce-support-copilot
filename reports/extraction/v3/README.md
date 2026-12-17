# Fine-tune v3 cho ranh giới tên sản phẩm

**Trên 64 tin từng đạt 7/64, v3 điền đúng toàn bộ 12/64 phiếu.** F1 sản phẩm tăng 9,3 điểm phần trăm và F1 lý do tăng 0,7 điểm. Trên 64 tin mới soạn độc lập, v3 điền đúng 9 phiếu so với 5 của v2. Kết quả mới cho thấy mức tăng F1 sản phẩm nhỏ hơn so với tập đã dùng để phân tích lỗi.

| Tập đánh giá | Chỉ số | V2 | V3 | Chênh lệch |
|---|---|---:|---:|---:|
| 64 tin đã phân tích | F1 sản phẩm | 33,3% | 42,6% | +9,3 điểm % |
| | F1 lý do | 41,8% | 42,5% | +0,7 điểm % |
| | Phiếu đúng toàn bộ | 7/64 | 12/64 | +5 phiếu |
| 64 tin mới | F1 sản phẩm | 30,0% | 33,3% | +3,3 điểm % |
| | F1 lý do | 22,2% | 38,9% | +16,7 điểm % |
| | Phiếu đúng toàn bộ | 5/64 | 9/64 | +4 phiếu |
| 40 tin test ban đầu | F1 sản phẩm | 41,7% | 42,6% | +0,9 điểm % |
| | F1 lý do | 55,6% | 70,3% | +14,7 điểm % |
| | Phiếu đúng toàn bộ | 13/40 | 16/40 | +3 phiếu |

Trên 64 tin đã phân tích, v3 sửa đúng 6 phiếu và làm sai 1 phiếu v2 từng đúng. Số lý do trích đúng giảm từ 19 xuống 17 trong 45 nhãn chuẩn, nhưng số dự đoán lý do sai cũng giảm từ 27 xuống 18, nên F1 tăng nhẹ. Trên 64 tin mới, v3 sửa đúng 5 phiếu và làm sai 1 phiếu từng đúng. V3 lấy đúng 17/56 tên sản phẩm và 14/37 lý do trên tập mới, đạt 9/64 phiếu đúng toàn bộ (14,1%). [Dự đoán từng tin đã phân tích](blind-paired.csv) · [Dự đoán từng tin mới](blind_v3-paired.csv) · [Tập 40 tin](test-paired.csv) · [Toàn bộ chỉ số](comparison.json)

## V3 xử lý 21 lỗi ranh giới như thế nào?

| Dạng lỗi ban đầu | Số tên | V3 khớp trọn tên | Còn sai ranh giới | Bỏ sót tên |
|---|---:|---:|---:|---:|
| Cắt ngắn | 10 | 3 | 6 | 1 |
| Lấy thừa ngữ cảnh | 7 | 3 | 4 | 0 |
| Lệch trái, lấy thừa đầu và mất đuôi | 4 | 0 | 4 | 0 |
| **Tổng** | **21** | **6** | **14** | **1** |

Hai trong 21 phiếu đúng toàn bộ sau fine-tune. Ở blind2-030, v2 lấy “chuông cửa”, v3 lấy đủ “chuông cửa có camera” và điền đúng cả phiếu. Ở blind2-049, v3 bỏ được động từ “giặt” khỏi “túi chườm hạt”, nhưng phiếu vẫn còn lỗi khác. Ở blind2-004, v3 đã lấy lại từ “vinyl” nhưng còn lấy thừa “lô”. Ngoài 14 lỗi ranh giới còn lại, v3 trích lệch ở hai tên v2 từng đúng và hai tên v2 từng bỏ sót. Tổng số tên sai ranh giới trên tập này giảm từ 21 xuống 18. [Danh sách 21 tên, dự đoán hai phiên bản và kết quả toàn phiếu](boundary-followup.csv)

## Cách so sánh với v2

Chạy lại hai checkpoint trên cùng từng tin. Một sản phẩm hoặc lý do được tính đúng khi khớp loại trường và cả hai vị trí ký tự. Một phiếu đúng hoàn toàn cần đúng ý định, trích đủ trường và không có trường thừa. Chênh lệch F1 tính bằng điểm phần trăm từ số liệu chưa làm tròn.

Tập 64 tin của v2 đã dùng để phân tích lỗi, nên kết quả trên đó đo mức cải thiện ở các tình huống đã xem. Tập 64 tin mới được soạn riêng và khóa trước khi chấm v3. Tập 40 tin test ban đầu cũng được chạy lại để kiểm tra hồi quy. 40 tin dev ban đầu dùng cho việc chọn model. Các tin trong cả ba tập test đều là dữ liệu tự tạo.

Quy trình đánh giá kiểm tra mã SHA-256 của dữ liệu, trọng số v2 dùng để khởi tạo v3 và các checkpoint được chấm. Các số đếm trường, ma trận ý định và số phiếu đúng của v2 trên các tập cũ phải khớp với báo cáo v2 đã lưu. [Phân tích đủ 21 ca gốc](boundaries.md) · [Báo cáo v2](../v2/README.md)

## Dữ liệu và huấn luyện

Thêm 384 tin vào 440 tin train của v2. Tập bổ sung gồm 192 khung câu với hai biến thể mỗi khung, 96 tin cho mỗi ý định. Tên sản phẩm xuất hiện sau thao tác mua, thuê, vệ sinh hoặc đơn vị đóng gói. Phần cuối tên có thể là công dụng, chất liệu, dung tích hoặc phụ kiện, đứng ngay trước từ chỉ định hay mệnh đề lý do. Ví dụ, “móc gắn tường hút chân không” cần giữ từ “không” cuối tên, còn “không bám được dù tường đã lau sạch” là lý do riêng. [Dữ liệu và quy tắc](../../../data/extraction/v3/train-notes.md)

Hai lượt đều fine-tune từ v2 trên 824 tin, dùng bốn luồng CPU, batch 8, seed 42 và 8 epoch. Lượt đầu tăng trọng số lỗi lên 1,75 lần ở đầu, cuối và ngay sau tên sản phẩm. Lượt đối chứng đặt hệ số bằng 1. Chọn epoch, bộ giải mã và lượt huấn luyện bằng trung bình F1 sản phẩm, F1 lý do và tỷ lệ phiếu đúng toàn bộ trên dev. [Cách huấn luyện và tham số](../../../artifacts/extraction/v3/README.md)

Lượt hệ số 1 đạt điểm chọn 39,26%, so với 38,76% của lượt hệ số 1,75. Chốt epoch 4 của lượt hệ số 1 trước khi chấm test. Trên dev, checkpoint này có F1 sản phẩm 62,5% (v2 66,7%), F1 lý do 27,8% (v2 26,3%) và 11/40 phiếu đúng (v2 9/40). Hiệu quả đo được thuộc về toàn bộ lượt fine-tune trên tập mở rộng. [Manifest, lịch sử epoch và SHA-256](../../../artifacts/extraction/v3/model/extraction.json)

## Tái lập

102/102 kiểm thử Python và HTTP đã qua, gồm bài chạy checkpoint v3 thật khi chặn kết nối mạng và DNS. 43/43 kiểm thử trình duyệt đã qua, gồm tô sáng đoạn, sửa và xác nhận phiếu với v3. Các số F1 và số phiếu đúng trong báo cáo đã được tính lại trực tiếp từ CSV để đối chiếu với JSON.

Từ thư mục gốc, chạy lệnh sau khi đã có hai checkpoint trên máy.

~~~powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv-ml\Scripts\python.exe -m tools.compare_extraction --candidate v3 --output data/runtime/compare-v2-v3
~~~
