# P0-01 — Production Deployment: trạng thái và phần cần Duy cung cấp

Ngày: 2026-12-07 (Asia/Ho_Chi_Minh)  
Trạng thái: **BLOCKED — thiếu quyền truy cập DNS/Cloudflare và thông tin thương mại.**

## Đã có / đang chạy

| Hạng mục | Trạng thái |
|---|---|
| DuyAI API + worker | `duyai-duyai-api-1` healthy tại `127.0.0.1:3100`; `/healthz` `{ok:true, db:true, redis:true}` |
| Chatwoot CE | `v4.20.3-ce` tại `127.0.0.1:3000`, 2 accounts / 6 conversations / 40 messages |
| Webhook nội bộ | hoạt động qua quick tunnel `trycloudflare` (chỉ dùng kiểm thử nội bộ) |
| E2E widget | đã có bằng chứng trả lời thật 450.000đ, guard ok, 13 step |
| Tenant 2 | đã kiểm tra cách ly dữ liệu (199.000đ) |

## Chặn cứng

1. **Cloudflare API token**: `~/.cloudflared/cf-api-token` gọi `GET /user/tokens/verify` trả **HTTP 401**, lỗi **`1000 Invalid API Token`** (lần kiểm tra trước trả `9109`). Không thể tạo/sửa DNS record hoặc tunnel DNS.
2. **Tên miền**: `chat.duyai.app`, `ai.duyai.app`, `worker.duyai.app` chưa có bản ghi A (DNS Google trả status 0, danh sách answer rỗng). `duyai.app` hiện phục vụ site shopping khác (`:7862`), không phải DuyAI.
3. **Dashboard Cloudflare**: phiên browser đang ở trang login; không có phiên hợp lệ để thao tác.
4. **SMTP**: chưa có thông tin SMTP production để gửi email mời/khôi phục mật khẩu. Không nên mở đăng ký công khai khi chưa có email xác thực.

## Cần Duy cung cấp / quyết định

- Cloudflare API token có quyền **Zone.DNS Edit** + **Account.Tunnel Edit** cho zone `duyai.app` (hoặc đăng nhập dashboard để tạo token mới).
- Xác nhận subdomain production: `chat.duyai.app` (Chatwoot), `ai.duyai.app` (DuyAI API), `worker.duyai.app` (worker) — hoặc tên khác.
- Xác nhận chủ sở hữu `duyai.app` và việc di chuyển/thay thế site shopping đang chạy ở `:7862` (không tự động xóa site khác).
- SMTP production (host/port/user/from) hoặc quyết định dùng email mời thủ công trong giai đoạn đầu.
- Quyết định có dùng Cloudflare Access cho dashboard quản trị hay không; nếu có cần cấu hình OAuth/email OTP.

## Không làm khi chưa có phê duyệt

- Không sửa DNS của `duyai.app` hoặc xóa site đang chạy.
- Không mở `ENABLE_ACCOUNT_SIGNUP` công khai.
- Không bật `SAFE_FETCH_ALLOW_PRIVATE_NETWORK`.
- Không dùng quick tunnel làm địa chỉ production chính thức.
