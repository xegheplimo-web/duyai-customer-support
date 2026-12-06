# Kiểm tra hệ thống hiện tại trước khi thay đổi

Yêu cầu (mục 2 và 19) đòi hỏi kiểm tra mã nguồn, container, API, database, giao diện và các chức năng đã có **trước khi thay đổi**. Máy chủ Chatwoot của bạn (`E:\chatwoot`) nằm trên máy của bạn, nên phần kiểm tra trực tiếp được đóng gói thành script **chỉ đọc**:

```
1-KIEM-TRA.cmd            (hoặc: scripts\windows\00-kiem-tra-chatwoot.ps1 -ChatwootDir E:\chatwoot)
```

Báo cáo `bao-cao-kiem-tra-<thời-gian>.txt` gồm:

| Nhóm | Nội dung |
|---|---|
| Container | Danh sách, image, trạng thái; nhận diện rails/sidekiq/postgres/redis; mạng Docker; file compose đang dùng |
| API | `GET /api` của Chatwoot (phiên bản, trạng thái) |
| Cấu hình `.env` | `FRONTEND_URL`, `ENABLE_ACCOUNT_SIGNUP`, `SAFE_FETCH_ALLOW_PRIVATE_NETWORK`, SMTP, Facebook, lưu trữ… (mật khẩu được che) |
| Database | phiên bản PostgreSQL, pgvector, dung lượng; số tài khoản/người dùng/liên hệ/hội thoại; kênh theo loại; Agent Bot hiện có (+ URL); Dashboard App; webhook; cấu hình cài đặt; đã có CSDL DuyAI chưa |
| Mã nguồn | Nếu là git: commit và **danh sách tệp đã sửa so với bản gốc** (để biết có tùy biến nào cần tránh xung đột) |
| Đánh giá nhanh | Cảnh báo SafeFetch (≥ 4.14), đăng ký tự phục vụ, SMTP |

## Những gì đã đối chiếu khi thiết kế (không cần máy của bạn)
- Tài liệu API chính thức của Chatwoot: Agent Bot cấp tài khoản, gắn bot vào kênh, Dashboard App và `appContext`, cookie phiên `cw_d_session_info`.
- Thay đổi bảo mật SafeFetch ở Chatwoot ≥ 4.14 (chặn webhook/Agent Bot tới mạng nội bộ, mở bằng `SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true`).
- Cấu trúc `docker-compose.production.yaml` chuẩn của Chatwoot (dịch vụ `rails`, `sidekiq`, `postgres`, `redis`; Redis có mật khẩu).

## Việc cần làm sau khi có báo cáo
1. Nếu có **Agent Bot khác** đang gắn vào kênh: DuyAI sẽ không ghi đè (trang Thiết lập báo "đang dùng bot khác").
2. Nếu mã nguồn Chatwoot **đã bị sửa**: DuyAI không phụ thuộc mã nguồn, nhưng nên ghi lại để nâng cấp Chatwoot an toàn.
3. Nếu `FRONTEND_URL` là `0.0.0.0`: script cài đặt dùng `127.0.0.1` cho các liên kết trình duyệt.
