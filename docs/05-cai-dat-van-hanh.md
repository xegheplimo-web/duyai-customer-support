# Cài đặt & vận hành

## Yêu cầu
- Chatwoot đang chạy bằng Docker (`chatwoot/chatwoot:v4.20.3-ce`, `pgvector/pgvector:pg16`, `redis:7-alpine`) – thư mục `E:\chatwoot`.
- Docker Desktop; Windows PowerShell 5.1+ (có sẵn trên Windows 10/11).
- Khóa API mô hình AI (OpenAI, Gemini, Claude, OpenRouter…) hoặc Ollama chạy trên máy. Nên chọn mô hình **đọc được ảnh** để đọc bảng giá dạng ảnh.

## Cài đặt trên máy (chế độ `local`)
1. `1-KIEM-TRA.cmd` – kiểm tra hiện trạng (chỉ đọc) → file `bao-cao-kiem-tra-*.txt`.
2. `2-CAI-DAT.cmd` – các bước script làm:
   1. Tìm container rails/sidekiq/postgres/redis và mạng Docker của Chatwoot.
   2. **Sao lưu** (CSDL Chatwoot, cấu hình) vào `E:\duyai-backups\<thời-gian>`.
   3. Tạo `deploy\.env`: sinh khóa bí mật, mật khẩu CSDL riêng, hỏi email quản trị hệ thống và nhà cung cấp mô hình AI. **Chạy lại không đổi khóa đã có.**
   4. Tạo CSDL `duyai` + tài khoản `duyai_app` (không phải superuser) + `vector`, `unaccent`, `pg_trgm`. Không đụng CSDL Chatwoot.
   5. Giữ/tắt `ENABLE_ACCOUNT_SIGNUP` (không mở đăng ký công khai; tạo admin/user thủ công) và giữ `SAFE_FETCH_ALLOW_PRIVATE_NETWORK` tắt trừ khi chủ sở hữu truyền rõ `-ChoPhepSafeFetch` cho local có kiểm soát (lưu bản `.env.truoc-duyai-*` trước khi sửa) rồi khởi động lại Chatwoot.
   6. Dựng & chạy `duyai-api` (cổng 3100) + `duyai-worker`.
   7. Chờ `healthz`; 8. chạy `python -m duyai.cli check` (CSDL, Redis, Chatwoot, mô hình AI, embedding).
3. Mở `http://127.0.0.1:3100` – **cùng tên máy với Chatwoot** (nếu mở Chatwoot bằng `127.0.0.1` thì mở DuyAI bằng `127.0.0.1`, không trộn với `localhost`) để tab Trợ lý AI tự đăng nhập.

Tham số: `2-CAI-DAT.cmd -ChatwootDir D:\cw -Port 3200 -BackupRoot D:\backup -KhongHoi [-ChoPhepSafeFetch]`.

Với `-KhongHoi`, phải chuẩn bị trước `deploy\.env`: `LLM_API_KEY` cho provider thật (`fake` chỉ là demo, không đạt nghiệm thu cuối), `DUYAI_SUPER_ADMIN_EMAILS`, và đường đăng nhập Chatwoot cho admin/user (`FRONTEND_URL` trong `.env` Chatwoot hoặc tham số `-ChatwootPublicUrl`). Ít nhất một email quản trị trong danh sách phải là administrator Chatwoot đã tạo thủ công. Script kiểm tra các đầu vào này **trước** sao lưu/thay đổi và dừng sớm nếu thiếu. `-KhongHoi` không bao giờ tự bật SafeFetch; SafeFetch chỉ bật khi có `-ChoPhepSafeFetch` (script in cảnh báo và ghi owner approval không chứa secret). Không có cờ này trong local, hãy dùng webhook HTTPS công khai được kiểm soát.

## Chạy thật cho nhiều khách (chế độ `public`)
```
2-CAI-DAT.cmd -CheDo public -PublicUrl https://ai.tenmien.vn -WebhookUrl https://ai.tenmien.vn -ChatwootPublicUrl https://chat.tenmien.vn
```
- Đặt DuyAI sau reverse proxy HTTPS (Caddy/Nginx/Cloudflare Tunnel) trỏ tới cổng 3100. **Giữ `SAFE_FETCH_ALLOW_PRIVATE_NETWORK` tắt.**
- Cùng tên miền gốc (`chat.tenmien.vn` + `ai.tenmien.vn`): cookie `Lax` hoạt động. Khác tên miền gốc: script đặt `DUYAI_COOKIE_SAMESITE=none` (bắt buộc HTTPS).
- Muốn tab Trợ lý AI tự đăng nhập bằng phiên Chatwoot: phục vụ DuyAI dưới cùng host Chatwoot, ví dụ `https://chat.tenmien.vn/duyai/` (đặt `DUYAI_PUBLIC_URL=https://chat.tenmien.vn/duyai`, proxy `/duyai/` → `duyai-api:8000` *không* cắt tiền tố). Ví dụ Nginx:
  ```nginx
  location /duyai/ { proxy_pass http://127.0.0.1:3100; proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto $scheme; client_max_body_size 30m; }
  ```

## Cấu hình mô hình AI (`deploy\.env`)
| Biến | Ý nghĩa |
|---|---|
| `LLM_PROVIDER` | `openai_compat` (OpenAI, Gemini, OpenRouter, Ollama, DeepSeek, vLLM…) · `anthropic` · `fake` (demo, không dùng thật) |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_VISION_MODEL` | Điểm cuối, khóa, mô hình trả lời / đọc ảnh |
| `EMBED_PROVIDER`, `EMBED_MODEL`, `EMBED_DIM` | Tìm kiếm ngữ nghĩa. `hash` = cục bộ (kém hơn), `none` = chỉ từ khóa. Đổi mô hình sau khi đã có dữ liệu → `docker compose -p duyai exec duyai-api python -m duyai.cli reembed` |
| `MODEL_PRICES_JSON` | Giá USD/1 triệu token để tính chi phí & chặn bất thường. Mô hình không khai báo được tính mức thận trọng 1/3 USD |

Đổi xong: `4-CAP-NHAT.cmd` hoặc `docker compose -p duyai -f deploy\docker-compose.duyai.yml --env-file deploy\.env up -d`.

## Vận hành hằng ngày
| Việc | Lệnh |
|---|---|
| Xem log | `docker compose -p duyai logs -f duyai-api duyai-worker` |
| Sức khỏe | `http://127.0.0.1:3100/healthz` (DB, Redis, việc đang chờ, việc lỗi 24h) |
| Kiểm tra kết nối | `docker compose -p duyai exec duyai-api python -m duyai.cli check` |
| Đổi gói cho tài khoản | Trang quản trị: `POST /api/admin/tenants/{account}/plan` (email trong `DUYAI_SUPER_ADMIN_EMAILS`) hoặc `python -m duyai.cli set-plan 1 basic` |
| Tăng worker | `WORKER_THREADS=8` trong `.env`, hoặc `docker compose ... up -d --scale duyai-worker=3` |
| Sao lưu | `SAO-LUU.cmd` (CSDL Chatwoot + DuyAI, cấu hình, tệp). Nên đặt lịch hằng ngày bằng Task Scheduler |
| Sửa gói/giới hạn | Bảng `plans` trong CSDL `duyai` (cột `limits` dạng JSON) |

**Giữ an toàn `DUYAI_MASTER_KEY`**: mất khóa này thì các token đã mã hóa không giải được – chỉ cần bấm "Kết nối lại" ở trang Thiết lập để cấp token mới, nhưng khóa API riêng của khách phải nhập lại.

## Gỡ cài đặt / quay lại (rollback)
`3-GO-CAI-DAT.cmd` sẽ: sao lưu lần cuối → gỡ Agent Bot DuyAI khỏi các kênh và **mở các hội thoại đang chờ bot** → xóa tab Trợ lý AI → dừng DuyAI (giữ dữ liệu) → khôi phục `.env` Chatwoot. Thêm `-XoaDuLieuDuyAI` để xóa hẳn, `-KhoiPhucCSDLChatwoot -BackupDir <thư mục>` để khôi phục CSDL Chatwoot (nguy hiểm, phải gõ xác nhận).

## Xử lý sự cố
| Hiện tượng | Nguyên nhân thường gặp |
|---|---|
| Bấm Kết nối báo lỗi quyền | Tài khoản không phải Quản trị viên của tài khoản Chatwoot |
| Khách nhắn mà AI không phản ứng, log Chatwoot có "blocked"/"private" | Chatwoot ≥ 4.14 chặn mạng nội bộ: dùng `-CheDo public`/webhook HTTPS được kiểm soát, hoặc chủ sở hữu chạy local với owner opt-in `-ChoPhepSafeFetch` |
| Tab Trợ lý AI luôn đòi đăng nhập | Mở Chatwoot và DuyAI bằng tên máy khác nhau (127.0.0.1 vs localhost) hoặc khác tên miền gốc mà chưa HTTPS + `SameSite=none` |
| Tạo Dashboard App lỗi | Một số phiên bản yêu cầu URL HTTPS cho Dashboard App → dùng chế độ public/HTTPS |
| Tài liệu "Lỗi" | Xem thông báo trong Kho kiến thức; ảnh mờ → chụp lại; PDF có mật khẩu → bỏ mật khẩu; bấm "Thử lại" |
| `RuntimeError ... superuser` khi khởi động | `DUYAI_DATABASE_URL` đang dùng tài khoản postgres – phải dùng `duyai_app` |
| Hội thoại kẹt ở "Chờ" sau khi tắt DuyAI | Chạy `3-GO-CAI-DAT.cmd` (gỡ bot khỏi kênh, mở hội thoại) hoặc gỡ bot trong Chatwoot → Cài đặt → Kênh → Bot |

## Chạy kiểm thử
Cần PostgreSQL có `pgvector` và Redis (có thể dùng chính container của Chatwoot qua cổng tạm, hoặc máy dev):
```
cd app
pip install -r requirements-dev.txt
set TEST_PG_ADMIN=postgresql+psycopg://postgres:MATKHAU@127.0.0.1:5432/postgres
set TEST_REDIS=redis://:MATKHAU@127.0.0.1:6379/15
pytest -v                         # 40 kiểm thử
pytest tests/test_nghiem_thu.py -v  # chỉ nghiệm thu mục 18
```
Kiểm thử tạo/xóa database `duyai_pytest` và tài khoản `duyai_app` – **không chạy trên CSDL thật**.
