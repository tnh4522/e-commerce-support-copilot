# Fine-tune v5 trên CPU

V5 tiếp tục từ trọng số v4 và dùng lại dữ liệu train gốc cùng các phần bổ sung v2, v3, v4. Phần train v5 tập trung vào các lý do bị bỏ sót, bị cắt ngắn hoặc nhận nhầm thành tên sản phẩm. Mô hình học từ nhãn ý định và vị trí thực thể trong văn bản. [Mô hình nền](../README.md)

## Cấu hình chốt trước khi chấm test

Chạy một lượt 8 epoch, seed 42, batch 8, CPU 4 luồng. Chỉ cập nhật hai tầng encoder cuối và hai đầu phân loại. Dùng tốc độ học 0,00002 cho encoder và 0,0002 cho hai đầu phân loại. Nhân trọng số của các token mở đầu và tiếp nối lý do (`B-reason`, `I-reason`) với 1,35 trong hàm mất mát token. Hệ số ranh giới riêng cho sản phẩm là 1 như ở v4.

Chọn epoch theo trung bình F1 lý do, F1 sản phẩm và tỷ lệ phiếu đúng toàn bộ trên 40 tin dev ban đầu, ưu tiên epoch sớm hơn khi bằng điểm. Trên checkpoint đã chọn, dùng lại các lựa chọn bộ giải mã và cách hiệu chuẩn ngưỡng của v4 trên dev. Cố định trọng số và bộ giải mã trước khi chạy các tập test. Lượt này thay cả dữ liệu và trọng số huấn luyện lý do, nên chỉ đo được hiệu quả kết hợp của hai thay đổi.

## Tái lập

Checkpoint lưu là epoch 2. Lượt train cập nhật 14.184.203 tham số trong khoảng 483 giây, cộng 7 giây hiệu chuẩn. Viterbi dùng hệ số chuyển nhãn 0,5 và hiệu chỉnh prior 1. Ngưỡng tin cậy ý định để đánh dấu phiếu cần xem lại là 0,95. SHA-256 của trọng số v5 là `7a62383e74dccd8d1a6909ad445cf8b7863a2ebd5401190dc32f9e3d6da13914`. [Manifest](model/extraction.json) · [Kết quả so với v4](../../../reports/extraction/v5/README.md)

Từ thư mục gốc, chạy lệnh sau để huấn luyện vào một thư mục riêng với mô hình nền và v4 đã có trên máy.

~~~powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv-ml\Scripts\python.exe -u -m tools.train_extraction --base data/runtime/distilmbert --warm-start artifacts/extraction/v4/model --extra-train data/extraction/v2/train-extra.jsonl --extra-train data/extraction/v3/train-extra.jsonl --extra-train data/extraction/v4/train-extra.jsonl --extra-train data/extraction/v5/train-extra.jsonl --output data/runtime/retrain-v5 --reason-weight 1.35 --epochs 8 --batch-size 8 --threads 4 --seed 42
~~~

Khi hai checkpoint v4 và v5 nằm ở `artifacts/extraction`, có thể chấm lại hai phiên bản bằng lệnh sau.

~~~powershell
.\.venv-ml\Scripts\python.exe -m tools.compare_extraction --candidate v5 --output data/runtime/v5-comparison
~~~
