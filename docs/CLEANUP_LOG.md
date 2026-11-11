# Cleanup log

## Snapshot trước cleanup

- Branch: `cleanup/plan-v1`
- Commit: `91dbe48` (`wip: snapshot before cleanup`)
- Toàn bộ working tree ban đầu đã được snapshot trước khi thay đổi.

## Bước 0 — Bị chặn bởi thay đổi parity không chỉ mang tính additive

### Môi trường và lệnh test

- Môi trường local: Windows, Python 3.12.10, pytest 9.1.1.
- Lệnh baseline yêu cầu: `python -m pytest -q -p no:cacheprovider`.
- Lần chạy nguyên bản gặp lỗi setup do pytest không thể tạo thư mục tạm bên
  trong thư mục temp của Windows sandbox. Khi chuyển pytest basetemp vào
  `.test-tmp`, `tests/test_admin_chat_archive.py::test_admin_sees_other_users_statement_tests_and_messages`
  bị treo trong thân test và full suite không hoàn tất; lần chạy này đã được
  dừng thủ công sau khi không có tiến triển.
- Lệnh test mục tiêu (với pytest basetemp trong workspace):
  `python -m pytest -q -p no:cacheprovider tests/test_refactor_parity.py tests/test_test_model_specs.py tests/test_pipeline.py::PipelineTests::test_sample_validators tests/test_experiment.py tests/test_experiment_summary.py --basetemp .test-tmp/pytest-step0-targeted-20261104`
- Kết quả mục tiêu: **29 passed, 5 failed**.
- Hai test bắt buộc `tests/test_experiment.py` và
  `tests/test_experiment_summary.py` đều pass trong lượt mục tiêu.

### Test fail

1. `tests/test_refactor_parity.py::test_report_and_artifact_parity[basic]`
2. `tests/test_refactor_parity.py::test_report_and_artifact_parity[holdout]`
3. `tests/test_refactor_parity.py::test_report_and_artifact_parity[repair]`
4. `tests/test_test_model_specs.py::TestModelSpecTests::test_generated_special_checker_is_never_executed`
   — lỗi cleanup của `TemporaryDirectory` trong Windows sandbox, không phải
   assertion sản phẩm.
5. `tests/test_test_model_specs.py::TestModelSpecTests::test_pipeline_applies_generated_specs_before_execution`
   — `DockerJudge.apply_sandbox_spec` nhận trực tiếp sandbox spec được sinh với
   `time_limit_seconds=3`, nên `run_timeout_seconds` là `3.0`; assertion cũ kỳ
   vọng `5`. Nguồn của `3.0` đã xác định là chính payload test-model trong test,
   không phải `config/sandbox.json` hay metadata máy.

`tests/test_pipeline.py::PipelineTests::test_sample_validators` pass trên máy
này vì các validator mẫu đang tồn tại. Chưa sửa test vì bước bị dừng theo điều
kiện parity bên dưới.

### Toàn bộ khác biệt additive giữa golden cũ và output hiện tại

Các đường dẫn dưới đây được so sánh đệ quy trên output đã normalize bởi helper
`run` của `tests/test_refactor_parity.py`. Không thấy khóa bị xóa hoặc giá trị
verdict/metric hiện hữu bị đổi.

#### `basic`

- `artifacts.executions-llm.jsonl[0].memory_kb`
- `artifacts.executions-llm.jsonl[1].memory_kb`
- `artifacts.executions-llm.jsonl[2].memory_kb`
- `artifacts.iteration-0.json.dynamic_case_quota.fixed`
- `artifacts.iteration-0.json.llm_metrics.negative_killed_resource`
- `artifacts.iteration-0.json.llm_metrics.positive_resource_failures`
- `artifacts.iteration-0.json.llm_metrics.verdict_counts`
- `artifacts.iteration-0.json.verdicts.ac1.memory_kb`
- `artifacts.iteration-0.json.verdicts.ac2.memory_kb`
- `artifacts.iteration-0.json.verdicts.wa1.memory_kb`
- `artifacts.report.json.degradation_reasons`
- `artifacts.report.json.llm_metrics.negative_killed_resource`
- `artifacts.report.json.llm_metrics.positive_resource_failures`
- `artifacts.report.json.llm_metrics.verdict_counts`
- `artifacts.report.json.llm_verdicts.ac1.memory_kb`
- `artifacts.report.json.llm_verdicts.ac2.memory_kb`
- `artifacts.report.json.llm_verdicts.wa1.memory_kb`
- `artifacts.report.json.oracle_status`
- `artifacts.report.json.quality_status`
- `report.degradation_reasons`
- `report.llm_metrics.negative_killed_resource`
- `report.llm_metrics.positive_resource_failures`
- `report.llm_metrics.verdict_counts`
- `report.llm_verdicts.ac1.memory_kb`
- `report.llm_verdicts.ac2.memory_kb`
- `report.llm_verdicts.wa1.memory_kb`
- `report.oracle_status`
- `report.quality_status`

#### `holdout`

- `artifacts.executions-holdout.jsonl[0].memory_kb`
- `artifacts.executions-llm.jsonl[0..5].memory_kb`
- `artifacts.iteration-0.json.dynamic_case_quota.fixed`
- `artifacts.iteration-0.json.llm_metrics.negative_killed_resource`
- `artifacts.iteration-0.json.llm_metrics.positive_resource_failures`
- `artifacts.iteration-0.json.llm_metrics.verdict_counts`
- `artifacts.iteration-0.json.verdicts.ac1.memory_kb`
- `artifacts.iteration-0.json.verdicts.ac2.memory_kb`
- `artifacts.iteration-0.json.verdicts.wa1.memory_kb`
- `artifacts.iteration-0.json.verdicts.wa2.memory_kb`
- `artifacts.iteration-0.json.verdicts.wa3.memory_kb`
- `artifacts.iteration-0.json.verdicts.wa4.memory_kb`
- `artifacts.report.json.degradation_reasons`
- `artifacts.report.json.llm_holdout_metrics.negative_killed_resource`
- `artifacts.report.json.llm_holdout_metrics.positive_resource_failures`
- `artifacts.report.json.llm_holdout_metrics.verdict_counts`
- `artifacts.report.json.llm_holdout_verdicts.wa5.memory_kb`
- `artifacts.report.json.llm_metrics.negative_killed_resource`
- `artifacts.report.json.llm_metrics.positive_resource_failures`
- `artifacts.report.json.llm_metrics.verdict_counts`
- `artifacts.report.json.llm_verdicts.ac1.memory_kb`
- `artifacts.report.json.llm_verdicts.ac2.memory_kb`
- `artifacts.report.json.llm_verdicts.wa1.memory_kb`
- `artifacts.report.json.llm_verdicts.wa2.memory_kb`
- `artifacts.report.json.llm_verdicts.wa3.memory_kb`
- `artifacts.report.json.llm_verdicts.wa4.memory_kb`
- `artifacts.report.json.oracle_status`
- `artifacts.report.json.quality_status`
- `report.degradation_reasons`
- `report.llm_holdout_metrics.negative_killed_resource`
- `report.llm_holdout_metrics.positive_resource_failures`
- `report.llm_holdout_metrics.verdict_counts`
- `report.llm_holdout_verdicts.wa5.memory_kb`
- `report.llm_metrics.negative_killed_resource`
- `report.llm_metrics.positive_resource_failures`
- `report.llm_metrics.verdict_counts`
- `report.llm_verdicts.ac1.memory_kb`
- `report.llm_verdicts.ac2.memory_kb`
- `report.llm_verdicts.wa1.memory_kb`
- `report.llm_verdicts.wa2.memory_kb`
- `report.llm_verdicts.wa3.memory_kb`
- `report.llm_verdicts.wa4.memory_kb`
- `report.oracle_status`
- `report.quality_status`

#### `repair`

- `artifacts.executions-llm.jsonl[0..4].memory_kb`
- `artifacts.iteration-0.json.dynamic_case_quota.fixed`
- `artifacts.iteration-0.json.llm_metrics.negative_killed_resource`
- `artifacts.iteration-0.json.llm_metrics.positive_resource_failures`
- `artifacts.iteration-0.json.llm_metrics.verdict_counts`
- `artifacts.iteration-0.json.verdicts.ac1.memory_kb`
- `artifacts.iteration-0.json.verdicts.ac2.memory_kb`
- `artifacts.iteration-0.json.verdicts.wa1.memory_kb`
- `artifacts.report.json.degradation_reasons`
- `artifacts.report.json.llm_metrics.negative_killed_resource`
- `artifacts.report.json.llm_metrics.positive_resource_failures`
- `artifacts.report.json.llm_metrics.verdict_counts`
- `artifacts.report.json.llm_verdicts.ac1.memory_kb`
- `artifacts.report.json.llm_verdicts.ac2.memory_kb`
- `artifacts.report.json.llm_verdicts.wa1.memory_kb`
- `artifacts.report.json.oracle_status`
- `artifacts.report.json.quality_status`
- `report.degradation_reasons`
- `report.llm_metrics.negative_killed_resource`
- `report.llm_metrics.positive_resource_failures`
- `report.llm_metrics.verdict_counts`
- `report.llm_verdicts.ac1.memory_kb`
- `report.llm_verdicts.ac2.memory_kb`
- `report.llm_verdicts.wa1.memory_kb`
- `report.oracle_status`
- `report.quality_status`

### Blocker bắt buộc dừng

Golden `repair` có 5 dòng trong `artifacts.executions-llm.jsonl`, còn output
hiện tại có 6 dòng. Dòng mới là:

```json
{"actual":"2.000\n","case_id":"fixture_i0_002","expected":"1.000\n","input":"repaired\n","label":"candidate_wa","memory_kb":null,"solution_id":"wa1","stderr":"","verdict":"WA"}
```

Đây là lần thực thi `wa1` trên case repaired thứ hai; do đó không phải chỉ là
thêm khóa schema. Theo chỉ dẫn Bước 0 (“nếu có giá trị nào đổi ... thì dừng lại
và báo cáo, không được ghi đè”), không fixture nào được regenerate và chưa có
thay đổi sản phẩm/test nào được thực hiện. Bước V và các Bước 1–10 chưa chạy.

### File đổi và thống kê dòng

- `docs/CLEANUP_LOG.md`: file mới, **180 dòng thêm, 0 dòng bớt**.

### Ngoại lệ/quyết định

- Không ghi đè golden vì số execution của scenario `repair` thay đổi.
- Không dùng máy KHOI vì Bước V chỉ được làm sau khi Bước 0 hoàn tất.
- Không xóa bất kỳ dữ liệu, temp directory, output, log, database hoặc
  container nào.

## Bước 0 — Hoàn tất theo quyết định reviewer ngày 2026-11-04

Reviewer đã chấp nhận dòng execution thứ sáu của scenario `repair` và cho phép
tiếp tục sau commit `804c150`. Câu xác nhận bắt buộc: **chấp nhận theo quyết
định reviewer bước 0.1**.

### Golden parity được regenerate

Thêm `scripts/regenerate_parity_fixtures.py`. Script gọi trực tiếp helper
`run()` trong `tests/test_refactor_parity.py`, bỏ ba khóa mà test tự chèn
(`quality_status`, `degradation_reasons`, `oracle_status`), rồi ghi lại ba
fixture bằng JSON ổn định.

| Scenario | `executions-llm.jsonl` cũ | mới | Quyết định |
|---|---:|---:|---|
| `basic` | 3 | 3 | chỉ bổ sung khóa schema |
| `holdout` | 6 | 6 | chỉ bổ sung khóa schema |
| `repair` | 5 | 6 | chấp nhận theo quyết định reviewer bước 0.1 |

Verdict giết mutant, danh sách testcase, metric và `iterations_used` không đổi.
Dòng thứ sáu chỉ là log kết quả `wa1` trên case thứ hai trong cùng batch sau
khi `wa1` đã bị giết bởi case đầu tiên.

### Sandbox timeout và các test WIP chưa đồng bộ

- Kỳ vọng `run_timeout_seconds` được đổi từ `5` sang `3.0`. Giá trị `3.0` đến
  trực tiếp từ test-model payload và khớp hành vi snapshot: giới hạn đề được áp
  dụng nguyên giá trị, không còn hệ số dư `ceil(time_limit * 1.5)`.
- Đây là thay đổi hành vi có chủ đích đã có trong snapshot WIP, không phát sinh
  từ cleanup. Cảnh báo: bỏ hệ số dư có thể làm reference Python chậm bị TLE ở
  đề có time limit chặt.
- Hai test gọi private `DockerJudge._run` được cập nhật theo tuple sáu phần tử
  của snapshot (`oom_killed`, `memory_kb` được thêm). Assertion về stdin UTF-8,
  timeout hạ tầng và cleanup container vẫn giữ nguyên; test còn xác nhận hai
  giá trị telemetry mới.

### Chuẩn hóa temp trên Windows sandbox

- Thêm `tests/conftest.py` để `tempfile` của stdlib dùng
  `.test-tmp/python-temp`, vì `--basetemp` chỉ điều khiển pytest `tmp_path` và
  không đổi thư mục của `TemporaryDirectory`.
- Hai test test-model dùng `TemporaryDirectory` trong `.test-tmp` với
  `ignore_cleanup_errors=True` để cleanup của Windows sandbox không che kết quả
  assertion.
- Các test online-judge truyền `JudgeOperationManager` với database trong
  `tmp_path`, thay vì để router tạo database trong system temp.

### Stack trace test treo và skip có điều kiện

Lệnh chẩn đoán:

```text
python -X faulthandler -c "import faulthandler,pytest; faulthandler.dump_traceback_later(60); ... pytest.main([...])"
```

Các frame quyết định của stack trace sau 60 giây:

```text
Thread AnyIO:
  socket.py:295 in accept
  socket.py:627 in _fallback_socketpair
  asyncio/proactor_events.py:787 in _make_self_pipe
  asyncio/windows_events.py:316 in __init__
  anyio/_backends/_asyncio.py:2547 in run
  anyio/from_thread.py:538 in run_blocking_portal

Main thread:
  concurrent/futures/_base.py:451 in result
  anyio/from_thread.py:554 in start_blocking_portal
  starlette/testclient.py:559 in __enter__
  tests/test_admin_chat_archive.py:45
```

Test bị kẹt trước request đầu tiên, khi Windows asyncio tạo socketpair cho
`TestClient`; logic admin archive chưa được gọi. Cùng hiện tượng xảy ra với các
module online-judge dùng `TestClient`. Vì vậy bảy test này được skip chỉ trên
Windows với reason đầy đủ; chúng vẫn chạy trên Linux/KHOI:

- 1 test trong `tests/test_admin_chat_archive.py`;
- 3 test trong `tests/test_online_judge_api.py`;
- 3 test trong `tests/test_online_judge_operations.py`.

Skip thứ tám là `NativeJudgeLinuxSmokeTests` có sẵn từ trước với reason
`Kaggle native judge is Linux-only`.

### Kết quả pytest chính thức

Lệnh:

```text
python -m pytest -q -p no:cacheprovider --basetemp .test-tmp/pytest-step0-firstfail4
```

Kết quả: **352 passed, 8 skipped, 0 failed, 42 subtests passed** trong 17.48s.
Hai file bắt buộc `tests/test_experiment.py` và
`tests/test_experiment_summary.py` đều pass. Có 6 warning: một
StarletteDeprecationWarning và năm PytestUnhandledThreadExceptionWarning do
thread daemon `judge-operations` còn thức sau khi test đã xóa temp database;
không có warning nào làm fail test. Vấn đề lifecycle này không được mở rộng sửa
trong Bước 0.

### File đổi và thống kê dòng

- `docs/cleanup-plan-chatgpt.md`: +55/-0 (quyết định reviewer do người dùng thêm).
- `scripts/regenerate_parity_fixtures.py`: +45/-0.
- `tests/fixtures/refactor/basic.json`: +103/-60.
- `tests/fixtures/refactor/holdout.json`: +153/-75.
- `tests/fixtures/refactor/repair.json`: +118/-62.
- `tests/conftest.py`: +13/-0.
- `tests/test_admin_chat_archive.py`: +9/-0.
- `tests/test_online_judge_api.py`: +46/-22.
- `tests/test_online_judge_operations.py`: +11/-0.
- `tests/test_retrying_judge.py`: +10/-4.
- `tests/test_test_model_specs.py`: +6/-3.
- `docs/CLEANUP_LOG.md`: +124/-0.

### Quyết định/ngoại lệ

- Reviewer cho phép regenerate cả ba golden và chấp nhận execution log thứ sáu.
- `test_sample_validators` pass vì hai validator mẫu tồn tại trên máy này; không
  cần skip và không tạo validator giả.
- Full suite Windows dùng skip có điều kiện cho giới hạn socketpair đã có stack
  trace; coverage tương ứng phải được kiểm lại trên Linux ở Bước V.

## Bước V — Kiểm chứng CH2 lần đầu trên KHOI (commit `7a0cadb`)

### V.1 Khảo sát chỉ đọc

- Máy: `KHOI@100.102.185.58`.
- Hệ điều hành: Microsoft Windows 11 Pro `10.0.26200`, 64-bit.
- Python hệ thống: `3.11.9`.
- Docker: `29.8.0 linux`.
- Ollama có sẵn: `beam:cloud`, `gemma4:31b-cloud`.
- Dung lượng trống: C: 14.53 GB; H: 895.96 GB; I: 11.49 GB;
  W: 1.58 GB.
- Container đang chạy trước kiểm chứng:
  - `telesale-sudocode2026-langmem-worker-1`
  - `telesale-backend`
  - `telesale-ai`
  - `telesale-sudocode2026-mcp-memory-1`
  - `telesale-sudocode2026-mcp-catalog-1`
  - `telesale-sudocode2026-mcp-order-1`
  - `telesale_postgres`
  - `telesale_redis`

### V.2 Chuẩn bị bản sao cô lập

- Người dùng xác nhận rõ cho phép truyền repository sang KHOI.
- Dùng `git archive --format=zip HEAD` từ commit `7a0cadb`; archive 65,083,607
  byte được truyền tới `C:\Users\KHOI\ftg-verify\source-7a0cadb.zip`.
- Code được giải nén vào `C:\Users\KHOI\ftg-verify\code`; commit được ghi ở
  `source-commit.txt`. Không dùng hoặc sửa repo đang phục vụ trên KHOI.
- Venv riêng: `C:\Users\KHOI\ftg-verify\.venv`, Python 3.11.9.
- `pip install -r requirements-dev.txt` thành công. Full test trên môi trường
  sạch ban đầu lỗi collection ở ba module `TestClient` vì Starlette mới yêu
  cầu `httpx2` nhưng dependency này không có trong `requirements-dev.txt`.
  Cài thêm `httpx2==2.16.0` **chỉ trong venv kiểm chứng**; đây là ngoại lệ môi
  trường cần được xử lý trong repo ở bước sau, không cài vào Python hệ thống.
- Oracle `p00242` trong `data/problems` không được Git track. Không truyền thêm
  payload untracked. Bản archive đã duyệt có cùng 42 file oracle và thêm
  `executions.jsonl` tại
  `output-gemma4/holdout-50-20261029-110633-441/problems/p00242/oracle`;
  copy nội bộ 43 file này sang `data/problems/p00242/oracle` trong bản sao.

### V.3 Unit test trên Windows/Docker Linux thật

Lệnh:

```text
C:\Users\KHOI\ftg-verify\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp .test-tmp/pytest-stepV-initial-3
```

Kết quả cuối: **352 passed, 8 skipped, 0 failed, 42 subtests passed** trong
28.02s; bằng baseline Bước 0 về số pass/skip. Có 6
`PytestUnhandledThreadExceptionWarning` do thread daemon `judge-operations`
còn truy cập temp database sau cleanup, giống vấn đề đã ghi ở Bước 0.

### V.4 Lệnh smoke test

Arm tạm được tạo trong `C:\Users\KHOI\ftg-verify\tmp-arms`. Cả hai dùng
`gemma4:31b-cloud`, `iterations=1`, `cases_per_round=5` và frozen directory
`output/experiments/verify-frozen`; `verify-replay` khác duy nhất ở `arm_id`
và `frozen_mode="replay"`.

```text
C:\Users\KHOI\ftg-verify\.venv\Scripts\python.exe scripts/experiment_testgen_models.py run --name verify --arms C:\Users\KHOI\ftg-verify\tmp-arms\verify-ref.json C:\Users\KHOI\ftg-verify\tmp-arms\verify-replay.json --problems p00242 --oracle --oracle-limit 10 --judge local
C:\Users\KHOI\ftg-verify\.venv\Scripts\python.exe scripts/experiment_testgen_models.py summarize --name verify --baseline-arm verify-ref --k 5 --bootstrap 200
```

Kết quả lệnh: `RUN_EXIT=0`, `SUMMARY_EXIT=0`.

### V.5 Bảng tiêu chí

| # | Kết quả | Bằng chứng |
|---:|:---:|---|
| 1 | **Đạt** | Cả hai `report.json` tồn tại. `verify-ref` returncode 0, 167.578s; `verify-replay` returncode 0, 75.547s. |
| 2 | **Không đạt** | Frozen file có 5 dòng: `build_test_model` ×1, `generate_solutions` ×1, `generate_validator` ×3; thiếu `generate_mutants`. |
| 3 | **Đạt** | Replay: `live_misses=0`, `replayed=5`, `recorded=0`. |
| 4 | **Không đạt** | Cả 5 code call đều `source=frozen_replay`, nhưng không có test-side call `source=live`. Pipeline dừng trước sinh test do validator semantic audit không đạt. |
| 5 | **Đạt theo comparator hiện tại** | `p00242` nằm trong `comparable_problems`, `excluded_problems={}`. Hai fingerprint đều `e3b0c44298fc1c14`; đây là fingerprint pool rỗng vì chưa sinh mutant. Suite SHA-256 hai arm cùng `58116bd32d6beca2e81ca7bc4449a1df6e5cfbe1d799f5c04e2936f8175df19a`. |
| 6 | **Không đạt** | `oracle_status=failed`; `oracle_labels` không có/null ở cả hai report. Suite chỉ có 1 official sample nên `TNR@5` là `—`; `summary.md` có ghi chú đề ít hơn k case bị loại khỏi chỉ số. |
| 7 | **Đạt** | `provenance.model.backend="experiment"`; arm ID lần lượt `verify-ref`, `verify-replay`. |
| 8 | **Đạt** | `run-config.json` của cả hai có `experiment.arm.budget.iterations=1`, `cases_per_round=5`. |
| 9 | **Đạt** | Sau smoke test vẫn đúng tám container telesale ở V.1; không có container testgen còn chạy, service/port hiện có không bị thay đổi. |

Nguyên nhân gốc của các tiêu chí 2, 4 và 6: cả ba validator do code-side model
sinh (bản đầu và hai replacement) không vượt semantic audit. Pipeline kết thúc
với `quality_status=degraded`, `stop_reason=degraded_official_samples`, chỉ giữ
1 official sample. Theo quy tắc Bước V, không sửa vùng cấm để làm smoke test
đạt; ghi bằng chứng và chuyển tiếp kế hoạch.

### Bằng chứng bắt buộc khi tiêu chí 4 không đạt

20 dòng cuối `run.log` của cả hai arm giống nhau ở phần kết luận:

```text
ds": [],
    "uncovered_critical": [
      "eq_no_match",
      "eq_many_matches",
      "dec_freq_tie",
      "dec_freq_diff"
    ],
    "uncovered_normal": [
      "eq_single_match",
      "bound_n_min",
      "bound_n_max",
      "bound_word_len_max",
      "scenario_multi_line",
      "format_spaces"
    ]
  },
  "stop_reason": "degraded_official_samples",
  "oracle_metrics": null
}
```

Các dòng `llm-calls.jsonl` liên quan của `verify-replay` (rút gọn các trường
không liên quan):

```json
{"seq":1,"side":"code","task_type":"build_test_model","source":"frozen_replay","outcome":"replayed","ordinal":0,"prompt_changed":false}
{"seq":2,"side":"code","task_type":"generate_solutions","source":"frozen_replay","outcome":"replayed","ordinal":0,"prompt_changed":false}
{"seq":3,"side":"code","task_type":"generate_validator","source":"frozen_replay","outcome":"replayed","ordinal":0,"prompt_changed":false}
{"seq":4,"side":"code","task_type":"generate_validator","source":"frozen_replay","outcome":"replayed","ordinal":1,"prompt_changed":false}
{"seq":5,"side":"code","task_type":"generate_validator","source":"frozen_replay","outcome":"replayed","ordinal":2,"prompt_changed":false}
```

Không có dòng `side="test"`; đây chính là phần không đạt của tiêu chí 4.

### Đính kèm `summary.md`

```markdown
# verify — so sánh mô hình sinh test

Bài so sánh được: **1/1**. Khoảng tin cậy 95% bootstrap (200 lần, lấy mẫu lại theo đề, trung bình replicate trước).

## Theo nhánh (%)

| Nhánh | TNR CodeNet | TPR CodeNet | TNR@5 | TNR mutant kín | Input hợp lệ | Output chứng nhận | Trùng | Gọi LLM lỗi | JSON retry |
|---|---|---|---|---|---|---|---|---|---|
| verify-ref | — | — | — | — | 100.0 | 100.0 | 0.0 | — | — |
| verify-replay | — | — | — | — | 100.0 | 100.0 | 0.0 | — | — |

## Chi phí

| Nhánh | Số test | Thời gian LLM test (s/đề) | Token sinh (đề) |
|---|---|---|
| verify-ref | 1.0 | 0.0 | 0.0 |
| verify-replay | 1.0 | 0.0 | 0.0 |

## Chênh lệch ghép cặp so với baseline (điểm %)

| Nhánh | Chỉ số | Δ trung bình [CI95] | thắng/hòa/thua |
|---|---|---|---|
| verify-replay − verify-ref | tnr_oracle | — | 0/0/0 |
| verify-replay − verify-ref | tpr_oracle | — | 0/0/0 |
| verify-replay − verify-ref | valid_input_rate | 0.0 | 0/1/0 |
| verify-replay − verify-ref | certified_output_rate | 0.0 | 0/1/0 |
| verify-replay − verify-ref | tnr_oracle_at_5 | — | 0/0/0 |

Ghi chú: tỷ lệ phễu tính trên mỗi lần đề xuất (input sửa lại được đề xuất lại sẽ được đếm lại). TNR@k cắt bộ test về k case đầu theo thứ tự suite; đề có ít hơn k case bị bỏ khỏi chỉ số đó.
```

### Đính kèm `verify-ref/experiment-summary.json`

```json
{
  "arm_id": "verify-ref",
  "replicate": 0,
  "call_log": "llm-calls.jsonl",
  "by_side": {
    "code": {"calls": 5, "failed": 0, "latency_seconds": 30.875, "completion_tokens": 6864}
  },
  "by_task_outcome": [
    {"side": "code", "task_type": "build_test_model", "outcome": "repaired", "calls": 1, "latency_seconds": 6.782, "prompt_tokens": 1100, "completion_tokens": 1055},
    {"side": "code", "task_type": "generate_solutions", "outcome": "repaired", "calls": 1, "latency_seconds": 8.782, "prompt_tokens": 1664, "completion_tokens": 1649},
    {"side": "code", "task_type": "generate_validator", "outcome": "repaired", "calls": 3, "latency_seconds": 15.311, "prompt_tokens": 8508, "completion_tokens": 4160}
  ],
  "frozen": {
    "directory": "C:\\Users\\KHOI\\ftg-verify\\code\\output\\experiments\\verify-frozen\\p00242",
    "mode": "replay_or_record",
    "code_model": "gemma4:31b-cloud",
    "replayed": 0,
    "recorded": 5,
    "live_misses": 0,
    "prompt_changed": 0,
    "replayed_errors": 0,
    "calls_by_task": {"build_test_model": 1, "generate_solutions": 1, "generate_validator": 3}
  }
}
```

### Đính kèm `verify-replay/experiment-summary.json`

```json
{
  "arm_id": "verify-replay",
  "replicate": 0,
  "call_log": "llm-calls.jsonl",
  "by_side": {
    "code": {"calls": 5, "failed": 0, "latency_seconds": 0.0, "completion_tokens": 0}
  },
  "by_task_outcome": [
    {"side": "code", "task_type": "build_test_model", "outcome": "replayed", "calls": 1, "latency_seconds": 0.0, "prompt_tokens": 0, "completion_tokens": 0},
    {"side": "code", "task_type": "generate_solutions", "outcome": "replayed", "calls": 1, "latency_seconds": 0.0, "prompt_tokens": 0, "completion_tokens": 0},
    {"side": "code", "task_type": "generate_validator", "outcome": "replayed", "calls": 3, "latency_seconds": 0.0, "prompt_tokens": 0, "completion_tokens": 0}
  ],
  "frozen": {
    "directory": "C:\\Users\\KHOI\\ftg-verify\\code\\output\\experiments\\verify-frozen\\p00242",
    "mode": "replay",
    "code_model": "gemma4:31b-cloud",
    "replayed": 5,
    "recorded": 0,
    "live_misses": 0,
    "prompt_changed": 0,
    "replayed_errors": 0,
    "calls_by_task": {"build_test_model": 1, "generate_solutions": 1, "generate_validator": 3}
  }
}
```

### File đổi và thống kê dòng

- `docs/CLEANUP_LOG.md`: +223/-0.
- Không commit `output/`, oracle copy, arm tạm hoặc artifact từ KHOI.

## Bước V.4b — Kiểm chứng lại nhánh sinh test sau review lần đầu

### Sửa comparator của reviewer

Hai file do reviewer sửa được commit nguyên trạng ở commit `691bd7c`
(`review(step V): exclude problems degraded before test generation`):

- `scripts/experiment_testgen_models.py` loại bài nếu arm thành công nhưng
  không có test-side call hoặc pool mutant rỗng;
- `tests/test_experiment_summary.py` thêm regression test tương ứng.

Lệnh kiểm tra mục tiêu:

```text
python -m pytest -q -p no:cacheprovider tests/test_experiment.py tests/test_experiment_summary.py
```

Kết quả: **22 passed, 0 failed**.

### Nguyên nhân thật của lần `verify` đầu

`report.json` của `verify-ref/p00242` ghi chính xác:

```json
{
  "quality_status": "degraded",
  "stop_reason": "degraded_official_samples",
  "oracle_status": "failed",
  "degradation_reasons": [
    {
      "stage": "generation",
      "error_type": "RuntimeError",
      "message": "Generated validator mismatched semantic probes: Line length within 1024 characters (expected PASS, got RE)"
    },
    {
      "stage": "oracle",
      "error_type": "ValueError",
      "message": "Source hash mismatch: s563727636"
    }
  ]
}
```

Vì vậy `oracle_status=failed` do **source hash mismatch**, không phải do suite
chỉ có một case. Việc suite chỉ còn một official sample là hệ quả riêng của
validator semantic audit thất bại.

### Chọn bài và chuẩn bị oracle cho `verify2`

Ứng viên đầu tiên là `p02768`: difficulty `easy`, checker `TOKEN`, có 2 sample,
và archive của run đã duyệt có oracle hoàn tất. Chỉ cần thử một bài vì ứng viên
này vượt audit và đi hết nhánh sinh test.

Oracle được copy nội bộ trong bản sao cô lập trên KHOI. Khi giải nén archive
trên Windows, 30/40 source bị đổi LF thành CRLF nên không còn khớp manifest.
Kiểm tra trước khi sửa cho thấy cả 30/30 file sai đều khớp SHA-256 sau khi đổi
CRLF về LF. Chỉ bản copy
`C:\Users\KHOI\ftg-verify\code\data\problems\p02768\oracle` được chuẩn hóa;
sau đó manifest đạt **40/40, 0 hash sai**. Archive nguồn và repository local
không bị sửa.

Hai arm tạm `verify2-ref` và `verify2-replay` dùng frozen directory mới
`output/experiments/verify2-frozen`, `iterations=1`, `cases_per_round=5`.
Lệnh chạy:

```text
C:\Users\KHOI\ftg-verify\.venv\Scripts\python.exe scripts\experiment_testgen_models.py run --name verify2 --arms C:\Users\KHOI\ftg-verify\tmp-arms\verify2-ref.json C:\Users\KHOI\ftg-verify\tmp-arms\verify2-replay.json --problems p02768 --oracle --oracle-limit 10 --judge local
C:\Users\KHOI\ftg-verify\.venv\Scripts\python.exe scripts\experiment_testgen_models.py summarize --name verify2 --baseline-arm verify2-ref --k 5 --bootstrap 200
```

Kết quả: run exit 0; summarize ghi `1 comparable / 1 problems`.

### Tỷ lệ validator trượt semantic audit

| Lượt | Bài | Số lần sinh validator | Audit | `stop_reason` |
|---|---|---:|---|---|
| V lần đầu | `p00242` | 3 | Trượt cả 3 | `degraded_official_samples` |
| V.4b | `p02768` | 1 | Đạt | `iteration_limit` |

- Theo bài trên toàn bộ smoke verification: **1/2 = 50%** bài trượt audit.
- Theo validator artifact: **3/4 = 75%** artifact trượt audit.
- Riêng cohort retry V.4b: **0/1 = 0%** bài trượt; không cần thử `p02685` hoặc
  `p02781`.

Đây là số liệu cần theo dõi cho CH2: validator là phía cố định, nên bài trượt
sẽ bị loại khỏi so sánh với mọi test model và làm giảm cohort hữu hiệu.

### Chấm lại 9 tiêu chí trên `p02768`

| # | Kết quả | Bằng chứng |
|---:|:---:|---|
| 1 | **Đạt** | Cả hai có `report.json`; returncode cùng 0. Reference 401.297s, replay 299.125s. |
| 2 | **Đạt** | `verify2-frozen/p02768/code-responses.jsonl` có 5 dòng: `build_test_model` ×1, `generate_solutions` ×1, `generate_validator` ×1, `generate_mutants` ×2. |
| 3 | **Đạt** | Replay: `live_misses=0`, `replayed=5`, `recorded=0`, `prompt_changed=0`, `replayed_errors=0`. |
| 4 | **Đạt** | Replay có 5/5 code calls `source=frozen_replay` và 2/2 test calls `source=live` (`generate_baseline_cases`, `repair_coverage_evidence`). |
| 5 | **Đạt** | `p02768` nằm trong `comparable_problems`, `excluded_problems={}`. Mỗi arm có pool 6 mutant, cùng fingerprint `81d752a0d7c3e82d`. |
| 6 | **Đạt** | Cả hai `oracle_status=completed`, mỗi report có 20 `oracle_labels`; suite có 7 cases và `summary.md` ghi TNR@5 = 70.0% cho cả hai arm. |
| 7 | **Đạt** | `provenance.model.backend="experiment"`; arm ID đúng `verify2-ref` và `verify2-replay`. |
| 8 | **Đạt** | `run-config.json` của cả hai có `iterations=1`, `cases_per_round=5`, lấy từ arm. |
| 9 | **Đạt** | Sau run vẫn đúng tám container telesale ban đầu; không có service/container nào bị đổi. |

Comparator mới không còn coi hai pool rỗng là so sánh được; với bài thật sự
đi qua nhánh sinh test, reference và replay có cùng pool fingerprint và đều
được đưa vào comparable set.

### `summary.md` của `verify2`

```markdown
# verify2 — so sánh mô hình sinh test

Bài so sánh được: **1/1**. Khoảng tin cậy 95% bootstrap (200 lần, lấy mẫu lại theo đề, trung bình replicate trước).

| Nhánh | TNR CodeNet | TPR CodeNet | TNR@5 | Input hợp lệ | Output chứng nhận | Gọi LLM lỗi | JSON retry |
|---|---:|---:|---:|---:|---:|---:|---:|
| verify2-ref | 70.0 | 90.0 | 70.0 | 100.0 | 100.0 | 0.0 | 0.0 |
| verify2-replay | 70.0 | 90.0 | 70.0 | 100.0 | 100.0 | 0.0 | 0.0 |

| Nhánh | Số test | Thời gian LLM test (s/đề) | Token sinh (đề) |
|---|---:|---:|---:|
| verify2-ref | 7.0 | 8.6 | 1796.0 |
| verify2-replay | 7.0 | 9.2 | 1543.0 |
```

Các paired delta chất lượng (`tnr_oracle`, `tpr_oracle`,
`valid_input_rate`, `certified_output_rate`, `tnr_oracle_at_5`) đều 0.0,
thắng/hòa/thua = 0/1/0.

### `experiment-summary.json` của hai arm

```json
{
  "verify2-ref": {
    "by_side": {
      "code": {"calls": 5, "failed": 0, "latency_seconds": 44.595, "completion_tokens": 12317},
      "test": {"calls": 2, "failed": 0, "latency_seconds": 8.562, "completion_tokens": 1796}
    },
    "frozen": {
      "mode": "replay_or_record",
      "replayed": 0,
      "recorded": 5,
      "live_misses": 0,
      "prompt_changed": 0,
      "calls_by_task": {"build_test_model": 1, "generate_solutions": 1, "generate_validator": 1, "generate_mutants": 2}
    }
  },
  "verify2-replay": {
    "by_side": {
      "code": {"calls": 5, "failed": 0, "latency_seconds": 0.0, "completion_tokens": 0},
      "test": {"calls": 2, "failed": 0, "latency_seconds": 9.235, "completion_tokens": 1543}
    },
    "frozen": {
      "mode": "replay",
      "replayed": 5,
      "recorded": 0,
      "live_misses": 0,
      "prompt_changed": 0,
      "calls_by_task": {"build_test_model": 1, "generate_solutions": 1, "generate_validator": 1, "generate_mutants": 2}
    }
  }
}
```

### Bảy test `TestClient` trên Linux

Đã thử đúng thứ tự reviewer yêu cầu:

1. `wsl --list --verbose`: Ubuntu WSL2 có sẵn và đang chạy, nhưng chỉ có
   Python **3.14.4**; `python3.12` không tồn tại.
2. `docker image inspect python:3.12-slim`: image không tồn tại.
3. `docker image ls python`: chỉ có `python:2.7.18-slim-buster`.

Lúc đó bảy test trong `tests/test_admin_chat_archive.py`,
`tests/test_online_judge_api.py` và `tests/test_online_judge_operations.py`
chưa kiểm được trên Linux/Python 3.12 vì kế hoạch yêu cầu người dùng đồng ý
trước khi pull image.

Sau khi người dùng cho phép ngày 2026-11-04:

- Docker CLI qua SSH không pull được vì credential helper của Docker Desktop
  trả lỗi `A specified logon session does not exist`. Không logout hoặc sửa
  credential người dùng. Cài `docker==7.1.0` chỉ trong venv cô lập và dùng
  Docker SDK với auth config rỗng để pull public image.
- Image đã pull: `python:3.12-slim`, ID
  `sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30`.
- Source `C:\Users\KHOI\ftg-verify\code` được mount read-only. Container dùng
  `PYTHONDONTWRITEBYTECODE=1`, tmpfs riêng cho `/src/.test-tmp` và
  `/src/output`; không bind port.
- Lần chạy bố trí đầu tiên dừng ở collection với
  `sqlite3.OperationalError: unable to open database file` vì module-level app
  cần tạo `output/api/product.db` trên mount read-only. Đây không phải lỗi test.
  Chạy lại với tmpfs `/src/output` giải quyết đúng quyền ghi tạm.
- Dependency được cài trong container, gồm `httpx2==2.16.0`; không cài vào
  Python hệ thống và không sửa repo ở Bước V.

Lệnh pytest cuối:

```text
python -m pytest -q -p no:cacheprovider --basetemp /src/.test-tmp/pytest-linux tests/test_admin_chat_archive.py tests/test_online_judge_api.py tests/test_online_judge_operations.py
```

Kết quả Linux/Python 3.12: **7 passed, 0 failed, 0 skipped trong 6.11s**.
Điều kiện coverage Linux của review Bước 0 đã hoàn tất. Container test dùng
`--rm` đã tự xóa; sau test vẫn đúng tám container telesale ban đầu.

### Việc chuyển sang Bước 2

Thêm vào danh sách Bước 2: đưa **`httpx2==2.16.0`** vào
`requirements-dev.txt`. Bước V chỉ cài pin này trong venv kiểm chứng trên KHOI;
không sửa dependency repo và không sửa vùng cấm ở bước này.

### File đổi và ngoại lệ

- Chỉ `docs/CLEANUP_LOG.md` được bổ sung cho V.4b.
- `docs/cleanup-plan-chatgpt.md` được giữ nguyên, không revert và không stage.
- Không commit `output/`, oracle copy, arm tạm hoặc artifact từ KHOI.

## Audit oracle trước khi chạy reference cohort

Thực hiện ngày 2026-11-05 trên bản sao commit F0 tại
`C:\Users\KHOI\ftg-verify\f0-code`, trước mọi reference-cohort run.
Cohort có 48 bài CodeNet kèm oracle staging và 2 bài Codeforces không có
bundle CodeNet. Đã kiểm SHA-256 của toàn bộ 1.920 source trong 48 manifest.

Script chỉ cho phép ghi CRLF→LF nếu hash sau chuẩn hóa bằng đúng SHA-256 trong
manifest; mismatch khác chỉ được báo cáo và giữ nguyên.

| Trạng thái bundle | Số bài | Số source |
|---|---:|---:|
| OK ngay | 48 | 1.920 |
| Đã chuẩn hóa CRLF→LF | 0 | 0 |
| Vẫn sai | 0 | 0 |

Kết quả: `initial_bad_files=0`, `normalized_files=0`,
`still_bad_files=0`. Không có file oracle nào bị sửa. Điều kiện toàn vẹn trước
reference cohort đã đạt; chưa chạy reference cohort trong bước này.
