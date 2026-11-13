# Việc để lại

Ghi theo quy tắc S7 và P13. Mỗi mục nêu quy tắc liên quan và lý do chưa làm
trong đợt refactor ngày 11/11/2026 (nhánh `testgen-refactor`).

## Cần quyết định trước khi làm

- **Merge `cleanup/plan-v1` vào `main`** (G2, G4). Nhánh refactor đang dựa trên
  nhánh này vì nó đi trước `main` 68 commit.
- **`mypy --strict`** (P5, mục 14 của quy tắc chung). CI hiện chạy mypy với
  `check_untyped_defs`. Bật strict cần thêm type hint cho rất nhiều hàm công
  khai (P4).
- **`.env.example`** (C3): file đang chứa giá trị giữ chỗ như
  `TESTGEN_API_KEY=dev-local-change-me`. Mục "Docker: cài máy mới" trong README
  dựa vào các giá trị này, nên đổi sang chỉ có tên biến cần duyệt.
- **Ngoại lệ P8 và E1** trong [docs/CONVENTIONS.md](docs/CONVENTIONS.md).

## Kỹ thuật

- **KtoxzJudge hai bản**: `apps/` (bản đang chạy) và repo riêng
  `D:/Github/KtoxzJudge` (dừng ở 25/10). Nhánh `claude_refactor` chỉ sửa
  `apps/`; cần quyết định lưu trữ bản kia.
- **Chat cũ**: luồng `/v1/chats/{id}/submissions` của Testcase API vẫn còn nhưng
  web không gọi nữa (đã chuyển sang Platform). Xóa sau khi xác nhận.

- **C1, P7** (một phần): `pipeline`, `judge`, `sandbox`, `oracle` đã được kiểm
  bằng Pydantic qua `testgen.settings`; file sai thì dừng khi khởi động.
  `runtimes.json` và `config/experiment*/` vẫn dùng bộ kiểm riêng của chúng.
- **A7**: `progress.py` đọc biến môi trường trong lớp (đã ghi ngoại lệ chờ duyệt). `experiment/factory.py` đọc secret theo tên khai báo trong config (C2 cho phép); `api/jobs.py` dựng tham số cho process con ở tầng API. Không còn chỗ nào khác.
- **A1**: đã chuyển 7 adapter vào `infrastructure/` (giữ alias ở đường dẫn cũ). Còn `fallback.py`, `task_router.py` và `throttle.py` ở gốc gói.
- **A3**: `checkers/generated_python.py` gọi `subprocess` ngoài tầng adapter.
- **P11** (mức NÊN): đã tách 13 hàm tĩnh của `generation/solutions.py` sang `generation/solution_helpers.py` (1.736 → 1.468 dòng). Còn `solutions.py`, `infrastructure/llm/ollama.py`
  (1.229), `generation/cases.py` (1.139) và `application/run_pipeline.py` (948)
  dài, và `SolutionGenerationService.generate` khoảng 360 dòng. Lý do chưa tách tiếp: các hàm này giữ nguyên prompt gửi LLM (`prompt_version`, X1), tách sâu cần test so sánh prompt trước.
- **T3**: cảnh báo thread `judge-operations` không mở được SQLite trong test
  (`api/judge_operations.py`). Test vẫn qua, nhưng worker còn chạy sau khi
  thư mục tạm bị xóa.
- **Node**: `apps/web` và `apps/platform` chưa có lint và format; `apps/platform`
  chưa có type check. CI chưa chạy test Node.
- **S7**: gom các file handoff tạm trong `docs/` (`handoff-*.md`,
  `cleanup-plan-chatgpt.md`) vào `OPS_LOG.md` hoặc xóa.
