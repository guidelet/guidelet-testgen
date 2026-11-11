# Thực nghiệm so sánh mô hình sinh test (CH2)

Tài liệu này mô tả chế độ `--experiment`, dùng để trả lời CH2 trong đề cương: với cùng điều kiện so sánh, mô hình nào sinh test tốt hơn. Mô hình sinh code luôn là `gemma4:31b-cloud`. Biến số thực nghiệm duy nhất là mô hình sinh test.

## Bốn cơ chế bảo đảm so sánh công bằng

| Cơ chế | File | Bảo đảm |
|---|---|---|
| Arm config | `config/experiment/*.json`, `testgen/experiment/config.py` | Mỗi nhánh khai báo provider của hai phía, cách chia task, decoding, ngân sách và thư mục frozen. `locked_code_model` không cho đổi mô hình sinh code. `fallback=true` bị từ chối. |
| Router không fallback | `testgen/experiment/router.py` | Khi mô hình sinh test lỗi, request không được chuyển sang Gemma. Task OPTIONAL lỗi sẽ trả kết quả rỗng để pipeline chạy tiếp, nhưng lần gọi đó được ghi `neutral_after_error` và tính là thất bại của mô hình. |
| Đóng băng phía code | `testgen/experiment/frozen.py` | Response của phía code được lưu theo khóa `(task_type, thứ tự gọi)`. Mọi nhánh replay đúng các lời giải tham chiếu, mutant, validator, test model và witness đó, kể cả khi prompt thay đổi. Lần gọi lỗi cũng được replay thành lỗi, để thứ tự các lần gọi sau không bị lệch. |
| Ngân sách cố định | `RefinementPolicy.fixed_case_quota`, `early_stop` | Quota mỗi vòng bằng `cases_per_round` và không dừng sớm. Mọi nhánh chạy đủ số vòng. |

Mỗi lần gọi LLM được ghi một dòng vào `llm-calls.jsonl` của run, gồm side, provider, source (`live`, `frozen_replay`, `frozen_record`), outcome, latency, token và số lần retry JSON. `report.json` có thêm khối `experiment` (tổng hợp theo side, task và outcome, kèm trạng thái frozen) và khối `oracle_labels`.

## Cách chia task mặc định

**Phía cố định** (Gemma, được đóng băng): `generic`, `generate_statement`, `analyze`, `build_test_model`, `generate_solutions`, `replace_reference`, `generate_validator`, `generate_checker`, `generate_mutants`, `generate_witnesses`, `repair_witnesses`.

**Phía biến số** (mô hình sinh test): `generate_cases`, `generate_baseline_cases`, `generate_adaptive_cases`, `repair_coverage_evidence`, `repair_case`, `repair_cases`, `audit`, `audit_batch`.

`build_test_model` được đặt ở phía cố định vì pipeline áp checker và giới hạn sandbox của test model trước khi chứng nhận mutant. Nếu để mô hình sinh test làm task này, nó có thể làm thay đổi pool mutant, tức thay đổi mẫu số của TNR. Muốn đo "thiết kế test end-to-end" thì tạo một arm riêng chuyển `build_test_model` sang `test_tasks`, và báo cáo như một thí nghiệm riêng.

## Quy trình chạy

1. **Nhánh tham chiếu (ghi frozen set).** Nhánh này chỉ chạy một replicate.
   ```powershell
   python scripts/experiment_testgen_models.py run --name ch2-v1 `
     --arms config/experiment/ref-gemma4-31b-cloud.json --cohort --oracle
   ```
2. **Các nhánh local, trên cùng GPU, cùng backend (llama-server), cùng mức lượng tử hóa.** Phục vụ từng mô hình lần lượt trên `:8080`, rồi chạy:
   ```powershell
   python scripts/experiment_testgen_models.py run --name ch2-v1 `
     --arms config/experiment/local-gemma4-e4b-base.json --cohort --oracle --replicates 3
   ```
   Context window của llama-server được đặt bằng `-c` khi khởi động server. `num_ctx` trong arm chỉ có tác dụng với backend `ollama`.
3. **Tổng hợp.**
   ```powershell
   python scripts/experiment_testgen_models.py summarize --name ch2-v1 `
     --baseline-arm local-gemma4-e4b-base --k 5 10 18
   ```
   Kết quả nằm ở `output/experiments/ch2-v1/summary/{summary.md, summary.json, rows.csv}`.

Lệnh `run` có thể chạy tiếp sau khi bị ngắt, vì các run đã có `report.json` sẽ được bỏ qua. Dùng `--dry-run` để xem trước các lệnh sẽ chạy. Tham số đặt sau `--` được chuyển nguyên cho `main.py`.

## Chỉ số trong bảng tổng hợp

- **TNR / TPR CodeNet:** chỉ số trên bài nộp thật, ứng với "tỷ lệ bài nộp sai đã biết bị phát hiện" ở Bảng 5 của đề cương.
- **TNR@k:** bộ test được cắt về k case đầu theo thứ tự suite, để so sánh ở cùng số lượng test (mục 4.4 của đề cương). Đề có ít hơn k case không được tính ở chỉ số đó.
- **Phễu:**
  - *Input hợp lệ*: không bị validator từ chối và không sai định dạng.
  - *Output chứng nhận*: các lời giải tham chiếu đồng thuận.
  - *Trùng*: input trùng với input đã có.
  - Tất cả tính trên mỗi lần đề xuất, nên một input được sửa rồi đề xuất lại sẽ được đếm lại.
- **Độ tin cậy của mô hình:** tỷ lệ gọi LLM lỗi, tỷ lệ phải retry JSON, tỷ lệ phải salvage hoặc bị circuit breaker.
- **Chi phí:** thời gian LLM phía test và số token sinh trên mỗi đề.
- **Khoảng tin cậy:** CI95 bootstrap, lấy mẫu lại theo đề; các replicate của cùng một đề được lấy trung bình trước. Có thêm bảng chênh lệch ghép cặp so với baseline, kèm số đề thắng, hòa, thua.

Một đề bị **loại khỏi so sánh** nếu rơi vào một trong các trường hợp sau, và lý do được liệt kê trong `summary.md`:
- có nhánh chưa chạy hoặc bị lỗi;
- phía code bị lệch khỏi frozen set (`live_misses > 0`);
- fingerprint của pool mutant khác nhau giữa các nhánh.

## Giới hạn cần ghi trong báo cáo

- Khi mô hình sinh test thay đổi, prompt gửi cho phía code cũng thay đổi theo (`prompt_changed`). Điều này là chủ đích: phía code được replay nên vẫn giống hệt nhau giữa các nhánh.
- Decoding mặc định có `per_task_defaults: true`, nghĩa là dùng đúng quy tắc của pipeline production: `top_p`/`repeat_penalty` chỉ áp cho task sinh source/witness, và temperature bằng 0. Ở temperature 0, các replicate chỉ đo được độ bất định của backend chứ không đo được độ biến thiên do lấy mẫu. Muốn đo biến thiên do lấy mẫu thì đặt `test_decoding.temperature > 0`. Seed của replicate r là `seed + r`.
- Nhánh tham chiếu dùng cloud. Nó chỉ là mốc trên (upper bound), không thuộc phép so sánh "cùng phần cứng".
- Đồng thuận giữa các lời giải tham chiếu chưa phải là chứng minh expected output đúng (xem `docs/README.md#trust-và-metric`).
