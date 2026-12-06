# Kênh kết nối – làm được gì, không làm được gì (mục 10)

DuyAI làm việc với **mọi kênh mà Chatwoot nhận tin**: AI gắn vào kênh nào thì trả lời kênh đó. Kết nối kênh vẫn làm trong Chatwoot (Cài đặt → Kênh), DuyAI chỉ cần bạn tick chọn ở trang Thiết lập.

| Kênh | Trạng thái | Ghi chú / giới hạn của nền tảng |
|---|---|---|
| **Website Chat** | ✅ Sẵn sàng (giai đoạn 1) | Tạo ngay trong trang Thiết lập của DuyAI, nhận đoạn mã gắn vào website. |
| **Telegram** | ✅ Dùng được qua kênh Telegram của Chatwoot | Cần bot tạo bằng BotFather. Chỉ nhận tin từ người đã nhắn cho bot; không truy cập tài khoản Telegram cá nhân. |
| **Facebook Messenger** | ✅ Dùng được qua kênh Facebook của Chatwoot | Cần Facebook Page + ứng dụng Meta đã cấu hình trong Chatwoot (`FB_APP_ID`…). Meta giới hạn thời gian được trả lời sau tin cuối của khách; không áp dụng cho tài khoản Facebook cá nhân. |
| Instagram, WhatsApp, Email, SMS, Line, API | ✅ Theo kênh tương ứng của Chatwoot | Theo chính sách từng nền tảng (WhatsApp có cửa sổ phản hồi và mẫu tin nhắn). |
| **Zalo OA** | 🟡 Chưa có sẵn trong Chatwoot CE – lộ trình giai đoạn 2 | Cách làm: kênh **API** của Chatwoot + dịch vụ cầu nối nhận webhook Zalo OA Open API và gửi trả lời qua API OA. Cần OA đã xác thực, ứng dụng trên Zalo for Developers, và tuân thủ giới hạn loại tin/thời gian phản hồi của Zalo. |
| Zalo / Facebook / Telegram **cá nhân** | ❌ Không làm | Không có API chính thức; dùng cách không chính thức vi phạm điều khoản và có thể bị khóa tài khoản. |

## Đồng bộ liên hệ & lịch sử
- Liên hệ, hội thoại, lịch sử do **Chatwoot** quản lý (đã chống trùng theo kênh). DuyAI lưu bản sao tin nhắn nhận được *từ khi bật AI* để làm ngữ cảnh, khóa duy nhất theo mã tin nhắn Chatwoot → gửi lại sự kiện không tạo trùng.
- Lịch sử trước khi bật AI: không tự nhập (tránh xử lý dữ liệu chưa được phép). Có thể bổ sung lệnh nhập có chủ đích ở giai đoạn 2.
- Không tự hợp nhất liên hệ giữa các kênh.

## Kế hoạch cầu nối Zalo OA (giai đoạn 2)
1. Tạo kênh "API" trong Chatwoot cho mỗi OA → nhận `inbox_identifier` và webhook tin đi.
2. Dịch vụ `duyai-zalo` (module mới, cùng mã nguồn): nhận webhook Zalo (kiểm tra chữ ký), tạo liên hệ/hội thoại/tin nhắn qua Chatwoot Public API; nhận tin đi từ Chatwoot → gửi qua API OA; tự làm mới access token.
3. Báo rõ trong giao diện các trường hợp không gửi được (hết thời hạn tương tác, loại tin không cho phép).
