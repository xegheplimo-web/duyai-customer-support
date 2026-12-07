# DuyAI v1.0.0 — Bằng chứng kiểm thử G4–G8 (2026-12-07)

Mọi báo cáo dưới đây là kết quả chạy thật trên máy hiện tại. Token, mật khẩu và webhook secret đã được lược bỏ.

## G4 — Webhook HTTPS thật + bảo vệ đầu vào

- Chatwoot `v4.20.3-ce` đang chạy tại `E:\chatwoot`; 4 container healthy, chỉ publish `127.0.0.1:3000`.
- Agent Bot `Trợ lý AI DuyAI` đã được tạo; `outgoing_url` trỏ tới tunnel HTTPS `/webhooks/chatwoot/<redacted>`.
- Tunnel `cloudflared` đang trả `GET https://else-wichita-policies-robbie.trycloudflare.com/healthz` → **HTTP 200**.
- Sự kiện thật từ Chatwoot: 3 lần `POST /webhooks/chatwoot/<token>` → **200** trong log API DuyAI (tin chào + tin khách).
- Kiểm tra trực tiếp đầu vào webhook:

| Trường hợp | Kết quả thật |
|---|---|
| Token không tồn tại | **404** `{"error":"not found"}` |
| JSON hỏng | **400** `{"error":"invalid json"}` |
| Sai `account.id` | **403** `{"error":"account mismatch"}` |
| Body > 2.000.000 byte | **413** `{"error":"too large"}` |
| Cùng `X-Chatwoot-Delivery` lần 1 | **200** `{"stored":true,"queued":true}` |
| Cùng `X-Chatwoot-Delivery` lần 2 | **200** `{"duplicate":true}` |

## G5 — AI thật, RAG ảnh, chống bịa, chống gửi trùng

- Tài liệu thật đã nạp: `bang-gia-dem-hoi.png` + text, AI đọc ra 3 sản phẩm: 450.000đ / 520.000đ / 150.000đ; worker `ingest_document` **done**.
- Chatwoot → DuyAI → Chatwoot thật:
  - Khách hỏi `Đệm hơi Intex 1m5 x 2m giá bao nhiêu?`
  - DuyAI trả lời thật: `Dạ em chào anh/chị ạ. Đệm hơi Intex kích thước 1m5 x 2m có giá là 450.000đ ạ.`
- Cập nhật giá mới `549.000đ`; hỏi lại qua playground: trả lời **549.000đ**, không còn dùng 520.000đ cũ.
- Sáu lần gửi trùng cùng câu hỏi: Chatwoot nhận 6 tin vào, DuyAI chỉ gửi **1** phản hồi/fallback và chuyển nhân viên do phát hiện vòng lặp; không gửi 6 lần.
- Câu hỏi chứa giá trị bịa `999.000đ`, giảm 20%, bảo hành 24 tháng: DuyAI **không gửi** các số này; chuyển nhân viên với `outcome=handoff` và reply fallback. Lưu ý: lần chạy này lý do ghi `Mô hình AI gặp lỗi` (JSON không hợp lệ từ model), không phải guard nội dung; fail-safe vẫn chặn số bịa, nhưng cần retry/giám sát model khi vận hành thương mại.

## G6 — UI thật

- Mở bằng Chrome thật (CDP), đăng nhập DuyAI bằng cookie phiên đã tạo từ API (không nhập mật khẩu vào trình duyệt).
- Trang `http://127.0.0.1:3100/a/1/setup` hiển thị tiếng Việt:
  - `Đã kết nối` Chatwoot
  - Kênh `DuyAI Website` (WebWidget) đã chọn
  - `3 tài liệu sẵn sàng`
  - AI đang hoạt động / đã lưu cấu hình / đã thử
- Ảnh chụp: `evidence/duyai-setup-ui.png` (đã kiểm tra bằng vision).
- Chatwoot Dashboard App `Trợ lý AI` đã được mở thật trong UI:
  - đăng nhập SPA bằng cookie `cw_d_session_info` lấy từ `POST /auth/sign_in`;
  - mở hội thoại `#5`, bấm tab `Trợ lý AI`;
  - panel hiển thị đầy đủ: chế độ AI, `Tự động`, nút `Tôi tiếp quản`, `Hoạt động AI gần đây (1)`, cài đặt AI riêng cho liên hệ;
  - ảnh chụp: `evidence/chatwoot-tab-ai.png` (2709×1668, đã kiểm tra bằng vision).
- Để iframe tải được trong môi trường local, Dashboard App URL được đổi từ `http://localhost:3100/panel` sang `http://127.0.0.1:3100/panel`; CSP `frame-ancestors` của DuyAI được cấu hình tương ứng với `DUYAI_PUBLIC_URL`/`CHATWOOT_PUBLIC_URL`. Khi triển khai thật, phải đặt hai biến này bằng domain HTTPS công khai.


## G7 — Build, lint, typecheck, test

- `git diff --check`: **exit 0**.
- `python -m compileall -q app/duyai`: **exit 0**.
- Build image thật: `docker build -t duyai/customer-support:1.0.0 F:/duyai-ai/app` → **exit 0**; image mới được recreate cho `duyai-api` và `duyai-worker` (healthy).
- Toàn bộ suite chạy trong container Linux (Postgres 16 + pgvector + Redis thật):
  - `pytest tests -q` → **44 passed, exit 0**.
- TDD cho lỗi mới phát hiện:
  - RED: `test_welcome_template_does_not_take_over_or_block_first_reply` fail `assert True is False`.
  - GREEN: cùng test pass; full suite pass.
- Hai lỗi test cũ chỉ do font Linux không có trên Windows đã được sửa bằng fallback font; không thay đổi hành vi sản phẩm.
- Commit: `77657b3` (fix welcome template), `a64675d` (gitignore + PowerShell helper).
- Graph gate: CRG đang index repo `hermes-agent`, không phải `F:\duyai-ai`; `head_matches_build=false`, nên **không dùng graph làm bằng chứng cho DuyAI**. Thay bằng kiểm tra callers thủ công + 44 test.

### G7.1 — Vá dependency theo security scan (2026-12-07)

- `pip-audit -r app/requirements.txt` trước khi sửa: **216 advisory / 5 package** (`python-multipart`, `cryptography`, `pypdf`, `pillow`, `starlette`).
- Đã nâng pin trong `app/requirements.txt`:
  - `fastapi 0.141.1`, `starlette 1.6.0`, `python-multipart 0.0.32`, `cryptography 50.0.1`, `pypdf 7.3.0`, `pillow 13.0.0`.
- `pip-audit` sau khi sửa: **0 advisory, exit 0** (`evidence/pip-audit-after2.json`).
- API tests: **16 passed**; full suite trong container image mới: **44 passed**.
- Image mới `duyai/customer-support:1.0.0` = `sha256:6b084492246ddd27b3b0d5fcd00c22facf37340bc9117f80f9a9499bcc4f24ad`; api + worker healthy.
- Smoke sau nâng cấp: khách hỏi đệm 1m5 → trả lời thật **450.000đ**; `ai_replies` ghi `sent`.

### G7.2 — Backup/restore, restart recovery, mobile

- Backup/restore DB DuyAI thật:
  - `pg_dump -Fc duyai` → 173 KB;
  - restore vào DB cô lập `duyai_restore_test` → **thành công**;
  - đối chiếu `tenants=2`, `products=8`, `ai_replies=8`; sau đó xoá DB test.
- Restart recovery: restart `duyai-api` + `duyai-worker` → cả hai **healthy**, `/healthz` **200**; số dòng DB trước/sau không đổi (`2/8/8`).
- Mobile UI: viewport **390×844** trên Chrome thật; `scrollWidth == innerWidth` → **không tràn ngang**; ảnh chụp `evidence/duyai-setup-mobile.png`.
- CI: đã thêm `.github/workflows/ci.yml` (pytest + Postgres/pgvector + Redis + Docker build). Repo **chưa có git remote** nên workflow **chưa chạy trên GitHub**; phần test/build tương đương đã chạy thật cục bộ.


## G8 — Hai tenant thật

- Tạo Chatwoot account `DuyAI Tenant 2` (id=2), cùng admin user; DuyAI tenant 2 tạo agent bot, web inbox và KB riêng.
- Khách tenant 2 hỏi `Áo thun DuyAI giá bao nhiêu?` → Chatwoot nhận trả lời thật: `Dạ, áo thun DuyAI có giá là 199.000đ ạ.`
- DB: tenant 1 chỉ có sản phẩm đệm/bơm; tenant 2 chỉ có `Áo thun DuyAI - 199000`; không lẫn dữ liệu.
- Tenant 2 `inbox_ids=[2]`, tenant 1 `inbox_ids=[1]`; webhook token riêng.

## Còn lại / rủi ro

- Tunnel `trycloudflare` là URL tạm, sẽ đổi khi restart cloudflared; cần tunnel ổn định trước khi giao khách.
- Một lượt câu hỏi bịa gặp lỗi JSON của model (không phải guard); đã fail-safe chuyển nhân viên. Nên bổ sung retry + log raw model response.
- Mật khẩu/token chỉ nằm trong file local đã gitignore, không có trong git tracked files.
- CI workflow đã có nhưng chưa chạy trên GitHub vì repo chưa có remote; `tests/e2e/ui_walkthrough.py` vẫn là script thủ công, chưa nằm trong CI.
- Backup/restore và restart recovery đã kiểm tra; chưa kiểm tra restore toàn bộ volume Chatwoot + Redis trong một môi trường sạch.
