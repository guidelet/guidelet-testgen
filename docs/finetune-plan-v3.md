# Kế hoạch finetune v3 (sau eval-50 v4)

*Lập ngày 2026-11-11. Kế hoạch dựa trên kết quả eval-50 v4 (`reports/ch2/eval50-v4-report.md`) và nối tiếp `docs/finetune-track.md`.*

## 0. Cách ly bộ test (đã xong, commit `7920cfe`)

Bộ đánh giá được cách ly khỏi dữ liệu finetune ở **ba lớp**:

| Lớp | Cơ chế | Phạm vi |
|---|---|---|
| ID | `config/train_exclusions.json` (114 ID) và `config/evaluation_holdout_50.json` (50 ID) | eval-50 v4 (50 đề chính + 15 dự phòng), 6 đề output không thứ tự, ứng viên eval-40, cohort cũ |
| Nội dung | `config/eval_isolation_fingerprints.json`: MinHash của 144 statement đề giữ lại, **không lưu nội dung đề**. Statement train nào có độ trùng 5-gram ≥ 0.5, hoặc trùng nguyên văn sau khi chuẩn hóa, sẽ bị loại với lý do `evaluation_near_duplicate`. | Bắt được đề giữ lại quay lại dưới ID khác: bài song sinh Div.1/Div.2, bản sao trên CodeNet, đề sửa chữ |
| Kiểm toán | `python finetune/scripts/eval_isolation.py audit <jsonl>... --problems-root <dir>`, trả mã thoát 1 nếu có vi phạm | Chạy trên mọi file train/validation/test trước khi train |

**Kết quả kiểm toán dữ liệu hiện có:**
- Các bộ v2, v2-clean, v2-candidate và v2-provisional: **0 trùng ID, 0 đề gần trùng.**
- 20 đề giữ lại chưa có statement tại chỗ nên chưa có MinHash: các đề dự phòng và ứng viên eval-40 chưa import. Chúng vẫn bị chặn theo ID. Khi import đề mới thì chạy lại `eval_isolation.py build`.

**Quy tắc làm việc từ nay:**
- Không chỉnh prompt, schema hay tham số pipeline dựa trên từng đề của eval-50.
- Mọi điều chỉnh chỉ được dựa trên validation split của dữ liệu finetune.
- eval-50 chỉ được chạy để báo cáo, mỗi phiên bản model một lần.

## 1. Chọn mô hình

| Ưu tiên | Mô hình | Lý do (eval-50 v4, bản base) |
|---|---|---|
| **Chính** | Gemma 4 E4B | Gần ref nhất: TNR 0.772 so với 0.798, coverage critical bằng ref (0.793), TPR cao nhất (0.941), nhanh nhất nhóm local (155s) |
| Phụ | Seed-Coder-8B | Xếp thứ hai về TNR (0.706) và số đề qualified (14). Thiếu coverage (0.62) và số case (10.1), còn nhiều chỗ để finetune cải thiện. |
| Tùy chọn | Qwen2.5-Coder-7B | Baseline phổ biến, có sẵn trong đề cương. Base yếu (valid input 0.55), nên nếu finetune hiệu quả thì cải thiện sẽ thấy rõ nhất. |
| Loại | DeepSeek-Coder-6.7B | Chậm nhất (246s/đề), GGUF làm llama-server segfault liên tục |

## 2. Mục tiêu đo được

Mục tiêu so với bản base, cho E4B:

| Chỉ số | Base | Mục tiêu bản ft | Vì sao |
|---|---|---|---|
| Valid input rate | 0.820 | **≥ 0.92**, bằng ref | Đòn bẩy chính: input hỏng kéo theo thiếu case, thiếu coverage, thiếu đề qualified |
| Cases/đề | 14.4 | ≥ 16 | Ref đạt 16.5 |
| Coverage critical | 0.793 | ≥ 0.85 | |
| TNR oracle | 0.772 | ≥ 0.80, không thấp hơn ref ngoài CI | Chỉ số chính của CH2 |
| TPR oracle | 0.941 | ≥ 0.93, không được giảm | Đảm bảo finetune không làm hỏng expected output |
| Qualified | 17/50 | ≥ 19 (bằng ref) | |
| Gen time | 155s | ≤ 150s | Ít vòng sửa hơn thì nhanh hơn |
| JSON/schema lỗi | đo | ≤ base | Bản v1 từng hỏng schema 45.7% |

## 3. Dữ liệu (serving-sft-v3)

**Hiện trạng bộ v2:** 604 mẫu train từ 81 nhóm đề, 90 mẫu validation, 169 mẫu test. Dữ liệu chỉ có 2 task sinh case.

**Thay đổi so với v2:**
1. **Thêm task sửa input** (`repair_case`, `repair_cases`).
   - eval-50 cho thấy các mô hình yếu rớt chủ yếu ở khâu input không hợp lệ.
   - Completion là bản sửa đã được chứng nhận: qua validator và các lời giải tham chiếu đồng thuận.
   - Cần mở rộng `collect_serving_dataset.py`, giữ đúng quy tắc "prompt huấn luyện = prompt phục vụ".
2. **Ưu tiên mẫu chất lượng cao:** nhân trọng số, hoặc chỉ giữ, các batch có test đã **giết được mutant**. Mục đích là dạy mô hình test nhắm lỗi, để nâng TNR ở nhóm B_YES_NO và bài mức 4–5.
3. **Mở rộng tập đề:** mục tiêu ≥ 1000 mẫu train từ ≥ 150 nhóm đề.
   - Hiện có 145 đề tại chỗ không thuộc tập giữ lại.
   - Cần import thêm khoảng 100–150 đề từ `open-r1/codeforces` và CodeNet, cân bằng 5 loại checker và 5 mức độ khó giống eval.
   - Đề mới phải qua `eval_isolation` trước khi chạy teacher.
4. **Teacher:** gemma4-31b-cloud chạy pipeline thường (không dùng `--experiment`) trên code hiện tại, tối đa 2 luồng.
   - Ước tính khoảng 2.5 phút/đề, tức khoảng 6–8 giờ cho 150–200 đề.
5. **Chia tập** theo nhóm đề với tỷ lệ 70/10/20. Mỗi cặp (đề, task) tối đa 8 mẫu. Cuối cùng chạy `eval_isolation.py audit` và lưu `dataset_manifest.json` kèm hash của exclusions và fingerprints.

## 4. Huấn luyện

- **Cấu hình:** `finetune/configs/sft-v2-matrix.json`, đổi đường dẫn sang v3 và giữ nguyên siêu tham số:
  - QLoRA NF4, LoRA r=16, α=32;
  - độ dài tối đa 8192 token, batch hiệu dụng 16;
  - 2 epoch, seed 3407.
- **Quét learning rate** {5e-5, 1e-4, 2e-4} cho mỗi họ, chọn bản có `eval_loss` validation thấp nhất.
- **Thứ tự chạy:** E4B (3 lần) → Seed-Coder (3 lần) → Qwen nếu chọn (3 lần).
  - Ước tính khoảng 1 giờ mỗi lần chạy trên A6000: 3 giờ cho E4B, khoảng 6 giờ cho E4B + Seed.
  - Chỉ chạy khi GPU A6000 rảnh.
  - Không đụng đến tiến trình của người khác hay dịch vụ ở cổng 8080.
- **Kiểm tra nhanh trước khi export:** chạy offline trên test split. Tỷ lệ JSON hợp lệ phải ≥ base, đúng số case, input sau khi mở rộng qua validator.

## 5. Export và phục vụ

- Gộp adapter vào base ở bf16, rồi lượng tử một lần sang **Q8_0** bằng `export_gguf.py`, giống hệt bản base.
- Lệnh phục vụ giống eval-50 v4: `--jinja -c 16384 -ngl 99 --parallel 1 --cache-ram 0`, có watchdog, cổng 8091.

## 6. Đánh giá

1. **Chạy chính:** arm `local-gemma4-e4b-ft` trên eval-50 v4.
   - Dùng **cùng frozen code** `ch2-v2-eval50` để ghép cặp với bản base theo từng đề.
   - Judge từ xa qua laptop, tối đa 2 luồng.
   - Ước tính khoảng 2.5–3 giờ.
2. **Ổn định:** nếu bản ft đạt mục tiêu, chạy thêm 2 replicate (tổng 3) cho cả ft và base. Lúc đó CI phản ánh cả biến thiên của mô hình.
3. **Báo cáo:**
   - chênh lệch ghép cặp `ft − base` (thắng / hòa / thua theo đề);
   - các bảng chung, theo độ khó và theo checker như báo cáo eval-50 v4;
   - số token train mỗi epoch.
4. **Tiêu chí thành công:**
   - TNR của ft > base, CI của chênh lệch ghép cặp không chứa 0;
   - TPR không giảm;
   - qualified ≥ 19.

## 7. Rủi ro

| Rủi ro | Giảm thiểu |
|---|---|
| Chưng cất từ chính mô hình code (Gemma 31B) nên mô hình nhỏ học theo teacher, không vượt được teacher | Ghi rõ là giới hạn. Ref là mốc trên. |
| Prompt train lệch prompt phục vụ (lỗi của v1) | Collector đối chiếu với request đã gửi thật, có test `test_serving_prompt_equals_wire_messages` |
| Overfit vì ít đề | Chia theo nhóm đề, theo dõi `eval_loss`, mỗi cặp (đề, task) tối đa 8 mẫu |
| llama-server segfault | Watchdog, `--cache-ram 0`, run thất bại khi server chết (commit `e3705c2`) |
| Rò rỉ dữ liệu eval | Ba lớp cách ly ở mục 0, audit bắt buộc trước khi train |

## 8. Việc cần bạn quyết định

1. Chọn họ mô hình để finetune: E4B + Seed (đề xuất), hay thêm Qwen.
2. Cho phép tải thêm khoảng 100–150 đề từ open-r1/codeforces và CodeNet.
3. Cho phép chạy teacher khoảng 6–8 giờ và train khoảng 6 giờ trên A6000. Mỗi đợt đều dưới 12 giờ.
