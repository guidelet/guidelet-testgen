# Quy tắc code chung — organization `guidelet`

Phiên bản 1.0 — 11/11/2026. Áp dụng cho mọi repo trong org `guidelet`.

## 0. Cách dùng tài liệu này

| Mục | Nội dung |
|---|---|
| Đối tượng | Mọi người và mọi công cụ viết code vào repo của org |
| Mức độ | **BẮT BUỘC**: vi phạm thì PR bị trả lại. **NÊN**: lệch được, nhưng PR phải ghi lý do |
| Vị trí | Mỗi repo đặt bản sao tại `docs/QUY-TAC-CODE.md` và dẫn link từ README |
| Quy ước riêng của repo | Ghi ở `docs/CONVENTIONS.md`. Quy ước riêng chỉ được bổ sung, không được mâu thuẫn với tài liệu này |
| Ngoại lệ | Ghi vào `docs/CONVENTIONS.md`, mục "Ngoại lệ", kèm lý do và người duyệt |
| Trích dẫn khi review | Dùng mã quy tắc, ví dụ "trả lại vì A2, T3" |

Thứ tự ưu tiên khi các quy tắc xung đột: đúng → không đổi hành vi đang chạy → dễ đọc → nhất quán → ngắn gọn.

## 1. Trạng thái từng repo

| Repo | Trạng thái | Việc cần làm theo tài liệu này |
|---|---|---|
| `guidelet-data-system` | Đang chạy ổn, **không refactor** (quyết định 10/11) | Chỉ áp cho code mới và code bị sửa. Không sửa hàng loạt code cũ |
| `guidelet-experiments` | Đã có khung ports/adapters, mypy strict, ruff, CI `cpu` | Rà theo mục 3–9 trong bước refactor, trước khi thêm tính năng |
| `guidelet-codegen` | Chưa rõ hiện trạng code | Khảo sát (mục 2, bước R-a) rồi mới quyết định phạm vi |
| `guidelet-testgen` | Của Khôi, chưa khảo sát | Như trên; Khôi quyết định phạm vi |
| `guidlet-judge` | Của Khôi, chưa khảo sát | Như trên; Khôi quyết định phạm vi |

Mục 5 chỉ áp cho code Python. Repo dùng ngôn ngữ khác áp các mục còn lại và ghi công cụ lint, format, type check tương đương vào `docs/CONVENTIONS.md`.

## 2. Quy tắc refactor

| Mã | Mức | Quy tắc |
|---|---|---|
| R1 | BẮT BUỘC | Refactor không đổi hành vi. Test cũ phải qua mà không sửa phần kiểm tra kết quả |
| R2 | BẮT BUỘC | Làm theo thứ tự, mỗi bước một PR: **R-a** khảo sát và lập danh sách đề xuất (chưa sửa code) → **R-b** lint, format, type check, CI → **R-c** cấu trúc module, design pattern, bỏ trùng lặp → **R-d** README và cấu hình mẫu |
| R3 | BẮT BUỘC | Danh sách đề xuất ở R-a phải được duyệt trước khi sửa code |
| R4 | BẮT BUỘC | Chỉ refactor khi CI và CD của repo đang xanh |
| R5 | BẮT BUỘC | Không trộn refactor với tính năng mới trong cùng một PR |
| R6 | BẮT BUỘC | Phần chưa có test thì viết test ghi lại hành vi hiện tại trước, rồi mới sửa |
| R7 | NÊN | PR format toàn repo đi riêng, không kèm thay đổi logic, để diff còn đọc được |

**Không được đổi trong refactor:**

1. Lược đồ DB và các migration đã chạy.
2. Tên secret, tên environment, tên biến môi trường.
3. Bộ đề đánh giá đã đóng băng và revision của chúng.
4. Định dạng output đang có các trường `model_id`, `revision`, `serving_mode`, `prompt_version`.
5. Cách tính metric.
6. Hợp đồng API giữa các repo (đường dẫn, trường, mã lỗi).

Cần đổi một trong sáu mục trên thì dừng lại và xin quyết định, không tự làm.

## 3. Cấu trúc repo

| Mã | Mức | Quy tắc |
|---|---|---|
| S1 | BẮT BUỘC | Code nằm trong `src/<tên_gói>/`, test nằm trong `tests/` và phản chiếu cấu trúc của `src/` |
| S2 | BẮT BUỘC | Có đủ: `README.md`, `pyproject.toml`, file khóa phiên bản thư viện, `.env.example`, `.gitignore`, workflow CI |
| S3 | BẮT BUỘC | `README.md` có 4 mục: mục đích repo, cách chạy local, cách chạy test, "Cấu trúc và quy ước" |
| S4 | BẮT BUỘC | Repo có từ hai tầng trở lên thì có `docs/ARCHITECTURE.md`: sơ đồ tầng, chiều phụ thuộc, điểm mở rộng |
| S5 | BẮT BUỘC | Mọi cấu hình công cụ (ruff, mypy, pytest) nằm trong `pyproject.toml`, không rải nhiều file |
| S6 | BẮT BUỘC | Không commit dữ liệu, checkpoint, log, file `.env`, kết quả chạy. Dữ liệu và model nằm ở Hugging Face hoặc VPS |
| S7 | NÊN | Thao tác vận hành ghi vào `OPS_LOG.md`; việc để lại ghi vào `FOLLOWUPS.md` |
| S8 | NÊN | Script chạy một lần nằm trong `scripts/`, không import ngược vào `src/` |

## 4. Kiến trúc và design pattern

| Mã | Mức | Quy tắc |
|---|---|---|
| A1 | BẮT BUỘC | Tách ba tầng: **domain** (logic thuần), **ports** (giao diện), **adapters** (DB, HTTP, Hugging Face, MLflow, GPU, file) |
| A2 | BẮT BUỘC | Chiều phụ thuộc đi vào trong: adapters → ports → domain. Domain không import thư viện hạ tầng |
| A3 | BẮT BUỘC | Chỉ adapter được gọi SDK bên ngoài. Ví dụ: không gọi SDK TensorBoard, MLflow, Hugging Face ở ngoài adapter tương ứng |
| A4 | BẮT BUỘC | Thứ có nhiều biến thể (model, metric, policy, host, backend) dùng **Strategy + Registry**. Thêm biến thể là thêm một lớp và đăng ký, không sửa `if/elif` ở nơi gọi |
| A5 | BẮT BUỘC | Quy trình có các bước cố định dùng **Template Method** (như `RunLifecycle`): lớp cha giữ thứ tự bước, lớp con cài từng bước |
| A6 | BẮT BUỘC | Ghi cùng một sự kiện ra nhiều nơi dùng **Composite** qua một port, không gọi lần lượt từng nơi trong logic |
| A7 | BẮT BUỘC | Phụ thuộc được truyền vào qua tham số khởi tạo. Không tạo client, kết nối DB hay đọc biến môi trường bên trong hàm logic |
| A8 | BẮT BUỘC | Không có trạng thái toàn cục thay đổi được. Hằng số thì được |
| A9 | NÊN | Chọn và tham số hóa thứ đã có bằng YAML; chỉ viết lớp mới khi có công thức hoặc hành vi mới |
| A10 | NÊN | Không thêm pattern khi chỉ có một biến thể và chưa có kế hoạch cho biến thể thứ hai |
| A11 | BẮT BUỘC | Mỗi PR có mục "Rà design pattern": đã kiểm gì, lệch ở đâu, đã sửa gì |

## 5. Python

| Mã | Mức | Quy tắc |
|---|---|---|
| P1 | BẮT BUỘC | Một phiên bản Python cho mỗi repo, khai báo trong `pyproject.toml` và dùng đúng phiên bản đó trong CI và Docker |
| P2 | BẮT BUỘC | `ruff check` không lỗi, tối thiểu bộ luật `E4, E7, E9, F, I, B, UP` (bộ đang dùng ở `guidelet-data-system`) |
| P3 | BẮT BUỘC | `ruff format --check` qua trong CI. Riêng `guidelet-data-system`: chưa bắt buộc, xem mục 14 |
| P4 | BẮT BUỘC | Mọi hàm và phương thức công khai có type hint đầy đủ cho tham số và giá trị trả về |
| P5 | BẮT BUỘC | Type check trong CI. `guidelet-experiments` giữ `mypy --strict`. Repo khác: xem mục 14 |
| P6 | BẮT BUỘC | Không dùng `Any`, `# type: ignore`, `# noqa` mà không có chú thích lý do ngay trên dòng đó |
| P7 | BẮT BUỘC | Dữ liệu đi qua ranh giới (API, file, YAML, DB → domain) được kiểm bằng Pydantic. Bên trong domain dùng kiểu đã kiểm, không truyền `dict` trần |
| P8 | BẮT BUỘC | Dùng `logging`, không dùng `print` trong `src/` |
| P9 | BẮT BUỘC | Dùng `pathlib.Path` cho đường dẫn; không nối chuỗi đường dẫn; không hard-code đường dẫn tuyệt đối |
| P10 | BẮT BUỘC | Thời gian lưu và truyền ở dạng UTC có múi giờ. Chỉ đổi sang `Asia/Ho_Chi_Minh` ở nơi hiển thị và nơi kiểm khung giờ |
| P11 | NÊN | Một hàm làm một việc. Hàm dài quá khoảng 50 dòng hoặc lồng quá 3 cấp thì tách |
| P12 | NÊN | Tên: `snake_case` cho hàm và biến, `PascalCase` cho lớp, `UPPER_SNAKE` cho hằng. Tên nói rõ nghĩa, không viết tắt tự đặt |
| P13 | NÊN | Không để lại code chết, code bị comment, `TODO` không có chủ. Việc để lại ghi vào `FOLLOWUPS.md` |

## 6. Xử lý lỗi và log

| Mã | Mức | Quy tắc |
|---|---|---|
| E1 | BẮT BUỘC | Không `except:` trần và không `except Exception: pass`. Bắt đúng loại lỗi; bắt rộng thì phải log và ném lại |
| E2 | BẮT BUỘC | Lỗi của domain dùng lớp exception riêng của repo. Adapter đổi lỗi của thư viện ngoài thành lỗi của repo |
| E3 | BẮT BUỘC | **Không fallback âm thầm** trong sinh dữ liệu và thực nghiệm. Model hoặc dịch vụ không sẵn sàng thì dừng và báo lỗi, không đổi sang model khác |
| E4 | BẮT BUỘC | Gọi mạng có timeout và số lần thử lại có giới hạn. Hết lượt thì báo lỗi rõ ràng |
| E5 | BẮT BUỘC | Không log secret, token, mật khẩu, nội dung file `.env` |
| E6 | NÊN | Log có đủ ngữ cảnh để truy vết: run ID, `model_id`, mã bài, bước đang chạy |
| E7 | NÊN | Lỗi đẩy kết quả lên nơi lưu phụ (Hugging Face, TensorBoard) không làm hỏng job chính: log lại và đẩy bù ở lần sau |

## 7. Cấu hình và secret

| Mã | Mức | Quy tắc |
|---|---|---|
| C1 | BẮT BUỘC | Cấu hình nằm trong YAML hoặc biến môi trường, được kiểm bằng Pydantic khi khởi động. Sai cấu hình thì dừng ngay, không chạy tiếp với giá trị mặc định ngầm |
| C2 | BẮT BUỘC | Secret chỉ lấy từ secret của GitHub (environment hoặc repo) và biến môi trường lúc chạy. Không lấy từ nguồn khác |
| C3 | BẮT BUỘC | Không commit secret. `.env.example` chỉ có tên biến và mô tả, không có giá trị thật |
| C4 | BẮT BUỘC | Không hard-code owner GitHub, tên host, IP, cổng, đường dẫn máy. Host là cấu hình (GPU, VRAM, hỗ trợ BF16, khung giờ được chạy) |
| C5 | BẮT BUỘC | Thêm model, metric, lưới tham số bằng YAML, không sửa code |
| C6 | NÊN | Mỗi run lưu kèm bản cấu hình đã giải (resolved) để chạy lại được |

## 8. Dữ liệu và cơ sở dữ liệu

| Mã | Mức | Quy tắc |
|---|---|---|
| D1 | BẮT BUỘC | Dữ liệu thô không bị sửa sau khi nạp. Tiền xử lý chạy lại được từ dữ liệu thô |
| D2 | BẮT BUỘC | Migration đã chạy trên môi trường thật thì không sửa, không xóa. Thay đổi lược đồ là một migration mới |
| D3 | BẮT BUỘC | Đổi lược đồ DB là quyết định vượt quyền của phiên code: dừng và xin quyết định |
| D4 | BẮT BUỘC | Bảng nhãn dùng khóa tự nhiên (slug + ID gốc của nguồn), không dùng khóa tự tăng làm định danh nghiệp vụ |
| D5 | BẮT BUỘC | CI chạy migration trên DB rỗng và kiểm lệch giữa model với migration |
| D6 | BẮT BUỘC | Truy vấn dùng tham số hóa của ORM hoặc driver. Không ghép chuỗi SQL từ dữ liệu đầu vào |
| D7 | BẮT BUỘC | Trên VPS: `/srv` chỉ đọc đối với phiên code; không động vào `/srv/guidelet/app` ngoài quy trình deploy |
| D8 | NÊN | Tập dữ liệu xuất ra có manifest: nguồn, thời điểm, số bản ghi, mã băm |

## 9. Thực nghiệm và khả năng tái lập

| Mã | Mức | Quy tắc |
|---|---|---|
| X1 | BẮT BUỘC | Mọi output và mọi run ghi `model_id`, `revision`, `serving_mode`, `prompt_version` |
| X2 | BẮT BUỘC | Tập đánh giá dùng theo revision cố định. Không sửa tập đã đóng băng; cần đổi thì tạo phiên bản mới |
| X3 | BẮT BUỘC | Seed được đặt qua cấu hình và ghi vào run |
| X4 | BẮT BUỘC | Metric phải là metric đã công bố. Mỗi metric có ghi nguồn trong docstring hoặc YAML. Không tự chế metric |
| X5 | BẮT BUỘC | Ngưỡng so sánh và quy tắc xếp hạng là cấu hình, được chốt **trước** khi chạy. Không chọn ngưỡng sau khi xem kết quả |
| X6 | BẮT BUỘC | Job dài tự lưu checkpoint và resume được. Suy luận và chấm điểm resume theo từng mẫu, không chạy lại mẫu đã có kết quả |
| X7 | BẮT BUỘC | Tôn trọng khung giờ của host: không process nào của repo giữ GPU A6000 trong 06:00–12:00 (giờ Việt Nam). Job trên gpu3 chịu được tắt máy đột ngột |
| X8 | BẮT BUỘC | Không động vào process của người khác trên GPU. Chỉ dừng PID do chính repo khởi chạy |
| X9 | BẮT BUỘC | Trên GPU Turing (gpu2, gpu3): không dùng BF16 và FlashAttention 2. Điều kiện này lấy từ registry host, không viết cứng trong code |
| X10 | BẮT BUỘC | Không báo "đã chạy", "đã kiểm" nếu không có log, run ID hoặc link làm bằng chứng |
| X11 | NÊN | Kết quả và cấu hình đẩy lên Hugging Face org `guidelet` (private) và ghi commit vào MLflow |

## 10. Dịch vụ và API giữa các repo

| Mã | Mức | Quy tắc |
|---|---|---|
| V1 | BẮT BUỘC | Mỗi dịch vụ có `/healthz` trả trạng thái của chính nó và các phụ thuộc chính |
| V2 | BẮT BUỘC | Request và response có schema Pydantic. Đổi trường là đổi hợp đồng: báo trước cho repo gọi và ghi vào tài liệu |
| V3 | BẮT BUỘC | Response sinh từ model có kèm `model_id`, `revision`, `serving_mode` |
| V4 | BẮT BUỘC | Lỗi trả về có mã và thông báo rõ. Không trả HTTP 200 kèm nội dung lỗi |
| V5 | BẮT BUỘC | Dịch vụ chỉ lắng nghe trên localhost hoặc mạng nội bộ (Tailscale), trừ khi có quyết định mở công khai |
| V6 | NÊN | Thay model phía sau API không làm đổi hợp đồng API |

## 11. Test

| Mã | Mức | Quy tắc |
|---|---|---|
| T1 | BẮT BUỘC | Code mới có test cho đường chính và ít nhất một đường lỗi |
| T2 | BẮT BUỘC | Sửa lỗi thì thêm test tái hiện lỗi đó trước khi sửa |
| T3 | BẮT BUỘC | Test đơn vị không gọi mạng, GPU, DB thật hay đồng hồ thật. Dùng fake cài cùng port, và đồng hồ giả cho logic thời gian |
| T4 | BẮT BUỘC | Test cần GPU hoặc dịch vụ thật được đánh dấu riêng và không chạy trong job CI mặc định |
| T5 | BẮT BUỘC | Không sửa hoặc xóa test để CI xanh. Test sai thì nêu lý do trong PR |
| T6 | NÊN | Mỗi tính năng lớn có một lần chạy smoke nhỏ trên máy thật, kèm bằng chứng trong PR |

## 12. Git, PR và CI

| Mã | Mức | Quy tắc |
|---|---|---|
| G1 | BẮT BUỘC | Không push thẳng vào `main`. Mọi thay đổi qua PR. Gói Free không có branch protection nên quy tắc này giữ bằng kỷ luật |
| G2 | BẮT BUỘC | PR có base là `main`, không xếp chồng PR |
| G3 | BẮT BUỘC | Tên nhánh mô tả chức năng (ví dụ `host-scheduling-time-window`). Không chứa tên công cụ, tên người, hay hậu tố phiên bản như `v1`, `v2` |
| G4 | BẮT BUỘC | Chỉ merge khi CI xanh và chủ repo ra lệnh "MERGE #n". Người hoặc công cụ viết PR không tự merge |
| G5 | BẮT BUỘC | Một PR một mục đích. Diff chỉ chứa thay đổi thuộc phạm vi đã nêu |
| G6 | BẮT BUỘC | CI tối thiểu: lint, type check, test. Repo có DB thêm kiểm migration; repo có image thêm build image |
| G7 | BẮT BUỘC | Merge kích hoạt deploy lên A6000 thì không merge trong khung 06:00–12:00 |
| G8 | BẮT BUỘC | Mô tả PR có: phạm vi, thay đổi chính, cách đã kiểm kèm bằng chứng, mục "Rà design pattern", việc còn thiếu |
| G9 | NÊN | Commit nhỏ, thông điệp nói rõ thay đổi gì và vì sao |

## 13. Tài liệu và comment

| Mã | Mức | Quy tắc |
|---|---|---|
| M1 | BẮT BUỘC | Tên định danh trong code viết bằng tiếng Anh. README và tài liệu trong `docs/` viết bằng tiếng Việt |
| M2 | BẮT BUỘC | Docstring cho lớp và hàm công khai: làm gì, đầu vào, đầu ra, lỗi có thể ném |
| M3 | BẮT BUỘC | Comment giải thích **vì sao**, không lặp lại code đang làm gì |
| M4 | BẮT BUỘC | Đổi hành vi, cấu hình hoặc cách chạy thì cập nhật README và tài liệu trong cùng PR |
| M5 | BẮT BUỘC | Không sửa link và nội dung lịch sử trong `OPS_LOG.md` và `docs/reports/` |

## 14. Điểm chưa chốt

Các mục dưới đây là đề xuất mặc định. Chúng có hiệu lực khi chủ repo xác nhận.

| # | Vấn đề | Đề xuất mặc định |
|---|---|---|
| 1 | Type check cho repo ngoài `guidelet-experiments` | Repo mới: `mypy --strict` từ đầu. `guidelet-data-system`: chưa thêm, vì đang ổn và chưa có type check trong CI |
| 2 | `ruff format` cho `guidelet-data-system` (103/174 file chưa theo format) | Không bắt buộc. Nếu làm thì một PR riêng chỉ format |
| 3 | Phiên bản Python chung cho các repo | Mỗi repo giữ phiên bản đang dùng, không ép thống nhất |
| 4 | Hai repo của Khôi | Khôi khảo sát theo R-a rồi quyết định mục nào áp dụng |

## 15. Checklist trước khi mở PR

- [ ] Đúng phạm vi, một mục đích, base `main`, tên nhánh theo chức năng (G2, G3, G5)
- [ ] Lint, format, type check, test xanh ở local và CI (P2–P5, G6)
- [ ] Có test cho đường chính và đường lỗi; không sửa test để qua (T1, T5)
- [ ] Không secret, không dữ liệu, không đường dẫn hay host viết cứng (S6, C3, C4)
- [ ] SDK ngoài chỉ được gọi trong adapter; chiều phụ thuộc đúng (A2, A3)
- [ ] Không fallback âm thầm; output có đủ `model_id`, `revision`, `serving_mode`, `prompt_version` (E3, X1)
- [ ] Không đụng 6 mục cấm ở mục 2
- [ ] README và tài liệu đã cập nhật (M4)
- [ ] Mô tả PR có bằng chứng và mục "Rà design pattern" (G8, A11)
