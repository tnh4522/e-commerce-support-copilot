# Extraction tiếng Việt · test

Đánh giá 40 tin tự tạo. Một đoạn đúng khi khớp loại trường và cả hai vị trí ký tự.

| Trường | Số nhãn | F1 baseline | Precision model | Recall model | F1 model | TP / FP / FN model |
|---|---:|---:|---:|---:|---:|---:|
| order_id | 25 | 100.0% | 100.0% | 100.0% | 100.0% | 25 / 0 / 0 |
| product | 27 | 0.0% | 31.8% | 25.9% | 28.6% | 7 / 15 / 20 |
| reason | 20 | 0.0% | 37.5% | 30.0% | 33.3% | 6 / 10 / 14 |
| micro | 72 | 50.5% | 60.3% | 52.8% | 56.3% | 38 / 25 / 34 |

| Chỉ số | Baseline | Model |
|---|---:|---:|
| Macro-F1 ý định | 51.2% | 58.9% |
| Phiếu đúng toàn bộ | 5/40 | 8/40 |
| p50 mỗi tin, ms | 0.05 | 24.65 |
| p95 mỗi tin, ms | 0.08 | 30.49 |

Độ trễ đo trên CPU, từng tin riêng lẻ sau một tin khởi động.

Hệ thống đánh dấu 40/40 phiếu cần kiểm tra kỹ. Trong 0 phiếu còn lại, 0 phiếu đúng toàn bộ.

## Ma trận ý định

Hàng là nhãn chuẩn, cột là nhãn model dự đoán.

| Nhãn chuẩn | tracking | return_exchange | refund | other_review |
|---|---:|---:|---:|---:|
| tracking | 7 | 1 | 0 | 2 |
| return_exchange | 1 | 7 | 2 | 0 |
| refund | 1 | 1 | 7 | 1 |
| other_review | 3 | 4 | 0 | 3 |

[Chỉ số chi tiết](test-scores.json) · [Dự đoán từng tin](test-predictions.csv)
