# TestProduct v1.0 — kế hoạch hợp nhất Testcase Generator và KtoxzJudge

## Trạng thái triển khai (2026-10-23)

- Phase 0 — baseline và characterization: **hoàn tất**.
- Phase 1 — MVC product core, SQLite repository và HTTP controller: **hoàn tất**.
- Phase 2 — background generation job, typed progress và SSE resume: **hoàn tất**.
- Phase 3 — View React/Vinext theo layout KtoxzJudge: **hoàn tất MVP**.
- Phase 4 — publish suite, readiness do server quyết định và submission flow:
  **hoàn tất MVP**.
- Phase 5 — chat và context: **đã hoàn tất lượt chat đầu tiên** gồm structured
  statement composition, lưu user/assistant messages và tự khởi chạy pipeline.
  Follow-up turn, context summary dài hạn và attachment multimodal còn để sau.
- Phase 6 — di chuyển/xóa legacy module: **chưa thực hiện**, chỉ làm sau khi có
  parity test để tránh big-bang rewrite.

Checkpoint hiện tại đã có automated gates cho Python, frontend architecture,
typecheck và production build. Visual browser QA bị chặn bởi thiết lập Work
không cho điều khiển browser local; Docker submission thật vẫn cần smoke test
trên máy có Docker daemon, còn test nghiệp vụ đang dùng judge giả định tất định.

## 1. Mục tiêu

Xây một modular monolith có biên MVC rõ ràng:

- **Model**: problem/chat/job/test-suite/submission và các use case của AI harness.
- **View**: React/Vinext lấy từ `D:/Github/KtoxzJudge`, tách nhỏ theo feature.
- **Controller**: FastAPI REST + SSE, không chứa thuật toán sinh testcase.
- **Harness**: các module generation, certification, evaluation và judge nằm sau
  interface của Model; không được View gọi trực tiếp.

Luồng MVP:

1. Người dùng tạo Current Chat bằng statement.
2. Statement được lưu thành một version bất biến và hiển thị ngay.
3. Job sinh testcase chạy nền và phát progress event.
4. Suite được chứng nhận, khóa bằng hash và publish cho chat.
5. Backend trả `submission_enabled=true` khi policy đã thỏa; View không tự suy
   luận readiness từ phần trăm hoặc số testcase.
6. Người dùng submit code và xem kết quả chấm.
7. Recently Chat hiển thị các chat/bài gần đây.

## 2. Quyết định kiến trúc

### 2.1. MVC ở biên sản phẩm, module nghiệp vụ ở bên trong

Không đổi tên cơ học các thư mục hiện tại thành Model/Controller/View. Cấu trúc
đích:

```text
apps/
└── web/                         # View: KtoxzJudge React/Vinext
    ├── app/
    ├── features/
    │   ├── current-chat/
    │   ├── recent-chats/
    │   ├── statement/
    │   ├── generation-progress/
    │   └── submission/
    └── shared/
        ├── api/
        └── ui/

testgen/
├── model/                      # Product Model
│   ├── entities/
│   ├── repositories/
│   ├── policies/
│   └── use_cases/
├── controller/                 # Product Controller
│   ├── http/
│   ├── sse/
│   └── schemas/
├── harness/                    # Facade vào pipeline AI
│   ├── generation/
│   ├── certification/
│   ├── evaluation/
│   └── judging/
├── infrastructure/
│   ├── llm/
│   ├── persistence/
│   ├── jobs/
│   └── judges/
└── composition/
    └── bootstrap.py
```

Các package `generation`, `certification`, `evaluation` hiện tại được di chuyển
từng bước sau characterization tests. Không big-bang rewrite.

### 2.2. Chỉ có một API sản phẩm

KtoxzJudge hiện có Node platform service và Testcase Generator có FastAPI job
API. Đích v1 dùng FastAPI làm Controller duy nhất. View được giữ lại; hành vi
auth/problem/submission cần thiết từ Node service được port theo use case và
repository. Node service cũ chỉ bị xóa sau khi contract tests đạt parity.

### 2.3. Một nguồn dữ liệu chuẩn

MVP dùng SQLite/WAL sau repository interface, phù hợp chạy local. Metadata không
được vừa nằm trong SQLite của KtoxzJudge vừa nằm trong `status.json` như hai nguồn
độc lập. File/object store chỉ chứa artifact lớn; DB chứa identity, state, version
và hash. Repository interface phải cho phép chuyển sang PostgreSQL về sau.

## 3. State machine

```text
DRAFT
  -> STATEMENT_READY
  -> GENERATION_QUEUED
  -> GENERATING
  -> CERTIFYING
  -> READY | DEGRADED_READY | FAILED | CANCELED
```

`submission_enabled` chỉ true khi:

- suite có trạng thái `READY` hoặc `DEGRADED_READY` theo policy sản phẩm;
- số testcase đạt `minimum_certified_cases` của job;
- checker/validator cần thiết đã được chứng nhận;
- suite đã khóa và có `suite_sha256`;
- suite version vẫn là version đang gắn với Current Chat.

Nếu chưa thỏa, `POST /submissions` phải trả `409 SUITE_NOT_READY`, kể cả khi
frontend bị sửa để bật nút.

## 4. Model dữ liệu tối thiểu

| Aggregate/bảng | Trường chính |
| --- | --- |
| `chats` | id, title, status, active_problem_version_id, active_suite_id, timestamps |
| `chat_messages` | id, chat_id, role, content, ordinal, created_at |
| `problems` | id, current_version_id, created_at |
| `problem_versions` | id, problem_id, statement, limits, checker profile, statement hash |
| `generation_jobs` | id, chat_id, problem_version_id, status, progress, stage, policy version |
| `job_events` | job_id, sequence, event type, stage, percent, message, timestamp |
| `test_suites` | id, problem_version_id, status, case count, quality label, sha256 |
| `testcases` | suite_id, ordinal, input/expected artifact refs, hashes, visibility |
| `submissions` | id, chat_id, suite_id, language, source ref/hash, status, verdict |
| `context_snapshots` | chat_id, problem/suite/prompt/model versions, summary, token budget |
| `artifacts` | id, kind, path/object key, sha256, size, created_at |

Statement, suite và submission đều versioned. Không overwrite suite đã có
submission.

## 5. API contract v1

```text
POST   /v1/chats
GET    /v1/chats?limit=20
GET    /v1/chats/{chat_id}
POST   /v1/chats/{chat_id}/messages

POST   /v1/chats/{chat_id}/generation-jobs
GET    /v1/generation-jobs/{job_id}
GET    /v1/generation-jobs/{job_id}/events       # SSE; hỗ trợ Last-Event-ID
DELETE /v1/generation-jobs/{job_id}

GET    /v1/chats/{chat_id}/suite
POST   /v1/chats/{chat_id}/submissions
GET    /v1/submissions/{submission_id}
GET    /v1/submissions/{submission_id}/events    # SSE
```

`POST /v1/chats` lưu và trả statement ngay; có thể đồng thời tạo job nếu request
đặt `generate_testcases=true`. Response chứa `chat`, `problem_version`, `job` và
`submission_enabled=false`.

Progress dùng event có kiểu, không parse chuỗi log:

```json
{
  "sequence": 17,
  "type": "stage_progress",
  "stage": "reference_certification",
  "completed_units": 2,
  "total_units": 5,
  "percent": 36,
  "message": "Certified 2/5 reference candidates"
}
```

Phần trăm phải monotonic trong một job; reload/reconnect lấy lại event bị thiếu.

## 6. View lấy từ KtoxzJudge

Tái sử dụng typography, màu sắc, statement Markdown/KaTeX, editor, result cards,
auth shell và responsive CSS. Không copy nguyên `PlatformUI.tsx` thành một file
lớn. Tách thành:

### 6.1. Bố cục desktop theo wireframe đã xác nhận

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Header                                                               │
├──────────────┬────────────────────────┬───────────────────────────────┤
│              │                        │ Statement                     │
│ Recently     │ Current Chat           ├───────────────────────────────┤
│ Chat         │                        │ Code editor                   │
│              │                        │                       Submit  │
└──────────────┴────────────────────────┴───────────────────────────────┘
```

- Header chạy toàn chiều rộng và giữ navigation/account/system status.
- Cột trái là Recently Chat, có thể thu gọn bằng control nằm giữa cột trái và
  Current Chat như mũi tên trong wireframe.
- Cột giữa là Current Chat: message, trạng thái AI harness, progress theo stage,
  cảnh báo degraded và composer.
- Cột phải chia dọc: Statement phía trên, Code phía dưới.
- Submit nằm cố định ở cuối Code pane; không thuộc Current Chat và không cuộn
  mất khi code dài.
- Gợi ý grid desktop: `240px minmax(360px, 0.9fr) minmax(520px, 1.25fr)`;
  chiều rộng sidebar sau khi thu gọn còn khoảng 52–64 px.
- Statement và Code có scroll độc lập; Current Chat giữ composer ở đáy.

### 6.2. Hành vi responsive

- Tablet: Recently Chat chuyển thành drawer; Current Chat và workspace chia đôi.
- Mobile: dùng tab `Chat | Statement | Code`; Submit sticky trong tab Code.
- Việc đổi tab/thu sidebar không unmount editor hoặc làm mất source đang nhập.

### 6.3. Component boundaries

- `CurrentChatPage`
- `AppHeader`
- `StatementPane`
- `GenerationProgress`
- `CodeEditorPane`
- `SubmissionGate`
- `SubmissionResult`
- `RecentChats`
- `RecentChatsCollapse`
- `ChatComposer` (placeholder có contract thật)

View state lấy từ server snapshot + SSE. Reload trang không làm mất tiến độ.
Nút Submit đọc trực tiếp `submission_enabled` và `submission_block_reason`.

Recently Chat hiển thị title, trạng thái generation, số test đã chứng nhận,
quality label và `updated_at`; không dùng danh sách recent submissions thay thế.

## 7. Quản lý context cho AI harness

### 7.1. Tách context theo phạm vi

- **System context**: policy, tool contract, prompt/schema version.
- **Problem context**: statement version, parsed test model, checker requirements.
- **Run context**: stage state, certified IDs, feedback và artifact references.
- **Chat context**: message gần đây, pinned facts và rolling summary.
- **Scratch context**: chỉ tồn tại trong một LLM task; không tự động truyền sang
  task khác.

### 7.2. Context envelope có version

Mỗi LLM request lưu envelope gồm `chat_id`, `problem_version_id`, `job_id`,
`stage`, `prompt_version`, `schema_version`, `model`, artifact hashes và token
budget. Nhờ vậy có thể replay và biết chính xác context nào đã sinh ra artifact.

### 7.3. Không nhét toàn bộ lịch sử vào prompt

- Giữ N message gần nhất theo token budget.
- Giữ pinned facts có cấu trúc: input format, constraints, checker semantics.
- Rolling summary được version hóa và có provenance.
- Source/log/report lớn lưu thành artifact; prompt chỉ nhận đoạn được retrieval
  theo stage.
- Stage generation không tự thấy scratch reasoning của stage trước.
- Hidden testcase và expected output không được đưa vào chat assistant dành cho
  người nộp bài.

### 7.4. Idempotency và chống context chéo

- Mọi write API nhận `Idempotency-Key`.
- Event có sequence tăng dần.
- Job luôn khóa `problem_version_id`; sửa statement tạo version/job mới.
- Cache key gồm statement hash + policy/prompt/schema/model/runtime versions.
- Không dùng đường dẫn “latest” làm identity nghiệp vụ.

## 8. Kế hoạch triển khai theo phase

### Phase 0 — Baseline và inventory

- Đóng băng contract CLI/API/UI hiện tại bằng characterization tests.
- Lập import graph và đánh dấu legacy facade.
- Chụp baseline: 305 test Python hiện tại, KtoxzJudge build/typecheck/service tests.
- Không di chuyển file khi chưa có test bảo vệ.

**Gate:** cả hai repo build/test sạch; có danh sách endpoint và artifact invariant.

### Phase 1 — MVC skeleton và persistence

- Tạo Model entities/repository ports/use cases.
- Tạo SQLite migrations cho chat/problem version/job/event/suite.
- Đưa FastAPI route hiện tại vào controller mỏng.
- Giữ CLI hoạt động qua cùng application facade.

**Gate:** dependency tests đảm bảo Model không import FastAPI/React/subprocess;
API job cũ vẫn pass.

### Phase 2 — Typed progress và background generation

- Thêm `ProgressEventPort` vào harness.
- Persist job snapshot + ordered events.
- Thêm SSE, reconnect và cancel idempotent.
- Không dùng việc tail/parse log làm nguồn progress chính.

**Gate:** integration test create chat -> statement trả ngay -> events monotonic ->
suite terminal; restart API không làm job đang chạy bị báo thành công giả.

### Phase 3 — KtoxzJudge View

- Chuyển frontend cần thiết vào `apps/web`.
- Tách `PlatformUI.tsx` theo feature.
- Kết nối Current Chat, StatementPane, progress và Recently Chat.
- Ảnh UI cần được gửi lại vì attachment hiện tại chỉ là khung đen.

**Gate:** component tests + browser flow; reload giữa generation vẫn phục hồi UI.

### Phase 4 — Suite publication và submit gate

- Import certified suite theo transaction và kiểm `suite_sha256`.
- Implement readiness policy phía backend.
- Nối submit/judge/result từ KtoxzJudge qua suite version bất biến.
- Hidden input/expected không xuất hiện trong response người dùng.

**Gate:** submit trước readiness trả 409; sau readiness chạy được; thay statement
không làm submission cũ đổi suite.

### Phase 5 — Current Chat và context manager

- Lưu message và rolling summary.
- Thêm context envelope, artifact retrieval và token budgeting.
- Chat composer ban đầu có thể chỉ lưu/echo trạng thái, nhưng contract không phải
  placeholder khó thay thế.

**Gate:** replay cùng context version tạo request tương đương; không rò hidden
tests; context của hai chat không trộn nhau.

### Phase 6 — Cleanup legacy

- Xóa Node platform routes đã được port sau parity tests.
- Xóa facade Python trùng lặp sau import map tests.
- Chuẩn hóa config, error envelope, logging, naming và docs.
- Chạy full unit/integration/e2e và một smoke generation thực.

**Gate:** không còn hai nguồn truth cho job/suite; không còn View gọi trực tiếp
harness; CLI, API và UI đều dùng cùng use cases.

## 9. Tiêu chí hoàn tất v1.0

- Statement xuất hiện mà không chờ LLM.
- Progress có stage rõ ràng, reload-safe và không giảm ngược.
- Submit không thể bypass trước khi suite đủ và đã lock.
- Recently Chat là dữ liệu chat thật.
- Degraded suite vẫn có testcase nhưng hiển thị nhãn và lý do; policy quyết định
  có cho submit hay không.
- Mọi suite/submission truy ngược được statement, prompt/schema/model/runtime và
  artifact hash.
- Không có source/test không tin cậy chạy trực tiếp trên host.
- Python tests, frontend typecheck/build, service tests và e2e đều pass.

## 10. Việc không làm trong nhánh chuẩn bị

- Không rewrite toàn bộ pipeline một lần.
- Không đưa microservice/message broker vào MVP.
- Không copy Node backend như một Controller thứ hai.
- Không để frontend quyết định chất lượng suite.
- Không dùng raw chat history hoặc toàn bộ artifact làm context mặc định.
