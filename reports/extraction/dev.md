# Extraction tiếng Việt · dev

Đánh giá 40 tin tự tạo. Một đoạn đúng khi khớp loại trường và cả hai vị trí ký tự.

| Trường | Số nhãn | F1 baseline | Precision model | Recall model | F1 model | TP / FP / FN model |
|---|---:|---:|---:|---:|---:|---:|
| order_id | 25 | 100.0% | 100.0% | 100.0% | 100.0% | 25 / 0 / 0 |
| product | 26 | 13.8% | 63.6% | 53.8% | 58.3% | 14 / 8 / 12 |
| reason | 22 | 0.0% | 11.1% | 4.5% | 6.5% | 1 / 8 / 21 |
| micro | 73 | 53.5% | 71.4% | 54.8% | 62.0% | 40 / 16 / 33 |

| Chỉ số | Baseline | Model |
|---|---:|---:|
| Macro-F1 ý định | 33.9% | 56.4% |
| Phiếu đúng toàn bộ | 2/40 | 3/40 |
| p50 mỗi tin, ms | 0.05 | 21.22 |
| p95 mỗi tin, ms | 0.06 | 23.53 |

Độ trễ đo trên CPU, từng tin riêng lẻ sau một tin khởi động.

Hệ thống đánh dấu 40/40 phiếu cần kiểm tra kỹ. Trong 0 phiếu còn lại, 0 phiếu đúng toàn bộ.

## Ma trận ý định

Hàng là nhãn chuẩn, cột là nhãn model dự đoán.

| Nhãn chuẩn | tracking | return_exchange | refund | other_review |
|---|---:|---:|---:|---:|
| tracking | 8 | 2 | 0 | 0 |
| return_exchange | 4 | 4 | 0 | 2 |
| refund | 0 | 1 | 7 | 2 |
| other_review | 2 | 1 | 3 | 4 |

[Chỉ số chi tiết](dev-scores.json) · [Dự đoán từng tin](dev-predictions.csv)
