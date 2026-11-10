# Việc để lại

Ghi theo quy tắc S7 và P13. Mỗi mục nêu quy tắc liên quan và lý do chưa làm
trong đợt refactor ngày 11/11/2026 (nhánh `testgen-refactor`).

## Cần quyết định trước khi làm

- **Merge `cleanup/plan-v1` vào `main`** (G2, G4). Nhánh refactor đang dựa trên
  nhánh này vì nó đi trước `main` 68 commit.
- **`mypy --strict`** (P5, mục 14 của quy tắc chung). CI hiện chạy mypy với
  `check_untyped_defs`. Bật strict cần thêm type hint cho rất nhiều hàm công
  khai (P4).
- **Dọn dữ liệu đã commit** (S6): khoảng 1.700 file trong `data/problems/` và
  `reports/`. Cần chọn nơi lưu (Hugging Face hoặc VPS) trước khi xóa khỏi Git.
- **`.env.example`** (C3): file đang chứa giá trị giữ chỗ như
  `TESTGEN_API_KEY=dev-local-change-me`. Mục "Docker: cài máy mới" trong README
  dựa vào các giá trị này, nên đổi sang chỉ có tên biến cần duyệt.
- **Ngoại lệ P8 và E1** trong [docs/CONVENTIONS.md](docs/CONVENTIONS.md).

## Kỹ thuật

- **C1**: `api/app.py` tự dùng `pipeline_config = {}` khi đọc
  `config/pipeline.json` lỗi, thay vì dừng. Sửa sẽ đổi hành vi lúc khởi động.
- **C1, P7**: cấu hình JSON trong `config/` chưa được kiểm bằng Pydantic lúc
  khởi động.
- **A7**: `progress.py`, `api/jobs.py` và `experiment/factory.py` đọc biến môi
  trường bên trong lớp. Nên chuyển lên composition root.
- **A1**: 17 module phẳng ở gốc gói (`claude.py`, `chatgpt.py`,
  `docker_judge.py`, `native_judge.py`, `remote_judge.py`, `codenet.py`…) là
  adapter, nên chuyển vào `infrastructure/`. Việc này đổi đường dẫn import mà
  test và script đang dùng, nên cần giữ module cũ làm shim.
- **A3**: `checkers/generated_python.py` gọi `subprocess` ngoài tầng adapter.
- **P11**: `generation/solutions.py` (1.736 dòng), `infrastructure/llm/ollama.py`
  (1.229), `generation/cases.py` (1.139) và `application/run_pipeline.py` (948)
  cần tách nhỏ.
- **S1**: `tests/` vẫn phẳng, chưa phản chiếu cấu trúc `src/testgen/`.
- **T3**: cảnh báo thread `judge-operations` không mở được SQLite trong test
  (`api/judge_operations.py`). Test vẫn qua, nhưng worker còn chạy sau khi
  thư mục tạm bị xóa.
- **Node**: `apps/web` và `apps/platform` chưa có lint và format; `apps/platform`
  chưa có type check. CI chưa chạy test Node.
- **S7**: gom các file handoff tạm trong `docs/` (`handoff-*.md`,
  `cleanup-plan-chatgpt.md`) vào `OPS_LOG.md` hoặc xóa.
