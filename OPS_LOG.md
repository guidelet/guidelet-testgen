# OPS LOG

## 2026-11-25T08:06Z (D25.1) — Dựng song song máy chấm `testgen-api` v1.1 trên `gpu3` (24/7)

- **Host:** `gpu3` (Ubuntu 24.04.5 LTS, Intel i7-7820X 8C/16T, RAM 31 GiB, đĩa trống 187 GiB, Tailscale `100.119.224.107`, user `hau`, `uid=1000`, `gid=1000`, `Linger=yes`)
- **Đường dẫn triển khai:** `/home/hau/guidelet-testgen` (`.venv` Python 3.12.3 qua `uv sync --locked --python 3.12`)
- **Cấu hình bảo mật:** `~/.config/testgen/api.env` (`chmod 600`, đồng bộ trực tiếp từ A6000, không in log)
- **Cổng lắng nghe:** `127.0.0.1:8010` (xác minh qua `ss -ltnp`)
- **Giới hạn CPU & sandbox:**
  - Systemd drop-in `~/.config/systemd/user/testgen-api.service.d/cpu-quota.conf`: `CPUQuota=200%`
  - Docker rootful (`Docker 29.9.3`), `config/sandbox.json`: `"cpus": "1"`, `"memory": "512m"`, `"compile_memory": "2048m"`, `1` slot (`submission_workers=1`)
- **Systemd user unit (`~/.config/systemd/user/`):**
  - `testgen-api.service` (`active (running)`, `enabled` 24/7)
- **Commit deploy:** `d0e4c445684a6dced5b62d9d5d71de720db8d161`
- **Docker image (`testgen-judge:local`):** `sha256:47f41d638e096ff342e9cd5a1ecfdd089698444902ecbb1c107811a948967b4a`
- **Kết quả smoke thật (`2026-11-25T08:04Z–08:06Z`, hợp đồng v1.1, `cpp20`, không lộ secret):**
  - `GET http://127.0.0.1:8010/healthz` → `200`: `{"status":"ok","submission_workers":1}`
  - `POST http://127.0.0.1:8010/v1/judge/evaluate` (không key) → `401`
  - 5 ca thật qua `POST /v1/judge/evaluate`:
    - **AC:** `verdict=AC`, `contractVersion=1.1`, `elapsedMs=486`, `wall=1.36s`
    - **WA:** `verdict=WA`, `contractVersion=1.1`, `elapsedMs=483`, `wall=1.32s`
    - **CE:** `verdict=CE`, `contractVersion=1.1`, `elapsedMs=0`, `compileError=171` ký tự, `wall=0.78s`
    - **TLE:** `verdict=TLE`, `contractVersion=1.1`, `elapsedMs=979` (`timeLimitMs=500`), `wall=1.57s`
    - **RE:** `verdict=RE`, `contractVersion=1.1`, `elapsedMs=632` (`std::abort()`), `wall=1.17s`
- **Trạng thái A6000:** **giữ chạy song song** (`testgen-api.service` trên A6000 không dừng theo D20.1 để không làm hỏng resume manifest `judge_host` của M2-FT / ablation).
