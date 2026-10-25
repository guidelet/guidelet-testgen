# Pipeline hiện tại của Final Testcase Generator

## 1. Phạm vi tài liệu

Tài liệu này mô tả pipeline hiện tại dựa trên ba nhánh/worktree của cùng repository:

1. `Final_TestcaseGenerator-Standard_v1`;
2. `Final_TestcaseGenerator-Standard_RecipeOutput`;
3. `Final_TestcaseGenerator`, nhánh `Standard` hiện tại.

Có thể xem quá trình phát triển như sau:

```text
Standard_v1
  -> Standard_RecipeOutput
  -> Standard (hiện tại)
```

- `Standard_v1` đặt nền tảng cho checker nhiều đáp án, fallback an toàn và khóa test suite.
- `Standard_RecipeOutput` bổ sung recipe cho input lớn, chứng nhận coverage bằng bằng chứng, kiểm toán và sửa validator, cùng các cơ chế kiểm soát output LLM.
- `Standard` kế thừa toàn bộ thay đổi trước đó và sửa lỗi coverage bằng 0 giả, bổ sung coverage evidence repair và bằng chứng cho thuộc tính toàn cục của input.

Pipeline hiện tại không đơn giản là yêu cầu LLM sinh testcase. Đây là một chuỗi sinh, kiểm tra, chứng nhận và đánh giá nhiều tầng:

```text
Đề bài
  -> Test model
  -> Output checker
  -> Validator
  -> AC reference pool
  -> Certified mutant pool
  -> Sinh testcase nhiều vòng
  -> Validator + reference consensus
  -> Đánh giá development mutants
  -> Khóa test suite
  -> Holdout evaluation
  -> CodeNet oracle tùy chọn
  -> Report và artifacts audit
```

---

## 2. Mục tiêu của pipeline

Pipeline nhận một đề bài lập trình thi đấu và cố gắng tạo ra một test suite có khả năng:

- giữ cho các lời giải đúng tiếp tục được chấp nhận;
- phát hiện các lời giải sai có lỗi cụ thể;
- bao phủ các boundary, relation, sequence, formatting và stress condition quan trọng;
- cung cấp expected output đáng tin cậy thông qua đồng thuận của nhiều reference;
- không dùng CodeNet oracle để hướng dẫn quá trình sinh test;
- lưu đầy đủ bằng chứng để có thể audit lại một lần chạy.

Triết lý chính là:

> LLM chỉ đề xuất. Validator, checker, reference consensus và judge mới quyết định một artifact có được chứng nhận hay không.

---

## 3. Đầu vào và cấu hình mặc định

Pipeline nhận các đầu vào chính:

- `problem_id`, ví dụ `p00254` hoặc `cf1003b`;
- `statement.md`;
- checker cục bộ nếu có tại `data/problems/<problem_id>/checker.json`;
- validator cục bộ nếu có tại `data/problems/<problem_id>/validator.py`;
- cấu hình pipeline, judge, runtime và sandbox;
- tùy chọn CodeNet oracle.

Các giá trị mặc định quan trọng trong `config/pipeline.json` hiện tại:

| Tham số | Giá trị mặc định |
| --- | ---: |
| AC candidates | 3 |
| WA/mutant candidates | 5 |
| Vòng sinh solution tối đa | 5 |
| Test cơ sở mỗi vòng | 10 |
| Số vòng refinement mặc định | 2 |
| Số vòng refinement tối đa | 3 |
| Số vòng tối thiểu | 2 |
| Tổng test tối thiểu | 18 |
| Top-up mỗi vòng | 1 |
| Sửa input bị validator từ chối | 1 lần |
| Mutant replacement rounds | 4 |
| Mutant recovery rounds bổ sung | 4 |
| Holdout fraction | 20% |
| Minimum verified mutants | 3 |
| Critical coverage target | 100% |
| Normal coverage target | 90% |

CLI cho phép `iterations` từ 1 đến 3. Mặc dù một số tài liệu cũ mô tả mặc định ba vòng, cấu hình hiện tại đặt mặc định là hai vòng.

---

## 4. Khởi tạo và lựa chọn judge

Pipeline lựa chọn judge trước khi gọi LLM hoặc sinh code.

### 4.1. Các chế độ judge

- `local`: bắt buộc sử dụng Docker local.
- `remote`: sử dụng Docker trên máy KHOI qua SSH.
- `auto`: kiểm tra Docker local trước; nếu không hoạt động thì thử remote judge.
- `native`: chạy trực tiếp trên Linux host, chỉ dành cho smoke test và phải xác nhận bằng `--allow-unsafe-native-judge`.

Việc fallback từ local sang remote chỉ diễn ra ở bước khởi tạo. Khi run đã bắt đầu, pipeline không đổi judge giữa chừng nhằm tránh trộn artifact và kết quả từ hai môi trường khác nhau.

### 4.2. Retry lỗi hạ tầng

Judge được bọc bởi `RetryingJudge`.

- Chỉ verdict `INFRA` được retry.
- `WA`, `RE`, `CE` và `TLE` không được retry như lỗi hạ tầng.
- Mặc định tối đa ba lần.
- Delay tăng theo cấp số nhân, mặc định từ hai giây và bị giới hạn tối đa mười giây.
- Lỗi cấu hình chắc chắn như không có runtime phù hợp không được retry.

Nếu hết retry mà vẫn `INFRA`, pipeline ném `InfrastructureError` thay vì tiếp tục tính metric trên tập kết quả thiếu.

---

## 5. Lựa chọn LLM và provider fallback

Pipeline hỗ trợ các backend:

- Ollama;
- llama-server tương thích OpenAI API;
- Claude;
- ChatGPT qua Codex CLI;
- task router.

### 5.1. Task router

Task router gửi các task fine-tuned sau tới llama-server:

- `GENERATE_CASES`;
- `REPAIR_WITNESSES`.

Các task còn lại được gửi tới Ollama tổng quát. Nếu fine-tuned endpoint lỗi, router thử lại bằng default client.

### 5.2. Provider fallback

Khi chạy Ollama và bật `--llm-fallback`, chuỗi fallback có thể là:

```text
Ollama chính
  -> Ollama fallback model
  -> Claude
```

Trong cấu hình `Standard` hiện tại, `llm_fallback_enabled` mặc định là `false`. Model chính và fallback cũng đang cùng là `gemma4:31b-cloud`, vì vậy mặc định không có chuyển model thực tế.

Task `REPAIR_WITNESSES` chỉ dùng client đầu tiên trong `FallbackLLMClient`. Đây là lựa chọn có chủ đích để tránh tăng chi phí và latency của một tác vụ sửa tùy chọn.

### 5.3. Optional task fallback

Với task có `FailurePolicy.OPTIONAL`, nếu mọi backend đều lỗi, pipeline trả về kết quả trung tính thay vì dừng toàn run. Ví dụ:

- audit trả `insufficient_evidence`;
- repair batch trả danh sách rỗng;
- generate cases tùy chọn trả không có case;
- metadata coverage repair giữ nguyên dữ liệu cũ.

Task bắt buộc không được phép giả vờ thành công theo cách này.

---

## 6. Chống lỗi transport và JSON của LLM

### 6.1. Transport retry

Một request có thể retry với các lỗi tạm thời như:

- HTTP 429;
- HTTP 500, 502, 503 hoặc 504;
- remote disconnect;
- một số connection error.

Hard timeout không được gửi lại ngay vào cùng endpoint. Job cũ có thể vẫn đang chạy trên server; gửi lại có thể tạo queue Ollama không giới hạn. Endpoint gate sẽ tạm đánh dấu endpoint là bận hoặc áp dụng cooldown.

### 6.2. Sửa JSON cục bộ

Trước khi gọi lại model, parser thử sửa những lỗi phổ biến:

- lấy JSON bên trong Markdown fence;
- bỏ phần giải thích đứng trước `{` hoặc `[`;
- escape control characters trong JSON string;
- xóa trailing comma;
- dùng `raw_decode` để bỏ suffix prose;
- bọc root array vào key phù hợp nếu contract yêu cầu một object chứa array;
- unwrap single-item array cho một số task đặc biệt.

### 6.3. Retry JSON bằng model

Mặc định có hai JSON attempts. Cách retry phụ thuộc loại task:

- Test model: giữ đề bài và response cũ để model sửa đúng schema.
- Testcase lớn: bỏ response lỗi và yêu cầu sinh lại bằng compact recipe.
- Witness lớn: bỏ response lỗi và yêu cầu witness recipe.
- Source code bị truncate hoặc lặp: bỏ hoàn toàn response cũ và sinh lại từ đầu.
- Task nhỏ: có thể gửi JSON lỗi lại cho model để sửa trực tiếp.

Nếu lần cuối vẫn lỗi, pipeline ném `LLMResponseError`.

Toàn bộ raw response, request, task type, model, attempt và SHA-256 được lưu trong `llm-raw/` để audit.

---

## 7. Dựng test model độc lập từ đề bài

Trước khi sinh AC hoặc mutant, pipeline yêu cầu LLM dựng `test-model.json` chỉ từ statement.

Test model mô tả:

- input grammar;
- constraints;
- variables và domain;
- relations giữa các trường;
- output partitions;
- sequence hoặc state behavior;
- fault model;
- checker dự kiến;
- time và memory dự kiến;
- coverage obligations.

Mỗi coverage obligation có:

- `id`;
- `category`;
- `priority`;
- `required`;
- `description`.

Việc dựng test model trước candidate pool giúp vòng baseline không bị overfit vào mutant cụ thể.

Test model được chuẩn hóa nhằm giới hạn dữ liệu không tin cậy:

- tối đa 80 obligations;
- ID được làm sạch và chống trùng;
- checker lạ bị hạ về `TOKEN`;
- epsilon phải nằm trong miền hợp lệ;
- time limit bị giới hạn trong khoảng 0.1 đến 60 giây;
- memory bị giới hạn từ 32 đến 4096 MB.

Nếu output hiện tại đã có `test-model.json` hợp lệ và có coverage obligations, pipeline tái sử dụng checkpoint thay vì gọi lại LLM.

---

## 8. Chọn và chứng nhận output checker

### 8.1. Checker lưu sẵn

Nếu `checker.json` tồn tại, pipeline ưu tiên checker cục bộ. Các loại checker hiện có gồm:

- `EXACT`;
- `TOKEN`;
- `CASE_INSENSITIVE_TOKEN`;
- `DECIMAL_EXACT`;
- `FLOAT`;
- `PYTHON_SCRIPT`;
- `GENERATED_PYTHON_SCRIPT`.

### 8.2. Auto checker thông thường

Nếu không có checker profile hoặc người dùng bật `--auto-checker`, pipeline có thể lấy loại checker từ test model, gồm TOKEN, case-insensitive token, EXACT hoặc FLOAT.

### 8.3. Checker cho bài có nhiều đáp án

Đây là phần được đưa vào từ `Standard_v1`.

Pipeline phát hiện những bài cho phép nhiều output đúng, ví dụ các câu như:

- `print any ...`;
- `if multiple answers ...`;
- `any valid construction ...`.

Nếu bài cần checker phụ thuộc input nhưng checker hiện tại chỉ so sánh với một expected output, pipeline yêu cầu LLM sinh Python checker.

Checker có tối đa ba lần sinh và chứng nhận:

1. Kiểm tra contract `requires_expected_output`.
2. Static safety trên AST.
3. Cấm file, network, subprocess, dynamic execution và reflection nguy hiểm.
4. Chạy official output hai lần để kiểm tra tính ổn định.
5. Bắt checker từ chối output vô nghĩa.
6. Bắt checker từ chối output đúng nhưng bị nối thêm token rác.

Chỉ checker vượt toàn bộ probe mới được dùng.

Checker LLM được ghi nhận với trust level:

```text
generated_unreviewed
```

Nếu không chứng nhận được checker:

- pipeline không âm thầm quay lại TOKEN;
- chuyển sang official-sample degraded suite;
- nếu người dùng yêu cầu oracle, oracle bị đánh dấu `skipped_uncertified_checker`.

Cơ chế này sửa lỗi từng xảy ra với các bài constructive như `cf1003b` và `cf1004b`, nơi output khác sample vẫn hoàn toàn hợp lệ.

---

## 9. Sinh validator và candidate solutions

Pipeline sinh:

- các AC candidates độc lập;
- validator Python;
- semantic analysis;
- semantic probes cho validator;
- các mutant dựa trên AC parent sau khi reference đã được chứng nhận.

Validator và source LLM không được chạy trực tiếp trên host. Chúng phải được compile và thực thi bằng judge.

Nếu có validator kiểm toán sẵn tại:

```text
data/problems/<problem_id>/validator.py
```

pipeline ưu tiên dùng validator đó. Validator LLM vẫn được lưu làm artifact đối chiếu.

---

## 10. Kiểm toán và sửa validator

Đây là phần được bổ sung trong `Standard_RecipeOutput`.

Một validator compile thành công chưa đủ để được tin. Pipeline chạy semantic probes gồm:

- input hợp lệ phải trả `PASS`;
- input không hợp lệ phải trả `RE`;
- mọi official sample phải được chấp nhận.

Nếu validator không khớp semantic probes:

1. Pipeline đọc source validator hiện tại.
2. Gửi source, audit và lỗi cho LLM.
3. Sinh validator thay thế.
4. Compile validator mới.
5. Chạy lại semantic audit.
6. Lặp tối đa hai replacement rounds.

Nếu vẫn sai, primary flow thất bại và có thể chuyển sang official-sample degraded fallback.

Artifacts liên quan:

```text
generated/validator-semantic-audit.json
generated/validator-semantic-audit-XX.json
generated/validator-replacement-XX-certification.json
```

---

## 11. Chứng nhận AC reference pool

Một AC candidate chỉ trở thành reference khi:

1. compile `PASS`;
2. chạy qua tất cả official samples;
3. output được checker hiện tại chấp nhận.

Pipeline cần ít nhất hai reference để tạo consensus.

Nếu thiếu reference:

- yêu cầu LLM sinh AC thay thế cho số còn thiếu;
- compile và chứng nhận lại;
- nếu cuối cùng vẫn ít hơn hai reference, pipeline dừng primary flow.

### 11.1. Reference consensus

Khi cần expected output cho testcase mới:

1. Chạy hai reference đầu tiên.
2. Nếu cả hai `PASS` và output tương đương theo checker, dừng sớm.
3. Nếu không, chạy thêm toàn bộ reference pool.
4. Chọn một output có quorum ít nhất hai reference.

Output rỗng không được xem là usable nếu checker yêu cầu expected output.

Consensus làm giảm rủi ro một reference sai, nhưng không phải bằng chứng toán học rằng đáp án đúng. Hai reference độc lập vẫn có thể cùng mắc một lỗi.

---

## 12. Sinh và chứng nhận mutant

Mutant không được tính là lời giải sai chỉ vì LLM gắn nhãn `candidate_wa`.

Mỗi mutant có metadata như:

- parent AC;
- mutation operator;
- bug class;
- bug origin;
- failure condition;
- target behavior;
- witness input;
- sample-preservation reason.

### 12.1. Chứng nhận strict mutant

Mutant phải:

1. Compile thành công.
2. Qua mọi official sample.
3. Witness được validator chấp nhận.
4. Ít nhất hai AC reference đồng thuận expected output.
5. Mutant cho output khác theo checker hoặc bị RE/TLE.
6. Failure phải lặp lại ổn định qua hai trial.

`CE` và `INFRA` không bao giờ được tính là mutant bị giết.

### 12.2. Sửa witness

Witness được xem là có thể sửa nếu:

- bị thiếu;
- bị validator từ chối;
- không phân biệt mutant với reference;
- failure không ổn định.

Nếu witness chỉ sai framing, prompt yêu cầu sửa format input mà không sửa code hay thay bug hypothesis.

### 12.3. Replacement và recovery

Nếu pool chưa đủ:

- sinh mutant thay thế;
- dùng oversampling mặc định 1.5;
- tối đa bốn replacement rounds thông thường;
- nếu vẫn thiếu minimum, thử tối đa bốn recovery rounds bổ sung;
- mutant đã chứng nhận được giữ lại, không làm lại từ đầu.

Với năm WA candidates mặc định, minimum thường là:

```text
max(3, ceil(5 * 0.6)) = 3
```

Nếu sau toàn bộ recovery vẫn chưa đạt ba mutant, primary flow thất bại.

### 12.4. Official-sample mutant fallback

Mutant fail official sample không hữu ích bằng sample-preserving mutant, nhưng vẫn có thể chứng minh là code sai.

Pipeline giữ loại mutant này làm reserve nếu:

- lỗi sample lặp lại giống nhau qua hai trial;
- không có CE hoặc INFRA;
- failure không flaky.

Chỉ sau khi hết replacement, reserve mới được promote để đủ minimum pool. Report ghi rõ:

```text
verification_tier = official_sample_fallback
```

Loại mutant này không bị trình bày như strict sample-preserving mutant.

---

## 13. Tách development và holdout

Nếu pool có ít nhất năm mutant và holdout fraction lớn hơn 0:

- một phần mutant được giấu làm holdout;
- phần còn lại là development mutants;
- chỉ development mutants được dùng để sinh feedback và testcase;
- holdout chỉ được chạy sau khi test suite đã khóa.

Với năm mutant và tỷ lệ 20%, thông thường có bốn development mutants và một holdout mutant.

Cơ chế này giảm nguy cơ test suite overfit trực tiếp vào các mutant đã được đưa vào prompt.

---

## 14. Vòng refinement testcase

### 14.1. Vòng baseline

Vòng đầu chỉ sử dụng:

- statement;
- input contract;
- test model;
- coverage obligations.

Vòng baseline không được thấy:

- mutant source;
- execution result;
- CodeNet oracle.

Official samples cũng được đưa qua quy trình chứng nhận ở iteration đầu.

### 14.2. Các vòng adaptive

Các vòng sau nhận feedback gồm:

- mutant còn sống;
- source hoặc source diff;
- bug hypothesis;
- test đã được chứng nhận;
- test bị reject hoặc quarantine;
- hypothesis đã bị chứng minh sai;
- coverage còn thiếu;
- TNR hiện tại;
- quota và nhu cầu top-up.

Mỗi testcase adaptive được yêu cầu có:

- target solution IDs;
- hypothesis ID;
- predicted expected;
- predicted candidate output;
- lý do output dự kiến khác nhau;
- coverage tags;
- coverage evidence.

Predicted output chỉ là hint phục vụ refinement. Nó không được dùng làm expected output có thẩm quyền.

---

## 15. Dynamic testcase quota

Số testcase cần sinh trong mỗi vòng thay đổi dựa trên áp lực kiểm thử:

- số mutant còn sống;
- khoảng thiếu TNR so với 0.9;
- số critical obligations chưa cover;
- số proposal bị reject hoặc duplicate ở vòng trước;
- số vòng không có tiến triển.

Quota tối đa bị giới hạn bằng ba lần base quota. Với base bằng 10, quota mỗi vòng nằm trong khoảng 10 đến 30 testcase.

---

## 16. Recipe cho input lớn

Đây là nội dung chính của nhánh `Standard_RecipeOutput`.

Literal input chỉ được dài tối đa 2.000 ký tự. Test lớn phải sử dụng `input_parts`.

Ví dụ sequence recipe:

```json
[
  "100000 1\n",
  {"start": 1, "step": 1, "count": 100000, "separator": " "},
  "\n"
]
```

Ví dụ repeat recipe:

```json
[
  {"text": "0 ", "repeat": 50000},
  "\n"
]
```

Giới hạn recipe:

- từ 1 đến 64 parts;
- tối đa 200.000 item hoặc repeat;
- tối đa 2.000.000 ký tự sau expansion;
- không chạy code hay expression;
- không chấp nhận `.repeat()`, Python expression hoặc ellipsis;
- không cho cả literal input và recipe cùng tồn tại;
- `input: null` được coi như không có literal nếu `input_parts` hợp lệ.

`predicted_expected` và `predicted_candidate_output` dài quá 256 ký tự bị xóa về chuỗi rỗng. `reason_for_difference` bị giới hạn 500 ký tự.

---

## 17. Chứng nhận từng testcase

Một proposal không được thêm trực tiếp vào suite.

### 17.1. Chuẩn hóa và dedup

- Newline được chuẩn hóa.
- Input được hash SHA-256.
- Input trùng không được thêm lại.
- Coverage evidence hợp lệ của proposal trùng có thể được merge vào testcase đã tồn tại.

### 17.2. Validator

Validator chạy trong sandbox.

Nếu validator từ chối:

- testcase được đưa vào quarantine;
- LLM có thể sửa input theo cùng testing intent;
- mặc định sửa tối đa một lần;
- batch repair giữ `proposal_index` để không gắn nhầm kết quả sửa cho proposal khác.

Nếu validator từ chối official sample, pipeline dừng vì validator không đáng tin cậy.

### 17.3. Reference consensus

Input qua validator tiếp tục được chạy trên reference pool.

- Phải có ít nhất hai reference đồng thuận.
- Nếu không đồng thuận, testcase bị quarantine.
- Pipeline không tự chế expected output.

### 17.4. Official expected

Với official sample, consensus còn phải được checker xác nhận so với official output.

Với checker input-aware, official output chỉ là một đáp án hợp lệ, không nhất thiết là output canonical duy nhất.

### 17.5. Expected output cuối

- Checker cần expected: dùng official expected hoặc consensus output.
- Checker input-aware không cần expected: file `.out` có thể không được tạo.

---

## 18. Coverage evidence

Pipeline không còn tin coverage chỉ vì LLM gắn một tag.

Một coverage tag chỉ được giữ khi có bằng chứng gắn với input thật và input đã qua validator/reference certification.

### 18.1. Verbatim excerpt

`input_excerpt` phải:

- là chuỗi không rỗng;
- dài không quá 240 ký tự;
- xuất hiện nguyên văn trong input.

Placeholder như `... repeated 50 times ...` không được chấp nhận nếu nó không thực sự có trong stdin.

### 18.2. Structured input fact

Đối với thuộc tính toàn cục không thể chứng minh bằng một excerpt ngắn, `Standard` hỗ trợ `input_fact`:

- `nonempty_line_count`;
- `token_count`;
- `character_count`;
- `first_nonempty_line`;
- `last_nonempty_line`.

Ví dụ:

```json
{
  "tag": "max-dataset-count",
  "input_fact": {
    "kind": "nonempty_line_count",
    "value": 51
  },
  "rationale": "50 datasets plus the terminating line"
}
```

Pipeline tự tính lại fact. Nếu type hoặc value không khớp, evidence bị loại.

---

## 19. Metadata-only coverage repair

Đây là sửa đổi quan trọng nhất của `Standard` hiện tại.

Trước đây, model có thể trả:

- `coverage_tags` nhưng thiếu evidence;
- evidence sai kiểu;
- placeholder không tồn tại trong input.

Testcase vẫn hợp lệ nhưng coverage bị tính bằng 0, dẫn tới false degradation.

Hiện tại:

1. Pipeline xác định tag nào chưa có evidence hợp lệ.
2. Gửi một optional LLM request để sửa metadata.
3. LLM không được thay đổi hoặc sinh lại stdin.
4. LLM chỉ được bổ sung coverage evidence.
5. Evidence được kiểm tra lại cục bộ.
6. Nếu repair lỗi, testcase vẫn được giữ nhưng tag không chứng minh được bị loại.

Coverage repair không thể biến một input sai thành đúng và không thay thế validator hay reference consensus.

---

## 20. Sửa input và top-up

### 20.1. Input repair

Input bị validator từ chối có thể được gửi lại cho LLM để sửa framing hoặc constraint, nhưng phải giữ testing intent ban đầu.

Mỗi repair phải giữ `proposal_index`, coverage intent, target mutant và hypothesis nếu chúng còn hợp lệ.

### 20.2. Top-up

Nếu số testcase được chứng nhận thấp hơn `requested_count`:

1. Pipeline tính số `missing`.
2. Yêu cầu LLM sinh đúng số test còn thiếu.
3. Ưu tiên critical obligations chưa cover.
4. Không lặp input đã certified hoặc rejected.
5. Chạy lại đầy đủ validator, consensus và dedup.

Mặc định có một top-up round mỗi iteration.

Nếu một request trong nhóm sinh testcase lỗi nhưng các request trước đã thành công, pipeline giữ kết quả thành công. Chỉ khi toàn bộ job đều lỗi mới propagate lỗi lên tầng trên.

---

## 21. Audit mutant còn sống

Nếu chưa đạt điều kiện dừng và vẫn còn mutant sống, pipeline gọi `audit_batch`.

LLM phân loại mutant thành:

- `counterexample_found`;
- `likely_equivalent`;
- `nondeterministic_ub`;
- `insufficient_evidence`.

Audit có thể đề xuất counterexample hoặc hypothesis mới, nhưng kết quả audit không tự được tin. Nó chỉ trở thành feedback cho vòng tiếp theo. Testcase cuối cùng vẫn phải qua validator và reference consensus.

Failed hypotheses được lưu để model không lặp lại ý tưởng đã bị execution disproving.

---

## 22. Điều kiện dừng

Pipeline chỉ dừng sớm khi đồng thời đạt tất cả điều kiện:

1. TPR development lớn hơn hoặc bằng 0.90.
2. TNR development lớn hơn hoặc bằng 0.90.
3. Critical coverage đạt target, mặc định 100%.
4. Normal coverage đạt target, mặc định 90%.
5. Đã chạy đủ số vòng tối thiểu.
6. Có ít nhất số testcase tối thiểu.
7. Không còn mutant sống hoặc đã stalled đủ số vòng cấu hình.

Nếu đạt toàn bộ:

```text
quality_status = qualified
stop_reason = all_quality_criteria_met
```

Nếu hết iteration nhưng chưa đạt, suite vẫn có thể được xuất nhưng:

```text
quality_status = degraded
```

---

## 23. Khóa test suite và holdout

Sau refinement:

1. Pipeline ghi các file `.in`.
2. Chỉ ghi `.out` nếu checker yêu cầu expected output.
3. Tạo `test-suite.lock.json` cùng SHA-256.
4. Sau khi khóa mới chạy holdout.
5. Sau holdout mới chạy CodeNet oracle nếu được yêu cầu.

Holdout kiểm tra lại suite lock trước khi chạy. Execution log được tách riêng:

```text
executions-holdout.jsonl
```

Điều này ngăn test generation nhìn thấy hoặc thích nghi theo holdout result.

---

## 24. CodeNet oracle

Oracle có thể đến từ:

- bundle cache cục bộ;
- `data/problems/<id>/oracle`;
- SSH host cấu hình trong `config/oracle.json`.

Remote workflow:

1. Tạo thư mục tạm `/tmp/testgen-export.XXXXXXXX`.
2. SCP exporter và runtime config.
3. Tạo virtual environment tạm.
4. Cài đúng phiên bản `pyarrow`.
5. Đọc parquet và chọn bounded AC/WA pool.
6. Tạo bundle tar nhỏ.
7. Tải bundle về local.
8. Xóa thư mục tạm remote.
9. Kiểm tra path traversal trong archive.
10. Kiểm SHA-256 từng source.

Giới hạn mặc định tối đa 100 source mỗi label.

Oracle không được dùng trong generation hoặc refinement. Nó chỉ được chạy sau suite lock.

Nếu oracle lỗi:

- suite đã khóa vẫn được giữ;
- `oracle_status = failed`;
- `quality_status` bị hạ thành `degraded`;
- degradation reason được ghi vào report;
- có thể dùng `--resume-oracle` để tiếp tục mà không gọi lại LLM.

Resume kiểm tra problem ID, test files, expected files, checkpoint và suite hash trước khi chấm lại.

---

## 25. Fallback toàn pipeline về official samples

Nếu primary pipeline gặp lỗi degradable và đề có official samples, pipeline tạo degraded suite từ sample thay vì làm mất toàn bộ run.

Nhóm lỗi degradable hiện gồm:

- `LLMTransportError`;
- `LLMResponseError`;
- `EndpointBusyError`;
- `TimeoutError`;
- `ConnectionError`;
- `OSError`;
- `RuntimeError`.

Degraded flow:

1. Copy official sample inputs.
2. Dùng official expected nếu checker cần.
3. Ghi test files.
4. Khóa suite.
5. Tạo report với `iterations_used = 0`.
6. Ghi `quality_status = degraded` cùng lý do lỗi.
7. Nếu checker hợp lệ, oracle vẫn có thể chạy.
8. Nếu special checker chưa được chứng nhận, oracle bị skip.

Official-sample degraded suite chỉ là artifact cứu hộ, không phải bộ testcase đạt chất lượng đầy đủ.

Do `RuntimeError` được bắt khá rộng, một số lỗi nội bộ cũng có thể bị chuyển thành degraded fallback. Hệ thống sử dụng kết quả phải đọc `quality_status` và `degradation_reasons`, không chỉ kiểm tra exit code.

---

## 26. Sandbox và verdict

Mỗi container mặc định có:

- network bị tắt;
- root filesystem read-only;
- drop toàn bộ Linux capabilities;
- `no-new-privileges`;
- PID limit 64;
- RAM 512 MiB;
- 1 CPU;
- `/tmp` tmpfs 32 MiB;
- compile timeout 90 giây;
- runtime timeout mặc định 5 giây;
- stdout lưu tối đa 64 KiB;
- stderr lưu tối đa 8 KiB.

Các verdict gồm:

- `PASS`;
- `WA`;
- `RE`;
- `CE`;
- `TLE`;
- `INFRA`.

Docker invocation timeout được xem là `INFRA`, không phải TLE của submission. Pipeline cố xóa chính container bị treo.

Một hạn chế hiện tại là stdout/stderr vẫn được `subprocess.run` thu vào bộ nhớ trước khi bị cắt theo giới hạn lưu artifact.

---

## 27. Metrics

TPR được tính theo công thức:

```text
số candidate/reference AC qua suite
-----------------------------------
       số AC có thể đánh giá
```

TNR được tính theo công thức:

```text
số mutant hoặc WA bị WA, RE hoặc TLE
-------------------------------------
          số WA có thể đánh giá
```

`CE` và `INFRA` không nằm trong mẫu số logic.

Các metric được đặt tên `label_based` vì:

- nhãn AC/WA do LLM tạo có thể sai;
- nhãn CodeNet là verdict lịch sử;
- checker hoặc toolchain hiện tại có thể khác môi trường gốc;
- TLE có thể là lỗi hiệu năng chứ không nhất thiết là logic bug.

Pipeline báo riêng:

- development metrics;
- holdout metrics;
- oracle metrics;
- metric gap giữa LLM pool và CodeNet pool.

---

## 28. Artifacts của một run

Một output điển hình có cấu trúc:

```text
output/<problem>/<timestamp>/
|-- statement.md
|-- run-config.json
|-- test-model.json
|-- generated/
|   |-- generation.json
|   |-- validator.py
|   |-- validator-semantic-audit.json
|   |-- reference-certification.json
|   |-- mutant-certification.json
|   |-- output_checker.py
|   `-- checker-certification.json
|-- refinement/
|   |-- feedback-0.json
|   |-- case-plan-0.json
|   `-- case-plan-0-topup-1.json
|-- context/
|   |-- candidates/
|   `-- audits/
|-- tests/
|   |-- *.in
|   `-- *.out
|-- iteration-0.json
|-- test-suite.lock.json
|-- checkpoint.json
|-- executions-llm.jsonl
|-- executions-holdout.jsonl
|-- latency.jsonl
|-- llm-raw/
|-- oracle/
|   `-- executions.jsonl
`-- report.json
```

Nhờ đó, một testcase có thể được truy vết qua toàn bộ chuỗi:

```text
LLM proposal
  -> recipe expansion
  -> validator result
  -> reference consensus
  -> candidate verdict
  -> coverage evidence
  -> final locked suite
```

---

## 29. Khác biệt giữa ba nhánh

### 29.1. `Standard_v1`

Các thay đổi chính:

- nhận diện bài có nhiều đáp án;
- sinh và chứng nhận input-aware checker;
- static safety cho generated checker;
- graceful fallback về official samples;
- skip oracle khi checker chưa được chứng nhận;
- hỗ trợ optional expected output cho generated checker.

### 29.2. `Standard_RecipeOutput`

Kế thừa `Standard_v1` và bổ sung:

- `input_parts` recipe cho testcase và witness lớn;
- completion budget 32.768 token;
- giới hạn literal stdin 2.000 ký tự;
- giới hạn predicted output và explanation;
- coverage evidence gắn với input;
- không dùng expected output rỗng làm consensus;
- semantic validator audit;
- tối đa hai lần tái sinh validator;
- compact witness generation và repair;
- thêm các bài CodeNet khó và remote exporter.

### 29.3. `Standard` hiện tại

Kế thừa toàn bộ thay đổi trước đó và sửa tiếp:

- optional metadata-only coverage repair;
- chấp nhận `input: null` cùng recipe hợp lệ;
- hỗ trợ structured `input_fact`;
- không tin placeholder hoặc ellipsis;
- tránh normalize recipe hai lần;
- giữ được large recipe sau expansion;
- coverage claim sai vẫn bị loại sau repair;
- ghi nhận rõ các failure mode upstream còn tồn tại.

---

## 30. Các giới hạn còn lại

1. Hai reference cùng đồng ý vẫn có thể cùng sai.

2. Generated checker đã qua probe vẫn chỉ có mức tin cậy `generated_unreviewed`.

3. Pipeline kiểm chứng được excerpt hoặc fact, nhưng chưa thể chứng minh tổng quát rằng một fact đủ để thỏa một coverage obligation viết bằng ngôn ngữ tự nhiên.

4. Nested testcase schema chưa được cưỡng chế hoàn toàn ở provider boundary. Model vẫn có thể trả expression kiểu JavaScript hoặc JSON quá lớn.

5. Chưa có deadline tổng thống nhất cho toàn job. Timeout và retry đang nằm ở nhiều tầng.

6. LLM inference phần lớn vẫn tuần tự. `judge_workers` và `compile_workers` chỉ tăng song song ở compile và execution.

7. Official-sample degraded suite không phải một test suite hoàn chỉnh.

8. Checker TOKEN mặc định cho bài không có profile chỉ nên được xem là provisional.

9. Native judge không có container isolation và chỉ phù hợp với smoke test trong môi trường đã cô lập.

10. Một run có thể kết thúc với exit code thành công nhưng `quality_status = degraded`. Consumer phải đọc report.

11. Labels của LLM và CodeNet đều chưa phải ground truth tuyệt đối.

12. stdout/stderr hiện được thu đầy đủ vào RAM rồi mới cắt khi lưu.

---

## 31. Kết luận

Pipeline hiện tại là một hệ thống nhiều tầng theo mô hình:

```text
LLM đề xuất
  -> deterministic validation
  -> multi-reference consensus
  -> bounded repair/replacement
  -> adaptive refinement
  -> locked evaluation
  -> auditable reporting
```

Các fallback được thiết kế để giữ lại artifact và khả năng điều tra, nhưng không biến dữ liệu chưa được chứng nhận thành dữ liệu đáng tin cậy. Nhánh `Standard` hiện tại là phiên bản đầy đủ nhất và nên được sử dụng làm mô tả chính thức cho pipeline hiện hành.
