# Checkpoint trích xuất phiếu CSKH

Checkpoint cục bộ trong `model/` gồm bộ mã hóa DistilBERT, hai đầu dự đoán, tokenizer và tệp `extraction.json` ghi nhãn, cấu hình, lịch sử train/dev, ngưỡng duyệt và mã SHA-256. File trọng số `model/model.safetensors` có kích thước lớn và được tạo trên máy chạy huấn luyện.

## Nguồn trọng số

Mô hình nền là **DistilBERT base multilingual (cased)** của Victor Sanh, Lysandre Debut, Julien Chaumond và Thomas Wolf (Hugging Face), bản `45c032ab32cc946ad88a166f7cb282f58c753c2e`, giấy phép Apache 2.0. Phiên bản fine-tune của dự án giữ tokenizer và bốn tầng encoder đầu, cập nhật hai tầng trên, thêm đầu phân loại ý định và đầu trích thực thể tiếng Việt. [Model card và revision nguồn](https://huggingface.co/distilbert/distilbert-base-multilingual-cased/tree/45c032ab32cc946ad88a166f7cb282f58c753c2e) · [Văn bản giấy phép](LICENSE-base-model.txt)

## Tái lập trên CPU

Từ thư mục gốc của repo, dùng Python 3.12 trong môi trường ảo. Lần chạy đầu tiên cần tải checkpoint nền. Với bản đã tải cục bộ, thêm `--base data/runtime/distilmbert` vào lệnh train. Bộ huấn luyện kiểm tra SHA-256 của trọng số nguồn trước khi bắt đầu.

```powershell
python -m pip install -r requirements-extraction.txt
python -m tools.train_extraction
```

Mặc định dùng seed 42, bốn luồng CPU, batch 4, độ dài cửa sổ 128 token và tám epoch. Trainer chọn epoch theo trung bình của micro-F1 thực thể và macro-F1 ý định trên dev, sau đó chọn ngưỡng chuyển duyệt trên cùng tập dev. Tệp `extraction.json` có số ca đúng và tổng số ca ở mỗi ngưỡng. Điểm thực thể yêu cầu khớp cả loại lẫn vị trí đầu và cuối theo ký tự trong tin gốc.

Để chạy offline trên máy khác, chép cả thư mục checkpoint và dùng `load_extractor(path)` trong `support_copilot.extraction_model` sau khi cài môi trường. Có thể đối chiếu `Get-FileHash model/model.safetensors` với `weight_sha256` trong manifest. Tất cả phiếu đều cần nhân viên xác nhận. Giá trị `needs_review` giúp đánh dấu phiếu cần kiểm tra kỹ.
