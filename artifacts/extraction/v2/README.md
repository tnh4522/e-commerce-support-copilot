# Fine-tune lần hai trên CPU

Mục tiêu là trích đúng ranh giới tên sản phẩm và lý do trong tin nhắn CSKH tiếng Việt, đồng thời điền đúng cả phiếu. Lượt train dùng checkpoint nền DistilBERT đa ngôn ngữ có cùng phiên bản và mã SHA-256 như lần đầu. Bộ mã hóa giữ cố định embedding và bốn tầng dưới. Hai tầng trên cùng với hai đầu phân loại được cập nhật. [Mô hình nền và giấy phép](../README.md)

## Quy trình đã chọn trước khi chấm test

1. Ghép 120 tin train ban đầu với toàn bộ tin trong `data/extraction/v2/train-extra.jsonl`. Dùng riêng 40 tin dev ban đầu cho việc chọn cấu hình. Trainer ghi mã SHA-256 của cả hai nguồn, số dòng, thông số và thời gian vào `model/extraction.json`.
2. Chạy 8 epoch, batch 8, seed 42, bốn luồng CPU. Đầu ra mỗi epoch được giải mã Viterbi với cả hai hệ số bằng 1, theo cấu hình đã chọn ở v1. Xác suất chuyển nhãn được ước lượng lại từ toàn bộ tin train lần này.
3. Lấy checkpoint có trung bình cộng lớn nhất giữa F1 sản phẩm, F1 lý do và tỷ lệ phiếu đúng toàn bộ trên dev. Trường đúng phải khớp loại và hai vị trí ký tự của đoạn gốc. Phiếu đúng cần khớp ý định và toàn bộ thực thể. Nếu bằng điểm, giữ epoch sớm hơn.
4. Trên epoch đã chọn, so giải mã greedy với năm cấu hình Viterbi đã định sẵn, dùng cùng tiêu chí trên dev. Hiệu chuẩn cảnh báo ý định bằng tiêu chí dev của v1. Tất cả phiếu cần nhân viên xác nhận. Ghi lại checkpoint trước khi so sánh trên test.

## Tái lập

Trên dev, lượt fine-tune từ mô hình nền đạt F1 sản phẩm 44,4%, F1 lý do 31,6% và 7/40 phiếu đúng toàn bộ. Do F1 sản phẩm thấp hơn v1 trên dev, lượt thứ hai khởi tạo từ checkpoint v1. Tốc độ học cho encoder là 0,00002 và cho hai đầu ra là 0,0002. Epoch 7 của lượt thứ hai đạt 66,7%, 26,3% và 9/40 phiếu đúng toàn bộ, có điểm chọn cao nhất. Bộ giải mã dùng trọng số chuyển nhãn 0,5 và hiệu chỉnh prior 1. [Manifest của v2 đã chọn](model/extraction.json)

Từ thư mục gốc của dự án trên Windows, dùng Python 3.12 và checkpoint v1 có sẵn để chạy lại cấu hình được chọn vào thư mục thực nghiệm.

~~~powershell
.\.venv-ml\Scripts\python.exe -u -m tools.train_extraction --base data/runtime/distilmbert --warm-start artifacts/extraction/model --extra-train data/extraction/v2/train-extra.jsonl --output data/runtime/retrain-v2 --epochs 8 --batch-size 8 --threads 4 --seed 42
~~~

Trên máy chưa có snapshot nền, bỏ tùy chọn `--base` để tải bản cố định. Để dùng v2 đã lưu với giao diện, thiết lập đường dẫn trước khi khởi động một tiến trình ứng dụng. Lệnh dưới dùng cổng 8002.

~~~powershell
$env:COPILOT_EXTRACTION_MODEL = (Resolve-Path artifacts/extraction/v2/model).Path
.\.venv-ml\Scripts\python.exe -m support_copilot --host 127.0.0.1 --port 8002
~~~
