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
