# Giao việc cho ChatGPT/Codex: luồng finetune (dữ liệu v2 → train thử trên A6000)

Đọc trước `docs/finetune-track.md` (thiết kế) và `docs/cleanup-plan-chatgpt.md`
(quy tắc chung). Khi hai file mâu thuẫn, **quy tắc chung của cleanup plan có
hiệu lực**, đặc biệt là vùng cấm và việc không xóa dữ liệu. Toàn bộ nhật ký ghi
vào `docs/FINETUNE_LOG.md`, cùng format với `CLEANUP_LOG.md`.

Vùng cấm bổ sung cho việc này (reviewer viết, ChatGPT không sửa logic):
- `finetune/scripts/serving_prompts.py`
- `finetune/scripts/collect_serving_dataset.py`
- `finetune/scripts/train_matrix.py`
- `finetune/scripts/export_gguf.py`
- `finetune/configs/sft-v2-matrix.json` (chỉ được sửa khối `paths`)
- phần nhận diện họ model trong `finetune/scripts/train_qlora.py`
- `pipeline_messages()` trong `testgen/infrastructure/llm/ollama.py`
- `config/experiment/local-*.json` (chỉ được điền trường `hardware`)

Nếu cần sửa để chạy được, **dừng lại, ghi lỗi kèm traceback vào log**. Reviewer
sẽ sửa.

---

## F0 — Commit phần finetune đang nằm trong working tree (laptop)

Trên branch `cleanup/plan-v1`, commit đúng các file dưới đây thành **một**
commit có message `feat(finetune): serving-identical v2 dataset, multi-family QLoRA, export, arms`:

```
testgen/infrastructure/llm/ollama.py
finetune/scripts/serving_prompts.py
finetune/scripts/collect_serving_dataset.py
finetune/scripts/export_gguf.py
finetune/scripts/train_matrix.py
finetune/scripts/train_qlora.py
finetune/configs/sft-v2-matrix.json
tests/test_finetune_serving_dataset.py
tests/test_train_qlora_families.py
docs/finetune-track.md
docs/handoff-chatgpt-finetune.md
config/experiment/local-*.json          (6 file)
```

Cũng commit hai file reviewer đã sửa ở bước V, với message riêng
`review(step V): exclude problems degraded before test generation`:
- `scripts/experiment_testgen_models.py`
- `tests/test_experiment_summary.py`

Arm cũ `config/experiment/local-qwen2.5-coder-7b.json` đã được chuyển vào
`_to_delete/`. Hãy `git rm --cached` file đó để git ghi nhận việc xóa, và thêm
`_to_delete/` vào `.gitignore`. Không xóa file trên đĩa.

Sau đó chạy:
```
python -m pytest -q -p no:cacheprovider --basetemp .test-tmp/pytest-F0
```
Kết quả không được kém baseline 352 passed / 8 skipped. Bộ test mới phải pass:
`test_finetune_serving_dataset.py` (5 test) và `test_train_qlora_families.py`
(5 test). Ghi số liệu vào log.

## F1 — Sinh dữ liệu teacher (máy có Docker Linux + Ollama `gemma4:31b-cloud`)

Ưu tiên chạy trên KHOI, trong thư mục cô lập `~/ftg-verify`, theo đúng ràng
buộc V.0. Chỉ dùng A6000 nếu nó có Docker Linux engine và Ollama.

1. Đưa commit F0 sang máy đó, theo cách đã làm ở V.2.
2. Lập danh sách bài: tất cả `data/problems/<id>/statement.md` **trừ** các ID
   trong `config/evaluation_holdout_50.json`. Lưu danh sách vào
   `tmp/finetune-teacher-problems.txt`. Ghi số bài vào log. Nếu có hơn 150 bài,
   chỉ lấy 150 bài đầu sau khi sort theo `sha256(id)` để lựa chọn tất định.
3. Chạy pipeline **thường** (Gemma cho mọi task, **không** dùng
   `--experiment`, không dùng `--oracle` vì không cần cho dữ liệu train).
   Chạy theo batch, có thể resume:
   ```
   python main.py --problems <id...> --output output/teacher-v2 --llm-timeout 300
   ```
   Chạy trước 10 bài để đo thời gian trung bình mỗi bài, ghi vào log, rồi mới
   chạy phần còn lại. Nếu ước tính tổng thời gian vượt 12 giờ, **dừng lại hỏi
   người dùng** trước khi chạy tiếp.
4. Tạo dataset:
   ```
   python finetune/scripts/collect_serving_dataset.py \
     --output-root output/teacher-v2 --destination finetune/data/processed/v2
   ```
   Dán toàn bộ `dataset_manifest.json` vào log.
   - **Ngưỡng tối thiểu (sửa ngày 2026-11-05):** ít nhất 500 mẫu train và ít
     nhất 90 nhóm đề. Chỉ có 105 bài ngoài cohort, và mỗi run chỉ có một batch
     baseline, nên collector mặc định sinh thêm `--baseline-subsets 6` mẫu tập
     con (mỗi tập 4 case), với giới hạn 8 mẫu cho mỗi cặp (đề, task). Dán vào
     log các trường `baseline_subset_samples` và `task_counts`. Mẫu tập con
     tương quan với nhau (dùng lại cùng case), nên phải báo cáo đồng thời số
     nhóm đề và số mẫu.
   - Nếu `template_drift` > 0: dừng và báo lỗi. Run mới không được drift.
   - Nếu chưa đạt ngưỡng: ghi phân bố `rejection_counts` và đề xuất số bài cần
     chạy thêm. Không nới quy tắc của collector.
5. Không commit `output/` hay `finetune/data/`. Chuyển thư mục
   `finetune/data/processed/v2` sang A6000 bằng `scp`, hoặc nén lại.

## F2 — Kiểm tra môi trường A6000 (`ssh a6000`)

Ghi vào log:
- `nvidia-smi`
- driver/CUDA, OS, Python, dung lượng đĩa trống
- danh sách tiến trình GPU đang chạy (không được dừng tiến trình nào của
  người khác)

Làm trong thư mục riêng `~/ftg-finetune`, dùng venv riêng. Cài
`requirements-finetune-*.txt` nếu có bản phù hợp; nếu không, cài
`torch transformers peft trl bitsandbytes datasets accelerate` với version
tương thích CUDA của máy. Ghi lại **bản chính xác** bằng `pip freeze`.

Hugging Face:
- Cần `HF_TOKEN` đã chấp nhận license của `google/gemma-4-E4B-it` và
  `meta-llama/Llama-3.1-8B-Instruct`.
- **Không** in token ra log. Nếu chưa có token, hỏi người dùng.

## F3 — Train thử (smoke), chưa chạy cả ma trận

1. Dry-run cả ba họ, để kiểm tra render chat template, mask và độ dài:
   ```
   python finetune/scripts/train_matrix.py run finetune/configs/sft-v2-matrix.json --dry-run
   for model in google/gemma-4-E4B-it Qwen/Qwen2.5-Coder-7B-Instruct meta-llama/Llama-3.1-8B-Instruct; do
     python finetune/scripts/train_qlora.py --model-id $model \
       --train-file finetune/data/processed/v2/train.jsonl \
       --validation-file finetune/data/processed/v2/validation.jsonl \
       --output-dir finetune/artifacts/smoke/$(basename $model)-dry \
       --max-length 8192 --overlong-policy drop --dry-run
   done
   ```
   Từ mỗi `run_config.json`, ghi vào log các trường: `model_family`,
   `pad_token`, `train_length_profile` (p50/p95/max, `dropped_overlong`) và
   `train_tokens_per_epoch`.
   - Nếu xuất hiện lỗi *"rendered generation prompt is not a prefix"*: **dừng
     và báo cáo**. Đây là lỗi chat template, không được tìm cách vòng qua.
2. Train ngắn cho mỗi họ, dùng các tham số của khối `shared` trong ma trận,
   learning rate 1e-4, `--max-train-samples 64 --max-eval-samples 16 --epochs 1`.
   Output đặt trong `finetune/artifacts/smoke/<họ>`. Mỗi họ cần ghi:
   - thời gian chạy;
   - đỉnh VRAM (`nvidia-smi --query-gpu=memory.used` lấy mẫu mỗi 30 giây);
   - `eval_loss`;
   - `train_tokens_per_epoch`.
3. Dựa trên số liệu ở bước 2, ước lượng thời gian cho cả ma trận (9 lần chạy).
   Ghi ước lượng vào log, rồi **dừng lại chờ người dùng đồng ý** trước khi
   chạy `train_matrix.py run` đầy đủ.

## Bàn giao

Gửi lại cho người dùng:
- `docs/FINETUNE_LOG.md`
- hash của commit F0
- `dataset_manifest.json`
- ba file `run_config.json` của dry-run
- bảng smoke gồm thời gian, VRAM, eval_loss và token theo từng họ

Ghi rõ những việc bị dừng hoặc bỏ qua, kèm lý do.
