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
