# Kế hoạch dọn dư thừa — giao cho ChatGPT/Codex

> Bạn (agent) sẽ refactor repo `Final_TestcaseGenerator`. Làm **đúng thứ tự**,
> **mỗi bước một commit**, không gộp bước. Mục tiêu là giảm dư thừa và làm rõ
> kiến trúc **mà không đổi hành vi**. Sau khi xong, một reviewer khác sẽ đọc
> từng commit, vì vậy bám sát phạm vi của từng bước.

## Quy tắc chung (bắt buộc ở mọi bước)

1. **Không đổi hành vi quan sát được** của pipeline. Các thứ sau phải giữ nguyên
   cho cùng một input: prompt, payload gửi LLM, verdict, `report.json`, các
   artifact. Bước nào cố ý đổi một thứ trong danh sách này thì commit message
   phải ghi rõ lý do.
2. **Vùng cấm sửa.** Đây là hạ tầng thực nghiệm CH2 vừa được thêm vào và đã có
   test. Chỉ được di chuyển code một cách cơ học khi bước đó yêu cầu rõ ràng,
   và phải giữ nguyên API:
   - `testgen/experiment/` (toàn bộ), `scripts/experiment_testgen_models.py`,
     `config/experiment/*.json`, `docs/experiment-testgen-models.md`
   - `RefinementPolicy.fixed_case_quota` / `early_stop` và hai tham số cùng tên
     của `RunPipeline`
   - Trong `OllamaClient`: tham số `decoding`, các method `pop_call_stats`,
     `_note_usage`, `_sampling`, và việc set `outcome` (`ok`, `repaired`,
     `salvaged`, `runaway_empty`)
   - Khóa `oracle_labels` trong `ExternalEvaluator`; khối `experiment` trong
     `report.json` và `run-config.json`; khối `model` có điều kiện trong
     `reporting/provenance.py`
   - Nhánh `experiment_router` trong `application/bootstrap.py`, và các cờ
     `--experiment` / `--experiment-replicate` trong `application/cli.py`
3. **Test là hợp đồng.** Trước bước 1, chạy và lưu kết quả:
   ```
   python -m pytest -q -p no:cacheprovider
   ```
   Sau mỗi bước, tập test **pass** không được nhỏ đi. Hai file
   `tests/test_experiment.py` và `tests/test_experiment_summary.py` phải pass ở
   mọi commit. Không xóa hay nới lỏng assertion để test pass. Nếu một test cũ
   phải đổi vì API được dọn, chỉ được đổi đường import hoặc tên, không được đổi
   nội dung kiểm tra.
4. **Không xóa dữ liệu của người dùng.** Áp dụng cho `output/`, `data/`,
   `DEMO1_/`, `.worktrees/`, `tmp/`, file `.db`, file log. Chỉ được di chuyển
   hoặc thêm vào `.gitignore`. Mọi lệnh xóa phải liệt kê ra để người dùng tự
   chạy.
5. **Ghi nhật ký.** Tạo `docs/CLEANUP_LOG.md`. Sau mỗi bước ghi một mục gồm:
   - các file đã đổi;
   - số dòng thêm/bớt;
   - kết quả pytest (số pass/fail, tên test fail nếu có);
   - mọi quyết định hoặc ngoại lệ so với kế hoạch.
6. Commit message có dạng `cleanup(step N): <tóm tắt>`. Không sửa file không
   nằm trong phạm vi của bước đang làm.

7. **Trước khi bắt đầu**, working tree hiện có rất nhiều thay đổi chưa commit
   (trong đó có cả phần thực nghiệm CH2). Tạo branch `cleanup/plan-v1`, rồi
   commit toàn bộ trạng thái hiện tại thành một commit
   `wip: snapshot before cleanup`. Không trộn snapshot này với bất kỳ thay đổi
   nào của kế hoạch. Mọi bước sau được diff so với commit snapshot này.

---

## Bước 0 — Làm xanh baseline test

Trạng thái ghi nhận trước khi dọn (môi trường Linux, chạy một nhóm test chính):
có 5 test đã fail từ trước, không do thay đổi thực nghiệm gây ra.

| Test | Nguyên nhân quan sát được |
|---|---|
| `test_refactor_parity.py::test_report_and_artifact_parity[basic\|holdout\|repair]` | Golden fixture trong `tests/fixtures/refactor/*.json` đã cũ hơn schema report hiện tại. Report hiện có thêm các khóa `quality_status`, `degradation_reasons`, cùng khóa mới `dynamic_case_quota.fixed`. |
| `test_test_model_specs.py::test_pipeline_applies_generated_specs_before_execution` | `AssertionError: 3.0 != 5` (giới hạn thời gian của sandbox). |
| `test_pipeline.py::test_sample_validators` | Cần file `data/problems/p00004/validator.py`, nhưng file này không có trong máy chạy test. |

Việc cần làm:
- **Parity:** sinh lại golden bằng chính code hiện tại. Nếu repo có helper sinh
  fixture thì dùng helper đó; nếu không thì viết một script nhỏ đặt trong
  `tests/fixtures/refactor/`. Trong `CLEANUP_LOG.md`, liệt kê **mọi** khóa
  khác nhau giữa golden cũ và golden mới. Chỉ được chấp nhận các khác biệt do
  thêm khóa. Nếu có giá trị nào đổi (verdict, số case, metric) thì **dừng lại
  và báo cáo**, không được ghi đè.
- **test_model_specs:** tìm xem 3.0 đến từ đâu. Có thể là
  `metadata_limits`/`auto_sandbox`, hoặc config `sandbox.json` khác với giả
  định của test. Sửa nguyên nhân thật hoặc làm test độc lập với config máy.
  Không được đổi số kỳ vọng nếu chưa giải thích được.
- **test_sample_validators:** đánh dấu `skipUnless` file tồn tại, với lý do rõ
  ràng. Không được bịa nội dung validator.

Tiêu chí chấp nhận: toàn bộ test pass, hoặc các test còn lại được skip có lý
do ghi trong log.

### Quyết định của reviewer cho bước 0 (2026-11-04, sau commit `804c1507`)

ChatGPT đã dừng đúng quy định khi phát hiện khác biệt không chỉ là thêm khóa.
Reviewer đã kiểm tra lại và đưa ra các quyết định sau. Hãy tiếp tục bước 0
theo các quyết định này rồi chuyển sang bước V.

1. **Dòng thực thi thứ 6 trong golden `repair` được chấp nhận. Regenerate cả 3 golden.**
   - Reviewer đã chạy scenario `repair` trên code **trước** khi thêm phần thực
     nghiệm CH2 và cũng ra đúng 6 dòng. Vậy khác biệt này không do phần thực
     nghiệm gây ra.
   - Nguyên nhân: `ExecutionService._judge_pool` chạy cả batch (`batch_size`
     case) qua `_execute_many` và ghi log từng kết quả trong batch, rồi mới
     `break` sau batch đầu tiên có lỗi. Golden cũ được ghi khi pipeline còn
     dừng ngay sau từng case. Mutant `wa1` vẫn bị giết ở `fixture_i0_001`.
     Verdict, danh sách case, metric và `iterations_used` đều giữ nguyên. Chỉ
     có thêm một dòng ghi log cho case thứ hai trong cùng batch.
   - Việc cần làm: thêm `scripts/regenerate_parity_fixtures.py` (hoặc một hàm
     trong `tests/fixtures/refactor/`). Hàm này dùng chính `run()` của
     `tests/test_refactor_parity.py`, rồi ghi lại 3 file JSON. **Bỏ 3 khóa**
     `quality_status`, `degradation_reasons`, `oracle_status` khỏi `report` và
     `artifacts["report.json"]` trước khi ghi, vì test tự chèn lại 3 khóa này.
   - Ghi vào log: số dòng `executions-llm.jsonl` cũ và mới của từng scenario,
     kèm câu "chấp nhận theo quyết định reviewer bước 0.1".
2. **`test_pipeline_applies_generated_specs_before_execution`: sửa kỳ vọng
   thành `3.0`.**
   - So với commit `cc4464c`, `DockerJudge.apply_sandbox_spec` trong snapshot
     đã bỏ hệ số dư `ceil(time_limit * 1.5)`. Timeout giờ bằng đúng time limit
     của đề.
   - Cách mới khớp với đề cương (mục 3.5: "Máy chấm áp dụng đúng giới hạn thời
     gian và bộ nhớ ghi trong đề"), nên giữ hành vi mới và sửa test thành
     `assertEqual(backend.limits["run_timeout_seconds"], 3.0)`.
   - Ghi vào log: đây là thay đổi hành vi có chủ đích, đến từ snapshot WIP chứ
     không phải từ kế hoạch dọn dẹp. Thêm cảnh báo để người dùng biết: bỏ hệ số
     dư có thể làm reference Python chậm bị TLE trên đề có giới hạn chặt.
3. **`test_generated_special_checker_is_never_executed`** fail vì lỗi cleanup
   của `TemporaryDirectory` trên Windows, không phải lỗi sản phẩm. Đổi test
   sang dùng fixture `tmp_path` của pytest, hoặc dùng
   `TemporaryDirectory(dir=ROOT / ".test-tmp", ignore_cleanup_errors=True)`.
   Không đổi assertion.
4. **`test_admin_chat_archive.py::test_admin_sees_other_users_statement_tests_and_messages`
   bị treo.** Không được để nó chặn baseline.
   - Chạy riêng test này một lần với
     `python -X faulthandler -m pytest <test> -p no:cacheprovider -s` và một
     timer khoảng 60 giây (ví dụ `faulthandler.dump_traceback_later(60)` trong
     `conftest.py` tạm), để lấy stack trace của chỗ treo.
   - Ghi stack trace vào log.
   - Nếu chỗ treo nằm ngoài vùng cấm, có thể sửa trong một commit riêng
     `cleanup(step 0): fix hanging admin archive test`. Nếu không sửa được
     trong 30 phút, đánh dấu `pytest.mark.skip(reason="hangs on Windows:
     <stack summary>")` và ghi rõ trong log.
5. **Lệnh baseline chính thức trên Windows** từ giờ là:
   `python -m pytest -q -p no:cacheprovider --basetemp .test-tmp/pytest-<tên-bước>`.
   Tiêu chí của bước 0 là toàn bộ test pass, hoặc mọi test bị skip đều có lý
   do ghi trong log.

### Review bước 0 (commit `7a0cadb`) — chấp nhận, kèm một điều kiện

Phần được chấp nhận:
- Regenerate golden, kèm script `scripts/regenerate_parity_fixtures.py`.
- Sửa kỳ vọng `3.0`.
- Thêm `tmp_path` / `ignore_cleanup_errors`.
- Cập nhật test `_run` theo tuple 6 phần tử.
- `tests/conftest.py`.

Điều kiện bắt buộc:
- 7 test dùng `TestClient` bị skip trên Windows, nhưng
  `tests/test_online_judge_api.py` lại được sửa phần setup (thêm
  `JudgeOperationManager`, tham số thứ 3 của `create_online_judge_router`,
  `shutdown()`). Phần sửa này **chưa được chạy ở bất kỳ đâu**.
- Máy ảo Linux của reviewer không có PyPI và chỉ có Python 3.10, nên reviewer
  không chạy thay được.

→ Bổ sung vào **V.3**: chạy toàn bộ suite trên **Linux với Python 3.12** và
liệt kê kết quả của đúng 7 test này:
`tests/test_admin_chat_archive.py`, `tests/test_online_judge_api.py`,
`tests/test_online_judge_operations.py`.

Nếu KHOI là Windows thì skipif vẫn sẽ bỏ qua chúng. Khi đó chạy theo thứ tự ưu
tiên sau:
1. WSL Ubuntu trên KHOI, nếu có Python 3.12. Dùng venv riêng trong
   `~/ftg-verify`.
2. Container `python:3.12-slim`, **chỉ khi image đã có sẵn** trên KHOI
   (`docker image ls python`). Mount bản sao code ở chế độ read-only rồi chạy
   `pip install -r requirements-dev.txt && pytest`. Kéo image mới chỉ khi
   người dùng đồng ý.
3. Nếu không có cách nào ở trên, ghi "chưa kiểm được trên Linux" và báo người
   dùng. **Không** được coi bước 0 là đã kiểm đủ.

Nếu trên Linux có test nào trong 7 test này fail, sửa test đó trong commit
`cleanup(step V): fix online-judge tests on Linux`, ngoài vùng cấm. Ghi
nguyên nhân vào log.

Ghi chú thêm (không chặn, làm ở bước 1): log có 5 cảnh báo
`PytestUnhandledThreadExceptionWarning` do thread `judge-operations` còn chạy
sau khi temp DB đã bị xóa. Ở bước 1, chỉ cần ghi lại test nào gây ra. Phần sửa
lifecycle để sau.

## Bước V — Kiểm chứng thực nghiệm CH2 trên máy KHOI (làm ngay sau bước 0, lặp lại ở cuối)

Phần thực nghiệm mới chỉ được kiểm bằng unit test, chưa chạy với LLM và Docker
thật. Bước này kiểm chứng nó trên máy `KHOI@100.102.185.58` (qua SSH/Tailscale).
**KHOI đang chạy dịch vụ thật**, nên mọi thao tác phải tách biệt hoàn toàn khỏi
những gì đang chạy.

### V.0 Ràng buộc an toàn trên KHOI

- Không dừng, restart, sửa hay cập nhật bất kỳ service, container, port hay
  thư mục nào đang có. Không chạy `docker system prune`, `docker rm` trên
  container không do mình tạo, `ollama rm`, `git pull` trong repo đang phục vụ,
  hay `pip install` vào Python hệ thống.
- Làm trong một thư mục riêng `~/ftg-verify` (Windows: `%USERPROFILE%\ftg-verify`)
  với venv riêng. Không bind thêm port nào. Không chạy `serve_api.py`.
- Chỉ dùng Ollama đang có sẵn. Không pull model mới nếu chưa hỏi người dùng.
- Container judge của pipeline đã có nhãn `testgen.owner=Final_TestcaseGenerator`.
  Chỉ được dọn container có nhãn `testgen.run` thuộc thư mục output của mình.
- Nếu thiếu điều kiện (không có Docker Linux engine, không có
  `gemma4:31b-cloud`, không đủ dung lượng), thì **dừng và báo cáo**, không tự
  cài đặt.

### V.1 Khảo sát (chỉ đọc)

Ghi vào `CLEANUP_LOG.md`:
- hệ điều hành và phiên bản Python;
- `docker info --format '{{.ServerVersion}} {{.OSType}}'`;
- `ollama list` (có `gemma4:31b-cloud` không);
- dung lượng đĩa trống;
- danh sách container đang chạy (`docker ps --format '{{.Names}} {{.Image}}'`),
  để chứng minh sau khi kiểm chứng không có gì bị động vào.

### V.2 Chuẩn bị bản sao code

Đưa đúng commit hiện tại của branch `cleanup/plan-v1` sang KHOI. Ưu tiên
`git bundle` hoặc `scp` một archive `git archive HEAD`. Push lên GitHub chỉ
khi người dùng đồng ý. Sau đó tạo venv riêng và
`pip install -r requirements-dev.txt`. Nếu thư mục `data/problems/<id>/oracle`
không nằm trong git, chỉ copy oracle của **một** bài dùng để kiểm chứng.

### V.3 Unit test trên Linux/Windows thật

```
python -m pytest -q -p no:cacheprovider
```
Ghi số pass/fail và so sánh với bước 0.

### V.4 Smoke test end-to-end (một bài, ngân sách nhỏ)

Chọn **một** bài có oracle cache local và checker `TOKEN`, ví dụ bài đầu tiên
trong `config/evaluation_holdout_50.json` đã có `data/problems/<id>/oracle`.
Tạo hai arm tạm trong `~/ftg-verify/tmp-arms/` (không sửa `config/experiment/`):

- `verify-ref.json`: copy `ref-gemma4-31b-cloud.json`, đổi `arm_id` thành
  `verify-ref`, đổi `frozen_code_dir` thành `output/experiments/verify-frozen`,
  đặt `budget.iterations=1` và `budget.cases_per_round=5`.
- `verify-replay.json`: giống hệt `verify-ref.json`, chỉ đổi `arm_id` thành
  `verify-replay` và `frozen_mode` thành `"replay"`. Test model vẫn là
  `gemma4:31b-cloud`. Arm này kiểm tra rằng replay tái tạo đúng phía code.

Chạy:
```
python scripts/experiment_testgen_models.py run --name verify \
  --arms tmp-arms/verify-ref.json tmp-arms/verify-replay.json \
  --problems <id> --oracle --oracle-limit 10 --judge local
python scripts/experiment_testgen_models.py summarize --name verify \
  --baseline-arm verify-ref --k 5 --bootstrap 200
```

### V.5 Tiêu chí đạt (ghi từng tiêu chí là đạt hay không đạt, kèm số liệu)

1. Cả hai run có `report.json`. `run-status.json` có `returncode=0`.
2. File `output/experiments/verify-frozen/<id>/code-responses.jsonl` tồn tại
   và có ít nhất các task `generate_solutions`, `generate_mutants`,
   `generate_validator`.
3. Trong `report.json` của `verify-replay`:
   - `experiment.frozen.live_misses == 0`
   - `experiment.frozen.replayed > 0`
   - `experiment.frozen.recorded == 0`
4. `llm-calls.jsonl` của `verify-replay` có mọi dòng phía code mang
   `source="frozen_replay"`, và có ít nhất một dòng phía test mang
   `source="live"`.
5. `summary.json` liệt kê bài đó trong `comparable_problems`. Nếu không, ghi
   lại lý do trong `excluded_problems`. Fingerprint của pool mutant giữa hai arm
   phải giống nhau.
6. `report.json` có `oracle_labels`, và `summary.md` có giá trị `TNR@5`, hoặc
   có lý do rõ ràng nếu suite ngắn hơn 5 case.
7. `provenance.model.backend == "experiment"` và `arm_id` đúng.
8. `run-config.json` có `iterations=1` và `cases_per_round=5`, lấy từ arm chứ
   không phải từ CLI.
9. Không có container hay service nào bị thay đổi so với danh sách ở V.1.

Nếu tiêu chí 3, 4 hoặc 5 không đạt, **không** sửa trong vùng cấm. Ghi đầy đủ
vào log (kèm 20 dòng cuối `run.log` và các dòng `llm-calls.jsonl` liên quan),
rồi chuyển sang bước 1. Reviewer sẽ xử lý phần này.

Đính kèm vào log: `summary.md`, `experiment-summary.json` của cả hai run, và
lệnh đã chạy. **Không** commit thư mục `output/` vào git.

Ở cuối kế hoạch (sau bước 9, hoặc sau bước 10 nếu làm), chạy lại V.3–V.5 trên
commit cuối cùng. Kết quả phải không kém lần đầu.

### Review bước V lần đầu (commit `f4f0125`): replay đạt, smoke test chưa đủ

Đạt:
- Replay phía code đúng: `replayed=5`, `recorded=0`, `live_misses=0`,
  `prompt_changed=false`.
- Budget lấy từ arm.
- Provenance đúng.
- Không đụng tới các container telesale.

Chưa kiểm được:
- Toàn bộ nhánh phía test (tiêu chí 2, 4, 6). Lý do: bài `p00242` bị dừng ở
  validator semantic audit trước khi sinh mutant.
- 7 test `TestClient` trên Linux. KHOI vẫn là Windows nên chúng vẫn bị skip
  (8 skipped), và log không nhắc gì tới WSL hay container.

**Reviewer đã sửa (nằm trong vùng cấm, ChatGPT chỉ cần commit):**
- `scripts/experiment_testgen_models.py`: một bài mà có arm nào không có lời gọi
  phía test, hoặc pool mutant rỗng, sẽ bị loại khỏi `comparable_problems` với
  lý do `pipeline stopped before test generation (<stop_reason>)`. Lần trước
  `p00242` vẫn bị tính là so sánh được, chỉ vì cả hai arm cùng có pool rỗng.
- `tests/test_experiment_summary.py`: thêm test cho trường hợp trên.
- Commit hai file này thành `review(step V): exclude problems degraded before
  test generation`. Không sửa thêm.

**Việc cần làm (bước V.4b), trước khi sang bước 1:**
1. Ghi vào log `degradation_reasons` và lý do `oracle_status=failed` (lỗi gốc)
   từ `report.json` của `verify-ref`. Oracle không nên fail chỉ vì suite có 1
   case, nên cần biết nguyên nhân thật.
2. Chọn **bài khác** trong cohort đã có oracle trong archive, ưu tiên bài
   `easy`, checker `TOKEN`, statement có ít nhất 2 sample. Chạy lại V.4 với tên
   thực nghiệm mới (`--name verify2`) và thư mục frozen mới
   (`output/experiments/verify2-frozen`). Không dùng lại frozen set của
   `p00242`.
   - Nếu validator lại fail audit: thử tối đa **3 bài**, rồi dừng và báo cáo.
     Tỷ lệ fail audit là số liệu quan trọng cho thực nghiệm, vì những bài này
     sẽ bị loại khỏi so sánh.
   - Ghi bảng gồm: bài, số lần sinh validator, kết quả audit, `stop_reason`.
3. Chấm lại đủ 9 tiêu chí trên bài chạy được.
4. Kiểm 7 test `TestClient` trên Linux theo đúng mục "Review bước 0" ở trên:
   WSL trước, rồi đến container có sẵn. Nếu không làm được, ghi rõ đã thử những
   gì.
5. Ghi `httpx2` vào danh sách việc của **bước 2**: thêm vào
   `requirements-dev.txt` kèm version pin. Không sửa ở bước V.

## Bước 1 — Vệ sinh repo và bí mật

1. Kiểm tra `tmp/colab_authorized_key_entry.txt`, `tmp/ktoxz-runtime.env` và
   `.env.local`:
   - đã nằm trong `.gitignore` chưa (`git check-ignore -v <file>`);
   - đã từng bị commit chưa (`git log --all --oneline -- <file>`).

   Không in nội dung các file này ra. Nếu từng bị commit, ghi vào log là cần
   **rotate key**. Không tự rewrite lịch sử git.
2. Thêm vào `.gitignore` nếu còn thiếu: `.worktrees/`, `.workspace-archive/`,
   `.test-tmp/`, `tmp/`, `DEMO1_/`, `output-gemma4/`, `*.err.log`, `*.out.log`,
   `__pycache__/`, `.archify/`.
3. Không xóa và không di chuyển các thư mục trên ở bước này. Chỉ ghi vào log
   danh sách lệnh mà người dùng có thể tự chạy để dọn.

Tiêu chí chấp nhận: `git status` sạch các file sinh ra khi chạy; không có file
bí mật nào bị track.

## Bước 2 — Thống nhất config

1. `config/pipeline.json` và `config/pipeline.advance.json` hiện gần như giống
   nhau. Dùng `diff` liệt kê chỗ khác (`code_model`, `llm_timeout_seconds`,
   `llama_server_*`, `claude_model`). Giữ `pipeline.json` làm nguồn chính.
   Biến `pipeline.advance.json` thành file chỉ chứa phần override nếu loader hỗ
   trợ merge; nếu không thì thêm hàm merge `{**base, **override}` trong
   `cli.py`, ngay chỗ `json.loads(initial.config...)`. Có test cho hàm merge.
2. `.env.example` và `compose.yaml` hiện mặc định `qwen2.5-coder:7b`, trong khi
   README nói mặc định là Gemma. Thêm comment giải thích rằng Docker Compose cố
   ý dùng một model local nhẹ, khác với mặc định của pipeline. Không đổi giá
   trị nếu không có yêu cầu.
3. Trong `bootstrap.py`, thư mục raw `llm-raw/nemotron` dùng cho
   `ollama_fallback_model` là tên cũ. Đổi thành `llm-raw/fallback`.
4. Trong `cli.py`, khối `task_routing` của run-config chỉ liệt kê
   `generate_cases` và `repair_witnesses`, trong khi router thật định tuyến 5
   task (`FINETUNED_TESTGEN_TASKS`). Hãy sinh khối này từ chính
   `FINETUNED_TESTGEN_TASKS`.

Tiêu chí chấp nhận: các test liên quan pass; `run-config.json` mới phản ánh
đúng các task được route.

## Bước 3 — Một nguồn duy nhất cho response shape

Hiện có ba nguồn mô tả cùng một cấu trúc:
- `SHAPES` trong `testgen/llm_contract.py`
- các model Pydantic trong `testgen/structured_output.py`
- các file `schemas/llm/*.schema.json`, sinh bằng `scripts/export_llm_schemas.py`

Việc cần làm:
1. Thêm `required_shape(task_type) -> dict[str, type]` vào
   `structured_output.py`. Hàm này suy ra danh sách khóa bắt buộc và kiểu
   Python ở mức gốc từ model Pydantic của task (`response_model_for_task`).
2. Viết test so sánh `required_shape(t)` với `SHAPES[t]` cho mọi task **trước
   khi** bỏ `SHAPES`. Chỗ nào khác nhau phải được giải thích trong log. Đặc biệt
   chú ý `REPAIR_CASE` (`family` là khóa bắt buộc duy nhất, vì union
   input/input_parts) và `AUDIT`.
3. Thay mọi chỗ dùng `SHAPES` (`ollama.py`, `claude.py`, `chatgpt.py`,
   `tests/test_structured_output.py`) bằng `required_shape`. Giữ `SHAPES` làm
   alias có deprecation comment cho đến bước 8.
4. **System prompt gửi LLM phải giữ nguyên từng ký tự.** Nó được ghép từ
   `expected_shape`, gồm cả thứ tự khóa. Thêm test chụp system message cho vài
   task trước và sau khi đổi.

Tiêu chí chấp nhận: `python scripts/export_llm_schemas.py` không sinh diff;
test chụp system message pass.

## Bước 4 — Bảng `TaskProfile` thay cho các tập task rải rác

Hiện các tập task đang được định nghĩa ngay trong hàm:
- `OllamaClient.ask_json`: `source_generation`, `compact_case_task`,
  `compact_witness_task`, `circuit_breaker_task`, `repetition_sensitive_task`
- `chatgpt.py` (khoảng dòng 135–145): có bản riêng, và **thiếu**
  `GENERATE_BASELINE_CASES` / `GENERATE_ADAPTIVE_CASES` trong
  `compact_case_task`. Đây là chỗ không nhất quán, gần như chắc chắn là bug.
- `llm_contract.ask_json`: tập task mặc định là REQUIRED

Việc cần làm:
1. Tạo `testgen/llm_tasks.py` chứa
   `@dataclass(frozen=True) class TaskProfile` với các trường `source_generation`,
   `compact_case`, `compact_witness`, `circuit_breaker`,
   `repetition_sensitive`, `default_failure_policy`. Thêm `PROFILES: dict[TaskType, TaskProfile]`
   phủ **mọi** `TaskType`, kèm test kiểm tra điều này.
2. Thay các tập trong `ollama.py` và `llm_contract.ask_json` bằng tra
   `PROFILES`. Giá trị phải giữ nguyên, kiểm bằng test đối chiếu với danh sách
   cũ.
3. Ở `chatgpt.py`, dùng `PROFILES` và **sửa** chỗ thiếu baseline/adaptive. Đây
   là thay đổi hành vi có chủ đích: ghi vào commit message và thêm test.
4. Hàm `OllamaClient._sampling` (thuộc vùng cấm) nhận `source_generation` và
   `repetition_sensitive`. Chỉ được đổi chỗ gọi để truyền giá trị lấy từ
   profile. Không đổi thân hàm.

Tiêu chí chấp nhận: test payload trong `tests/test_ollama_json.py` pass mà
không phải sửa.

## Bước 5 — Gộp hai lớp fallback

`FallbackLLMClient` (`testgen/fallback.py`) và `TaskRoutingLLMClient`
(`testgen/task_router.py`) cùng làm ba việc: bắt
`LLMTransportError/LLMResponseError/EndpointBusyError/TimeoutError/OSError`,
thử client kế tiếp, rồi trả `neutral_result` nếu task là OPTIONAL.

1. Tạo `testgen/llm_routing.py` với
   `RoutingLLMClient(routes: Mapping[TaskType, Sequence[tuple[str, client]]], default: Sequence[...], progress)`.
   Mỗi task có một chuỗi provider có thứ tự. `REPAIR_WITNESSES` chỉ dùng
   provider đầu tiên, đúng như hành vi hiện tại trong `FallbackLLMClient.ask`.
2. Viết lại `FallbackLLMClient` và `TaskRoutingLLMClient` thành wrapper mỏng
   (hoặc factory) dựa trên `RoutingLLMClient`, giữ nguyên chữ ký constructor.
   Khi đó `tests/test_fallback.py` và `tests/test_task_router.py` phải pass
   không cần sửa.
3. `neutral_result` vẫn ở `fallback.py`, vì `testgen/experiment/router.py`
   import nó.
4. **Không** gộp `ExperimentRouter` vào lớp mới. Nó cố ý không có fallback và
   có ghi log riêng.

Tiêu chí chấp nhận: test fallback và task_router pass không đổi; log
`LLM route: ...` và `LLM ... lỗi ở ...` vẫn được in như cũ.

## Bước 6 — Factory tạo client trong `bootstrap.py`

`build_pipeline` hiện gọi `OllamaClient(...)` 5 lần với gần như cùng tham số,
và có một chuỗi `if/elif` dài chỉ để log.

1. Thêm `testgen/infrastructure/llm/factory.py` với
   `ollama_client(args, *, url, model, raw_dir, api_style="ollama", timeout=None, max_tokens=None)`.
   Hàm này gom các tham số chung (`progress`, throttle, cooldown, `api_key` từ
   `LLAMA_SERVER_API_KEY` khi `api_style="openai"`).
2. Thay 5 chỗ gọi bằng factory. Gom phần log backend vào một hàm
   `describe_backend(args) -> str`.
3. Nhánh `experiment_router` (thuộc vùng cấm) giữ nguyên vị trí và hành vi.

Tiêu chí chấp nhận: dòng log `LLM backend` / `LLM chain` / `LLM task router`
trùng với trước. Kiểm bằng test gọi `describe_backend` với các tổ hợp `--model`.

## Bước 7 — Tách `infrastructure/llm/ollama.py` (khoảng 50 KB)

File này chứa ba thứ khác nhau: logic sửa và salvage JSON, adapter wire format
cho Ollama native và OpenAI-compatible, và vòng retry/ghi raw output.

1. Chuyển các hàm thuần (`_escape_json_string_controls`,
   `_remove_json_trailing_commas`, `_json_candidates`, `_parse_json_locally`,
   `_salvage_array_response` và các helper liên quan) sang
   `testgen/infrastructure/llm/json_repair.py`. Giữ re-export ở `ollama.py`,
   vì test và `testgen/ollama.py` đang import từ đó.
2. `testgen/claude.py` đang import hàm private `_escape_json_string_controls`
   từ module ollama. Chuyển sang import từ `json_repair` với tên public.
3. Bỏ các tham số không còn dùng `soft_timeout_seconds`,
   `soft_timeout_retry_delay_seconds`, `soft_timeout_budget_seconds`. Chỉ
   `ollama.py` và `tests/test_ollama_json.py` còn tham chiếu chúng. Giữ
   `**legacy` để constructor vẫn nhận các tham số này kèm `DeprecationWarning`,
   và cập nhật test tương ứng.
4. Tùy chọn: tách phần xây payload thành `_build_payload(...)` trả
   `(endpoint, payload)`. Giữ thứ tự khóa và giá trị (đã có test payload).
   `decoding`, `_sampling`, `_note_usage` và `pop_call_stats` phải còn nguyên
   trên `OllamaClient`.
5. Không đổi tên class `OllamaClient` ở bước này. Nếu muốn có tên trung tính,
   thêm alias `LLMHttpClient = OllamaClient`.

Tiêu chí chấp nhận: `tests/test_ollama_json.py` và `tests/test_experiment.py`
pass; `ollama.py` nhỏ hơn đáng kể.

## Bước 8 — Bỏ các shim tương thích

- `testgen/ollama.py` re-export `OllamaClient` và các generator.
- `testgen/pipeline.py` re-export `RunPipeline as Pipeline` và các helper.
- `persistence.default_run_store()` là composition ngầm.

Các file test đang import shim: `test_pipeline.py`, `test_mutant_recovery.py`,
`test_refactor_parity.py`, `test_ollama_json.py`, `test_structured_output.py`,
`test_experiment.py`.

1. Đổi import trong test và trong code (`grep -rn "testgen.ollama\|testgen.pipeline"`)
   sang module thật. Ở `test_experiment.py` chỉ được đổi dòng
   `from testgen.pipeline import Pipeline`.
2. Giữ hai shim thêm một commit, kèm `warnings.warn(..., DeprecationWarning)`.
   Xóa chúng ở commit tiếp theo của cùng bước, sau khi grep không còn chỗ dùng.
3. Đến bước này mới bỏ alias `SHAPES` (từ bước 3).

Tiêu chí chấp nhận: grep không còn import shim; toàn bộ test pass.

## Bước 9 — Giảm output console của LLM

Mỗi response LLM hiện được in nguyên văn ra stderr giữa các marker
`LLM OUTPUT BEGIN/END`. Raw output đã được lưu sẵn trong `llm-raw/`, nên khi
chạy batch nhiều nghìn lời gọi, log in ra rất lớn.

1. Thêm cờ `--llm-console {full,truncated,off}` vào CLI, mặc định `truncated`
   (dùng lại `_bounded_console_response`). `full` giữ đúng hành vi cũ.
2. Truyền cờ qua factory ở bước 6. `ExperimentRouter` không phụ thuộc cờ này.

Tiêu chí chấp nhận: có test cho cả ba chế độ; dòng `LATENCY` vẫn được ghi.

## Bước 10 (tùy chọn, chỉ làm khi còn thời gian) — File quá lớn

`generation/solutions.py` (khoảng 79 KB), `generation/cases.py` (khoảng 51 KB)
và `application/run_pipeline.py` (khoảng 41 KB).

- Chỉ được tách **các hàm dựng prompt thuần** (nhận dict/str, trả str) ra
  `generation/prompts/{solutions,cases}.py`.
- Thêm test chụp prompt (golden string) cho mỗi hàm **trước khi** di chuyển.
- Không đổi logic điều phối, thứ tự gọi LLM, hay số lần gọi. Thứ tự gọi theo
  từng task là khóa replay của frozen set trong thực nghiệm. Đổi thứ tự sẽ làm
  frozen set đã ghi trở nên vô hiệu.

---

## Bàn giao cho reviewer

Khi xong, để lại:
1. Mỗi bước một commit (hoặc nhiều hơn), theo đúng thứ tự trên.
2. `docs/CLEANUP_LOG.md` đầy đủ các mục đã nêu ở quy tắc 5.
3. Kết quả `python -m pytest -q -p no:cacheprovider` cuối cùng, dán vào cuối log.
   Kèm kết quả bước V ở cả lần đầu và lần cuối (bảng 9 tiêu chí).
4. Danh sách mọi thay đổi hành vi có chủ đích. Dự kiến chỉ có: sửa
   `compact_case_task` trong `chatgpt.py` (bước 4), đổi tên thư mục raw (bước 2),
   và mặc định `--llm-console truncated` (bước 9).
5. Danh sách việc bị bỏ qua hoặc dừng giữa chừng, kèm lý do.
