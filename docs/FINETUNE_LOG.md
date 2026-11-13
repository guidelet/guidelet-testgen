# Finetune log

## F0 — Commit luồng finetune v2 trên laptop

### Commit và phạm vi

- Branch: `cleanup/plan-v1`.
- Commit: `f9a36d3` (`feat(finetune): serving-identical v2 dataset,
  multi-family QLoRA, export, arms`).
- Commit gồm đúng phần serving-identical dataset v2, QLoRA ba họ, matrix,
  export, sáu arm local, hai bộ test và hai tài liệu bàn giao; thêm
  `_to_delete/` vào `.gitignore` theo handoff.
- Arm cũ `config/experiment/local-qwen2.5-coder-7b.json` được bỏ tracking.
  Git nhận diện nó là rename 73% sang
  `config/experiment/local-qwen2.5-coder-7b-base.json`. Bản cũ vẫn còn trên
  đĩa trong `_to_delete/`; không có dữ liệu nào bị xóa.
- Hai file comparator của reviewer đã nằm trong commit riêng trước đó:
  `691bd7c review(step V): exclude problems degraded before test generation`.
- `docs/cleanup-plan-chatgpt.md` không được stage, sửa hoặc revert trong F0.

Thống kê commit F0: **18 files changed, 1,412 insertions, 56 deletions**.

### Pytest

Lệnh `python -m pytest ...` đầu tiên dùng Python 3.12 hệ thống và dừng trước
collection vì interpreter đó chưa cài pytest. Chạy lại bằng venv của repo:

```text
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test-tmp/pytest-F0
```

Kết quả: **363 passed, 8 skipped, 0 failed, 42 subtests passed** trong 36.13s;
không kém baseline 352/8. Có 7 warning: một Starlette deprecation về `httpx2`
và sáu `PytestUnhandledThreadExceptionWarning` của thread `judge-operations`,
cùng nhóm vấn đề lifecycle đã ghi trong cleanup log.

Hai bộ test mới được chạy riêng:

```text
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test-tmp/pytest-F0-targeted tests/test_finetune_serving_dataset.py tests/test_train_qlora_families.py
```

Kết quả: **10 passed** trong 0.80s; mỗi file có 5 test pass.

## Kiểm toàn vẹn oracle trước reference-cohort run

Kiểm trên bản sao commit F0 tại
`C:\Users\KHOI\ftg-verify\f0-code`, trước khi chạy bất kỳ nhánh tham chiếu
trên cohort. `config/evaluation_holdout_50.json` có 50 bài: 48 CodeNet có
oracle staging và 2 Codeforces không có bundle CodeNet.

48 bundle từ `data/problems/<id>/oracle` được truyền vào bản sao cô lập. Script
audit đọc từng `manifest.json`, kiểm SHA-256 của toàn bộ source. Với file sai,
script chỉ được ghi CRLF→LF nếu hash của byte sau chuẩn hóa bằng đúng hash
manifest; mismatch khác chỉ báo lỗi, không sửa.

| Trạng thái bundle | Số bài | Số source |
|---|---:|---:|
| OK ngay, không cần sửa | 48 | 1,920 |
| Đã chuẩn hóa CRLF→LF | 0 | 0 |
| Vẫn sai sau kiểm tra | 0 | 0 |

Kết quả tổng: `initial_bad_files=0`, `normalized_files=0`,
`still_bad_files=0`. Vì archive oracle được tạo bằng `tar` bảo toàn byte LF,
không có file nào cần chuẩn hóa. Điều kiện hash cho reference cohort đã đạt.

## F1 — Sinh dữ liệu teacher trên KHOI

### Bản sao và danh sách bài

- Archive đúng commit `f9a36d3` được truyền vào thư mục mới
  `C:\Users\KHOI\ftg-verify\f0-code`; không sửa repo/service đang phục vụ.
- Lần gọi batch đầu tiên dừng trước import vì `Expand-Archive` vẫn đang chạy,
  package `testgen` chưa được giải nén. Không có pipeline/LLM call nào xảy ra.
  Sau khi tiến trình giải nén kết thúc, `testgen/__init__.py` được xác nhận rồi
  mới chạy lại.
- Có 105 bài có `statement.md` nằm ngoài 50 ID holdout, nên chọn cả 105; không
  cần cắt về 150.
- Thứ tự: SHA-256 của `problem_id` tăng dần. Danh sách lưu tại
  `tmp/finetune-teacher-problems.txt`; SHA-256 của file danh sách là
  `37d235a61333b4ac68353c82adaee6210134903127bcc5f0bcd9cc1e72c655ad`.
- Pipeline thường dùng `gemma4:31b-cloud` cho mọi task, không `--experiment`,
  không `--oracle`, timeout 300 giây, output `output/teacher-v2`.

### Batch đo thời gian 10 bài

Lệnh:

```text
python main.py --problems p00225 cf12c cf105a cf114a cf1003b p02702 cf1352c cf10b p00263 p00004 --output output/teacher-v2 --llm-timeout 300
```

| # | Bài | Trạng thái batch | Giây | Cases | Lý do chính nếu chưa qualified |
|---:|---|---|---:|---:|---|
| 1 | `p00225` | succeeded | 380.890 | 21 | — |
| 2 | `cf12c` | succeeded | 284.328 | 22 | — |
| 3 | `cf105a` | failed | 400.297 | 8 | dưới floor 18 cases |
| 4 | `cf114a` | failed | 278.750 | 16 | dưới floor 18 cases |
| 5 | `cf1003b` | degraded | 332.625 | 21 | TPR candidate AC = 0.4 |
| 6 | `p02702` | failed | 237.390 | 11 | dưới floor; coverage 0 |
| 7 | `cf1352c` | failed | 345.672 | 17 | dưới floor; TPR = 0.667 |
| 8 | `cf10b` | degraded | 254.891 | 19 | thiếu normal coverage |
| 9 | `p00263` | degraded | 315.078 | 18 | TPR = 0.667 |
| 10 | `p00004` | degraded | 276.219 | 20 | TPR = 0.667 |

Batch report: 10/10 hoàn tất; 2 succeeded, 4 degraded, 4 failed-by-floor.
Tổng thời gian **3,106.14 giây**, trung bình **310.614 giây/bài** (5.177
phút). Ước tính 105 bài là **9.06 giờ**; 95 bài còn lại **8.20 giờ**, dưới
ngưỡng 12 giờ nên tiếp tục mà không cần xin phép thêm.

### Batch 95 bài còn lại

Chạy từ dòng 11 của danh sách bằng
`C:\Users\KHOI\ftg-verify\run_teacher_remaining.ps1`. Trước khi chạy xác nhận
không có teacher process cũ; chỉ có đúng tám container telesale ban đầu.
Batch đang chạy và ghi tiếp vào cùng `output/teacher-v2`.

## F2 — Trạng thái truy cập A6000

Khảo sát SSH không tương tác hiện bị chặn trước khi đọc môi trường:

```text
ssh -o BatchMode=yes -o ConnectTimeout=10 a6000 hostname
thanhkhoi@113.171.83.34: Permission denied (publickey,password).
```

Chưa cài package, chưa tạo venv và chưa chạy workload nào trên A6000. Cần
người dùng làm cho alias `a6000` xác thực được bằng key/session; không ghi mật
khẩu hoặc `HF_TOKEN` vào log/chat.
