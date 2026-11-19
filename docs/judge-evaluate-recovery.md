# Hợp đồng online judge v1.1

Cả hai endpoint nhận cùng JSON và xác thực bằng `X-API-Key`. Kết quả của
`POST /v1/judge/evaluate` có cùng định dạng với trường `result` của một
operation mới ở trạng thái `completed`. Các kết quả v1.0 đã lưu vẫn đọc được
theo định dạng lúc chúng được ghi.

## Giới hạn

Máy chủ kiểm tra cấu hình lúc khởi động. Các giá trị mặc định trong
[`config/sandbox.json`](../config/sandbox.json) áp dụng như sau.

| Khóa | Mặc định | Phạm vi |
|---|---:|---|
| `compile_memory` | `2048m` | Bộ nhớ container biên dịch. Container chạy bài dùng `memoryLimitMb` của request. |
| `container_user` | `auto` | UID:GID của process chạy Docker judge trên Linux, gồm cả SSH worker. Docker Desktop trên Windows dùng `1000:1000` khi đặt `auto`. |
| `test_limit_bytes` | 16 MiB | Tổng byte UTF-8 của `input_text` và `expected_output` trong mỗi test. |
| `request_limit_bytes` | 64 MiB | Toàn bộ JSON body, gồm source, test, các trường và cú pháp JSON. |
| `output_limit_bytes` | 64 MiB | Byte stdout của một lần chạy. Vượt mức trả `OLE` và bỏ qua checker. |
| `stdout_limit_bytes` | 64 KiB | Phần stdout đưa vào kết quả. Checker nhận toàn bộ stdout trong giới hạn output. |
| `busy_wait_seconds` | 120 giây | Thời gian chờ slot duy nhất của `/evaluate`. Khi hết thời gian, trả HTTP `503` và `Retry-After: 2`. |

Request vượt giới hạn test hoặc body nhận HTTP `422`. Source tối đa 64 KiB
UTF-8, mỗi request có từ 1 đến 200 test và ID test phải duy nhất.

## Kết quả chấm

`verdict` tổng là `CE` nếu lỗi biên dịch, verdict đầu tiên khác `AC` theo
thứ tự test, hoặc `AC` nếu mọi test đều đạt. Verdict từng test gồm
`AC`, `WA`, `CE`, `RE`, `TLE`, `MLE` và `OLE`. Với CE, kết quả
giữ `compileError` và có một dòng CE cho mỗi ID. OOM khi biên dịch là lỗi hạ
tầng. `/evaluate` trả HTTP `503` với chi tiết `compile OOM`, còn operation
được ghi là `failed`.

`elapsedMs` là wall time của một lần chạy test, gồm overhead khởi động
container và xử lý kết quả Docker. Chỉ số này không dùng để so thời gian
chạy lời giải. TLE vẫn xét bằng lệnh `timeout` trong container theo
`timeLimitMs`.

Bước chạy đặt stack ở mức `unlimited` trong giới hạn bộ nhớ container.
Container compile và execute chạy với UID/GID khác 0. Nếu process judge chạy
với quyền root, đặt `container_user` thành UID:GID khác 0 để judge bàn giao
thư mục làm việc cho UID đó. Process judge chạy non-root dùng chính UID của
nó để ghi `/work`. Nếu kernel không cung cấp hoặc không cho đọc
`memory.peak` và số liệu tương ứng của cgroup v1, `memoryKb` là `null`.
Verdict không phụ thuộc vào số liệu peak. MLE dùng tín hiệu OOM từ Docker
hoặc `memory.events`, còn TLE dựa trên mã thoát của `timeout`.

```json
{"mode":"ONLINE_JUDGE","contractVersion":"1.1","verdict":"AC","results":[{"id":"t1","verdict":"AC","stdout":"42\n","stderr":"","elapsedMs":231,"memoryKb":3072}]}
```

```json
{"mode":"ONLINE_JUDGE","contractVersion":"1.1","verdict":"WA","results":[{"id":"t1","verdict":"WA","stdout":"41\n","stderr":"","elapsedMs":229,"memoryKb":3072}]}
```

```json
{"mode":"ONLINE_JUDGE","contractVersion":"1.1","verdict":"CE","compileError":"error: expected ';'\n","results":[{"id":"t1","verdict":"CE","stdout":"","stderr":"compilation failed","elapsedMs":0,"memoryKb":null}]}
```

## Gửi và khôi phục operation

Use the authenticated asynchronous API for batch evaluation. The older
`POST /v1/judge/evaluate` still returns a synchronous result for existing
clients, but its response cannot be recovered after a connection timeout.

1. Send the same `JudgeRequest` body to `POST /v1/judge/operations` with
   `X-API-Key` and a stable `Idempotency-Key` (for example, one key per
   run/submission/suite pair). The server commits the request to SQLite before
   returning HTTP 202, an `operation_id`, and a relative `Location` header.
2. Poll `GET /v1/judge/operations/{operation_id}`. `completed` includes the
   judge result. `failed` is infrastructure failure, never WA or CE.
3. If the POST response is lost, resend the **identical body and key**. The
   server returns the same operation. Reusing a key with changed body returns
   HTTP 409. If the client did not supply a key and lost the response, there
   is no safe lookup; always supply one for batch work.
4. `DELETE /v1/judge/operations/{operation_id}` cancels queued work immediately.
   For a running job, it requests cancellation. The active compile or testcase
   is allowed to finish, then the judge stops before the next phase and
   records `canceled`. Poll until the terminal status is visible.

Operations are persisted in `output/api/online-judge/operations.sqlite3` and
survive an API restart. A running operation is queued again after a process
crash under the **same ID**. Its sandbox execution may repeat after a crash;
the contract deduplicates client submissions, not physical executions across
an unclean process failure. Terminal records are retained for at least seven
days and purged on a later submission. Keep the returned ID and request hash
with the client run manifest.

The request hash covers the canonical JSON body, including source, language,
all testcases, checker, and resource limits. Source and testcases are stored in
the local database to allow recovery, but are absent from status responses
and ordinary operation log lines. Limit access to the database as to other
private judge artifacts.

The historic timed-out request `cf954-B:36523046:official` used the synchronous
endpoint. It has no operation ID or server-side request hash in the available
access log, so its outcome remains **UNKNOWN**. Do not replay that old request
to infer its prior outcome. Start a separate, explicitly authorized retest
using the asynchronous endpoint and a new idempotency key.
