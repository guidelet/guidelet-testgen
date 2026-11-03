# KtoxzJudge + TestProduct web

Frontend hợp nhất giữ nguyên KtoxzJudge và gắn AI Testcase Harness tại `/chat`.

- `/`: trang chủ và danh sách bài tập KtoxzJudge.
- `/problems/[id]`: workspace giải bài.
- `/admin/problems`: quản lý đề và testcase.
- `/submissions`, `/queue`, `/account`, `/login`: các route KtoxzJudge.
- `/chat`: AI Harness tạo statement, sinh testcase và chấm code.

KtoxzJudge Platform service trong `../platform` chạy tại `:8080`. TestGen
FastAPI ở root repository chạy tại `:8000` và chỉ được browser truy cập qua
server-side proxy `/api/testgen`.

```powershell
Copy-Item .env.example .env.local
npm ci
npm run dev
```

Không đặt API key vào biến `NEXT_PUBLIC_*`: route proxy đọc `TESTGEN_API_KEY`
ở server và không gửi secret xuống browser.
