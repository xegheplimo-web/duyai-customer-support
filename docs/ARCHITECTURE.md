# Architecture

## Thành phần

```text
Chatwoot CE (không sửa mã nguồn)
  ├─ Webhook / REST API ─────────────┐
  ├─ Agent Bot + tab Trợ lý AI        │
  └─ PostgreSQL + Redis + Storage     │
                                      ▼
DuyAI API (FastAPI, /healthz, /api/a/{account}/...)
  ├─ Xác thực phiên Chatwoot + CSRF
  ├─ Multi-tenant theo chatwoot_account_id
  ├─ Pipeline 13 bước + guard chống bịa
  ├─ RAG pgvector + đọc ảnh/PDF/Word/Excel
  ├─ Playground, nhật ký, billing
  └─ Redis queue ──► DuyAI worker
                         ├─ webhook idempotency
                         ├─ debounce / chống gửi trùng
                         └─ gọi Chatwoot API gửi tin
```

## Ranh giới

- **Chatwoot** giữ vai trò nguồn hội thoại, kênh, người dùng và quyền.
- **DuyAI** là dịch vụ độc lập; mỗi account Chatwoot là một tenant, dữ liệu tách biệt.
- **Model provider** nằm sau interface `providers/`; mặc định OpenRouter-compatible, có fake/hash cho test.
- **Hermes/Devin** không nằm trong đường xử lý tin nhắn khách hàng; chỉ giám sát, phát triển và kiểm thử.

## Luồng một tin nhắn

1. Chatwoot gửi webhook có token + account.
2. DuyAI xác minh, chống trùng, debounce, nạp cấu hình tenant/liên hệ.
3. Truy xuất kiến thức lai; lọc giá cũ/mâu thuẫn; dựng prompt có nguồn.
4. Model trả lời; JSON hỏng được retry đúng một lần, vẫn hỏng thì handoff.
5. Guard kiểm tra số liệu/giá/chủ đề không có nguồn; nếu sai thì không gửi.
6. Ghi `ai_replies`, log 13 bước, gửi Chatwoot hoặc tạo bản nháp/chuyển nhân viên.

## Dữ liệu

- PostgreSQL: tenants, sản phẩm, chunks/embeddings, hội thoại, phản hồi, usage, login sessions.
- Redis: queue, debounce, idempotency, cache ngắn hạn (DB riêng, không dùng chung key Chatwoot).
- Uploads: ảnh/tài liệu tenant; quota và ACL theo tenant.
- Backup: DB + Redis + cấu hình + storage + uploads; xem `docs/10-van-hanh-sao-luu-khoi-phuc.md`.

## Rủi ro kiến trúc đã biết

- Chatwoot và DuyAI dùng chung hạ tầng PostgreSQL/Redis vật lý nhưng database/key namespace riêng; lỗi hạ tầng ảnh hưởng cả hai.
- Pipeline đọc tài liệu lớn có thể chậm; worker cần theo dõi job failed.
- E2E hiện dùng Chatwoot giả lập cho phần lớn kiểm thử; cần thêm một làn CI với Chatwoot thật khi có môi trường phù hợp.
