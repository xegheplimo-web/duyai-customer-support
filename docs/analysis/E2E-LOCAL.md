# Chạy E2E trên máy — 2026-12-07

Mục đích: chạy lại toàn bộ luồng UI trên Windows, không dùng GitHub Actions,
để xác nhận kịch bản E2E và các thay đổi gần đây chạy được ngoài CI.

## Môi trường

- PostgreSQL 16 + pgvector: `127.0.0.1:5433`, database `duyai_e2e_local`.
- Redis: `127.0.0.1:6380`, DB 14.
- Mock Chatwoot: `127.0.0.1:3010` (`tests.e2e.mock_chatwoot_server`).
- DuyAI API: `127.0.0.1:8000` (`python -m duyai.cli serve`).
- Worker: `python -m duyai.cli worker`.
- Model: `LLM_PROVIDER=fake`, `EMBED_PROVIDER=hash`, `EMBED_DIM=64`.
- Trình duyệt: Chromium qua Playwright, desktop 1366×900 + mobile 390×844.

## Kết quả

- Migration `001_init`, `002_rls` áp dụng sạch trên DB mới.
- Walkthrough chạy hết 17 bước, chụp **17 ảnh** tại
  `evidence/e2e-local/`.
- Không có lỗi JavaScript trên mọi trang.
- Webhook → worker → bản nháp trong tab Trợ lý AI → gửi cho khách:
  **PASS**; có 1 tin gửi thật qua mock Chatwoot.
- Nút nhập giọng nói `#btnNlMic` hiện trên trang cài đặt: **PASS**.
- Không còn assertion rỗng `or True`; kịch bản fail nếu không có tin gửi.

## Giới hạn

- Dùng mock Chatwoot và model fake, không phải Chatwoot production / model thật.
- Chưa kiểm tra micro thật; chỉ kiểm tra control và fallback Web Speech.
- Ảnh local dùng font Windows; CI Linux dùng DejaVu, cả hai đã được hỗ trợ
  trong `tests/e2e/ui_walkthrough.py`.
