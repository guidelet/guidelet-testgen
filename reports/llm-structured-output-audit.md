# Kiểm định Structured Output của LLM — audit toàn bộ llm-raw trên máy

Ngày audit: 2026-10-25 · Phương pháp và script: `scripts/audit_structured_output.py`
(đếm lại được bất cứ lúc nào). Quy mô: **3323 lần gọi LLM** từ 2026-10-19 → 2026-10-24.

## Phương pháp

- Parse mỗi response bằng **chính parser của hệ thống** (`_parse_json_locally`) —
  nên "parse fail" = parser không cứu được (tầng cú pháp).
- Validate **strict** theo `schemas/llm/<task>.schema.json` (tầng hình dạng).
- Đếm `attempt >= 2` = lần đầu hỏng đến mức phải gọi lại (tầng "sai thật sự, tốn thêm 1 call").
- Nhóm theo model và ngày chạy (mtime).

## Kết quả tổng thể

| Chỉ số | Giá trị | Ghi chú |
|---|---|---|
| Tổng số call | 3 323 | 5 ngày, 4 model |
| Cú pháp hỏng (parser không cứu được) | **155 (4,7%)** | `Unterminated string` (output đứt), `Invalid \escape` (code chứa `\d`, `\n` không escape) |
| Bọc markdown fence nhưng parse được | 2 690/3 168 (85%) | parser tự bóc — không chết, nhưng model thường bỏ qua lời dặn "Return JSON only" |
| Vi phạm schema (strict) | **1 031 (31,0%)** | xem caveat dưới |
| Phải gọi lại (attempt 2) | **273 (8,2%)** | con số phản ánh "sai thật" nhiều nhất |

Caveat quan trọng: strict-validate theo **schema hiện tại**, nên một phần vi phạm
của các batch cũ là do schema/pipeline thời đó khác nay (không hẳn model sai).
Ngoài ra normalizer của pipeline tự sửa nhiều vi phạm (bỏ field thừa) nên
1 031 vi phạm strict chỉ dẫn tới 273 lần gọi lại.

## Theo model

| Model | Calls | Cú pháp hỏng | Schema hỏng (strict) |
|---|---|---|---|
| gemma4:31b-cloud | 2 946 | 4,3% | 25,2% |
| gemma-4-E4B-it-Q4_0.gguf (local) | 331 | 8,3% | **91,7% / 57,4%** theo 2 đường gọi |
| **testgen-gemma4-e4b (finetune)** | 46 | **0%** | 45,7% |

## Theo thời gian (cloud model)

| Ngày | Calls | Schema hỏng | Nhận xét |
|---|---|---|---|
| 10-21 | 666 | 35% | hỗn hợp model |
| 10-22 | 242 | 70% | batch xấu nhất |
| 10-23 | 1 868 | 18% | cải thiện rõ |
| 10-24 | 170 | **6%** | gần sạch; retry 5% |

→ Chất lượng structured output cải thiện theo thời gian (prompt/schema/pipeline
được siết dần), không phải hằng số của model.

## Loại vi phạm schema (strict)

| Loại | Số lượng |
|---|---|
| Thêm field ngoài schema (additionalProperties) | 647 |
| Thiếu field bắt buộc | 203 |
| Sai giới hạn số | 63 |
| Sai kiểu dữ liệu | 52 |
| Khác / enum / rỗng | 66 |

Stage yếu nhất (cloud): `generate_validator` (264), `generate_cases` (175),
`repair_cases` (91).

## Các repair call là gì (không phải "AI sai")

- `repair_coverage_evidence`: 427 call / 2 546 case — **theo thiết kế 2 pha**:
  sinh input (schema cố tình không có `coverage_evidence`) → kiểm tra
  deterministic → 1 call đính kèm evidence copy nguyên văn từ excerpt hệ thống
  tính sẵn (chống bịa). Chạy sau 100% batch sinh case là hành vi mặc định.
- `repair_cases` (228 batch): input bị validator từ chối — đây là lỗi ngữ nghĩa
  thật (tầng 3), chỉ bắt được bằng validator, schema không thể chặn.

## Kết luận 4 tầng cho khóa luận

1. **Cú pháp**: 95,3% parse được ngay hoặc qua fence-stripping; 4,7% hỏng thật.
2. **Hình dạng**: grammar/json_schema + normalizer đưa thất bại hiệu dụng về ~8%.
3. **Ngữ nghĩa** (đúng shape, sai sự thật): chỉ phát hiện bằng validator +
   vòng repair — 228 batch trong dữ liệu này.
4. **Thiết kế 2 pha evidence** là biện pháp chống hallucination có số liệu:
   evidence luôn neo verbatim vào input thật.

## Khuyến nghị

- Báo cáo nên dùng 3 metric tách bạch: syntax-OK%, strict-schema%,
  effective-failure (retry%) — tránh gộp thành "AI trả JSON sai".
- Finetune hiện thắng ở tầng cú pháp (0/46) — hướng tinh chỉnh tiếp: phạt
  field thừa (647/1031 vi phạm là additionalProperties).
- Giảm `Unterminated string`: tăng giới hạn token sinh cho stage code dài.
- Nếu chạy local GGUF bắt buộc: dùng lượng tử hóa Q8 trở lên hoặc bật format=schema
  (constrained decoding) — Q4_0 làm JSON vỡ nặng (92% schema fail).
