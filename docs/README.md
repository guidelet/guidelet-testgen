# Kiến trúc và vận hành

Đây là tài liệu kỹ thuật duy nhất cần đọc sau `README.md`. Những kế hoạch theo
phase, báo cáo thử nghiệm và prompt điều tra cũ đã được loại khỏi nhánh hiện tại;
chúng vẫn có thể được xem trong Git history trước commit dọn tài liệu.

## Bức tranh tổng thể

```text
KtoxzJudge (repo riêng)
    web (:3000) -> platform (:8080) -> HTTP JudgePort
    web server proxy -> Testcase API (:8000)  chat, generation job, certified suite
           -> Ollama (:11434)      structured LLM responses
           -> Docker               compile, validator, checker, hidden tests
```

- `src/testgen/model` và `src/testgen/domain.py` chứa quy tắc nghiệp vụ và interface; không phụ thuộc HTTP,
  UI hay process runner.
- `src/testgen/application` điều phối use case và pipeline.
- `src/testgen/infrastructure` hiện thực Ollama, Docker, persistence và oracle.
- `src/testgen/api` cùng `scripts/serve_api.py` là controller/composition root.
- KtoxzJudge giữ website, platform DB và worker ở repo riêng. TestcaseGenerator
  giữ pipeline, artifact, runtime catalog và Docker judge. Không dùng chung filesystem.

API `/v1/judge/languages` và `/v1/judge/evaluate` là contract chấm dành cho
platform bên ngoài. `OnlineJudgePort` là abstract interface; `DockerOnlineJudge`
hiện thực bằng máy chấm hiện có. Phía KtoxzJudge dùng `JudgePort` và
`TestgenHttpJudge`. Request yêu cầu `mode=ONLINE_JUDGE`; lỗi hạ tầng trả `503`,
lỗi code trả `CE`/`WA`/`RE`/`TLE`, đáp án đúng trả `AC`. Bản đầu hỗ trợ checker
`TOKEN`, `EXACT`, `CASE_INSENSITIVE_TOKEN`; checker sinh riêng của AI harness vẫn
được chấm qua API submission gắn với suite đã chứng nhận.

## Luồng testcase

1. Người dùng chat một mô tả bài toán; backend tạo và lưu statement có version.
2. Pipeline sinh lời giải tham chiếu, mutant, validator/checker và input theo
   structured schema.
3. Source và validator được compile/chạy trong Docker; không chạy code LLM trên
   host.
4. Official samples được kiểm tra trước. Ít nhất hai reference phải đồng thuận
   theo checker để một expected output được chứng nhận.
5. Test bất đồng, input không hợp lệ hoặc reference lỗi được quarantine.
6. Suite đạt policy được khóa bằng hash rồi publish bất biến cho đúng problem
   version. Chỉ lúc này nút Submit mới được bật.
7. Kết quả public chỉ trả thứ tự test và verdict; input/output của hidden test
   không được gửi xuống trình duyệt.

## Trạng thái sản phẩm

Generation job dùng các trạng thái `queued`, `running`, `succeeded`, `degraded`,
`failed`, `cancelled`. Progress là event có kiểu và số thứ tự, được lưu bền vững
rồi phát qua SSE; frontend không đoán trạng thái từ log chữ. Sau restart, job bị
ngắt được đánh dấu lỗi thay vì báo thành công giả.

`degraded` nghĩa là pipeline vẫn trả về suite dùng được nhưng thiếu một phần bằng
chứng hoặc mục tiêu chất lượng. `failed` chỉ dùng khi không thể publish một suite
hợp lệ. Lỗi hạ tầng (`INFRA`) và lỗi compile (`CE`) không được biến thành lỗi
logic của submission.

## Checker và sandbox

Checker là plugin được chọn từ profile của từng bài: `EXACT`, `TOKEN`,
`CASE_INSENSITIVE_TOKEN`, `DECIMAL_EXACT`, `FLOAT`, hoặc checker Python riêng.
Bài nhiều đáp án phải dùng checker theo ngữ nghĩa; không ép sinh một expected
output duy nhất nếu checker không cần nó.

Mỗi source không tin cậy chạy trong container không mạng, filesystem gốc chỉ
đọc, drop capability, giới hạn CPU/RAM/PID và timeout. Cấu hình runtime nằm ở
`config/runtimes.json`; giới hạn tài nguyên ở `config/sandbox.json`; cấu hình
pipeline, judge và oracle nằm trong các file tương ứng dưới `config/`.

## Trust và metric

Hai reference đồng ý chỉ là đồng thuận, không phải chứng minh đáp án đúng. Nhãn
CodeNet và nhãn do LLM tạo đều là provisional. `tpr_label_based` và
`tnr_label_based` chỉ có ý nghĩa theo tập nhãn hiện có; luôn xem thêm verdict,
quarantine, sample checks và oracle độc lập trước khi kết luận chất lượng.

Một mutant chỉ được tính khi compile, qua official samples, có witness hợp lệ và
thể hiện sai khác ổn định. `CE`/`INFRA` không nằm trong mẫu số logic. Test suite
được khóa trước khi chạy holdout/oracle để tránh rò dữ liệu đánh giá vào prompt.

## Context của AI harness

Context được tách theo `chat`, `problem_version`, `generation_job` và
`submission`; không nối toàn bộ lịch sử vào một prompt. Mỗi request dùng envelope
có version, statement snapshot và artifact IDs. Summary có cấu trúc được lưu
riêng với raw turns; idempotency key ngăn tạo trùng job khi client retry.

## Ranh giới mở rộng

- Provider LLM mới hiện thực port trong infrastructure, không sửa domain.
- Judge/oracle mới dùng adapter, không thêm nhánh đặc biệt vào pipeline.
- Checker mới đăng ký plugin và có contract test riêng.
- UI chỉ dùng API contract; không đọc trực tiếp `output/` hoặc SQLite.

Thực nghiệm so sánh mô hình sinh test (CH2, chế độ `--experiment`) được mô tả
trong [`experiment-testgen-models.md`](experiment-testgen-models.md); kế hoạch dọn
dư thừa theo thứ tự nằm trong [`cleanup-plan-chatgpt.md`](cleanup-plan-chatgpt.md).

Hướng dẫn cài đặt, chạy local/Docker và lệnh kiểm thử nằm trong
[`README.md`](../README.md). Quy tắc đóng góp nằm trong
[`CONTRIBUTING.md`](../CONTRIBUTING.md).
