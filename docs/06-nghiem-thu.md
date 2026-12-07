# Nghiệm thu (mục 18) – bằng chứng thực tế

> **Cập nhật 2026-12-07:** đã kiểm chứng lại trên môi trường thật: Chatwoot CE `v4.20.3-ce`, DuyAI API + worker, PostgreSQL 16 + pgvector, Redis 7, Docker image `duyai/customer-support:1.0.0`, mô hình OpenRouter thật; **44/44 test pass**, E2E qua Chatwoot thật, tab “Trợ lý AI” hoạt động, mobile 390×844 không tràn, backup/restore DB và restart recovery đạt. Bằng chứng chi tiết: [`evidence/G4-G8-verification.md`](../evidence/G4-G8-verification.md). Các mục “chưa kiểm chứng” bên dưới là trạng thái lịch sử của bản đóng gói ban đầu.

Kết quả đầy đủ: [`evidence/ket-qua-kiem-thu.txt`](../evidence/ket-qua-kiem-thu.txt) – **40/40 kiểm thử đạt** (bản gốc); bổ sung **4 test hồi quy** → **44/44** trên môi trường thật.

Kiểm thử trình duyệt: [`evidence/kiem-thu-trinh-duyet.txt`](../evidence/kiem-thu-trinh-duyet.txt) + 17 ảnh trong [`evidence/screenshots/`](../evidence/screenshots/) – **không có lỗi JavaScript**.

## Môi trường kiểm thử
- **Thật:** PostgreSQL 16 + pgvector, Redis 7, dịch vụ DuyAI (API + worker chạy như production), trình duyệt Chromium.
- **Giả lập:** Chatwoot (máy chủ giả lập đúng các API DuyAI dùng: đăng nhập, profile, kênh, Agent Bot, Dashboard App, liên hệ, hội thoại, gửi tin, đổi trạng thái; ghi lại mọi lời gọi để kiểm chứng) và mô hình AI (hành vi xác định, có chế độ cố tình "bịa" để thử lớp chặn). OCR Tesseract tiếng Việt là thật.

## Đối chiếu 10 tiêu chí

| # | Tiêu chí | Kiểm thử | Cách chứng minh |
|---|---|---|---|
| 1 | Hai tài khoản độc lập không truy cập được dữ liệu của nhau | `test_01_…` | API trả 403 cho 6 nhóm đường dẫn; tìm kiếm của TK2 không thấy sản phẩm TK1; **CSDL chặn đọc/ghi chéo bằng Row-Level Security**; webhook mang token TK1 nhưng dữ liệu TK2 bị từ chối (403); token lạ → 404 |
| 2 | Hai liên hệ cùng tài khoản nhận câu trả lời theo cấu hình khác nhau | `test_02_…`, `test_02b_…` | Bạn bè (Tự động) → gửi thẳng; VIP (Chờ duyệt riêng) → chỉ bản nháp + ghi chú; Người thân → không gọi mô hình, không tin nhắn; chỉ dẫn/xưng hô/quan hệ riêng nằm trong prompt |
| 3 | AI đọc đúng hình ảnh bảng giá | `test_03_…` + ảnh 05 | Ảnh PNG bảng giá tiếng Việt → đọc ra đúng 450.000đ / 520.000đ / 150.000đ, liên kết về tệp gốc + vị trí dòng, tải lại được tệp gốc |
| 4 | AI dùng đúng bảng giá mới khi cập nhật | `test_04_…`, `test_04b_…`, `test_kb_manage_…` | Trả lời 520.000đ → tải bảng giá mới → trả lời 549.000đ, giá cũ chuyển "Đã thay thế" và **bị che trong đoạn tài liệu gốc**; giá mâu thuẫn → không báo giá + chuyển nhân viên → xác nhận 1 giá → AI dùng ngay; xóa bảng giá mới → giá cũ tự hiệu lực lại |
| 5 | AI không bịa thông tin khi thiếu dữ liệu | `test_05_…`, `test_05b_…`, `test_missing_price_…`, `test_guard_…` | Mô hình cố tình bịa "999.000đ, giảm 20%, bảo hành 24 tháng" → **bị chặn**, khách chỉ nhận "em kiểm tra lại", nhân viên nhận ghi chú lý do; khách tự nói "giá 100k" không thành giá chính thức; giá không khớp tài liệu gốc → không báo |
| 6 | Tin nhắn đến nhiều lần không gây gửi trùng | `test_06_…`, `test_06b_…` | Cùng sự kiện gửi 6 lần + chạy lại việc → đúng **1** câu trả lời; tin của chính bot không kích hoạt xử lý; 3 tin liên tiếp → 1 câu trả lời theo tin cuối |
| 7 | Người thật có thể tiếp quản AI | `test_07_…`, `test_07b_…`, `test_takeover_auto_resume`, `test_resolved_…` + ảnh 13 | Nhân viên trả lời → AI im lặng; bấm "Bật lại AI" → AI trả lời tiếp; khách đòi gặp nhân viên → chuyển ngay; tự bật lại sau N phút (tùy chọn); hội thoại kết thúc → đặt lại |
| 8 | Tắt AI thì không phát sinh tin nhắn tự động | `test_08_…`, `test_08b_…` | Tắt mặc định / tắt riêng hội thoại / tạm dừng toàn bộ → **0** tin nhắn; hội thoại được mở cho nhân viên (không kẹt ở "Chờ bot") |
| 9 | Chế độ thử nghiệm không gửi tin nhắn thật | `test_09_…` + ảnh 10–11 | Kể cả ở chế độ Tự động: **0** lời gọi gửi tin/đổi trạng thái tới Chatwoot, không ghi vào nhật ký thật; hiển thị câu trả lời, nguồn đã dùng, so sánh trước/sau |
| 10 | Khách hàng mới tự hoàn thành thiết lập | `test_10_…` + ảnh 01–03, 08, 12 | Đăng nhập → Kết nối (tự tạo Agent Bot + tab Trợ lý AI) → tạo kênh Website (nhận mã nhúng) → chọn kênh → tải bảng giá → chọn mẫu → thử → kích hoạt → tin thật đầu tiên ra bản nháp → nhân viên sửa & gửi → ghi nhận "đã sửa" |

## Kiểm thử bổ sung
CSRF & đăng nhập sai, phân quyền Quản trị viên/Nhân viên, đăng nhập một lần bằng phiên Chatwoot, trần chi phí theo giờ tự dừng chế độ Tự động, hết hạn mức tin nhắn, vòng đời bộ nhớ (AI ghi nhận → xác nhận → thêm → tắt → xóa), phát hiện bot đối diện nhại lại, đọc Word/Excel/CSV/PDF scan, từ chối tệp giả mạo, giờ hoạt động qua nửa đêm, cấu hình riêng không nới được quy tắc an toàn, xóa toàn bộ dữ liệu AI.

## Ảnh chụp giao diện (`evidence/screenshots/`)
01 đăng nhập · 02–03 thiết lập · 04–07 kho kiến thức (tài liệu, sản phẩm, cần xem lại/mâu thuẫn, thử tìm kiếm) · 08 cài đặt AI · 09 cài đặt riêng liên hệ + bộ nhớ · 10–11 kiểm thử & so sánh · 12 kích hoạt · 13 tab Trợ lý AI trong Chatwoot (bản nháp, chế độ, cài đặt VIP) · 14 nhật ký 13 bước · 15 gói sử dụng · 16–17 trên điện thoại.

## Việc cần làm khi chạy trên máy bạn
Những phần dưới đây **chưa thể kiểm chứng trong môi trường dựng** (không tải được image Docker, không có Windows, không có khóa mô hình):
1. Chạy `1-KIEM-TRA.cmd`, đọc báo cáo (Agent Bot khác, mã nguồn đã sửa, SMTP, đăng ký).
2. Chạy `2-CAI-DAT.cmd` – lần đầu dựng image cần Internet (python:3.12-slim, gói Python, Tesseract).
3. `docker compose -p duyai exec duyai-api python -m duyai.cli check` phải ra ✓ cho CSDL, Redis, Chatwoot, mô hình AI.
4. Trên Chatwoot thật: Thiết lập → Kết nối → gắn kênh Website → mở widget, nhắn thử → xem tab Trợ lý AI. Nếu tin không tới DuyAI: kiểm tra `SAFE_FETCH_ALLOW_PRIVATE_NETWORK` (xem tài liệu cài đặt).
5. Tải 5–10 ảnh bảng giá thật → kiểm tra tab "Cần xem lại" – độ chính xác phụ thuộc mô hình đọc ảnh bạn chọn.
6. Lặp lại 10 tiêu chí trên bằng tay với 2 tài khoản Chatwoot thật (mất khoảng 30 phút).
