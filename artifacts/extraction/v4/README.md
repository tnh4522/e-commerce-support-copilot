# Checkpoint v4 cho phiếu CSKH tiếng Việt

V4 tiếp tục huấn luyện DistilBERT từ trọng số v3 với một đợt dữ liệu mới tập trung vào cả hai ranh giới tên sản phẩm. Giữ cấu hình của lượt v3 đã chọn để đánh giá việc tiếp tục fine-tune với dữ liệu bổ sung. Chạy offline trên CPU, cập nhật hai tầng encoder trên cùng và hai đầu phân loại. [Mô hình nền và giấy phép](../README.md)

## Quy tắc chọn checkpoint

Chạy một lượt 8 epoch với seed 42, batch 8, bốn luồng CPU và hệ số loss ranh giới bằng 1. Tốc độ học là 0,00002 cho encoder và 0,0002 cho hai đầu phân loại. Dùng lại dữ liệu train gốc, v2 và v3 cùng dữ liệu bổ sung v4. Chọn epoch theo trung bình F1 sản phẩm, F1 lý do và tỷ lệ phiếu đúng toàn bộ trên 40 tin dev gốc. Giữ epoch sớm hơn khi bằng điểm. Chọn bộ giải mã và hiệu chuẩn ngưỡng cảnh báo trên cùng tập dev theo quy trình của v3. Khóa trọng số và bộ giải mã trước khi so sánh trên các tập test.

## Chạy lại

Lượt đã chạy cập nhật 14.184.203 tham số trên 1.144 tin trong khoảng 440 giây, cộng 7 giây hiệu chuẩn. Chọn epoch 6 và bộ giải mã Viterbi với hệ số chuyển nhãn 0,5 và hiệu chỉnh prior 1. Ngưỡng cảnh báo ý định là 0,9. SHA-256 của trọng số v4 là `bdad8c9e33690f25b8ff68fb92586eca541d95c1a3aa7e6f4de15b2d56f53f63`. [Manifest checkpoint](model/extraction.json) · [Kết quả trên các tập test](../../../reports/extraction/v4/README.md)

Từ thư mục dự án, lệnh sau tạo một bản riêng với bộ dữ liệu và checkpoint nền đã có trên máy.

~~~powershell
.\.venv-ml\Scripts\python.exe -u -m tools.train_extraction --base data/runtime/distilmbert --warm-start artifacts/extraction/v3/model --extra-train data/extraction/v2/train-extra.jsonl --extra-train data/extraction/v3/train-extra.jsonl --extra-train data/extraction/v4/train-extra.jsonl --output data/runtime/retrain-v4 --product-boundary-weight 1 --epochs 8 --batch-size 8 --threads 4 --seed 42
~~~

Với v3 và v4 đã cài tại `artifacts/extraction`, có thể chấm lại hai checkpoint và chạy ứng dụng với v4 bằng các lệnh sau.

~~~powershell
.\.venv-ml\Scripts\python.exe -m tools.compare_extraction --candidate v4 --output data/runtime/v4-comparison
$env:COPILOT_EXTRACTION_MODEL = (Resolve-Path artifacts/extraction/v4/model).Path
.\.venv-ml\Scripts\python.exe -m support_copilot --host 127.0.0.1 --port 8001
~~~
