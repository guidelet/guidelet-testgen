# Kế hoạch fine-tune Gemma 4 E4B IT bằng QLoRA cho Final Testcase Generator

Ngày lập kế hoạch: 2026-10-19

## 1. Kết luận điều hành

Mục tiêu của vòng đầu không phải thay toàn bộ `gemma4:31b-cloud`, mà là tạo một
adapter Gemma 4 E4B IT chuyên cho các nhiệm vụ có nhãn kiểm chứng tự động và có
tần suất gọi cao:

1. dựng test model có cấu trúc;
2. sinh testcase baseline và adaptive;
3. sửa testcase sai định dạng;
4. tìm/sửa witness cho mutant;
5. audit giả thuyết lỗi ở dạng JSON.

Vòng đầu **không** dùng adapter để sinh reference AC, validator hoặc source
mutant trong benchmark chính. Ba nhiệm vụ này có bán kính lỗi lớn hơn và E4B
có thể yếu hơn model 31B về coding. Sau khi adapter v1 đạt gate chất lượng, có
thể huấn luyện adapter `code-mutant` riêng ở vòng hai.

Định nghĩa thành công:

- giảm ít nhất 50% latency LLM trên cùng phần cứng phục vụ;
- JSON/schema-valid rate >= 98%;
- validator acceptance rate không thấp hơn E4B base;
- holdout TNR không giảm quá 3 điểm phần trăm so với `gemma4:31b-cloud`;
- oracle TPR không giảm quá 2 điểm phần trăm;
- không tăng pipeline abort rate;
- kết quả được đo trên problem holdout chưa xuất hiện trong train.

Nếu không đạt các gate trên, adapter vẫn có thể được dùng riêng cho test-model
hoặc repair, nhưng không thay model chính trong toàn pipeline.

## 2. Hiện trạng dữ liệu

Kiểm kê nhanh workspace ngày 2026-10-19:

| Artifact | Số lượng đọc được |
|---|---:|
| `report.json` có `problem_id` | 293 |
| Problem duy nhất trong các report | 74 |
| Testcase đã xuất hiện trong report | 6.068 |
| Testcase bị quarantine | 380 |
| Development-mutant slots | 794 |
| Holdout-mutant slots | 75 |
| Report có oracle | 288 |
| `test-model.json` | 296 |
| `test-suite.lock.json` | 233 |
| Raw LLM response | khoảng 2.800 |
| Refinement artifacts | khoảng 1.436 |

Đây là lượng dữ liệu đủ để chạy pilot, nhưng chưa phải 6.068 training example
độc lập. Contract hiện tại sinh một batch testcase trong một response; vì vậy
đơn vị SFT chính phải là request/response, không phải tùy tiện tách từng case và
làm thay đổi contract inference.

Các run lặp lại cùng problem nhiều lần. Một số problem có 7-11 report. Vì thế
random split theo row hoặc theo run sẽ gây leakage nghiêm trọng.

## 3. Phạm vi adapter v1

### 3.1 Task được đưa vào v1

| Task | Tỷ trọng mục tiêu | Nguồn nhãn | Gate riêng |
|---|---:|---|---|
| `BUILD_TEST_MODEL` | 15% | `test-model.json`, schema/checker audit | schema valid, constraint precision |
| `GENERATE_CASES` baseline/adaptive | 40% | case-plan + certified cases + execution | valid, novel, kill, coverage |
| `REPAIR_CASE(S)` | 15% | quarantine -> repaired certified input | repair success |
| `GENERATE/REPAIR_WITNESSES` | 20% | mutant certification, two trials | certified witness rate |
| `AUDIT(_BATCH)` | 10% | candidate context + later execution outcome | classification accuracy |

Tỷ trọng được áp dụng bằng sampler theo task, không nhân bản file vật lý. Có thể
điều chỉnh sau khi đo token distribution; tỷ trọng ở đây là tỷ trọng batch train,
không phải tỷ trọng row thô.

### 3.2 Task tạm loại khỏi v1

- `GENERATE_SOLUTIONS` và `REPLACE_REFERENCE`: cần năng lực coding mạnh và có
  nguy cơ làm giảm TPR.
- `GENERATE_VALIDATOR`: validator sai có thể làm sai toàn bộ chứng nhận.
- `GENERATE_MUTANTS`: giữ cho adapter v2 riêng; trước mắt witness/case generation
  đã có reward execution sạch hơn.
- expected output: không huấn luyện model tự tính output; expected output vẫn do
  reference consensus xác nhận.

## 4. Kiến trúc dữ liệu

### 4.1 Định dạng canonical

Lưu dataset ở JSONL theo prompt-completion để kiểm soát loss mask rõ ràng:

```json
{
  "id": "sha256:...",
  "problem_id": "p02586",
  "problem_group": "sha256-normalized-statement",
  "task_type": "GENERATE_CASES_ADAPTIVE",
  "split": "train",
  "prompt_version": "testgen-v1",
  "source_run": "output/...",
  "prompt": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."}
  ],
  "completion": [
    {"role": "assistant", "content": "{...JSON only...}"}
  ],
  "quality": {
    "tier": "gold",
    "schema_valid": true,
    "validator_valid": true,
    "novel": true,
    "killed_solution_ids": ["wrong-initial-02"],
    "coverage_gain": 1,
    "stable_trials": 2
  },
  "provenance": {
    "teacher_model": "gemma4:31b-cloud",
    "prompt_sha256": "...",
    "completion_sha256": "...",
    "git_commit": "..."
  }
}
```

Không thêm token đặc biệt mới cho task. Dùng text tag như
`<TASK>GENERATE_CASES_ADAPTIVE</TASK>` bằng vocabulary hiện có. Gemma 4 E4B có
vocabulary và per-layer embeddings lớn; tránh resize embedding và tránh phải lưu
`embed_tokens`/`lm_head` trong adapter.

### 4.2 Gold, silver và reject

**Gold** phải thỏa contract và có nhãn máy kiểm chứng:

- JSON parse được và qua Pydantic/schema;
- testcase qua validator;
- input không trùng trong run;
- expected output được reference consensus xác nhận;
- nếu target mutant/witness: khác biệt ổn định qua hai trial;
- provenance không dùng external oracle trong prompt;
- artifact không bị sửa tay mà không có audit marker.

**Silver** được giữ riêng, mặc định không đưa vào pilot đầu:

- testcase hợp lệ nhưng không tạo coverage/kill mới;
- test model đúng schema nhưng có obligation mơ hồ;
- witness hợp lệ nhưng không phân biệt được mutant;
- output do fallback provider sinh nhưng vẫn qua certification.

**Reject** chỉ dùng cho báo cáo lỗi hoặc preference training về sau:

- invalid JSON/schema;
- validator reject;
- duplicate;
- equivalent/unstable mutant;
- hallucinated constraint;
- input vượt giới hạn hoặc vi phạm guarantee;
- case có dự đoán expected sai nhưng chưa được consensus xác nhận.

Không bao giờ đưa reject vào completion SFT như một câu trả lời đúng.

### 4.3 Preference pair cho phase sau

Cặp preference chỉ hợp lệ khi có cùng prompt hoặc cùng context chuẩn hóa:

```json
{
  "prompt": "...",
  "chosen": "case hợp lệ, mới, bắt được survivor",
  "rejected": "case hợp lệ nhưng không bắt survivor hoặc bị validator từ chối",
  "reason": "execution-certified"
}
```

Không chạy DPO/ORPO trong pilot. Chỉ triển khai khi SFT v1 đã vượt E4B base và có
ít nhất khoảng 1.000 cặp preference sạch.

## 5. Chuẩn hóa input lớn

Không train trên testcase literal hàng chục/hàng trăm nghìn token. Một số artifact
hiện tại đã expand `K=200000` thành một chuỗi cực lớn. Quy tắc:

- completion train ưu tiên `input_parts` theo contract trong
  `testgen/input_recipe.py`;
- recipe phải deterministic, bounded và được expand rồi chạy validator trước khi
  row được gắn nhãn gold;
- loại row nếu completion sau canonicalization vẫn vượt hard cap;
- không dùng truncation để cắt giữa JSON hoặc giữa source code;
- lưu cả `recipe_sha256` và `expanded_input_sha256`, không cần lưu expanded input
  trong training row;
- case nhỏ vẫn dùng trường `input` literal.

Tokenizer profiling phải được chạy trước khi chọn `max_length`. Báo cáo ít nhất
p50, p90, p95, p99 và max theo từng task cho prompt, completion và tổng sequence.

## 6. Thu thập prompt đúng phiên bản

Raw hiện tại chủ yếu lưu response, trong khi prompt được dựng động từ source code
và context từng vòng. Reconstruct prompt bằng code hiện tại có thể sai với prompt
của run cũ.

Thứ tự ưu tiên:

1. Bổ sung request envelope cho mọi LLM call mới: task type, full prompt, parsed
   response, model, sampling config, prompt version, git commit và hash.
2. Chạy một teacher collection mới trên train problems bằng prompt version đã
   khóa.
3. Với run cũ, chỉ dùng row có thể reconstruct hoàn toàn từ artifact và qua
   round-trip test; gắn `provenance=reconstructed`.
4. Không trộn row không rõ prompt version vào gold.

Teacher collection không cần oracle trong prompt. Oracle chỉ dùng sau suite lock
để chấm, giữ đúng ranh giới thí nghiệm hiện tại.

## 7. Split và chống leakage

### 7.1 Đơn vị split

Split theo `problem_group`, không theo row/run. `problem_group` được tạo từ:

1. normalize statement (bỏ metadata không mang nghĩa, chuẩn hóa whitespace);
2. hash normalized statement;
3. nếu có mapping bài trùng/biến thể, ép chung group thủ công.

Mọi replicate, raw response, mutant, testcase và oracle source của một group chỉ
được nằm trong một split.

### 7.2 Tỷ lệ đề xuất cho 74 problem hiện tại

- train: 52 problem (~70%);
- validation: 7 problem (~10%);
- test khóa kín: 15 problem (~20%).

Stratify theo độ khó và họ bài: arithmetic, string, greedy, graph, DP, data
structure, geometry/float, multi-test/EOF, constructive/checker đặc biệt. Nếu
không đủ nhãn taxonomy, sinh taxonomy rồi kiểm tra thủ công trước khi split.

Tập test phải chứa bài dễ, vừa và khó; không chỉ giữ bài khó vì metric khi đó
không đại diện workload.

### 7.3 Hai lớp holdout

- **Validation problems**: dùng chọn checkpoint/hyperparameter.
- **Final test problems**: chỉ mở sau khi khóa recipe train và checkpoint.

Nếu cần con số luận văn nghiêm ngặt, thêm 10-20 problem hoàn toàn mới sau ngày
khóa dataset làm external holdout.

## 8. Kiểm tra dữ liệu trước train

Pipeline build dataset phải fail nếu vi phạm một trong các invariant:

- trùng `problem_group` giữa split;
- duplicate prompt+completion cross-split;
- invalid JSON completion;
- response không khớp Pydantic contract của task;
- row gold nhưng thiếu evidence certification;
- row adaptive chứa oracle evidence;
- path/source provenance không tồn tại;
- completion vượt token cap;
- assistant mask bằng 0 token hoặc ăn vào prompt;
- recipe expand không deterministic;
- secret, local hostname, username hoặc absolute host path lọt vào prompt.

Sinh `dataset_manifest.json` chứa số row/token theo task, tier, provider, language,
problem, split và lý do loại. Manifest phải có hash của toàn bộ shard.

## 9. Baseline trước fine-tune

Trước khi train, chạy `google/gemma-4-E4B-it` nguyên bản trên validation/test đã
khóa với cùng prompt contract. Lưu:

- raw response;
- parsed response;
- schema/validator verdict;
- execution results;
- latency, input/output token count và peak VRAM;
- seed, temperature, top-p, max-new-tokens;
- model revision/digest.

Baseline cần ít nhất hai chế độ decode:

1. deterministic: `do_sample=false` hoặc temperature gần 0;
2. production-like: sampling đúng với pipeline dự kiến.

Không so E4B tuned với 31B bằng sampling khác nhau hoặc token budget khác nhau.

## 10. Cấu hình QLoRA pilot

Model: `google/gemma-4-E4B-it`, pin revision cụ thể sau khi chấp nhận model access.

Quantization:

```python
BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_use_double_quant=True,
    bnb_4bit_compute_dtype=torch.bfloat16,  # fp16 nếu GPU không hỗ trợ BF16
    bnb_4bit_quant_storage=torch.bfloat16,
)
```

LoRA pilot:

```python
LoraConfig(
    r=16,
    lora_alpha=32,
    lora_dropout=0.05,
    bias="none",
    task_type="CAUSAL_LM",
    # Ban đầu không set target_modules: dùng PEFT defaults cho Gemma 4 LM.
    # Không modules_to_save vì không thêm special token mới.
)
```

Training profile mặc định:

| Tham số | Pilot |
|---|---:|
| Epoch | 2, đánh giá thêm checkpoint epoch 1 |
| Learning rate | `1e-4` |
| Scheduler | cosine, warmup ratio `0.03` |
| Weight decay | `0.01` |
| Micro batch | 1 |
| Effective batch | 16 bằng gradient accumulation |
| Gradient checkpointing | bật |
| Gradient clipping | `1.0` |
| Optimizer | `paged_adamw_8bit` hoặc `adamw_torch_fused` nếu đủ VRAM |
| Precision | BF16 ưu tiên, FP16 fallback |
| Seed | 3 seed cho run cuối; 1 seed cho smoke/pilot |
| Save/eval | theo fixed step, ít nhất 3 checkpoint/epoch |
| Loss | chỉ assistant/completion tokens |

Không chốt `max_length=4096` một cách cảm tính. Chọn sau tokenizer profiling:

- bắt đầu 2.048 cho smoke test;
- mục tiêu 4.096 nếu p95 không bị cắt và VRAM cho phép;
- 8.192 chỉ khi ablation chứng minh có lợi;
- sequence vượt cap phải được compact bằng context policy, không cắt JSON âm thầm.

Packing chỉ bật sau khi unit test chứng minh boundary và loss mask đúng. Với row
dài hoặc JSON phức tạp, pilot đầu có thể tắt packing để giảm biến số. Nếu bật,
dùng BFD và không cho split một sample qua hai block.

### 10.1 Profile phần cứng dự kiến

Đây là điểm khởi đầu cần xác nhận bằng smoke test, không phải cam kết VRAM:

| GPU | Profile |
|---|---|
| 16 GB | seq 1.024-2.048, batch 1, checkpointing, có thể cần CPU offload; chỉ smoke/pilot |
| 24 GB | seq 2.048-4.096, batch 1, grad accumulation; profile khuyến nghị tối thiểu |
| 32-48 GB | seq 4.096-8.192, ít offload hơn, phù hợp run chính |

E4B có khoảng 4,5B effective nhưng 8B tổng khi tính embeddings. Vì vậy không ước
lượng VRAM chỉ từ chữ “E4B”. Luôn log `max_memory_allocated` và dừng nếu có OOM
thay vì tự động giảm sequence mà không ghi nhận.

## 11. Chat template và loss masking

- Dùng `AutoProcessor` và chat template chính thức của chính
  `google/gemma-4-E4B-it`.
- Inference và train phải dùng cùng `enable_thinking` policy.
- V1 dùng `enable_thinking=False`; không học hoặc công bố hidden chain-of-thought.
- Chỉ loss trên completion. Với Gemma 4, thêm unit test tìm đúng model turn marker
  hoặc dùng prompt-completion mask được kiểm chứng.
- Test bằng cách decode token màu/mask trên ít nhất 20 row thuộc mọi task.
- Không train vào padding, system prompt hay statement.

## 12. Ma trận thí nghiệm

### 12.1 Run bắt buộc

| ID | Model | Dữ liệu | Mục đích |
|---|---|---|---|
| B0 | `gemma4:31b-cloud` | none | teacher/production reference |
| B1 | E4B IT base | none | baseline nhỏ |
| F1 | E4B IT QLoRA | gold v1 | mô hình chính |
| F2 | E4B IT QLoRA | gold, bỏ witness/audit | ablation task mix |
| F3 | E4B IT QLoRA | gold + silver có trọng số | kiểm tra silver data |

F3 chỉ chạy nếu F1 vượt B1. Preference tuning là thí nghiệm riêng P1, không trộn
vào kết luận SFT.

### 12.2 Ablation hyperparameter nhỏ

Không grid search lớn. Trên validation problems chỉ thử:

- rank 16 so với 32;
- learning rate `1e-4` so với `2e-4`;
- max length 2.048 so với 4.096 nếu profiling cho phép.

Chọn theo execution utility, không chọn theo eval loss đơn thuần.

## 13. Evaluation

### 13.1 Offline contract metrics

- parse success;
- Pydantic/schema-valid rate;
- đúng số lượng item yêu cầu;
- field completeness;
- duplicate rate;
- constraint hallucination rate trên test model;
- token length và truncation rate.

### 13.2 Execution metrics

- validator acceptance rate;
- certified-case rate;
- certified-witness rate;
- mutant kill rate và số mutant bị kill/case;
- critical/normal coverage;
- repair success rate;
- TPR/TNR trên development và LLM holdout;
- TPR/TNR trên external oracle sau suite lock;
- CE/INFRA/TLE phải báo riêng, không gộp thành lỗi logic.

### 13.3 System metrics

- latency p50/p95 theo task;
- tokens/s và time-to-first-token nếu backend hỗ trợ;
- peak VRAM/RAM;
- số request retry/timeout;
- pipeline wall-clock;
- số token sinh cho mỗi certified testcase;
- pipeline abort rate.

### 13.4 So sánh thống kê

- paired comparison trên cùng problem và cùng seed;
- bootstrap 95% CI theo problem, không bootstrap từng testcase như độc lập;
- báo macro và micro metric;
- ít nhất 3 replicate cho tập final nếu chi phí cho phép;
- lưu per-problem delta để thấy E4B thất bại ở nhóm DP/graph/stress nào.

## 14. Gate triển khai

### Gate A: dataset

- không leakage;
- 100% gold row có evidence;
- 100% row qua schema;
- truncation rate = 0 trên gold sau compact;
- ít nhất 30 train problems và 10 final-test problems có task coverage phù hợp.

### Gate B: smoke train

- train 50-100 steps không NaN/OOM;
- chỉ LoRA params có gradient;
- loss mask đúng;
- checkpoint load lại cho output giống trước khi unload;
- một batch inference parse được.

### Gate C: offline validation

- schema-valid >= 98%;
- không kém E4B base ở bất kỳ hard safety invariant;
- execution utility cao hơn B1 có CI/paired evidence hợp lý.

### Gate D: pipeline shadow

- chạy tuned E4B song song nhưng không điều khiển kết quả production;
- judge cả output base/teacher/tuned;
- không đưa output của nhánh kia vào prompt;
- đủ ít nhất 15 problem khóa kín.

### Gate E: production candidate

- đạt tiêu chí thành công ở mục 1;
- adapter/model artifact có hash và model card;
- rollback về `gemma4:31b-cloud` bằng config, không sửa code;
- chưa dùng tuned E4B cho AC/validator nếu chưa có benchmark riêng.

## 15. Tích hợp serving

Thứ tự triển khai:

1. đánh giá adapter trực tiếp bằng Transformers/PEFT để tránh lỗi convert;
2. reload base ở BF16/FP16, merge adapter trên máy đủ RAM;
3. lưu merged checkpoint với provenance;
4. convert sang GGUF bằng phiên bản `llama.cpp` đã pin;
5. quantize Q4_K_M và Q5_K_M để làm ablation chất lượng/latency;
6. phục vụ bằng `llama-server` hoặc import Ollama;
7. dùng provider interface hiện có, giữ judge/certification không đổi.

So sánh adapter BF16/4-bit PEFT với GGUF sau quantization trên một canary set. Nếu
metric giảm sau convert, lỗi thuộc deployment artifact chứ không kết luận adapter
train kém.

Artifact release tối thiểu:

- adapter weights;
- processor/tokenizer files và revision;
- train config;
- dataset manifest/hash, không nhất thiết phát hành raw private data;
- eval report;
- merged/GGUF digest;
- model card nêu rõ task được/không được hỗ trợ;
- lệnh rollback.

## 16. Rủi ro và biện pháp

| Rủi ro | Biện pháp |
|---|---|
| Leakage do replicate cùng problem | group split theo normalized statement |
| Học lỗi của teacher 31B | chỉ lấy output đã execution-certify |
| Overfit JSON nhưng giảm semantic quality | chọn checkpoint theo execution metric |
| Literal stress input làm nổ context | train recipe, expand sau inference |
| Dạy model tự tính expected sai | không train expected output generation |
| Catastrophic forgetting | LoRA nhỏ, mix task, early stop, giữ base benchmark |
| Adapter học prompt version cũ | prompt envelope + version + git commit |
| Oracle contamination | oracle không vào prompt; chỉ đánh giá sau lock |
| Quantized deployment làm giảm chất lượng | canary trước/sau merge/GGUF |
| 74 problem chưa đủ tổng quát | external holdout và thu thập thêm problem |
| E4B yếu cho coding khó | không giao AC/validator ở v1; fallback 31B |

## 17. Cấu trúc thư mục đề xuất

```text
finetune/
  README.md
  configs/
    data-v1.yaml
    qlora-e4b-r16.yaml
    eval-e4b.yaml
  data/
    manifests/
    splits/
    processed/
  scripts/
    capture_requests.py
    build_dataset.py
    validate_dataset.py
    profile_tokens.py
    train_qlora.py
    evaluate_contracts.py
    evaluate_pipeline.py
    export_adapter.py
    merge_and_convert.py
  tests/
    test_split_leakage.py
    test_contracts.py
    test_loss_mask.py
    test_recipe_roundtrip.py
    test_dataset_determinism.py
  artifacts/        # gitignored
```

Dataset và model artifact lớn không commit vào Git. Chỉ commit script, config,
manifest, hash và báo cáo.

## 18. Lộ trình thực thi

### Phase 0 - Khóa protocol, 0,5-1 ngày

- chốt task v1 và success gates;
- ghi GPU/driver/CUDA;
- pin model revision và package versions;
- khóa danh sách final-test problem trước khi xem kết quả tuned.

Deliverable: `protocol-v1.yaml`, `split-v1.json`.

### Phase 1 - Dataset builder, 2-3 ngày

- thêm request envelope logging;
- extractor cho artifact cũ;
- canonical JSON và recipe compact;
- evidence join từ report/certification/execution;
- leakage tests và manifest.

Deliverable: gold v1 dataset + quality report.

### Phase 2 - Baseline E4B, 1-2 ngày

- inference base trên validation/final test;
- contract + execution metrics;
- đo memory/latency;
- xác định max length thực tế.

Deliverable: B1 baseline report.

### Phase 3 - QLoRA smoke và pilot, 1-2 ngày

- 50-100 step smoke;
- một full run rank 16;
- kiểm tra checkpoint, loss mask và overfit.

Deliverable: F1 candidate checkpoints.

### Phase 4 - Chọn checkpoint và ablation, 2-3 ngày

- eval mọi checkpoint trên validation problems;
- chạy tối đa 2-3 ablation có chủ đích;
- khóa checkpoint trước final test.

Deliverable: selected checkpoint + decision log.

### Phase 5 - Final evaluation, 2-4 ngày tùy chi phí judge

- B0/B1/F1 paired runs;
- 3 replicate nếu khả thi;
- bootstrap CI và per-problem analysis;
- quyết định go/no-go.

Deliverable: final evaluation report dùng cho luận văn.

### Phase 6 - Serving và canary, 1-2 ngày

- merge/convert/quantize;
- shadow pipeline;
- rollback test.

Tổng thời gian kỹ thuật ước tính: 9-15 ngày làm việc, chưa tính thời gian chờ
teacher collection và full oracle runs.

## 19. Quyết định cần chốt trước khi bắt đầu code

1. GPU train cụ thể, VRAM và môi trường Linux/WSL/Kaggle/Cloud.
2. Có được tải `google/gemma-4-E4B-it` từ Hugging Face hay không.
3. Final test 15 problem nào sẽ bị khóa.
4. Có chấp nhận collection mới bằng 31B hay chỉ dùng artifact hiện có.
5. Backend serving đích: Transformers, `llama-server` hay Ollama.
6. Mục tiêu ưu tiên: chất lượng gần 31B, giảm latency, hay chạy offline.

## 20. Tài liệu kỹ thuật tham chiếu

- Google Gemma QLoRA guide:
  https://ai.google.dev/gemma/docs/core/huggingface_text_finetune_qlora
- Gemma 4 prompt formatting:
  https://ai.google.dev/gemma/docs/core/prompt-formatting-gemma4
- Gemma 4 E4B IT model card:
  https://huggingface.co/google/gemma-4-E4B-it
- Transformers Gemma 4 documentation:
  https://huggingface.co/docs/transformers/model_doc/gemma4
- TRL SFTTrainer:
  https://huggingface.co/docs/trl/sft_trainer
- TRL memory reduction and packing:
  https://huggingface.co/docs/trl/reducing_memory_usage
