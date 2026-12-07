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
| `chatwoot-redis.rdb` | 90 KB, `redis-check-rdb`: 860 keys; khôi phục vào Redis 7.4.12 tạm, `DBSIZE=804` |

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

Toàn bộ suite: **56 passed** (44 test cũ + 12 test P0), cùng môi trường PostgreSQL + pgvector + Redis thật.

## 5. Giới hạn còn lại

- Redis của Chatwoot đã được backup thủ công (`chatwoot-redis.rdb`) và kiểm tra `redis-check-rdb` + khôi phục vào Redis tạm. Script `01-sao-luu.ps1` hiện chưa tự động copy Redis; cần bổ sung vào script trước khi coi là quy trình tự động đầy đủ.
- Chưa diễn tập **toàn bộ cụm Chatwoot + DuyAI** bằng compose cô lập có webhook/traffic thật; mới kiểm tra DB + Rails login + DuyAI health.
- Chưa có retention policy tự động và chưa mã hóa backup; hiện bảo vệ bằng ACL Windows. Nếu backup ra ngoài máy phải mã hóa.
- Chưa có chính sách xóa/retention dữ liệu cá nhân theo NĐ 13/2023/NĐ-CP (đã có chính sách quyền và thời hạn mặc định, chưa có quy trình vận hành xóa tự động).

## 5. Trạng thái

**P0-02 — PARTIAL**: đã đóng phần backup/restore lõi và secret ACL; còn Redis, lịch tự động, mã hóa offsite, và chính sách dữ liệu.
