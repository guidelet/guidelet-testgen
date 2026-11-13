# KtoxzJudge platform service

Backend local cho các route KtoxzJudge: tài khoản, problem, testcase, submission,
hàng chờ và worker chấm bài. Database SQLite và workspace runtime nằm trong
`data/` và `work/`; cả hai đều không được commit.

Yêu cầu Node.js 22.13 trở lên, Python environment của repository và Docker
Linux engine. Từ thư mục này:

```powershell
npm ci
$env:TESTGEN_ROOT = (Resolve-Path ../..).Path
$env:PYTHON_BIN = (Resolve-Path ../../.venv/Scripts/python.exe).Path
npm run dev
```

Các cổng mặc định:

- Platform API: `http://127.0.0.1:8080`
- LLM placeholder: `http://127.0.0.1:8082`

Lần chạy đầu tạo tài khoản local `admin`. Nếu chưa đặt
`KTOXZJUDGE_ADMIN_PASSWORD`, mật khẩu tạm là `admin12345`; chỉ dùng mặc định này
trên máy phát triển. Sao chép `.env.example` thành `.env.local` để tham khảo cấu
hình, nhưng các script không tự nạp file env.

Chạy contract tests:

```powershell
npm test
```

## Luồng chấm và gợi ý

```text
web → platform :8080 (submissions, judge_jobs)
    → judge worker → Testcase API :8000 POST /v1/judge/operations, poll tiến độ từng test
    → ghi test_results ngay khi có verdict → verdict cuối
    → bài không AC: hint_interactions PENDING → LLM service :8082 soạn gợi ý
```

- Worker cần `TESTGEN_API_URL` và `TESTGEN_API_KEY` (giống Testcase API).
  Lỗi hạ tầng được thử lại tối đa `JUDGE_MAX_ATTEMPTS` lần (mặc định 5), chờ
  theo cấp số nhân từ `JUDGE_RETRY_DELAY_MS` (5s, 15s, 45s, 135s), đủ để qua
  một lần restart API hoặc Docker; sau đó mới thành `IE`.
- Admin chấm lại một submission đã xong (ví dụ `IE`) bằng
  `POST /api/v1/submissions/{id}/rejudge`.
- Testcase API chạy `TESTGEN_JUDGE_OPERATION_WORKERS` (mặc định 4) lượt chấm
  song song.
- Bài sinh từ chat AI được nộp qua `POST /api/v1/chats/{chatId}/submissions`.
  Platform kiểm quyền sở hữu chat, lấy suite đã chứng nhận từ
  `/v1/chats/{id}/suite/export` và tạo một problem ẩn (`status = 'chat'`) cho
  mỗi hash suite.
- Gợi ý: đặt `HINT_MODEL` (model Ollama, `HINT_OLLAMA_URL` mặc định
  `http://127.0.0.1:11434`) cho LLM service; không đặt thì gợi ý ở trạng thái
  `DISABLED`. `HINT_POLICY_URL` (tùy chọn) là endpoint chính sách RL nhận
  `{state}` và trả `{level: 1|2|3, policy}`; lỗi thì dùng chính sách luật.
  Prompt chỉ chứa verdict từng test, không chứa dữ liệu test ẩn. Gợi ý chứa code
  bị chặn (`BLOCKED`). Bảng `hint_interactions` lưu cấp, chính sách, trạng thái
  người học, hash prompt và độ trễ để đánh giá.
