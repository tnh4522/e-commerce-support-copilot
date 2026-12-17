# Fine-tune lần hai cho tên sản phẩm và lý do

Trên 64 tin mới, fine-tune tiếp từ v1 nâng F1 sản phẩm **17,4 điểm phần trăm**, F1 lý do **30,0 điểm phần trăm** và số phiếu đúng toàn bộ từ **1 lên 7**. Trên 40 tin cũ, v2 điền đúng thêm 5 phiếu. Các phép đo đều trên tin tự tạo.

| Tập | Chỉ số | V1 | V2 | Chênh lệch |
|---|---|---:|---:|---:|
| 40 tin cũ | F1 sản phẩm | 28,6% | 41,7% | +13,1 điểm % |
| | F1 lý do | 33,3% | 55,6% | +22,2 điểm % |
| | Phiếu đúng toàn bộ | 8/40 (20,0%) | 13/40 (32,5%) | +5 phiếu |
| 64 tin mới | F1 sản phẩm | 15,9% | 33,3% | +17,4 điểm % |
| | F1 lý do | 11,8% | 41,8% | +30,0 điểm % |
| | Phiếu đúng toàn bộ | 1/64 (1,6%) | 7/64 (10,9%) | +6 phiếu |

Đối chiếu theo từng ID, v2 sửa đúng 6 phiếu và làm sai 1 phiếu từng đúng trên tập cũ. Trên tập mới, số tương ứng là 7 và 1. Các chênh lệch tính trên giá trị chưa làm tròn. [CSV test cũ](test-paired.csv) · [CSV test mới](blind-paired.csv) · [Chỉ số, số đếm và dấu vân tay từng checkpoint](comparison.json)

### Những ca đã sửa và lỗi còn lại

- Trong vi-173, v1 gán “máy xay cầm tay” vào trường lý do. V2 tách đúng sản phẩm “máy xay cầm tay”, lý do “hộp không có lưỡi dao”, đúng cả mã đơn lẫn yêu cầu đổi. Trong vi-167, v2 đã lấy đủ “bộ ấm trà”, nhưng vẫn phân loại sai ý định theo dõi giao hàng.
- Trên tin mới blind2-021, v2 lấy đủ sản phẩm “dây đeo đồng hồ” và cả cụm “đeo một lúc là cổ tay nổi mẩn đỏ”. Ở blind2-039, v2 lại gán cụm “chênh lệch” trong yêu cầu hoàn tiền thành tên sản phẩm, khiến một phiếu v1 từng đúng trở thành sai.
- Trong 57 tên sản phẩm của tập mới, v2 khớp chính xác 18, sai ranh giới 21, bỏ hẳn 12 và chỉ có nhãn khác chồng lên 6. Trong 45 lý do, các số tương ứng là 19, 10, 11 và 5. V2 lấy đúng cả 32 mã đơn. Người duyệt vẫn cần kiểm tra ranh giới của cụm sản phẩm và lý do. Chỉ 4/20 phiếu không bị cờ cảnh báo đúng toàn bộ trên tập mới. Ngưỡng cảnh báo được chọn theo độ đúng của ý định trên dev.

## Lỗi ở lần chạy đầu

Trong 40 tin test cũ, v1 nhận đúng ý định nhưng điền sai ít nhất một trường ở 16 tin. Có thêm 13 tin sai cả ý định lẫn trường trích xuất, 3 tin đúng hết trường nhưng sai ý định và 8 tin đúng toàn bộ. Do đó việc tăng F1 cho hai trường chỉ cải thiện số phiếu hoàn chỉnh khi model cũng nhận đúng ý định.

| Trường | Đoạn chuẩn | Đúng cả loại và ranh giới | Có dự đoán cùng loại nhưng lệch ranh giới | Chỉ có loại khác chồng lên | Bỏ sót hoàn toàn |
|---|---:|---:|---:|---:|---:|
| Sản phẩm | 27 | 7 | 8 | 1 | 11 |
| Lý do | 20 | 6 | 5 | 3 | 6 |

Các cột chia từng đoạn **nhãn chuẩn** vào một nhóm. Nếu một dự đoán kéo dài từ sản phẩm sang lý do, nó có thể ảnh hưởng hai nhãn chuẩn. Phép chấm F1 vẫn dùng đối sánh chính xác theo loại trường và cả hai vị trí ký tự. [Dự đoán v1 trên từng tin](../test-predictions.csv)

- **Bỏ sót tên món được nhắc trong yêu cầu khác.** Ở vi-165, v1 lấy đúng mã đơn nhưng bỏ “giấy in” trong câu hỏi về hành trình kiện hàng.
- **Cắt cụm danh từ hoặc mệnh đề lý do.** Ở vi-167, “bộ ấm trà” thành “ấm trà”. Ở vi-181, “kiện hàng bị thất lạc” thành “hàng bị thất lạc”.
- **Lẫn sản phẩm và nguyên nhân.** Ở vi-173, v1 đưa “máy xay cầm tay” vào trường lý do. Ở vi-174, đoạn sản phẩm lấn sang phần mô tả thiếu phụ kiện.

## Cách kiểm tra mức cải thiện

Giữ nguyên 200 tin gốc, nhãn, quy tắc chấm và checkpoint v1. Chỉ dùng tin bổ sung để train. Chọn cấu hình trên 40 tin dev. So sánh bằng cách chạy lại cả v1 và v2 trên đúng cùng các tin và đối chiếu dự đoán theo ID. F1 trong báo cáo là F1 của các đoạn khớp chính xác. Một phiếu đúng toàn bộ khi đúng ý định và mọi thực thể, kể cả không trích thừa.

Tập 40 tin cũ đo mức cải thiện trên các dạng lỗi đã được phân tích. Tập 64 tin mới được biên soạn riêng và khóa trước khi chấm. Tập mới có 16 nhóm tình huống, với 16 tin cho mỗi ý định. Kết quả trên tập này đo khả năng xử lý tình huống chưa dùng để sửa model. [Mô tả tập mới và mã SHA-256](../../../data/extraction/v2/blind-notes.md)

## Dữ liệu và cấu hình v2

Thêm 320 tin tiếng Việt vào train, chia đều bốn ý định. Dữ liệu bổ sung có 272 đoạn sản phẩm và 214 đoạn lý do. Bộ mới gồm 160 khung câu, mỗi khung có hai biến thể. Tổng cộng train có 440 tin, với 347 đoạn sản phẩm và 272 đoạn lý do. Rà soát trước vòng train chính thức đã bổ sung 18 lý do và mở rộng hai đoạn bị cắt mất vế giải thích. Chẳng hạn ở vi-aug-209, nhãn lý do gồm cả việc shop đã nhận chịu phí thu hồi và việc khách vẫn phải trả tiền. [Dữ liệu train bổ sung](../../../data/extraction/v2/train-extra.jsonl) · [Thống kê và quy tắc](../../../data/extraction/v2/train-notes.md)

Đã kiểm tra ID, nhóm tình huống, văn bản và vị trí ký tự trên toàn bộ dữ liệu. Sau khi thay các đoạn có nhãn bằng tên trường, bỏ dấu và dấu câu, không có tin dev, test cũ hoặc test mới trùng nguyên khung với một tin train.

Thử hai cách khởi tạo trên cùng 440 tin. Mỗi lượt chạy 8 epoch trên CPU với bốn luồng, seed 42 và batch 8, cập nhật hai tầng encoder trên cùng và hai đầu ra. Điểm chọn là trung bình F1 sản phẩm, F1 lý do và tỷ lệ phiếu đúng toàn bộ trên dev. Lượt từ DistilBERT nền đạt điểm chọn 31,2% (44,4%, 31,6% và 7/40 phiếu). Lượt tiếp tục từ v1 với tốc độ học thấp hơn đạt 38,5% (66,7%, 26,3% và 9/40 phiếu). Chọn lượt thứ hai, epoch 7, trước khi đánh giá trên hai tập test. Độ chênh đo được phản ánh cả việc bổ sung dữ liệu và thay đổi cấu hình huấn luyện. [Quy trình và lệnh tái lập](../../../artifacts/extraction/v2/README.md) · [Lịch sử train/dev của checkpoint đã chọn](../../../artifacts/extraction/v2/model/extraction.json)

101/101 kiểm thử Python và HTTP đạt, gồm bài nạp checkpoint v2 và xử lý yêu cầu với kết nối mạng bị chặn. Kiểm thử Chrome headless với v2 cũng đạt qua các bước tô sáng đoạn trích, sửa và xác nhận phiếu.

## Chạy lại phép so sánh

Từ thư mục gốc, dùng hai checkpoint cục bộ đã lưu. Lệnh này kiểm tra SHA-256 của trọng số và dữ liệu, đối chiếu các chỉ số v1 với báo cáo cũ, rồi xuất JSON và một bảng CSV ghép hai dự đoán cho từng tin.

~~~powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv-ml\Scripts\python.exe -m tools.compare_extraction --output data/runtime/extraction-comparison
~~~
