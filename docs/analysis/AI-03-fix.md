# AI-03 — Sửa ngữ cảnh hội thoại và giá cũ

Ngày: 2026-12-07. Phạm vi: `app/duyai/ai/pipeline.py`, `app/duyai/ai/guard.py`,
`app/duyai/knowledge/search.py`, test hồi quy. Không đổi production, không merge.

## Nguyên nhân và cách sửa

| Nguyên nhân | Sửa |
|---|---|
| Tin hiện tại bị lặp trong prompt vì so sánh dict khác shape | `_exclude_batch()` so theo `chatwoot_message_id`; `simulate()` không tự thêm tin hiện tại lần nữa |
| History bị cắt 12 dòng, production chỉ lấy 14 tin | Giữ 30 dòng prompt và lấy 30 tin gần nhất |
| Fact tên/địa chỉ đầu hội thoại bị trôi khỏi cửa sổ | Pin `THÔNG TIN KHÁCH ĐÃ CUNG CẤP` từ lời khách, không phụ thuộc memory chạy nền |
| Lặp lời chào | Quy tắc 8 trong system prompt: đã có lời chào thì không chào lại |
| Khách hỏi tiếng Anh vẫn trả lời tiếng Việt | Dò ngôn ngữ tin hiện tại và chèn `Ngôn ngữ bắt buộc cho reply` khi `language=auto` |
| Giá cũ bị che bằng `CHƯA XÁC NHẬN`, trùng tín hiệu “hẹn kiểm tra” | Đổi marker thành `[GIÁ CŨ ĐÃ BỊ THAY THẾ – BỎ QUA HOÀN TOÀN]`; prompt nói rõ product active là nguồn giá hiện hành |
| Guard chặn câu đính chính giá cũ khách tự nêu | Chỉ cho phép số của khách khi câu trả lời thể hiện đính chính/so sánh (`giá cũ`, `thông tin cũ`, `chưa cập nhật`, `không phải`…); câu khẳng định giá hiện tại vẫn bị chặn |

## Kiểm chứng

- `app/tests/test_ai_context.py`: 10 test hồi quy, RED trước khi sửa, GREEN sau khi sửa.
- Full suite local: 82 tests pass (gồm 10 test bộ chấm ở nhánh AI-04).
- Live playground (container test cổng 3101, model thật): 53 case, 43/43 normal
  (100%), 0 critical fail, `passed=true`; báo cáo `evidence/p2-live-final3.json`.
- Case #46 (giá cũ 520k) từ handoff → sent; case #31 (English) → `expect_language=en`
  pass; case #51/#53 (memory/không lặp chào) pass.

## Còn lại

- Chưa chạy webhook production end-to-end; mới chạy playground thật.
