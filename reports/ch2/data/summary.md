# ch2-v1 — so sánh mô hình sinh test

Bài so sánh được: **9/10**. Khoảng tin cậy 95% bootstrap (2000 lần, lấy mẫu lại theo đề, trung bình replicate trước).

## Theo nhánh (%)

| Nhánh | TNR CodeNet | TPR CodeNet | TNR@5 | TNR@10 | TNR@18 | TNR mutant kín | Input hợp lệ | Output chứng nhận | Trùng | Gọi LLM lỗi | JSON retry |
|---|---|---|---|---|---|---|---|---|---|---|---|
| local-qwen2.5-coder-7b-base | 74.2 [54.3, 91.0] | 93.4 [87.9, 98.4] | 81.3 [76.9, 86.0] | 90.7 [83.0, 97.5] | 95.0 | — | 48.9 [29.2, 67.6] | 91.7 [80.6, 100.0] | 0.0 [0.0, 0.0] | 2.0 [0.0, 5.1] | 0.0 [0.0, 0.0] |
| ref-gemma4-31b-cloud | 83.0 [67.7, 96.4] | 86.1 [75.0, 95.8] | 60.6 [44.1, 77.0] | 80.6 [67.1, 93.5] | 79.4 [60.9, 97.9] | — | 90.6 [80.1, 98.3] | 99.4 [98.1, 100.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] |

## Chi phí

| Nhánh | Số test | Thời gian LLM test (s/đề) | Token sinh (đề) |
|---|---|---|---|
| local-qwen2.5-coder-7b-base | 9.3 [5.2, 13.7] | 200.9 [135.3, 273.9] | 8822.3 [6067.9, 11813.2] |
| ref-gemma4-31b-cloud | 19.2 [17.3, 21.2] | 24.7 [19.5, 30.8] | 5796.3 [4974.7, 6570.0] |

## Chênh lệch ghép cặp so với baseline (điểm %)

| Nhánh | Chỉ số | Δ trung bình [CI95] | thắng/hòa/thua |
|---|---|---|---|
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | tnr_oracle | 12.9 [6.4, 19.2] | 7/1/0 |
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | tpr_oracle | -9.0 [-18.2, -1.3] | 0/4/4 |
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | valid_input_rate | 41.7 [16.8, 66.0] | 7/0/2 |
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | certified_output_rate | 7.7 [0.0, 18.8] | 2/7/0 |
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | tnr_oracle_at_5 | -7.4 [-25.3, 3.0] | 1/3/1 |
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | tnr_oracle_at_10 | 1.3 [-2.5, 5.1] | 2/1/1 |
| ref-gemma4-31b-cloud − local-qwen2.5-coder-7b-base | tnr_oracle_at_18 | 5.0 | 1/0/0 |

## Bài bị loại khỏi so sánh

- `p00106`: pipeline stopped before test generation (degraded_official_samples)

Ghi chú: tỷ lệ phễu tính trên mỗi lần đề xuất (input sửa lại được đề xuất lại sẽ được đếm lại). TNR@k cắt bộ test về k case đầu theo thứ tự suite; đề có ít hơn k case bị bỏ khỏi chỉ số đó.
