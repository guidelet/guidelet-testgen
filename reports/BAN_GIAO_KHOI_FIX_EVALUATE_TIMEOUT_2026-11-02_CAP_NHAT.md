# Bàn giao cập nhật cho KHOI — evaluate timeout và sắp xếp ổ H/I

**Ngày kiểm tra:** 02/11/2026 (Asia/Bangkok)  
**Nguồn:** `BAN_GIAO_KHOI_FIX_EVALUATE_TIMEOUT_2026-11-02.md` do người dùng cung cấp, code và log trực tiếp trên máy KHOI.  
**Trạng thái:** API evaluate có cơ chế phục hồi mới đã triển khai và smoke PASS. **Chưa GO cho bulk labeling** cho tới khi client chuyển sang contract mới và chạy pilot độc lập.

## 1. Kết luận về request HTTP 524 cũ

Request `cf954-B:36523046:official`, SHA-256 do client ghi
`38f63a66737266d820cc6b5be75257c2c40b8867c5552438e1316fca97639ac6`, đi qua endpoint đồng bộ `POST /v1/judge/evaluate`. Endpoint cũ không tạo operation record. Log Uvicorn hiện có chỉ ghi phương thức/đường dẫn/status, không ghi request hash, submission ID hoặc thời điểm từng request. Vì vậy **không xác định được request này đã đến worker, hoàn tất, hay còn kết quả nào** từ bằng chứng hiện có. Không có căn cứ kết luận 524 do Docker, OOM, LLM hoặc mã chấm. Giữ trạng thái **UNKNOWN**; không replay request cũ.

## 2. Sửa P0 đã triển khai

- Thêm `POST /v1/judge/operations` trả HTTP 202 ngay sau khi lưu operation vào SQLite, kèm `operation_id`, hash request và `Location` tương đối.
- Thêm `GET /v1/judge/operations/{id}` trả trạng thái `queued`, `running`, `completed`, `failed`, `canceled`; kết quả chỉ có khi `completed`.
- Thêm `DELETE /v1/judge/operations/{id}`. Job trong queue hủy ngay; job đang chạy dừng sau pha compile hoặc testcase hiện tại. Client cần poll tới trạng thái terminal.
- `Idempotency-Key` + cùng payload trả cùng operation; key cũ + payload khác trả HTTP 409. Hash bao phủ toàn bộ body đã chuẩn hóa, gồm source, tests, checker, runtime và giới hạn tài nguyên.
- Database: `C:\Users\KHOI\CPTestcaseGenerator-deploy\output\api\online-judge\operations.sqlite3`. Operation hoàn tất được giữ ít nhất 7 ngày, dọn khi có submission sau. Khi API process chết giữa chừng, operation đang chạy được xếp lại dưới **cùng ID** sau restart. Việc chạy Docker vật lý có thể lặp sau crash không sạch; contract bảo đảm client không tạo operation mới khi retry cùng key.
- Log mới có operation ID, request hash, chuyển trạng thái, thời gian compile/từng testcase, verdict và memory KB; không ghi source hoặc input/output vào log thường. `failed` là lỗi hạ tầng, không được biến thành WA/CE.
- Endpoint đồng bộ `/v1/judge/evaluate` vẫn tồn tại để giữ tương thích, nhưng client bulk phải chuyển sang `/v1/judge/operations`. Hướng dẫn: [`docs/judge-evaluate-recovery.md`](../docs/judge-evaluate-recovery.md).

## 3. Bằng chứng nghiệm thu hiện có

- Local: 6/6 kiểm thử hợp đồng judge và operation PASS, gồm trùng key, 409 khi payload khác, hủy queued, kết quả sau restart và requeue operation đang chạy.
- KHOI: smoke operation `378a0840245c4a8095a4a184c1df7770` hoàn tất AC; cùng key trả đúng cùng ID. Operation `74f092f7bf2f40658a0a3446280d63bc` hoàn tất AC và log ghi `queued → running → compile 969 ms → case AC 953 ms, 6096 KB → completed`.
- API OpenAPI trên KHOI đã có `/v1/judge/operations`; `https://api2.ktoxz.id.vn/healthz` và `https://judge.ktoxz.id.vn/login` đều trả HTTP 200 sau triển khai.
- Kiểm thử pytest trực tiếp trên KHOI chưa chạy được vì `.venv` không có `pytest`; kiểm thử đã chạy trên máy local và smoke thực tế đã chạy trên KHOI.

## 4. Danh tính bản triển khai

| Trường | Giá trị |
|---|---|
| Checkout đang phục vụ | `C:\Users\KHOI\CPTestcaseGenerator-deploy` |
| Bản source sao chép | `H:\2026\github\CPTestcaseGenerator` |
| Git commit nền | `cc4464c7a367ef35e8c600a9d2e980d371780567` |
| Git dirty | `true` (61 mục khi kiểm tra; commit đơn lẻ không định danh đủ code) |
| Source-tree SHA-256 | `6f5d91da96cebb0887ef4a7b9f77b093a8f092f8affd6836b93aaa92917d9543` (258 tệp source, C và H giống nhau) |
| Docker Engine | `29.8.0` |
| Judge image ID | `sha256:3bac597fdd39b787e0a06a32207812fa69b8398c8ff0ad0c344cbf5200d0c4c1` |
| C++ compiler trong image | `g++ 12.2.0` |
| LLM checkpoint/digest | `UNVERIFIED`; không dùng LLM trong thao tác evaluate này |

Hash source-tree được tính trên các tệp Git tracked và untracked không bị ignore thuộc `testgen/`, `apps/`, `scripts/`, `config/`, `docker/`, `docs/`, `schemas/`, `finetune/scripts/` và các tệp cấu hình gốc. Không bao gồm data, output, môi trường ảo hoặc bí mật.

## 5. Sắp xếp ổ H và I

- `H:\2025`: đã chuyển 124/128 mục dữ liệu ở gốc H. Còn `H:\Agent workspace`, `H:\LoadingBay`, `H:\WSL` đang bị tiến trình sử dụng và `H:\Project_CodeNet` chứa điểm gắn kết không được Windows tin cậy khi di chuyển. Chưa cố cưỡng bức/đóng các ứng dụng khác.
- `I:\2025`: đã chuyển 48/48 mục dữ liệu ở gốc I.
- `H:\2026\github\CPTestcaseGenerator`: đã tạo và sao chép source từ bản deploy trên C. Không sao chép `.venv`, `node_modules`, dữ liệu, output, file log và secret. Service vẫn chạy từ ổ C.
- Các mục Windows (`$RECYCLE.BIN`, `System Volume Information`, pagefile/boot log) ở lại gốc ổ; không phải dữ liệu cần gom.

## 6. Việc còn lại trước bulk

1. Client pilot chuyển sang `POST /v1/judge/operations`, lưu key/ID/hash và poll kết quả; không replay hai POST 524 lịch sử. Chạy pilot riêng có budget/halt rules theo bàn giao gốc.
2. Kiểm thử mất kết nối và hủy **trên môi trường kiểm thử được kiểm soát**. Smoke production hiện chưa chứng minh cleanup khi Docker treo hoặc mất điện giữa testcase; không tuyên bố exactly-once cho container execution.
3. P1 compiler `cc1plus Killed`, source/runtime mapping và các nhãn WA/AC lịch sử vẫn chưa được điều tra trong đợt này. Không tự đổi nhãn hoặc kết luận nguyên nhân.
4. Muốn di chuyển hết bốn thư mục còn lại trên H, cần xác định ứng dụng hoặc mount đang giữ chúng và chọn thời điểm dừng tương ứng; không cưỡng bức trong khi đang phục vụ dữ liệu.
