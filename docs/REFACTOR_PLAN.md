# Kế hoạch refactor (bước R-a)

Ngày lập: 11/11/2026. Căn cứ: `QUY-TAC-CODE.md` v1.0 của org `guidelet`.
Trạng thái: **đã được chủ repo duyệt bắt đầu (11/11/2026)**; ba điểm ở mục 4 vẫn chờ chốt.

Bước này chỉ khảo sát và lập danh sách đề xuất, chưa sửa code (R2, R3).

## 1. Hiện trạng lệch quy tắc

| Mã | Hiện trạng |
|---|---|
| S1 | Code nằm ở `testgen/` tại gốc repo, chưa ở `src/testgen/`. `tests/` có 46 file phẳng, chưa phản chiếu cấu trúc gói |
| S2, S5, P1 | Không có `pyproject.toml` và file khóa phiên bản; chỉ có `requirements*.txt`. Chưa cấu hình ruff, mypy |
| G6, R4 | Không có workflow CI (`.github/workflows` không tồn tại) |
| R1, R6 | Baseline 11/11/2026 (bỏ `tests/test_admin_chat_archive.py` vì từng treo): 364 passed, 7 skipped. Còn cảnh báo thread `judge-operations` không mở được SQLite (`testgen/api/judge_operations.py:44`). File bị bỏ cần xử lý ở bước 0 |
| S6 | Khoảng 1.700 file dữ liệu được commit (`data/problems`, `reports/`) |
| S6 | Gốc repo có `.env.local`, `*.log`, `.codenet-descriptions.parquet`, `_to_delete/`, `DEMO1_/`, `tmp/`, `output*/` (chỉ `tmp/.gitkeep` đang được track) |
| A1–A3 | Đã có `model/`, `application/`, `infrastructure/`, nhưng 17 module phẳng ở gốc gói là adapter (`claude.py`, `chatgpt.py`, `ollama.py`, `docker_judge.py`, `native_judge.py`, `retrying_judge.py`…). `checkers/generated_python.py` gọi subprocess ngoài adapter |
| A7, C1 | Đọc `os.environ` trực tiếp trong 7 file: `api/app.py`, `api/jobs.py`, `application/bootstrap.py`, `claude.py`, `experiment/factory.py`, `native_judge.py`, `progress.py` |
| P8 | 26 lệnh `print(` trong `testgen/` |
| E1 | 9 chỗ `except Exception` cần rà |
| G3 | Nhánh làm việc `cleanup/plan-v1` có hậu tố phiên bản |
| S7 | `docs/` có nhiều file handoff tạm (`handoff-*.md`, `cleanup-plan-chatgpt.md`), nên gom vào `OPS_LOG.md` / `FOLLOWUPS.md` |

Remote hiện tại là `ktoxz/CPTestcaseGenerator`, chưa nằm trong org `guidelet`.

## 2. Các bước, mỗi bước một PR có base `main`

0. **Ổn định nền (R4).** Merge nhánh `cleanup/plan-v1` vào `main` (do chủ repo ra lệnh, G4). Đưa test suite về xanh: test cần Docker/Windows sandbox được đánh dấu riêng (T4), xử lý test treo. Không sửa phần kiểm tra kết quả (T5).
1. **R-a.** Tài liệu này.
2. **R-b, công cụ và CI.** `pyproject.toml` (Python 3.12, ruff `E4,E7,E9,F,I,B,UP`, mypy, pytest), file khóa phiên bản, workflow CI gồm lint, type check, test. Sửa lỗi ruff.
3. **R-b, format (R7).** `ruff format` toàn repo, không kèm thay đổi logic.
4. **Dọn dữ liệu (S6).** Chuyển `data/problems`, `reports/` lên Hugging Face hoặc VPS, bổ sung `.gitignore`, xóa thư mục rác sau khi xác nhận.
5. **R-c, cấu trúc và pattern.** Chuyển sang `src/testgen/` với domain / ports / adapters; LLM client và judge thành Strategy + Registry (A4); cấu hình qua Pydantic settings truyền vào (A7, C1); `logging` thay `print`; exception riêng của repo (E2); `tests/` phản chiếu `src/`. Có thể tách nhiều PR.
6. **R-d, tài liệu.** README đủ 4 mục (S3), `docs/ARCHITECTURE.md` (S4), `docs/CONVENTIONS.md` cho phần Node (`apps/web`, `apps/platform`), `OPS_LOG.md`, `FOLLOWUPS.md`.

## 3. Không đổi trong refactor

- Lược đồ `output/api/product.db` và `apps/platform/data/ktoxzjudge.db`.
- Tên biến môi trường (`TESTGEN_API_KEY`, `TESTGEN_API_URL`, …).
- Hợp đồng API `/v1/judge/languages`, `/v1/judge/evaluate`.
- Trường output `model_id`, `revision`, `serving_mode`, `prompt_version`; cách tính metric.
- Các bộ đề đánh giá đã đóng băng.

## 4. Điểm chờ chốt

1. Repo này có phải `guidelet-testgen` không, ai duyệt phạm vi.
2. `mypy --strict` ngay cho toàn repo hay bật dần theo module.
3. `tests/test_admin_chat_archive.py` treo: test sai hay code sai.

## 5. Kết quả đợt 11/11/2026 (nhánh `testgen-refactor`)

| Bước | Trạng thái | Commit |
|---|---|---|
| R-a | Xong | `docs: add R-a refactor plan` |
| R-b công cụ | Xong: `pyproject.toml`, `uv.lock`, `src/` layout, ruff sạch, mypy sạch, CI | `refactor: move package to src/ layout…`, `style: fix ruff lint…`, `refactor(types)…`, `ci: …` |
| R-b format | Xong, commit riêng (R7) | `style: apply ruff format…` |
| R-c | Một phần: port đủ phương thức, log mọi chỗ bắt rộng; phần còn lại ở `FOLLOWUPS.md` | `refactor(errors)…` |
| Sửa lỗi | 503 cho các endpoint run khi thiếu service, có test tái hiện (T2) | `fix(api)…` |
| R-d | Xong: README 4 mục, `ARCHITECTURE.md`, `CONVENTIONS.md`, `FOLLOWUPS.md` | `docs: …` |

Bằng chứng (X10): `pytest -q` cho 369 passed, 8 skipped; `ruff check`,
`ruff format --check` và `mypy` đều sạch, chạy local trên Windows,
Python 3.12.10. CI chưa chạy vì nhánh chưa được push.
