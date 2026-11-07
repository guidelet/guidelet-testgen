# Tiêu chí chọn 50 đề đánh giá CH2 (eval-50), phiên bản 4

Bộ đề này **chỉ dùng để đánh giá** các nhánh sinh test (base, finetune, tham chiếu). Không bao giờ
được dùng để train, làm dữ liệu teacher hay tinh chỉnh prompt.

Cấu trúc bộ đề: **5 loại checker × 10 đề = 50 đề**. Trong mỗi loại có **5 mức độ khó × 2 đề**. Như vậy cả
loại checker lẫn mức độ khó đều cân bằng, và mỗi ô (loại × mức) có đúng 2 đề.

## A. Nguồn đề

1. Được lấy từ hai nguồn:
   - **CodeNet** (AtCoder, AOJ);
   - **Codeforces** qua dataset `open-r1/codeforces` (đề, rating, tag, checker) và
     `open-r1/codeforces-submissions` (lời giải AC/WA).
2. Với Codeforces, ghi **revision SHA đầy đủ** của cả hai dataset vào selection. Không dùng `main`.
3. Nên dùng Codeforces cho các loại checker C, D và E (mục C). Codeforces có rating để chia độ khó, và
   thông tin checker giúp xác định đề cần special judge.

## B. Loại trừ bắt buộc (chống rò rỉ dữ liệu)

4. Không dùng ID nào trong `data/problem-sets/ch2-eval40-exclude.json` (195 ID, gồm cả CodeNet
   `pNNNNN` và Codeforces `cf<contest><index>`). Danh sách này gồm:
   - mọi đề đã có trong `data/problems/` (trừ 48 đề ứng viên 20261106);
   - mọi đề có trong file SFT;
   - holdout đánh giá 50 đề;
   - cohort `ch2-v1`.
5. Không lấy đề trùng nội dung với đề đã dùng, kể cả khi khác ID (ví dụ cùng một bài xuất hiện ở hai
   nguồn). Tiêu chí so: tên đề đã chuẩn hoá cộng 2 cặp ví dụ đầu.
6. Có thể giữ những đề của bộ 20261106 vẫn đạt các tiêu chí dưới đây.

## C. Năm loại checker, mỗi loại 10 đề

| Loại | `checker_kind` | Số đề | Điều kiện để vào loại |
|---|---|---|---|
| A. Token | `TOKEN` | 10 | Đáp án duy nhất, so theo token: số nguyên, chuỗi, nhiều dòng. Kiểu `wcmp` của testlib. |
| B. Yes/No | `CASE_INSENSITIVE_TOKEN` (hoặc `TOKEN` nếu đề phân biệt hoa thường) | 10 | Đáp án chính là Yes/No, Possible/Impossible hoặc tương tự. Có thể in kèm dữ liệu khi trả lời Yes, miễn dữ liệu đó là duy nhất. |
| C. Số thực | `FLOAT` + `epsilon` | 10 | Đề ghi rõ sai số cho phép, ví dụ "absolute or relative error at most 10^-6". Ghi epsilon và kiểu sai số (`abs_or_rel`, `abs`, `rel`). **Toàn bộ output là số** (xem mục G). |
| D. Nhiều đáp án: chọn một | `SPECIAL` | 10 | "If there are multiple answers, print any". Đáp án là **một giá trị hoặc một dãy/tập ngắn** được chọn trong nhiều lời đúng (ví dụ chọn một tập đồ chơi tối ưu, một cách chia tập số). Checker kiểm tính hợp lệ và tối ưu của giá trị đó. |
| E. Dựng cấu trúc | `SPECIAL` | 10 | Output là **một cấu trúc phải tự dựng**: đồ thị, cây, hoán vị, ma trận, cách định hướng cạnh, chuỗi thao tác. Checker phải dựng lại cấu trúc từ output và kiểm mọi ràng buộc (ví dụ liên thông, không cạnh lặp, đúng K cặp khoảng cách 2). Thường có nhánh in `-1`/`No` khi không dựng được. |

Phân biệt D và E: nếu checker chỉ cần kiểm **một giá trị/dãy ngắn** có hợp lệ và tối ưu không thì
là D; nếu checker phải **dựng lại cấu trúc** (đọc danh sách cạnh, ma trận, hoán vị dài) rồi kiểm nhiều
ràng buộc thì là E. Đề lưng chừng thì ghi lý do chọn loại vào `checker_evidence`.

Đề có đáp án duy nhất chỉ khác thứ tự in (kiểu `uncmp`) **không** thành loại riêng vì nguồn đã ghim
không đủ đề (báo cáo 2026-11-07: 6 đề, chỉ ở mức 1 và 3). Sáu đề đó (`cf306a`, `cf749a`, `cf776a`,
`cf987a`, `cf159a`, `cf898c`) không vào bộ chính, nhưng phải được thêm vào danh sách loại trừ train.

## D. Năm mức độ khó, mỗi loại 2 đề mỗi mức

| Mức | Codeforces (rating) | AtCoder (vị trí bài) | Số đề mỗi loại | Tổng (5 loại) |
|---|---|---|---|---|
| 1. Rất dễ | ≤ 1000 | ABC A | 2 | 10 |
| 2. Dễ | 1100–1300 | ABC B | 2 | 10 |
| 3. Trung bình | 1400–1600 | ABC C, ARC A | 2 | 10 |
| 4. Khó | 1700–1900 | ABC D, ARC B | 2 | 10 |
| 5. Rất khó | ≥ 2000 | ABC E trở đi, ARC C trở đi, AGC | 2 | 10 |

7. Ưu tiên đề có **rating Codeforces**, vì đây là thang độ khó khách quan nhất. Với AtCoder thì dùng vị
   trí bài trong contest như bảng trên. Với AOJ thì phải ghi rõ cách xác định độ khó; nếu không xác
   định được thì không dùng đề AOJ.
8. Nếu một ô (loại × mức) không đủ đề, được lấy từ **mức kề bên trong cùng loại**, nhiều nhất 1 lần
   mỗi loại. Ghi lại lần lệch đó vào `selection.json`.
9. Tối đa **2 đề cùng một contest**. Trong mỗi loại, không dạng bài (tag) nào chiếm quá 3/10 đề.

## E. Điều kiện chung cho mọi đề

10. Input/output qua stdin/stdout. Không interactive, không đọc/ghi file, không chấm điểm từng phần.
11. Có ít nhất **2 cặp ví dụ chính thức** đầy đủ input và output. Output mẫu phải là một đáp án hợp lệ.
12. Ràng buộc input ghi bằng số, để viết được validator.
13. Có **time limit và memory limit** riêng cho từng đề.
14. Mỗi đề cần **ít nhất 30 lời giải AC và 30 lời giải WA** bằng C++ hoặc Python, đếm sau khi đã lọc
    các dialect dùng thư viện ngoài (AC Library, numpy, scipy). Lời giải WA của Codeforces lấy từ
    verdict `WRONG_ANSWER`; không dùng TLE, RE, CE.

## F. Metadata bắt buộc cho mỗi đề

Mỗi đề trong `primary` và `reserves`, và trong `metadata.json` của bundle, phải có các trường sau:

```json
{
  "problem_id": "cf1234c",
  "source": "codeforces",
  "source_revision": "<SHA đầy đủ của dataset, chỉ với Codeforces>",
  "contest": "Codeforces Round #590 (Div. 3)",
  "index": "C",
  "rating": 1500,
  "difficulty_level": 3,
  "difficulty_method": "codeforces_rating",
  "tags": ["greedy", "math"],
  "time_limit_ms": 2000,
  "memory_limit_kb": 262144,
  "checker_kind": "FLOAT",
  "checker_params": {"epsilon": 1e-6, "error_type": "abs_or_rel"},
  "checker_evidence": "câu trích nguyên văn trong đề nói về cách chấm",
  "case_sensitive": true,
  "special_rule": null
}
```

- `difficulty_level` nhận giá trị 1–5 theo mục D. `difficulty_method` là `codeforces_rating`,
  `atcoder_position` hoặc mô tả cách làm với AOJ.
- `rating` để `null` nếu nguồn không có rating.
- `checker_evidence` bắt buộc với loại B–E. Với loại A, ghi "no tolerance or multiple-answer clause".
- Loại D và E bắt buộc có `special_rule`: mô tả ngắn điều kiện để một output là đúng. Ví dụ: "đồ thị liên
  thông, không cạnh lặp, có đúng K cặp đỉnh khoảng cách 2". Mình sẽ viết checker dựa trên mô tả này.

## G. Hạn chế hiện tại của checker (người chọn đề cần tránh)

- `FLOAT` **từ chối mọi output có token chữ**. Tạm thời không chọn cho loại C những đề số thực có
  nhánh in chữ (`-1`, `Impossible`).
- `FLOAT` gộp sai số tuyệt đối và tương đối (chấp nhận khi sai số ≤ eps × max(1, |đáp án|)). Đề chỉ
  cho phép một trong hai kiểu sai số vẫn chọn được, nhưng phải ghi đúng `error_type`.
- Không có checker so theo dòng (kiểu `lcmp`). Tránh đề mà riêng việc xuống dòng sai đã bị tính là WA.
- Bộ dò "nhiều đáp án" của pipeline bỏ sót một số cách viết. Vì vậy loại D, E **bắt buộc** khai báo
  checker trong metadata, không dựa vào việc pipeline tự phát hiện.

## H. Đề dự phòng

15. Mỗi loại checker có **3 đề dự phòng**, tổng cộng 15 đề. Ba đề dự phòng thuộc 3 mức độ khó khác
    nhau, ưu tiên các mức 3–5 vì đề khó dễ bị loại hơn.
16. Đề dự phòng chỉ được thay cho đề **cùng loại**, ưu tiên cùng mức độ khó, theo thứ tự đã ghi.

## I. Kiểm tra kỹ thuật và ghim checker trước khi đóng băng (mình làm)

17. Import đề cùng oracle (`scripts/import_codenet_bundle.py --with-oracle`) và chuẩn hoá dialect
    sang runtime của judge. Đề Codeforces dùng cùng định dạng bundle.
18. Ghi `data/problems/<id>/checker.json` **đã được duyệt** cho từng đề, để pipeline dùng checker này
    thay cho checker do LLM chọn:
    - loại A, B: `TOKEN` hoặc `CASE_INSENSITIVE_TOKEN`;
    - loại C: `FLOAT` với epsilon lấy từ đề;
    - loại D, E: `PYTHON_SCRIPT` do người viết.
19. Chạy toàn bộ lời giải AC và WA trên ví dụ mẫu bằng chính checker đã ghim. Một đề bị thay bằng đề
    dự phòng nếu rơi vào một trong các trường hợp sau:
    - hơn 10% lời giải AC trượt ví dụ mẫu;
    - còn dưới 30 lời giải AC đạt;
    - có dưới 5 lời giải WA qua được ví dụ mẫu;
    - judge gặp lỗi hạ tầng.
20. Loại D, E: checker do người viết phải chấp nhận **mọi** lời giải AC và được đối chiếu chéo với output
    của ít nhất 3 lời giải AC khác nhau. Với Codeforces, chạy thêm trên official tests nếu dataset có.
21. Đóng băng vào `data/problem-sets/ch2-eval50.json` gồm:
    - danh sách ID cùng loại checker và mức độ khó của từng đề;
    - sha256 của bundle và của từng `checker.json`;
    - revision của nguồn dữ liệu và quy tắc chọn.

    Đồng thời thêm cả 65 đề (chính và dự phòng) vào danh sách loại trừ của mọi lần sinh dữ liệu train
    sau này.

## J. Báo cáo kết quả

22. Mọi chỉ số (TNR, TPR, input hợp lệ, Δ ghép cặp) được tính:
    - trên **cả 50 đề**;
    - **theo từng loại checker** (10 đề mỗi loại);
    - **theo mức độ khó** (10 đề mỗi mức).

    Tất cả kèm CI95 bootstrap theo đề. Không kết luận thống kê ở cấp từng ô (2 đề); bảng theo ô chỉ
    dùng để mô tả.

## Định dạng bàn giao

- Bundle cùng định dạng với `ch2-eval40-candidates-20261106.tar.gz`. Mỗi đề gồm `statement.html`,
  `metadata.json` (đủ các trường ở mục F), `manifest.json` và `sources/{AC,WA}/<lang>/`.
- `selection.json` ghi: quy tắc chọn, revision của nguồn, bảng phân bố 5 × 5, các lần lệch ô, đề bị
  loại và lý do, danh sách dự phòng theo từng loại.
