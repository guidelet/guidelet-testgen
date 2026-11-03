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
