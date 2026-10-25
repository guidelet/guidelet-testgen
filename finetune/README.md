# Gemma 4 E4B IT — certified QLoRA pipeline

Pipeline này biến artifact của `Final_TestcaseGenerator` thành dữ liệu SFT có
thể truy vết, chia tập theo **problem statement** để tránh leakage, rồi train
adapter QLoRA trên một GPU Kaggle T4 16 GB.

## 1. Điều gì được đưa vào dataset

- `gold / GENERATE_CASES_*`: testcase có trong plan của model **và** trong
  `report.json` cuối cùng, tức đã qua input validator và reference consensus.
- `gold / REPAIR_WITNESSES`: counterexample đã verified, không làm hỏng official
  samples và có ít nhất hai trial cho cùng verdict/output.
- `silver / BUILD_TEST_MODEL`: đúng schema nhưng chưa được chứng nhận ngữ nghĩa.
  Trainer mặc định chỉ lấy `gold`, nên silver không vô tình đi vào phase đầu.
- Official samples, case bị reject, witness fallback/không ổn định và mutant
  source chưa được chứng nhận đều không trở thành nhãn huấn luyện.

Các lần sinh mới còn ghi một file `*.request.json` cạnh raw output. File này lưu
đúng task, model, messages, trạng thái thinking và hash response để audit về sau;
không chứa URL endpoint hay secret.

## 2. Thu thập dữ liệu

Chạy từ root repository:

```powershell
.venv\Scripts\python.exe finetune\scripts\collect_certified_dataset.py `
  --output-root output `
  --destination finetune\data\processed\v1 `
  --max-cases-per-sample 4 `
  --max-per-problem-task 8
```

Có thể lặp `--output-root` để gộp nhiều đợt chạy. Collector tạo:

- `train.jsonl`, `validation.jsonl`, `test.jsonl`
- `splits.json`: statement group nào thuộc split nào
- `dataset_manifest.json`: số mẫu theo task/tier và lý do loại
- `rejections.jsonl`: audit trail từng artifact bị loại

Đừng chỉ nhìn tổng số mẫu. Trước khi train hãy kiểm tra
`dataset_manifest.json`, đặc biệt `rejection_counts`, rồi spot-check vài dòng ở
mỗi task. Split test phải được giữ nguyên cho đánh giá cuối.

### Đóng gói để upload Kaggle

Sau khi build dataset, tạo cả thư mục upload cho Kaggle CLI và file ZIP cho giao
diện web (thay `ten-kaggle-cua-ban` bằng username thật):

```powershell
.venv\Scripts\python.exe finetune\scripts\package_kaggle_dataset.py `
  --owner ten-kaggle-cua-ban `
  --force
```

Kết quả:

- `finetune/kaggle_upload/gemma4-e4b-certified-sft-v1/`: upload bằng CLI;
- `finetune/dist/gemma4-e4b-certified-sft-v1.zip`: kéo thả trong trang tạo
  Dataset của Kaggle.

Packager kiểm tra lại JSON, ID trùng, completion contract và leakage giữa ba
split. Nó chỉ đưa các split cùng manifest vào gói; `rejections.jsonl`, raw output
và source artifact không được upload.

Upload bằng Kaggle CLI, mặc định tạo dataset **private**:

```bash
pip install kaggle
kaggle datasets create \
  -p finetune/kaggle_upload/gemma4-e4b-certified-sft-v1 \
  -t
```

Không thêm `--public` trước khi đã rà lại quyền phân phối các problem statement.

## 3. Chuẩn bị Kaggle

1. Tạo notebook GPU, chọn accelerator `GPU T4 x2`. Script chủ động chỉ dùng GPU
   đầu tiên để không phụ thuộc model parallel trên hai card 16 GB.
2. Bật Internet ở bước cài/model download, hoặc attach model/dataset dưới dạng
   Kaggle Dataset nếu notebook cần chạy offline.
3. Chấp nhận license của `google/gemma-4-E4B-it` trên Hugging Face và tạo Kaggle
   secret `HF_TOKEN` nếu repository yêu cầu authentication.
4. Upload/attach repository cùng thư mục dataset đã build, sau đó:

```bash
pip install --upgrade --upgrade-strategy only-if-needed \
  -r requirements-finetune-kaggle.txt
export HF_TOKEN="$(python - <<'PY'
from kaggle_secrets import UserSecretsClient
print(UserSecretsClient().get_secret("HF_TOKEN"))
PY
)"
```

Notebook này là text-only nhưng processor Gemma 4 vẫn import `torchvision`.
Không gỡ `torchvision`; giữ đúng cặp `torch`/`torchvision` mà image cung cấp.
Không nâng cấp riêng `torch`, `torchvision` hoặc `cuda-toolkit` trong Kaggle vì
lệch binary có thể làm lỗi operator như `torchvision::nms`.

Trên image Colab A100 có `torch==2.11.0+cu130`, dùng file riêng đã pin đúng
`torchvision==0.26.0+cu130` và protobuf tương thích TensorFlow 2.21:

```bash
pip install --upgrade --upgrade-strategy only-if-needed \
  -r requirements-finetune-colab.txt
```

Không in token ra log notebook. Nếu model đã attach local, truyền đường dẫn đó
vào `--model-id` và bỏ bước lấy secret.

## 4. Profile trước, train sau

Dry-run vẫn tải processor để render đúng chat template nhưng chưa tải model:

```bash
python finetune/scripts/train_qlora.py \
  --train-file finetune/data/processed/v1/train.jsonl \
  --validation-file finetune/data/processed/v1/validation.jsonl \
  --output-dir finetune/artifacts/e4b-v1-profile \
  --max-length 1024 \
  --dry-run
```

Xem `run_config.json`. Nếu còn mẫu quá dài, ưu tiên compact dữ liệu; chỉ dùng
`--overlong-policy drop` khi đã xem danh sách `dropped_ids`.

Phase A khuyến nghị cho T4:

```bash
python finetune/scripts/train_qlora.py \
  --train-file finetune/data/processed/v1/train.jsonl \
  --validation-file finetune/data/processed/v1/validation.jsonl \
  --output-dir finetune/artifacts/e4b-v1-gold \
  --tiers gold \
  --tasks GENERATE_CASES_BASELINE,GENERATE_CASES_ADAPTIVE,REPAIR_WITNESSES \
  --max-length 1024 \
  --lora-r 8 \
  --lora-alpha 16 \
  --batch-size 1 \
  --gradient-accumulation-steps 16 \
  --learning-rate 1e-4 \
  --epochs 1
```

Thiết lập này dùng NF4 + double quantization, FP16 trên T4, completion-only loss,
gradient checkpointing và `enable_thinking=False`. Script không dùng
`device_map=auto`, không thêm token mới, không save embedding/LM head cỡ lớn.

Chỉ sau khi audit ngữ nghĩa các test model silver mới thử phase riêng với
`--tiers gold,silver`. Không nên trộn silver ngay từ đầu vì lỗi đặc tả sẽ lan vào
mọi testcase model sinh sau đó.

Resume khi Kaggle bị ngắt:

```bash
python finetune/scripts/train_qlora.py [các tham số cũ] \
  --resume-from-checkpoint finetune/artifacts/e4b-v1-gold/checkpoint-N
```

Kết quả chính nằm ở `final_adapter/`, kèm `run_config.json` và
`final_metrics.json`. Tải chúng thành Kaggle Dataset/Notebook Output trước khi
session hết hạn.

## 5. Gate đánh giá

Loss chỉ là kiểm tra phụ. Adapter chỉ nên được nhận nếu trên `test.jsonl` và một
đợt pipeline end-to-end chưa thấy khi train, nó cải thiện đồng thời:

- JSON/schema validity và tuân thủ đúng số lượng case;
- input-validator pass rate;
- reference-consensus pass rate;
- unique mutant kill rate / coverage obligation;
- retry, timeout, output truncation và duplicate rate.

Kaggle phù hợp cho train/profile. Chạy đánh giá Docker/oracle cuối trên máy có
pipeline đầy đủ; không coi một notebook không có sandbox tương đương chứng nhận
end-to-end.
