# P0-02 — Security & Disaster Recovery: biên bản kiểm chứng

Ngày: 2026-12-07 (Asia/Ho_Chi_Minh)  
Phạm vi: máy Windows hiện tại, `F:\duyai-ai`, Chatwoot `E:\chatwoot`.  
Nguyên tắc: chỉ ghi **đã xác minh** khi có lệnh/kết quả thật; không ghi mật khẩu/token vào file này.

## 1. Bảo vệ secret

| Kiểm tra | Kết quả |
|---|---|
| `E:\chatwoot\.chatwoot-admin-secret` trước sửa | `Authenticated Users:(M)`, `BUILTIN\Users:(RX)` — world-readable |
| Sau `icacls /inheritance:r` | chỉ `USD\atton:(F)`, `SYSTEM:(F)`, `BUILTIN\Administrators:(F)` |
| Đọc bằng user hiện tại | PASS |
| `E:\duyai-backups` | chỉ `atton`, `SYSTEM`, `Administrators`; bỏ kế thừa `Authenticated Users`/`Users` |
| `deploy\.env`, `E:\chatwoot\.env` | đã bỏ kế thừa; chỉ `atton`, `SYSTEM`, `Administrators` |
| `evidence\.cw-admin-token`, `evidence\.dy-cookies` | đã bỏ kế thừa; chỉ `atton`, `SYSTEM`, `Administrators` |
| Bản backup hiện có | kế thừa ACL hạn chế của thư mục cha |

Lịch tự động: Task Scheduler `DuyAI-Daily-Backup`, chạy hằng ngày 02:00, `LastTaskResult=0`, lần chạy thử 09:56 tạo bản `20261207-095619`. Task chạy dưới phiên đăng nhập của `atton` (Interactive, Limited); không lưu mật khẩu Windows.

Lưu ý: file secret không được đưa vào git; không in nội dung trong log.

## 2. Backup toàn bộ (thực tế)

Lệnh:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts/windows/01-sao-luu.ps1 `
  -ChatwootDir 'E:\chatwoot' -BackupRoot 'E:\duyai-backups'
```

Kết quả: exit 0; thư mục `E:\duyai-backups\20261207-094114`, khoảng **1,2 MB**.

| Thành phần | Kết quả |
|---|---|
| `chatwoot.dump` | 877.923 bytes |
| `duyai.dump` | 293.800 bytes |
| `chatwoot-env` | có |
| `chatwoot-docker-compose.yml` | có |
| `duyai.env` | có |
| `chatwoot-storage` | có thư mục; hiện không có file đính kèm (DB `attachments=0`) |
| `duyai-uploads/1/a06e1ac19d49420d8f17af5ebf516483.png` | 22.123 bytes; SHA-256 khớp file đang chạy |
| `manifest.json` | có, liệt kê 7 mục |
| `chatwoot-redis.rdb` | 90–127 KB, `redis-check-rdb`: 860 keys; khôi phục vào Redis 7.4.12 tạm, `DBSIZE=804`; script tự chạy `BGSAVE` + copy từ 10:02 |

Script `01-sao-luu.ps1` đã được bổ sung bước `Backup-Redis` (BGSAVE, chờ `rdb_bgsave_in_progress:0`, `docker cp`) và ACL tự động cho thư mục backup. Lần chạy qua Task Scheduler lúc **10:45:48** tạo `20261207-104548` với 8 mục, gồm `chatwoot-redis.rdb`; `LastTaskResult=0`.

## 3. Diễn tập khôi phục trong môi trường cô lập
Đã dùng container PostgreSQL 16 + pgvector tạm, **không** ghi vào DB thật:

1. Tạo database `chatwoot_production` và `duyai`.
2. `pg_restore --no-owner --no-privileges --exit-on-error` cả hai dump.
3. Đếm dữ liệu:

| Database | Kết quả |
|---|---|
| Chatwoot | `accounts=2`, `conversations=6`, `messages=40`, `attachments=0` |
| DuyAI | `tenants=2`, `products=8`, `ai_replies=9` |

4. Chạy **Chatwoot Rails thật** (`chatwoot/chatwoot:v4.20.3-ce`) trỏ vào DB đã restore:
   - `ACCOUNTS=2`, `CONVERSATIONS=6`, `MESSAGES=40`, `USERS=1`.
5. Đăng nhập Chatwoot qua HTTP vào bản restore (port tạm 3001):
   - `POST /auth/sign_in` → **200**;
   - `GET /api/v1/accounts/1/conversations` → **200**, **3** hội thoại trả về.
6. Chạy **DuyAI API** với DB đã restore:
   - `/healthz` → `200`, `{"ok":true,"db":true,"redis":true}`.
7. So sánh file upload DuyAI: SHA-256 khớp.

Kết luận: **DB Chatwoot + DB DuyAI + cấu hình + file upload đã được khôi phục và ứng dụng đọc được** trong môi trường cô lập. Đây là bằng chứng restore thực tế, không chỉ là “có file dump”.

## 4. Kiểm thử hồi quy bảo mật

Lệnh:

```bash
export PATH="/c/Program Files/Tesseract-OCR:$PATH"
cd F:/duyai-ai/app
../.venv-test/Scripts/python -m pytest tests/test_security_p0.py -q
```

Kết quả: **12 passed** — SSRF metadata/foreign ActiveStorage bị chặn trước khi gọi mạng, redirect không được theo, URL tin cậy được rewrite, host phụ được allowlist, IDOR tài khoản bị 403, CSRF thiếu bị 403, webhook sai account bị 403, token sai bị 404.

Toàn bộ suite: **62 passed** (57 test cũ + 5 test JSON retry P0-03a), cùng môi trường PostgreSQL + pgvector + Redis thật; JUnit ghi 62 tests, 0 failures/errors/skips.

## 5. Giới hạn còn lại

- Chưa diễn tập **toàn bộ cụm Chatwoot + DuyAI** bằng compose cô lập có webhook/traffic thật; đã kiểm tra DB + Rails login + DuyAI health + upload, nhưng chưa dựng lại nguyên cụm webhook/sidekiq.
- Chưa có retention policy tự động và chưa mã hóa backup; hiện bảo vệ bằng ACL Windows. Nếu backup ra ngoài máy phải mã hóa.
- Chính sách dữ liệu cá nhân đã có tại `docs/09-chinh-sach-du-lieu-ca-nhan.md`; chưa có quy trình xóa tự động theo yêu cầu.
- Task Scheduler dùng principal `atton` Interactive Limited; nếu user đăng xuất, lịch 02:00 có thể không chạy. Cần chuyển sang tài khoản dịch vụ hoặc xác nhận chính sách vận hành.

## 6. Trạng thái

**P0-02 — PASS nội bộ**: backup phủ DB + cấu hình + storage + uploads + Redis, restore có bằng chứng ứng dụng đọc được, ACL secret/backup siết, lịch tự động chạy `LastTaskResult=0`, 12 test bảo mật và toàn suite 62 pass. Các mục retention/mã hóa/diễn tập toàn cụm còn để lại như giới hạn vận hành, không chặn bản cài nội bộ.
