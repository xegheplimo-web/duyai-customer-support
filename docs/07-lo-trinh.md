# Lộ trình (mục 17)

## Giai đoạn 1 – Nền tảng MVP: ✅ trong bản này
| Hạng mục | Trạng thái |
|---|---|
| Kiểm tra hệ thống hiện tại | ✅ Script chỉ đọc `1-KIEM-TRA.cmd` (chạy trên máy bạn) |
| Đăng ký & cách ly tài khoản | ✅ Đăng ký của Chatwoot + RLS + kiểm tra quyền backend |
| Kho kiến thức hình ảnh & văn bản | ✅ Ảnh, PDF (kể cả scan), Word, Excel, CSV, TXT, văn bản; trùng/thiếu/mâu thuẫn; phiên bản |
| Cài đặt AI chung | ✅ Mẫu + mô tả bằng lời + lịch sử phiên bản |
| Cài đặt AI riêng từng liên hệ | ✅ Trang riêng + trong tab Chatwoot |
| Tích hợp Website Chat | ✅ Tạo kênh và mã nhúng ngay trong DuyAI |
| Kiểm thử luồng AI hoàn chỉnh | ✅ Khu vực kiểm thử + so sánh trước/sau |
| Chuyển tiếp cho người thật | ✅ Tự động (từ khóa, phàn nàn, thiếu căn cứ, vòng lặp) + thủ công |
| Giới hạn chi phí cơ bản | ✅ Hạn mức gói + trần theo giờ + phát hiện bất thường |

## Giai đoạn 2 – Mở rộng: một phần đã có
| Hạng mục | Trạng thái |
|---|---|
| Kênh có API phù hợp | ✅ Telegram/Facebook/… qua kênh Chatwoot · 🟡 Zalo OA (cầu nối – xem 04-kenh-ket-noi.md) |
| Bộ nhớ thông minh | ✅ Ngắn hạn/dài hạn/đã xác nhận, xem/sửa/xóa/tắt |
| Xử lý tài liệu nâng cao | 🟡 Có PDF scan, bảng Word/Excel; cần thêm: tách bảng phức tạp trong PDF, nhiều ảnh trong một trang |
| Quản lý phiên bản kiến thức | ✅ Thay thế tài liệu, ưu tiên thông tin mới, khôi phục khi xóa · 🟡 giao diện so sánh 2 phiên bản |
| Thống kê chất lượng phản hồi | ✅ Kết quả, đúng/sai, tỉ lệ nhân viên sửa, độ trễ, chi phí · 🟡 biểu đồ theo thời gian |
| Nhập lịch sử trước khi bật AI | ⬜ Lệnh nhập có chủ đích (cần sự đồng ý xử lý dữ liệu) |

## Giai đoạn 3 – Thương mại hóa: nền móng đã có
| Hạng mục | Trạng thái |
|---|---|
| Gói thuê bao | ✅ Bảng `plans`, đổi gói qua API/CLI · ⬜ trang tự nâng cấp |
| Thanh toán | ⬜ Tích hợp cổng thanh toán, hóa đơn |
| Báo cáo chi phí | ✅ Theo tháng/giờ cho từng tài khoản · ⬜ xuất báo cáo |
| Hệ thống quản trị | 🟡 API quản trị hệ thống (danh sách tài khoản, mức dùng, đổi gói) · ⬜ giao diện |
| Giám sát, sao lưu, phục hồi | ✅ `healthz`, nhật ký, script sao lưu/rollback · ⬜ cảnh báo tự động (email/Telegram), sao lưu theo lịch |

## Đề xuất thứ tự tiếp theo
1. Chạy thật trên máy bạn với 1–2 shop thử nghiệm ở chế độ **Chờ duyệt** trong 1–2 tuần, theo dõi tỉ lệ "nhân viên sửa" và "bị chặn".
2. Cầu nối Zalo OA (nhu cầu lớn nhất ở Việt Nam).
3. Chuyển sang chế độ `public` (HTTPS) trước khi mở đăng ký cho khách lạ.
4. Thanh toán + trang quản trị.
