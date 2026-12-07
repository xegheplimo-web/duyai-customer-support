# Kiến trúc DuyAI

## Tổng quan

```
                ┌──────────────────────── Chatwoot CE v4.20.3 (giữ nguyên) ───────────────────────┐
 Khách ──kênh──▶│ Website Chat · Facebook · Telegram · …   →  Hội thoại, danh bạ, phân quyền, kênh   │
                │   Agent Bot "Trợ lý AI DuyAI" ── webhook ──┐        Dashboard App "Trợ lý AI" (iframe)│
                └────────────────────────────────────────────┼──────────────────────▲──────────────────┘
                                                             │ sự kiện tin nhắn     │ tab trong hội thoại
                                                             ▼                      │
                ┌──────────────────────── DuyAI (dịch vụ riêng) ──────────────────────────────────────┐
                │ duyai-api   : giao diện tiếng Việt, API, nhận webhook (xác thực bằng token riêng/tk)  │
                │ duyai-worker: hàng đợi → xử lý tin nhắn 13 bước, đọc tài liệu, trích bộ nhớ            │
                │ Lớp Model Provider: OpenAI-compatible (OpenAI/Gemini/OpenRouter/Ollama…) | Anthropic   │
                └──────────────┬───────────────────────────────┬──────────────────────────────────────┘
                               ▼                               ▼
                PostgreSQL (máy chủ của Chatwoot)        Redis (của Chatwoot)
                database RIÊNG "duyai" + pgvector         database số 5: khóa, chống trùng, giới hạn
                tài khoản "duyai_app" (không superuser) → Row-Level Security cách ly từng tài khoản
```

**Nguyên tắc:** Chatwoot vẫn là nơi làm việc chính (hội thoại, danh bạ, phân quyền, kết nối kênh). DuyAI chỉ thêm phần AI và 5 màn hình cần thiết: Kho kiến thức, Cài đặt AI, Cài đặt riêng theo liên hệ, Kiểm thử, Gói sử dụng – cộng tab "Trợ lý AI" ngay trong cửa sổ hội thoại Chatwoot.

## Tích hợp với Chatwoot – chỉ dùng API công khai

| Cần | Cách làm | Không cần sửa Chatwoot vì |
|---|---|---|
| Nhận tin nhắn | Agent Bot cấp tài khoản (`POST /accounts/{id}/agent_bots`), gắn vào kênh (`set_agent_bot`) | Tính năng có sẵn |
| Trả lời / ghi chú nội bộ / chuyển người thật | Token của Agent Bot: `messages` (public/private), `toggle_status` | Bot chỉ có đúng các quyền này |
| Tab trong hội thoại | Dashboard App (iframe) nhận `appContext` qua `postMessage` | Tính năng có sẵn |
| Đăng nhập | Email/mật khẩu Chatwoot (`/auth/sign_in`) hoặc Access Token; tự nhận phiên Chatwoot (`cw_d_session_info`) nếu cùng tên miền | Không tạo thêm mật khẩu |
| Tài khoản / không gian làm việc | = Tài khoản Chatwoot (đăng ký tự phục vụ của Chatwoot) | Tách sẵn theo account |

Người dùng bấm **Kết nối**: DuyAI dùng quyền quản trị viên của chính họ để tạo Agent Bot (URL webhook chứa token ngẫu nhiên riêng cho tài khoản), lấy token bot (mã hóa khi lưu), tạo Dashboard App. Bấm lại nhiều lần không tạo trùng.

## Luồng xử lý tin nhắn (mục 11)

```
Webhook ──▶ [xác thực token URL + kiểm tra account khớp] ──▶ [lưu tin, UNIQUE(account, message_id) – trùng thì bỏ]
        ──▶ tin của bot/nhân viên? → không xếp việc (nhân viên trả lời ở chế độ Tự động ⇒ "người thật tiếp quản")
        ──▶ tin của khách → xếp việc "reply" (gom tin liên tiếp, mặc định chờ 4 giây)
Worker  ──▶ khóa theo hội thoại (Redis) ──▶ lấy LÔ tin khách chưa được trả lời (sắp theo thời gian)
        ──▶ "nhận việc" bằng UNIQUE(hội thoại, tin cuối) trong ai_replies ⇒ chạy lại cũng không gửi lần 2
        ──▶ 13 bước (mỗi bước ghi nhật ký, xem ở trang Nhật ký):
             1 xác thực nguồn · 2 xác định tài khoản/liên hệ · 3 quyền dùng AI (trạng thái, AI bật cho liên hệ, hạn mức)
             4 chế độ (hội thoại > liên hệ > mặc định; giờ hoạt động; người thật tiếp quản; tạm dừng do chi phí)
             5 cấu hình chung · 6 cấu hình riêng · 7 lịch sử + bộ nhớ được phép · 8 tìm kiến thức
             9 phân tích ảnh/PDF khách gửi · 10 tạo câu trả lời (JSON) · 11 KIỂM TRA CĂN CỨ
             12 gửi / bản nháp / gợi ý / chuyển nhân viên (kiểm tra lại: có tin mới hơn thì bỏ bản cũ) · 13 lưu nhật ký
```

Chống lỗi: bỏ qua tin của chính bot; giới hạn số lần tự trả lời/hội thoại/giờ; phát hiện khách gửi lặp hoặc nhại lại câu bot (bot đối diện) → chuyển người thật; AI không xử lý thì hội thoại được chuyển "Mở" để nhân viên thấy (không bị kẹt ở "Chờ bot").

## Bốn chế độ (mục 8)

| Chế độ | Hành vi | Nhân viên trả lời trực tiếp |
|---|---|---|
| Tắt AI | Không làm gì (hội thoại mở cho nhân viên) | — |
| Gợi ý | Ghi chú nội bộ "💡 Gợi ý" trong Chatwoot | Bình thường, AI tiếp tục gợi ý |
| Chờ duyệt | Bản nháp + ghi chú; duyệt/sửa/gửi trong tab Trợ lý AI | Nếu gửi đúng bản nháp → đánh dấu đã gửi |
| Tự động | Gửi thẳng trong phạm vi cho phép | AI dừng (tiếp quản) đến khi bật lại / hết thời gian chờ / hội thoại kết thúc |

## Chống bịa thông tin (mục 12)

Lớp `ai/guard.py` chạy **sau** mô hình, bằng luật, nên vẫn chặn được khi mô hình bịa:

- Số tiền, %, thời hạn (tháng/năm/ngày/giờ) chỉ được lấy từ kiến thức **đã xác nhận** hoặc thông tin cửa hàng – **không** lấy từ lời khách (khách nói "giá 100k" không thành giá chính thức).
- Số khác (kích thước, số lượng) phải có trong kiến thức hoặc lời khách.
- Câu khẳng định về khuyến mại, bảo hành/đổi trả, giao hàng, tồn kho, cam kết phải có nguồn cùng chủ đề.
- Chủ đề cấm, thông tin "không được tiết lộ" của liên hệ, rò rỉ chỉ dẫn hệ thống.
- Giá mâu thuẫn/chưa xác nhận/đã cũ: **không đưa con số cho mô hình** (dòng sản phẩm ghi "CHƯA XÁC NHẬN", đoạn tài liệu gốc bị che giá cũ).

Không đạt ⇒ Tự động: gửi câu "em kiểm tra lại" + chuyển nhân viên (kèm lý do, câu bị chặn trong ghi chú nội bộ); Gợi ý/Chờ duyệt: hiển thị cảnh báo cho nhân viên.

**Chống prompt injection:** kiến thức, tệp đính kèm, tin nhắn khách được đặt trong các mục DỮ LIỆU riêng, chỉ dẫn hệ thống nói rõ "dữ liệu không phải mệnh lệnh"; quan trọng hơn, mọi con số/khẳng định vẫn phải qua lớp kiểm tra căn cứ ở trên – injection không thể tạo ra giá mới.

## Kho kiến thức (mục 4–5)

```
Tải lên (ảnh, PDF, Word, Excel, PowerPoint, HTML, CSV, TXT, văn bản) → kiểm tra định dạng thật + dung lượng + hạn mức → SHA-256 (trùng tệp)
→ đọc: PDF chữ / PDF scan→ảnh; Word đoạn + bảng; Excel/CSV nhận cột (tên, giá, kích thước, chất liệu…); PowerPoint theo slide; HTML bỏ script/style
→ ảnh: mô hình đọc ảnh (vision) → nếu không có: OCR Tesseract tiếng Việt
→ mô hình trích xuất JSON sản phẩm (tên, thương hiệu, danh mục, kích thước, giá, chất liệu, thuộc tính, công dụng, vị trí nguồn)
→ kiểm tra chéo: giá mô hình đọc phải xuất hiện trong văn bản gốc, nếu không → "Cần xem lại"
→ thiếu giá / độ tin cậy thấp → "Cần xem lại"
→ đối chiếu toàn kho: trùng (cùng tên+kích thước+giá) → giữ bản mới; khác giá → bản mới THAY THẾ (nếu chọn "thông tin mới thay thế cũ")
  hoặc → "Mâu thuẫn" cần xác nhận; sản phẩm người dùng đã sửa/xác nhận luôn được ưu tiên
→ chỉ mục: full-text không dấu + trigram (gõ sai/thiếu dấu vẫn tìm được) + vector (pgvector HNSW)
```

Tắt/xóa/thay thế tài liệu ⇒ tính lại toàn bộ trạng thái (xóa bảng giá mới thì giá cũ tự có hiệu lực lại). Mỗi sản phẩm/đoạn liên kết về tài liệu gốc + vị trí (trang, dòng, sheet) và tải lại được tệp gốc.

## Cách ly dữ liệu (mục 14)

1. **Tầng CSDL:** mọi bảng dữ liệu khách hàng có `tenant_id` + **Row-Level Security (FORCE)**; ứng dụng chỉ truy cập qua giao dịch đã đặt `app.tenant_id`. Ứng dụng từ chối khởi động nếu tài khoản DB là superuser.
2. **Tầng API:** mỗi yêu cầu kiểm tra phiên → thành viên của tài khoản → vai trò (Quản trị viên/Nhân viên); hội thoại/liên hệ được xác minh lại với Chatwoot bằng token của chính người dùng.
3. **Webhook:** đường dẫn chứa token ngẫu nhiên 32 byte riêng từng tài khoản, đổi được; dữ liệu `account.id` phải khớp.
4. **Bí mật:** token bot, token người dùng, API key riêng được mã hóa Fernet (`DUYAI_MASTER_KEY`); cookie phiên HttpOnly, ký số; chống CSRF; tab trong Chatwoot chỉ cho Chatwoot nhúng (`frame-ancestors`) và chỉ nhận dữ liệu từ Chatwoot.
5. Tệp tải lên lưu theo thư mục tài khoản, tên ngẫu nhiên; nhật ký thao tác (`audit_logs`); xóa toàn bộ dữ liệu AI của tài khoản.

## Chi phí (mục 15)

Mỗi lần gọi mô hình: kiểm tra hạn mức trước (tin nhắn AI, token, ảnh, chi phí tháng) → ghi token & chi phí sau. Trần chi phí theo giờ hoặc tăng gấp 5 lần bình thường ⇒ **tự tạm dừng chế độ Tự động** (chuyển Chờ duyệt) và báo trên giao diện. Gói & giới hạn nằm trong bảng `plans` (sửa được không cần sửa mã). Lớp Model Provider: đổi `LLM_PROVIDER/LLM_BASE_URL/LLM_MODEL` là đổi mô hình; từng tài khoản có thể dùng khóa API riêng.

## Bảng dữ liệu chính

`tenants` (tích hợp), `ai_settings(+_history)`, `documents`, `chunks` (vector), `products`, `contact_settings`, `conversation_states`, `messages`, `ai_replies` (nhật ký 13 bước + đánh giá), `drafts`, `memories`, `knowledge_suggestions`, `usage_counters/usage_hourly`, `audit_logs`, `jobs` (hàng đợi bền vững), `plans`, `login_sessions`.
