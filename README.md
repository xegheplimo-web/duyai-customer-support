# DuyAI Customer Support – trợ lý giao tiếp AI trên nền Chatwoot

DuyAI là **một dịch vụ độc lập chạy cạnh Chatwoot** (không sửa mã nguồn Chatwoot). Người dùng đăng nhập bằng chính tài khoản Chatwoot, tự kết nối kênh, tải kiến thức, chỉnh cách AI giao tiếp, thử và bật AI – không cần biết API, webhook, prompt hay RAG.

| Bạn cần | Mở |
|---|---|
| Cài đặt nhanh trên Windows | [docs/05-cai-dat-van-hanh.md](docs/05-cai-dat-van-hanh.md) |
| Hướng dẫn cho chủ shop / nhân viên | [docs/08-huong-dan-nguoi-dung.md](docs/08-huong-dan-nguoi-dung.md) |
| Kiến trúc, luồng xử lý 13 bước, bảo mật | [docs/02-kien-truc.md](docs/02-kien-truc.md) |
| Phản biện yêu cầu & phương án đơn giản hơn | [docs/03-phan-bien-va-de-xuat.md](docs/03-phan-bien-va-de-xuat.md) |
| Kênh nào làm được / không làm được | [docs/04-kenh-ket-noi.md](docs/04-kenh-ket-noi.md) |
| Nghiệm thu mục 18 + bằng chứng | [docs/06-nghiem-thu.md](docs/06-nghiem-thu.md) · [evidence/](evidence/) |
| Kiểm tra hệ thống hiện có trước khi cài | [docs/01-kiem-tra-hien-trang.md](docs/01-kiem-tra-hien-trang.md) |
| Lộ trình giai đoạn 2–3 | [docs/07-lo-trinh.md](docs/07-lo-trinh.md) |

## Cài đặt trong 3 bước (Windows, Chatwoot ở `E:\chatwoot`)

1. Giải nén thư mục này (ví dụ `E:\duyai-ai`). Mở Docker Desktop.
2. Bấm đúp **`1-KIEM-TRA.cmd`** → xem/gửi file báo cáo `bao-cao-kiem-tra-*.txt` (chỉ đọc, không thay đổi gì).
3. Bấm đúp **`2-CAI-DAT.cmd`** → script tự sao lưu, tạo CSDL riêng, hỏi khóa mô hình AI, dựng và chạy DuyAI, rồi kiểm tra kết nối.

Khi chạy không tương tác bằng `-KhongHoi`, phải chuẩn bị trước `deploy\.env`: `LLM_API_KEY` cho provider thật (`fake` chỉ là demo, không đạt nghiệm thu cuối) và `DUYAI_SUPER_ADMIN_EMAILS`; Chatwoot cũng phải có đường đăng nhập admin/user (`FRONTEND_URL` hoặc tham số `-ChatwootPublicUrl`) và ít nhất một email quản trị trong danh sách phải là administrator Chatwoot đã tạo thủ công. Thiếu dữ liệu này script dừng trước khi thay đổi hệ thống.

Mở `http://127.0.0.1:3100` (cùng tên máy với Chatwoot), đăng nhập bằng tài khoản Chatwoot → làm theo trang **Thiết lập**.
Gỡ bỏ / quay lại như cũ: **`3-GO-CAI-DAT.cmd`**. Cập nhật: **`4-CAP-NHAT.cmd`**.

> ⚠️ Chatwoot từ 4.14 chặn webhook/Agent Bot tới mạng nội bộ. `SAFE_FETCH_ALLOW_PRIVATE_NETWORK` mặc định **tắt** và `-KhongHoi` không bao giờ tự bật; chế độ local chỉ bật khi chủ sở hữu truyền rõ `-ChoPhepSafeFetch`, còn đường khuyến nghị là webhook HTTPS công khai được kiểm soát. `ENABLE_ACCOUNT_SIGNUP` luôn giữ/tắt trong giai đoạn này — tạo admin/user thủ công trong Chatwoot.

## Cấu trúc

```
1-KIEM-TRA.cmd  2-CAI-DAT.cmd  3-GO-CAI-DAT.cmd  4-CAP-NHAT.cmd  SAO-LUU.cmd
app/                 Mã nguồn dịch vụ (Python/FastAPI) + Dockerfile + kiểm thử
  duyai/ai/          Luồng xử lý tin nhắn, kiểm tra căn cứ (chống bịa), bộ nhớ, chế độ, tiếp quản
  duyai/knowledge/   Đọc ảnh/PDF/Word/Excel/TXT, trích xuất sản phẩm, trùng lặp/mâu thuẫn, tìm kiếm lai
  duyai/providers/   Lớp Model Provider (OpenAI-compatible, Anthropic, chế độ demo)
  duyai/chatwoot/    Gọi API Chatwoot, chuẩn hóa webhook
  duyai/billing/     Gói, hạn mức, chặn chi phí bất thường
  duyai/web/         Giao diện tiếng Việt + API + tab "Trợ lý AI" trong Chatwoot
  duyai/migrations/  Lược đồ CSDL + Row-Level Security
  tests/             40 kiểm thử (nghiệm thu mục 18, API, đơn vị) + kiểm thử trình duyệt
deploy/              docker-compose.duyai.yml, .env.example
scripts/windows/     Kiểm tra, sao lưu, cài đặt, rollback, cập nhật (PowerShell)
docs/                Tài liệu tiếng Việt
evidence/            Kết quả kiểm thử, ảnh chụp giao diện
```

## Đã kiểm chứng / chưa kiểm chứng

- ✅ 40/40 kiểm thử tự động đạt trên **PostgreSQL 16 + pgvector và Redis thật**, Chatwoot **giả lập** đúng các API được dùng, mô hình AI **giả lập** (để kiểm chứng lớp chặn bịa, gửi trùng, cách ly… một cách xác định).
- ✅ Chạy thật dịch vụ + worker, đi hết quy trình bằng trình duyệt Chromium, 17 ảnh chụp, **không có lỗi JavaScript**.
- ⚠️ Chưa chạy với Chatwoot v4.20.3 thật của bạn (môi trường dựng không tải được image Docker), chưa chạy script PowerShell trên Windows, chưa dựng image Docker, chưa gọi mô hình AI thật. Danh sách việc cần làm khi chạy lần đầu nằm trong [docs/06-nghiem-thu.md](docs/06-nghiem-thu.md#việc-cần-làm-khi-chạy-trên-máy-bạn).
