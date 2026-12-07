# Security

## Nguyên tắc

- Không commit secret, token, cookie, mật khẩu, `.env` thật, dump CSDL hoặc dữ liệu khách hàng.
- Token Platform App của Chatwoot chỉ nằm trong biến môi trường/kho bí mật; không đưa vào mã nguồn hay chat.
- Quyền tối thiểu: API dùng tài khoản DB ứng dụng không phải superuser; RLS bật cho tenant.
- Mọi thay đổi bảo mật phải có test hồi quy hoặc bằng chứng kiểm tra thật.

## Đã thực hiện

| Kiểm soát | Trạng thái |
|---|---|
| ACL file secret, `.env`, backup trên Windows | Chỉ `atton`, `SYSTEM`, `Administrators` |
| Gitleaks toàn bộ lịch sử trước push GitHub | 0 finding sau khi loại bỏ file chứa website token và thay placeholder test |
| SSRF: metadata/foreign ActiveStorage | Chặn trước khi gọi mạng; có test |
| Redirect tải file | Không theo redirect; allowlist host |
| IDOR tài khoản / CSRF / webhook sai account | 403/404 theo test P0 |
| JSON LLM hỏng | Retry 1 lần, excerpt redact, handoff an toàn |
| Backup mã hóa/ACL | ACL; chưa mã hóa offsite — xem Known Issues |

## Quy tắc vận hành

1. Rotate token ngay nếu token từng xuất hiện trong chat/log/file không tin cậy.
2. Không bật `SAFE_FETCH_ALLOW_PRIVATE_NETWORK` nếu chưa có phê duyệt và kiểm tra webhook HTTPS.
3. Không mở `ENABLE_ACCOUNT_SIGNUP` công khai khi chưa có SMTP/kiểm soát.
4. Backup ra ngoài máy phải mã hóa; hiện backup local bảo vệ bằng ACL Windows.
5. GitHub Actions dùng secret của repository; không hardcode key trong workflow.

## Báo cáo sự cố

- Ghi Issue GitHub với nhãn `security`, mô tả phạm vi, thời điểm, bằng chứng và biện pháp tạm thời.
- Không đăng token/cookie/dữ liệu khách hàng trong Issue; chỉ mô tả loại secret và nơi lưu.
