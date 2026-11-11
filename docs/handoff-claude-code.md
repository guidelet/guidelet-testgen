# Bàn giao cho Claude Code — thực nghiệm CH2 và luồng finetune

> Viết ngày 2026-11-05. Bạn tiếp nhận công việc từ một phiên trước, gồm Claude
> (thiết kế, review) và ChatGPT/Codex (thực thi trên KHOI). Đọc hết file này
> trước khi làm. Mọi nhật ký ghi vào `docs/CLEANUP_LOG.md` (phần dọn dẹp) hoặc
> `docs/FINETUNE_LOG.md` (phần finetune) theo đúng format đang có, rồi commit
> theo từng bước.

## 1. Bối cảnh

**Đề tài:** khóa luận "Xây dựng hệ thống hỗ trợ học lập trình cho sinh viên sử
dụng các cải tiến của LLM" (IUH, 2026). Repo này là module **sinh test case**.

Việc đang làm là **CH2** (câu hỏi nghiên cứu 2): trong cùng điều kiện so sánh,
mô hình nào sinh test tốt hơn, gồm cả trước và sau finetune.

**Ràng buộc từ người dùng:**
- Mô hình sinh code trong pipeline luôn là `gemma4:31b-cloud` (Ollama) và phải
  giữ cố định ở mọi lần chạy. Chỉ mô hình sinh test được thay đổi.
- Đề cương (mục 4.4 và Bảng 7) yêu cầu:
  - các mô hình cùng quy mô, chạy cùng phần cứng;
  - cùng dữ liệu, cùng ngân sách sinh, cùng cấu hình giải mã;
  - CI bootstrap lấy mẫu lại theo đề;
  - chọn cấu hình trên tập phát triển; tập đánh giá cuối (cohort 50 bài) chỉ
    chạy **một lần** theo giao thức đã khóa.

**Tài liệu chính trong repo (đọc theo thứ tự):**
1. `docs/experiment-testgen-models.md`: chế độ `--experiment` (arm, router
   không fallback, frozen set phía code, ngân sách cố định, script tổng hợp).
2. `docs/finetune-track.md`: thiết kế luồng finetune (dữ liệu v2, ma trận
   train, export, đánh giá).
3. `docs/handoff-chatgpt-finetune.md`: các bước F0–F3 chi tiết. Bạn tiếp quản
   từ F1.
4. `docs/cleanup-plan-chatgpt.md`: kế hoạch dọn dư thừa (bước 0–10), các quyết
   định của reviewer, và **vùng cấm**.
5. `docs/CLEANUP_LOG.md`, `docs/FINETUNE_LOG.md`: bằng chứng của những gì đã
   chạy.

## 2. Trạng thái hiện tại

Branch `cleanup/plan-v1`, các commit chính:

| Commit | Nội dung |
|---|---|
| `91dbe48` | Snapshot WIP trước khi dọn |
| `7a0cadb` | Bước 0: regenerate golden parity, baseline xanh |
| `691bd7c` | Comparator loại các bài dừng trước khi sinh test |
| `025fd79` | Bước V: smoke test end-to-end trên KHOI đạt 9/9 tiêu chí (`p02768`) |
| `7996e97` | 7 test `TestClient` pass trên Linux |
| `86833e4` | Audit oracle cohort: 48/48 bundle, 1.920/1.920 source đúng hash |
| `f9a36d3` | Luồng finetune: dữ liệu v2, QLoRA đa họ, export, 6 arm local |

Full suite trên Windows: 363 passed, 8 skipped.

**Thay đổi chưa commit trên laptop** (reviewer sửa sau `f9a36d3`):
- `finetune/scripts/collect_serving_dataset.py`: thêm `--baseline-subsets`
  (mặc định 6) và `--subset-size` (mặc định 4). Mỗi batch baseline đã chứng
  nhận sinh thêm mẫu từ tập con, và prompt được render lại đúng theo số case.
- `tests/test_finetune_serving_dataset.py`: thêm test cho tính năng trên (6
  test).
- `docs/finetune-track.md`, `docs/handoff-chatgpt-finetune.md`: ngưỡng dữ liệu
  mới là ≥ 500 mẫu train và ≥ 90 nhóm đề.
- `docs/FINETUNE_LOG.md`: checkpoint F1 do ChatGPT ghi.

→ Việc đầu tiên: chạy test, rồi commit phần reviewer thành
`feat(finetune): baseline subset samples for v2 dataset`. Commit
`FINETUNE_LOG.md` sau khi F1 xong.

**F1 đang chạy trên KHOI**:
- Máy `KHOI@100.102.185.58`, Windows 11, Docker Linux, Ollama có
  `gemma4:31b-cloud`.
- Bản sao cô lập nằm ở `C:\Users\KHOI\ftg-verify`, chạy bằng script
  `run_teacher_remaining.ps1`.
- Output ghi vào `C:\Users\KHOI\ftg-verify\code\output\teacher-v2`.
- Tiến độ: 10 bài đo thời gian đã xong (trung bình 310,6 giây/bài). Batch 95
  bài còn lại bắt đầu khoảng 01:00 ngày 05/11, dự kiến mất khoảng 8,2 giờ.
- Kết quả 10 bài đầu: 2 succeeded, 4 degraded, 4 failed vì dưới floor số case.
  Collector v2 vẫn lấy các case đã chứng nhận trong `report.json`, nên run
  degraded hoặc failed-by-floor vẫn đóng góp dữ liệu.

**F2/F3 đang bị chặn:** `ssh a6000` (`thanhkhoi@113.171.83.34`) báo
`Permission denied`. Người dùng sẽ tự cấu hình key cho alias `a6000` và đăng
nhập Hugging Face trên A6000 (`hf auth login`, token lưu ở
`~/.cache/huggingface/token`). **Không yêu cầu và không ghi mật khẩu hay
token.**

## 3. Quy tắc bắt buộc

1. **KHOI đang chạy dịch vụ thật** (8 container `telesale*`). Chỉ làm trong
   `C:\Users\KHOI\ftg-verify`. Không restart, prune hay sửa container, service
   hoặc port nào của người khác. Không pull model hay image mới khi chưa hỏi.
   Mỗi lần dùng KHOI đều phải so danh sách container trước và sau, rồi ghi vào
   log.
2. **A6000:** không dừng tiến trình GPU của người khác. Làm trong
   `~/ftg-finetune` với venv riêng.
3. **Vùng cấm** (xem `cleanup-plan-chatgpt.md` và
   `handoff-chatgpt-finetune.md`): `testgen/experiment/`,
   `scripts/experiment_testgen_models.py`, `config/experiment/*.json` (chỉ
   được điền trường `hardware`), `finetune/scripts/{serving_prompts,collect_serving_dataset,train_matrix,export_gguf}.py`,
   phần nhận diện họ model trong `train_qlora.py`, `pipeline_messages()` trong
   `ollama.py`, và các hook thực nghiệm trong `OllamaClient` / `RefinementPolicy`.
   Bạn **được** sửa các file này nếu có lý do kỹ thuật, nhưng phải: commit
   riêng, mô tả rõ lý do, có test, và báo người dùng trong phần tóm tắt.
   Không được nới quy tắc chứng nhận dữ liệu hay quy tắc so sánh chỉ để có số
   liệu đẹp hơn.
4. **Không xóa dữ liệu** (`output/`, `data/`, `finetune/data/`, artifacts,
   `.db`, log). Không commit `output/`, `finetune/data/`, `finetune/gguf/` hay
   các file token/key.
5. **Thứ tự gọi LLM phía code là khóa replay của frozen set.** Sau khi frozen
   set của cohort đã được ghi, không được sửa code làm thay đổi thứ tự hay số
   lần gọi phía code. Nếu buộc phải sửa, ghi lại frozen set và chạy lại mọi arm.
6. **Các điểm phải dừng hỏi người dùng:**
   - trước khi train full ma trận;
   - trước khi chạy nhánh tham chiếu trên toàn cohort;
   - trước khi chạy 6 arm × 3 replicate;
   - khi ước tính thời gian vượt 12 giờ;
   - khi cần quyết định sửa phía validator.

## 4. Việc cần làm (theo thứ tự)

### T1 — Hoàn tất F1 và tạo dataset v2
1. Kiểm tra batch teacher trên KHOI: process còn chạy không, đã xong bao nhiêu
   bài, có run nào crash không. Ghi checkpoint vào `FINETUNE_LOG.md`.
2. Khi batch xong, chạy collector **bản mới** (đã commit ở bước trên) trên
   output teacher:
   ```
   python finetune/scripts/collect_serving_dataset.py \
     --output-root output/teacher-v2 --destination finetune/data/processed/v2
   ```
   Dán `dataset_manifest.json` vào log. Ngưỡng: ≥ 500 mẫu train và ≥ 90 nhóm
   đề. `template_drift` phải bằng 0; nếu khác 0 thì dừng và điều tra.
3. Chuyển `finetune/data/processed/v2` sang A6000.

### T2 — F2/F3 trên A6000 (sau khi người dùng xác nhận `ssh -o BatchMode=yes a6000` chạy được)
Làm theo `handoff-chatgpt-finetune.md` mục F2 và F3:
1. Khảo sát môi trường, cài venv, ghi `pip freeze`.
2. Dry-run cả 3 họ.
3. Smoke train 64 mẫu cho mỗi họ, ghi thời gian, VRAM, `eval_loss`, số token.
4. Ước lượng thời gian cho cả ma trận, rồi **dừng chờ duyệt**.

Sau khi được duyệt:
1. `train_matrix.py run`, rồi `select`.
2. `export_gguf.py` cho 6 bản: 3 họ × {base, ft}, Q8_0, ghi kèm commit
   llama.cpp.
3. Điền trường `hardware` của các arm local.

### T3 — Thực nghiệm CH2
1. **Nhánh tham chiếu** `ref-gemma4-31b-cloud` trên cohort 50 bài, chạy trên
   KHOI (cần Docker và Ollama cloud). Nhánh này ghi frozen set phía code.
   **Hỏi người dùng trước khi chạy.**
   - Sau khi chạy, báo cáo **tỷ lệ bài dừng ở validator semantic audit**
     (`stop_reason=degraded_official_samples`). Smoke test trước đây cho thấy
     1/2 bài trượt.
   - Nếu tỷ lệ lớn hơn 30%, dừng lại và đề xuất cách sửa phía validator cho
     người dùng quyết định. Chỉ được sửa **trước** khi các arm khác replay.
2. **6 arm local** trên A6000, mỗi arm 3 replicate:
   - Phục vụ từng GGUF bằng `llama-server --jinja -c 16384 -ngl 99 --parallel 1 --port 8080 --alias <arm_id>`.
   - Pipeline (judge Docker) chạy ở máy có Docker. Nếu đó không phải A6000,
     URL trong arm phải trỏ tới llama-server trên A6000 qua đường hợp lệ (SSH
     tunnel). Ghi cách đã dùng vào log.
3. Chạy `summarize` với baseline là bản base của **từng họ** (3 lần). Báo cáo
   chênh lệch ghép cặp `ft − base`, và so sánh giữa các họ ở bản base và bản
   ft.

### T4 — Dọn dư thừa (ưu tiên thấp, làm xen khi đang chờ máy)
Tiếp tục từ **bước 1** của `docs/cleanup-plan-chatgpt.md` (bước 0 và bước V đã
xong). Các ghi chú đã có:
- Bước 2 thêm pin `httpx2==2.16.0` vào `requirements-dev.txt`.
- Thread `judge-operations` gây cảnh báo trong test: ghi lại test nào gây ra.

**Không** làm bước 7–10 (tách `ollama.py`, bỏ shim, tách file lớn) trong lúc
T3 đang chạy hoặc đã có frozen set. Trước khi merge các bước này, chạy lại
smoke test bước V để chứng minh thứ tự gọi LLM không đổi.

## 5. Các vấn đề đã biết cần theo dõi

- `DockerJudge.apply_sandbox_spec` đã bỏ hệ số dư 1.5 (timeout bằng đúng time
  limit của đề). Lời giải tham chiếu Python chậm có thể bị TLE. Cần theo dõi tỷ
  lệ reference bị TLE ở nhánh tham chiếu.
- Giải nén archive trên Windows có thể đổi LF thành CRLF và làm sai hash oracle.
  Luôn chạy audit hash trước khi chạy cohort trên một bản sao mới.
- Với `temperature=0`, model cloud vẫn không hoàn toàn tất định (token khác
  nhau giữa hai lần chạy giống nhau). Vì vậy cần 3 replicate.
- Collector v2 chỉ finetune `generate_baseline_cases` và
  `generate_adaptive_cases`. Các task test-side khác vẫn dùng hành vi của bản
  base; phải nêu giới hạn này trong báo cáo.
- E4B có khoảng 4B tham số hiệu dụng, còn Qwen và Llama là 7–8B. Đây chưa phải
  "cùng quy mô" theo đúng nghĩa. Nếu người dùng muốn, có thể thêm
  Phi-4-mini 3.8B để ghép cặp với E4B.

## 6. Báo cáo lại cho người dùng

Sau mỗi T*, báo cáo ngắn bằng tiếng Việt gồm:
- commit đã tạo;
- số liệu chính;
- điều kiện nào chưa đạt và lý do;
- việc tiếp theo hoặc quyết định cần người dùng đưa ra.

Không tóm tắt lại từng bước đã làm.
