# Checkpoint v3 · ranh giới tên sản phẩm

V3 tiếp tục fine-tune DistilBERT từ checkpoint v2 trên CPU. Bộ huấn luyện đọc 120 tin train gốc và hai phần tin bổ sung, rồi chọn cấu hình trên 40 tin dev gốc. Hai tầng encoder trên cùng cùng các đầu phân loại ý định và thực thể được cập nhật. Các mảnh token dùng chung từ được nối theo ràng buộc BIO như ở v2. [Nguồn và giấy phép mô hình nền](../README.md)

### Cách chọn cấu hình

Dùng seed 42, batch 8, 4 luồng CPU, 8 epoch, tốc độ học encoder 0,00002 và đầu ra 0,0002. Lượt đầu nhân trọng số loss với 1,75 tại token đầu tên sản phẩm, token cuối tên và token kế tiếp. Mỗi token nhận hệ số nhiều nhất một lần. Mẫu số của loss tính lại tổng trọng số trên các token có nhãn.

Chọn epoch bằng trung bình F1 đoạn sản phẩm, F1 đoạn lý do và tỷ lệ phiếu đúng toàn bộ trên dev. Chọn bộ giải mã cho epoch đó theo cùng điểm số trong sáu lựa chọn đã dùng với v2. Nếu có chỉ số dev nào thấp hơn v2, chạy đối chứng trên cùng dữ liệu và checkpoint gốc với hệ số loss bằng 1. Chọn lượt có điểm trung bình cao nhất, ưu tiên lượt đầu khi bằng điểm. Các lần hiệu chuẩn ngưỡng cảnh báo dùng riêng nhãn dev.

### Chạy lại trên CPU

Trên 40 tin dev, lượt tăng trọng số ranh giới đạt 62,7% F1 sản phẩm, 23,5% F1 lý do và 12 phiếu đúng. Lượt dùng trọng số thông thường đạt 62,5%, 27,8% và 11 phiếu đúng. Điểm chọn lần lượt là 38,76% và 39,26%, nên v3 bàn giao là lượt dùng trọng số thông thường, epoch 4. Cả hai lượt chạy hết 8 epoch. Thời gian lượt được chọn là 350 giây trước hiệu chuẩn và khoảng 8 giây hiệu chuẩn.

Giải mã Viterbi dùng hệ số chuyển nhãn 0,5, hệ số hiệu chỉnh prior 1 và ngưỡng cảnh báo ý định 0,9. SHA-256 của trọng số v3 là `312c885407f7fcc3e014cf394df36355d3ea4ee3ce1f01c50de602875dbfe5c8`. [Lịch sử huấn luyện và cấu hình đã khóa](model/extraction.json)

Lệnh dưới đây tái lập cấu hình được chọn và ghi vào thư mục riêng.

~~~powershell
.\.venv-ml\Scripts\python.exe -u -m tools.train_extraction --base data/runtime/distilmbert --warm-start artifacts/extraction/v2/model --extra-train data/extraction/v2/train-extra.jsonl --extra-train data/extraction/v3/train-extra.jsonl --output data/runtime/retrain-v3 --product-boundary-weight 1 --epochs 8 --batch-size 8 --threads 4 --seed 42
~~~

Tệp `model/extraction.json` ghi SHA-256 của trọng số đầu vào, trọng số sau huấn luyện và từng nguồn dữ liệu, cùng số mẫu, lịch sử epoch, các điểm dev, cấu hình giải mã và ngưỡng cảnh báo. Chép cả thư mục checkpoint khi chạy ứng dụng offline.
