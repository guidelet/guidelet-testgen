# Quy ước riêng của repo

Bổ sung cho [QUY-TAC-CODE.md](QUY-TAC-CODE.md), không thay thế nó.

## Python

| Mục | Giá trị |
|---|---|
| Phiên bản | Python 3.12 (`pyproject.toml`, CI, `docker/Dockerfile.api`) |
| Khóa thư viện | `uv.lock`; cập nhật bằng `uv lock` |
| Lint | `ruff check`, bộ luật `E4, E7, E9, F, I, B, UP`, độ dài dòng 120 |
| Format | `ruff format` |
| Type check | `mypy` theo cấu hình trong `pyproject.toml`, kiểm với `platform = "linux"` vì judge chạy trong container Linux |
| Marker test | `docker`, `gpu`, `native`: cần môi trường thật, CI mặc định bỏ qua |

`requirements.txt` vẫn được giữ vì `docker/Dockerfile.api` cài từ file này.
Khi đổi dependency, sửa cả `pyproject.toml` và `requirements.txt`, rồi chạy
`uv lock`.

## Node (`apps/web`, `apps/platform`)

Mục 5 của quy tắc chung chỉ áp cho Python. Với hai app Node:

| Mục | `apps/web` | `apps/platform` |
|---|---|---|
| Type check | `npm run typecheck` (`tsc --noEmit`) | chưa có, xem FOLLOWUPS |
| Test | `npm test` | `npm test` (`node --test`) |
| Lint, format | chưa có, xem FOLLOWUPS | chưa có, xem FOLLOWUPS |

## Ngoại lệ

Các mục dưới đây **chờ chủ repo duyệt**. Chưa duyệt thì chúng chỉ là đề xuất.

| Quy tắc | Phạm vi | Lý do | Người duyệt |
|---|---|---|---|
| P8 (`print` trong `src/`) | `progress.py`, `application/cli.py`, `application/batch_runner.py`, `generation/solutions.py`, `infrastructure/llm/ollama.py`, `claude.py` | Đây là output CLI và log tiến độ ra stdout/stderr mà README mô tả là hành vi. Test (`test_ollama_json.py`, `test_pipeline.py`, `test_main_batch.py`) kiểm nội dung stderr và stdout qua `redirect_stderr`/`redirect_stdout`. Đổi sang `logging` sẽ đổi hành vi và buộc sửa phần kiểm tra của test (R1, T5) | chờ duyệt |
| E1 (bắt rộng phải ném lại) | worker nền trong `api/jobs.py`, `api/judge_operations.py`, `infrastructure/submissions.py`, `model/use_cases/conversations.py` | Đây là ranh giới worker: ném lại sẽ làm chết thread phục vụ các job khác. Lỗi được log bằng `LOG.exception` và ghi vào trạng thái job hoặc run | chờ duyệt |
| A10 so với A4 | `--judge auto` thử Docker local rồi SSH KHOI | Đây là chế độ người dùng chọn và có ghi log, không phải fallback âm thầm (E3). Ghi lại để reviewer biết | chờ duyệt |
| A7 (đọc biến môi trường trong lớp) | `progress.py` (`TESTGEN_PROGRESS_EVENTS`) | `tests/test_progress.py` đặt biến này rồi gọi `ConsoleProgress()` trực tiếp; chuyển việc đọc ra ngoài buộc sửa test (T5). Process con của `api/jobs.py` nhận đường dẫn qua chính biến này | chờ duyệt |
