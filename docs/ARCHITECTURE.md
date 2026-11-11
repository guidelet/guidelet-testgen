# Kiến trúc

Tài liệu này mô tả các tầng của gói `src/testgen`, chiều phụ thuộc giữa chúng
và các điểm mở rộng. Luồng nghiệp vụ chi tiết nằm ở [docs/README.md](README.md).

## Sơ đồ tầng

```text
             ┌──────────────────────────────────────────────┐
  vào        │ controller/http, api/      (FastAPI, CLI)    │
             │ application/bootstrap.py   (composition root)│
             └───────────────┬──────────────────────────────┘
                             │ gọi use case, truyền adapter vào
             ┌───────────────▼──────────────────────────────┐
  điều phối  │ application/  generation/  certification/   │
             │ evaluation/   experiment/  reporting/        │
             └───────────────┬──────────────────────────────┘
                             │ chỉ biết port
             ┌───────────────▼──────────────────────────────┐
  port       │ model/repositories (Protocol), domain.Judge, │
             │ domain.OracleSource, llm_contract.LLMClient, │
             │ persistence.RunStore, checker.Checker        │
             └───────────────┬──────────────────────────────┘
                             │
             ┌───────────────▼──────────────────────────────┐
  domain     │ model/entities, model/policies, domain.py,   │
             │ policies.py, suite.py, problem.py            │
             └──────────────────────────────────────────────┘

  adapter (cài port):
    infrastructure/llm/{ollama,claude,chatgpt}.py         → LLMClient
    infrastructure/judges/{docker,remote,native}_judge.py → Judge
    infrastructure/judges/retrying_judge.py, fallback.py, task_router.py → bọc Judge / LLMClient
    infrastructure/persistence/sqlite_chats.py            → các repository
    infrastructure/file_run_store.py                      → RunStore
    infrastructure/oracle/codenet.py                      → OracleSource
```

## Chiều phụ thuộc

Phụ thuộc đi vào trong: adapter → port → domain (A2).

- `model/` không import FastAPI, Starlette, `subprocess`, `urllib` hay
  `requests`. `tests/test_product_mvc.py::ProductModelDependencyTests` kiểm
  điều này.
- Chỉ composition root (`application/bootstrap.py`, `api/app.py`) được chọn
  adapter cụ thể và đọc biến môi trường. Phần còn lại nhận phụ thuộc qua tham số
  khởi tạo (A7).
- Đường dẫn trong repo (`config/`, `scripts/`) lấy từ
  `testgen.project_paths`, không tự đếm `parents`.

Các chỗ còn lệch khỏi sơ đồ được ghi ở [FOLLOWUPS.md](../FOLLOWUPS.md).

## Điểm mở rộng

| Muốn thêm | Làm gì | Không cần sửa |
|---|---|---|
| Kiểu checker | Lớp con `Checker` trong `src/testgen/checkers/`, gắn `@register_checker` (Strategy + Registry, A4) | `checker.py`, pipeline, CLI |
| Ngôn ngữ, dialect | Thêm entry vào `config/runtimes.json` và image tương ứng | generator, judge |
| Backend LLM | Lớp cài `LLMClient`, đăng ký trong `bootstrap.py` | use case |
| Backend chấm | Lớp con `Judge` (`compile`, `execute`) | pipeline |
| Repository | Cài các `Protocol` trong `model/repositories/` | use case |
| Arm thực nghiệm | YAML trong `config/experiment/` | code (C5) |

## Ranh giới đánh giá

Oracle CodeNet chỉ được tải và chấm sau khi bộ test đã khóa hash trong
`test-suite.lock.json`. Kết quả oracle không đi ngược vào prompt hay feedback.
Mọi thay đổi ở `evaluation/` phải giữ ranh giới này (X2, X5).

Các module cũ ở gốc gói (`testgen.claude`, `testgen.docker_judge`, …) chỉ là
alias trỏ tới module mới qua `sys.modules`, giữ cho script và test cũ chạy
nguyên. Code mới import từ `testgen.infrastructure.*`.
