# P0-01 — Production Deployment: trạng thái

Ngày: 2026-12-07 (Asia/Ho_Chi_Minh)  
Trạng thái: **PARTIAL — DNS/HTTPS đã mở; còn SMTP production và quyết định Cloudflare Access.**

## Đã hoàn tất

| Hạng mục | Bằng chứng |
|---|---|
| Cloudflare Tunnel `duyai-customer-support` | ID `b9018178-f6ce-475e-a7e8-059e17d6dd4f`, status `healthy` |
| `chat.duyai.app` | CNAME proxied → tunnel → `http://127.0.0.1:3000`; HTTPS 200, trang `/app/login` |
| `ai.duyai.app` | CNAME proxied → tunnel → `http://127.0.0.1:3100`; HTTPS 200, `/healthz` `{ok:true,db:true,redis:true}` |
| Chatwoot frontend | `FRONTEND_URL=https://chat.duyai.app` |
| DuyAI URLs | `DUYAI_PUBLIC_URL`/`DUYAI_WEBHOOK_BASE_URL=https://ai.duyai.app`; `CHATWOOT_PUBLIC_URL=https://chat.duyai.app`; cookie `Secure` |
| Agent bot webhook | Cả 2 account trỏ `https://ai.duyai.app/webhooks/chatwoot/...` |
| Apex không đổi | `duyai.app`/`www` vẫn trỏ site hiện có; chỉ thêm 2 subdomain |
| Tự khởi động tunnel | Startup script người dùng `DuyAI-Cloudflare-Tunnel.vbs`; token ngoài repo |
| Đăng ký công khai | `ENABLE_ACCOUNT_SIGNUP=false`; `/app/register` redirect về login |

## Còn chặn / cần quyết định

1. **SMTP production** cho email mời/khôi phục mật khẩu: chưa có cấu hình.
2. **Cloudflare Access** cho dashboard quản trị: chưa cấu hình; hiện chỉ dựa vào đăng nhập ứng dụng.
3. **`worker.duyai.app`**: không mở vì worker không có HTTP endpoint; worker chạy nội bộ.
4. Healthcheck/backup offsite/rollback production cần nghiệm thu vận hành.

## Ghi chú kỹ thuật

- Token Cloudflare là **account-scoped token**: `GET /user/tokens/verify` trả `1000 Invalid API Token`, nhưng API account/zone/DNS/tunnel hoạt động; đã tạo tunnel và CNAME.
- Tunnel chạy bằng `cloudflared tunnel run --token-file ...`; không dùng quick tunnel.
- Không thay đổi DNS apex và không xóa site shopping đang chạy.
