# Phản biện yêu cầu và phương án đơn giản hơn (mục 19)

Tài liệu yêu cầu rất đầy đủ. Dưới đây là những điểm cần điều chỉnh để sản phẩm **làm được thật, an toàn và bảo trì được**, cùng cách DuyAI đã xử lý.

## 1. "Giao tiếp với bạn bè, người quen" – giới hạn bởi nền tảng
Các nền tảng chỉ cho tự động hóa qua **tài khoản doanh nghiệp/bot**: Facebook Page (không phải Facebook cá nhân), Telegram Bot (không phải tài khoản Telegram cá nhân), Zalo OA (không phải Zalo cá nhân), WhatsApp Business. Không có API hợp lệ để AI đọc/trả lời tin nhắn **tài khoản cá nhân**; các cách "giả lập" vi phạm điều khoản, dễ bị khóa tài khoản.
→ DuyAI vẫn hỗ trợ phân loại *bạn bè / người thân / đối tác…* để giao tiếp khác nhau, nhưng chỉ trên các kênh doanh nghiệp. Người thân mặc định **không** tự trả lời.

## 2. "Tự đăng ký, tạo không gian làm việc" – dùng luôn của Chatwoot
Chatwoot đã có đăng ký tài khoản, xác thực email, đa tài khoản, phân quyền. Xây lại sẽ trùng lặp và lệch dữ liệu.
→ DuyAI dùng tài khoản Chatwoot làm "không gian làm việc", đăng nhập bằng chính tài khoản Chatwoot. Cần bật `ENABLE_ACCOUNT_SIGNUP` và cấu hình SMTP cho Chatwoot (script cài đặt hỏi).

## 3. Không thêm menu vào giao diện Chatwoot
Chatwoot CE không có cơ chế thêm mục menu mà không sửa mã nguồn. Dashboard App chỉ hiện trong cửa sổ hội thoại.
→ Màn hình quản lý (Kho kiến thức, Cài đặt…) là trang riêng của DuyAI (cùng tên máy, đăng nhập tự động khi được), còn thao tác hằng ngày (chế độ, duyệt nháp, cài đặt liên hệ, bộ nhớ) nằm ngay trong tab **Trợ lý AI** của Chatwoot. Có liên kết qua lại hai phía.

## 4. "Chờ duyệt" trong Chatwoot
Chatwoot không có khái niệm "bản nháp của bot". → Bản nháp lưu ở DuyAI, hiển thị + gửi trong tab Trợ lý AI; đồng thời có ghi chú nội bộ chứa nội dung nháp để nhân viên sao chép nếu muốn. Nhân viên sửa trước khi gửi ⇒ được ghi lại làm dữ liệu đánh giá chất lượng.

## 5. Agent Bot làm hội thoại ở trạng thái "Chờ" (pending)
Khi gắn bot, hội thoại mới vào trạng thái pending (ẩn khỏi danh sách "Mở"). Nếu AI tắt/hỏng mà không xử lý thì khách bị bỏ quên.
→ Mọi trường hợp AI không trả lời (tắt, ngoài giờ, hết hạn mức, lỗi) đều chuyển hội thoại sang "Mở". Script gỡ cài đặt cũng tự mở các hội thoại đang chờ bot.

## 6. Bảo mật webhook của Chatwoot ≥ 4.14
Chatwoot chặn webhook/Agent Bot tới địa chỉ nội bộ. Bật `SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true` thì khách lạ tự đăng ký cũng có thể trỏ webhook vào dịch vụ nội bộ (rủi ro SSRF).
→ Chạy trên máy/nhóm nhỏ: dùng chế độ `local`. **Thương mại hóa: dùng chế độ `public`** (DuyAI có URL HTTPS công khai) và giữ nguyên bảo vệ của Chatwoot.

## 7. "AI tự hiểu mọi ảnh" – cần mô hình đọc ảnh
Bảng giá dạng ảnh cần mô hình vision (OpenAI, Gemini, Claude… đều có). OCR (Tesseract) là dự phòng, đọc kém hơn với ảnh chụp nghiêng/mờ hoặc chữ có dấu nhỏ.
→ Mọi giá trích từ ảnh đều được kiểm tra chéo với văn bản đọc được; sai lệch → "Cần xem lại". Người dùng sửa → "đã xác nhận".

## 8. Hợp nhất liên hệ giữa nhiều kênh
Đồng ý với yêu cầu: **không tự hợp nhất**. DuyAI không hợp nhất; dùng tính năng gộp liên hệ thủ công có sẵn của Chatwoot khi nhân viên chắc chắn.

## 9. Bộ nhớ dài hạn & dữ liệu cá nhân
Ghi nhớ chỉ những gì khách nói, loại trừ dữ liệu nhạy cảm (số thẻ, giấy tờ, sức khỏe, tôn giáo, chính trị); người dùng xem/sửa/xác nhận/xóa từng mục hoặc tắt theo liên hệ. **Không dùng để huấn luyện mô hình.** Lưu ý: dữ liệu gửi tới nhà cung cấp mô hình chịu điều khoản của họ – chọn nhà cung cấp/gói không dùng dữ liệu API để huấn luyện, nêu rõ trong chính sách quyền riêng tư của bạn (Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân cần được tư vấn pháp lý riêng).

## 10. Thanh toán trực tuyến
Giai đoạn 1 chỉ cần hạn mức & chặn chi phí. Cổng thanh toán (VNPay/MoMo/Stripe…) gắn với pháp nhân, hóa đơn – để giai đoạn 3. Hiện quản trị hệ thống đổi gói bằng API/CLI (`python -m duyai.cli set-plan <account> basic`).

## 11. Những gì cố ý KHÔNG làm (tránh mở rộng phạm vi)
- Không xây lại dashboard, danh bạ, phân quyền, kết nối kênh.
- Không viết cầu nối Zalo OA trong bản này (xem [04-kenh-ket-noi.md](04-kenh-ket-noi.md)) – cần OA thật để kiểm thử.
- Không tự đổi thông tin kinh doanh từ lời khách; mọi đề xuất cập nhật kiến thức từ đánh giá đều phải được quản trị viên duyệt.
