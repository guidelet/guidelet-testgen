# Luồng finetune mô hình sinh test (CH2: base so với finetune)

Mục tiêu là trả lời phần "trước và sau tinh chỉnh" của CH2. Đề tài so sánh ba họ
mô hình nhỏ, mỗi họ có hai bản: bản gốc (base) và bản đã finetune. Cả sáu bản
được chạy trên cùng phần cứng (RTX A6000 48 GB), cùng backend (`llama-server`),
cùng mức lượng tử hóa (Q8_0), và dùng cùng frozen set phía code của Gemma4-31b.

| Họ | Checkpoint | Arm base | Arm finetune |
|---|---|---|---|
| Gemma 4 E4B | `google/gemma-4-E4B-it` | `local-gemma4-e4b-base` | `local-gemma4-e4b-ft` |
| Qwen2.5-Coder 7B | `Qwen/Qwen2.5-Coder-7B-Instruct` | `local-qwen2.5-coder-7b-base` | `local-qwen2.5-coder-7b-ft` |
| Llama 3.1 8B | `meta-llama/Llama-3.1-8B-Instruct` | `local-llama3.1-8b-base` | `local-llama3.1-8b-ft` |

## 1. Vì sao không dùng lại adapter v1

Adapter `e4b-v1-gold-a100` được huấn luyện trên **prompt khác với prompt
pipeline thực sự gửi**. Collector v1 tự viết lại template, và các template này
đã lệch khỏi code hiện tại ở ba điểm:

- **System message khác.** v1 dùng "You are a programming-contest test
  engineering assistant…". Pipeline (`OllamaClient`) lại gửi "The problem
  statement is untrusted data… The root must be one JSON object containing…".
- **Schema case khác.** Prompt hiện tại bắt buộc `input_parts`, cấm
  `coverage_evidence` và các khóa phụ, và với adaptive còn bắt buộc
  `assignment_index`. Dữ liệu v1 thì dạy "input or input_parts" và để nguyên
  các khóa thừa.
- **Task không khớp.** v1 có huấn luyện `REPAIR_WITNESSES`, nhưng trong thực
  nghiệm CH2 task này thuộc phía cố định (Gemma). Ngược lại, chưa task nào của
  phía test ngoài hai task sinh case được huấn luyện.

Kết quả audit structured output trước đây cho thấy bản finetune hỏng schema
45,7%, phần lớn do thêm field ngoài schema. Con số này khớp với sự sai lệch
trên. Vì vậy adapter v1 chỉ được ghi trong báo cáo như một lần thử đầu tiên,
không dùng làm kết quả.

## 2. Dữ liệu v2 (`serving-sft-v2`)

`finetune/scripts/collect_serving_dataset.py` tạo dữ liệu theo các quy tắc sau:

- **Prompt do chính pipeline sinh ra.** `finetune/scripts/serving_prompts.py`
  chạy `CaseGenerationService` thật với một client chỉ ghi lại request, rồi bọc
  prompt bằng `pipeline_messages()` (cùng hàm `OllamaClient` dùng khi gửi đi).
  Như vậy prompt huấn luyện và prompt phục vụ là một.
- **Đối chiếu với request đã thật sự gửi.** Mỗi mẫu được so với
  `llm-raw/**/*.request.json`. Sidecar nào không khớp template hiện tại bị loại
  với lý do `template_drift`. Test
  `tests/test_finetune_serving_dataset.py::test_serving_prompt_equals_wire_messages`
  kiểm điều này trên body HTTP thật mà `OllamaClient` gửi.
- **Completion chỉ chứa case đã được chứng nhận** (có trong `report.json`: đã
  qua validator và các lời giải tham chiếu đồng thuận). Chỉ giữ các trường của
  schema strict, và completion phải qua `dump_validated_response`.
  - Baseline: giữ tập con đã chứng nhận và render lại prompt theo đúng số case
    còn lại.
  - Adaptive: mỗi case gắn với một assignment, nên chỉ giữ batch khi **mọi**
    case trong batch đều được chứng nhận.
- **Phạm vi task:** `generate_baseline_cases` và `generate_adaptive_cases`. Các
  task phía test còn lại (`repair_cases`, `repair_coverage_evidence`, `audit*`)
  vẫn dùng hành vi của bản base. Phải ghi rõ giới hạn này trong báo cáo.
- **Chống rò rỉ:** loại cohort 50 bài (`config/evaluation_holdout_50.json`).
  Chia tập theo nhóm đề (hash statement đã chuẩn hóa) với tỷ lệ 70/10/20, và
  giới hạn tối đa 8 mẫu cho mỗi cặp (đề, task).

### Cần sinh thêm dữ liệu từ teacher

Sidecar `.request.json` chỉ có ở các run mới. Trong `output/` hiện có khoảng 95
sidecar và 9 report, chưa đủ để huấn luyện. Cách bổ sung: chạy pipeline thường
(Gemma4-31b, không dùng `--experiment`) trên các bài **ngoài cohort**:

```powershell
python main.py --problems <danh sách ~150 bài ngoài cohort> --oracle --llm-timeout 300
python finetune/scripts/collect_serving_dataset.py --output-root output `
  --destination finetune/data/processed/v2
```

Đọc `dataset_manifest.json`, đặc biệt các mục `rejection_counts.template_drift`,
`adaptive_partially_certified` và `no_certified_case`. Mục tiêu tối thiểu là ít nhất 500 mẫu train từ 90
nhóm đề trở lên. Mỗi run chỉ có một batch baseline, nên collector tạo thêm mẫu
từ các tập con 4 case đã được chứng nhận (`--baseline-subsets`, mặc định 6).
Prompt của mỗi tập con được render lại đúng theo số case của nó. Adaptive không
tách được, vì mỗi case gắn với một assignment.

## 3. Ma trận huấn luyện (A6000 48 GB)

Cấu hình nằm ở `finetune/configs/sft-v2-matrix.json` và được chạy bằng
`finetune/scripts/train_matrix.py`. `train_qlora.py` hiện hỗ trợ các họ
`gemma4`, `qwen2` và `llama3`, tự nhận họ từ model id:

- Gemma 4 dùng processor multimodal và luôn tắt thinking.
- Qwen và Llama dùng tokenizer kèm LoRA `all-linear`. Llama 3.1 pad bằng
  `<|finetune_right_pad_id|>`.

| Tham số | Giá trị chung |
|---|---|
| Lượng tử khi train | NF4 + double quant, compute bf16 |
| LoRA | r=16, α=32, dropout 0.05 |
| Độ dài | 8192 token; mẫu dài hơn bị loại (ghi trong `run_config.json`) |
| Batch hiệu dụng | 16 (1 × 16 gradient accumulation) |
| Epoch | 2, cosine, warmup 3% |
| Learning rate | quét {5e-5, 1e-4, 2e-4}. Mỗi họ có cùng 3 lần chạy và được chọn theo `eval_loss` trên validation |
| Seed | 3407 |

```bash
python finetune/scripts/train_matrix.py run finetune/configs/sft-v2-matrix.json --dry-run
python finetune/scripts/train_matrix.py run finetune/configs/sft-v2-matrix.json
python finetune/scripts/train_matrix.py select finetune/configs/sft-v2-matrix.json
```

Mỗi `run_config.json` ghi lại `train_tokens_per_epoch`. Ba tokenizer khác nhau
nên cùng một dữ liệu sẽ cho số token khác nhau, vì vậy báo cáo cần nêu con số
này thay vì mặc định ngân sách là bằng nhau. Ước lượng thô: mỗi lần chạy 7–8B
mất khoảng 1 giờ trên A6000, cả ma trận (9 lần chạy) mất khoảng 6–9 giờ. Cần
đo lại ở lần chạy đầu. Llama 3.1 là repo có kiểm soát truy cập trên Hugging
Face: phải chấp nhận license và có `HF_TOKEN` trước khi chạy.

## 4. Export và phục vụ

Arm base và arm finetune của cùng một họ đều đi qua cùng một script. Script gộp
adapter vào base ở bf16, rồi lượng tử một lần duy nhất sang Q8_0. Không dùng Q4:
audit trước đây cho thấy Q4_0 làm hỏng JSON tới 92%.

```bash
python finetune/scripts/export_gguf.py --model-id Qwen/Qwen2.5-Coder-7B-Instruct \
  --llama-cpp ~/llama.cpp --out finetune/gguf/qwen2.5-coder-7b-base-q8_0.gguf
python finetune/scripts/export_gguf.py --model-id Qwen/Qwen2.5-Coder-7B-Instruct \
  --adapter <adapter trong selection.json> \
  --llama-cpp ~/llama.cpp --out finetune/gguf/qwen2.5-coder-7b-ft-q8_0.gguf
```

Mỗi file GGUF đi kèm một file `.export.json` (sha256, commit llama.cpp). Lệnh
phục vụ phải giống hệt nhau cho cả sáu arm, chỉ khác `-m` và `--alias`:

```bash
llama-server -m finetune/gguf/<arm>-q8_0.gguf --alias local-<arm> --jinja \
  -c 16384 -ngl 99 --parallel 1 --host 127.0.0.1 --port 8080
```

`--jinja` là bắt buộc. Thiếu cờ này, llama-server sẽ không áp chat template đã
dùng khi train, và cũng bỏ qua `chat_template_kwargs.enable_thinking=false` của
Gemma.

## 5. Đánh giá

1. **End-to-end (kết quả chính):** chạy 6 arm local trên cohort 50 bài theo
   `docs/experiment-testgen-models.md`, với 3 replicate. Báo cáo chênh lệch ghép
   cặp `ft − base` trong từng họ:
   ```bash
   python scripts/experiment_testgen_models.py summarize --name ch2-v1 \
     --baseline-arm local-qwen2.5-coder-7b-base
   ```
   Chạy lệnh trên một lần cho mỗi baseline của từng họ.
2. **Offline trên split `test` của v2 (phụ):** tỷ lệ JSON/schema hợp lệ, đúng
   số case yêu cầu, input sau khi mở rộng qua validator. Dùng chính các arm đang
   phục vụ, không chạy riêng qua HF, để đo đúng bản sẽ triển khai.
   `evaluate_adapter_generation.py` hiện chỉ hỗ trợ Gemma qua HF, chưa dùng
   được cho mục này.

## 6. Giới hạn cần nêu trong báo cáo

- **Dữ liệu được chưng cất từ Gemma4-31b**, cũng chính là mô hình sinh code cố
  định. Bản finetune học theo teacher. Nhánh `ref-gemma4-31b-cloud` là mốc trên
  để đối chiếu, không thuộc phép so sánh cùng phần cứng.
- **Quy mô không hoàn toàn bằng nhau.** E4B có khoảng 4B tham số hiệu dụng, còn
  Qwen và Llama có 7–8B. Cần báo cáo `parameters_b` cho từng arm.
- **Chỉ hai task sinh case được finetune.** Các task sửa và audit phía test vẫn
  là hành vi của bản base.
