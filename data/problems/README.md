# Problem fixtures

Mỗi thư mục con là một fixture độc lập. File bắt buộc là `statement.md`; các file
khác có thể gồm `metadata.json`, `checker.json`, `validator.py` và manifest
oracle. Pipeline tra cứu đề theo `data/problems/<problem_id>/statement.md`.

`statement.original.md` là bản nguồn tạm do công cụ chuẩn hóa tạo ra. File này
không được commit vì không tham gia runtime; khi cần đối chiếu có thể tạo lại từ
nguồn hoặc xem lịch sử Git cũ.

Các bộ dữ liệu hiện có gồm:

- Codeforces fixtures dùng để phát triển và regression test;
- hai bài Div. 4 `cf1352b`, `cf1352c`, mỗi bài có pool 20 accepted và 20
  non-accepted trong oracle local;
- CodeNet exact-output collection gồm 20 bài, mỗi bài 20 AC và 20 WA;
- CodeNet additional collection gồm 20 bài, trong đó 17 `EXACT`, một `TOKEN`
  và hai checker Python cho bài nhiều đáp án.

Oracle source lớn nằm ngoài Git theo rule `data/problems/*/oracle/`. Manifest và
checker nhỏ vẫn được giữ để fixture có thể kiểm tra, còn snapshot oracle cần được
tải/materialize riêng trước khi chạy đánh giá đầy đủ.
