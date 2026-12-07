# Known issues

Cập nhật: 2026-12-07.

| ID | Vấn đề | Mức độ | Trạng thái / hành động |
|---|---|---|---|
| P0-01 | Chưa có production domain/HTTPS/SMTP; Cloudflare token không hợp lệ; subdomain chưa có A record | Blocker | Chờ chủ sở hữu cấp token/DNS/SMTP; xem `evidence/P0-01-production-blocked.md` |
| CI-E2E | Playwright E2E chưa chạy tự động trong GitHub Actions | Cao | Issue riêng; hiện có kịch bản thủ công `app/tests/e2e/ui_walkthrough.py` |
| CI-AI | Quality gate AI cần API key/ngân sách trong CI | Cao | Nếu thiếu secret phải ghi NOT RUN; không báo PASS |
| BACKUP-01 | Backup chưa mã hóa offsite; retention tự động chưa có | Trung bình | Backup local ACL; cần mã hóa trước khi đưa ra ngoài máy |
| BACKUP-02 | Task Scheduler dùng principal Interactive; có thể không chạy khi user logoff | Trung bình | Chuyển sang tài khoản dịch vụ hoặc xác nhận lịch vận hành |
| RESTORE-01 | Chưa diễn tập toàn cụm Chatwoot + DuyAI bằng compose cô lập có webhook/traffic thật | Trung bình | Đã restore DB + Rails + DuyAI health; còn full-cluster drill |
| AI-CI | Model provider thật trong CI chưa được cấu hình secret/ngân sách | Cao | Chờ secret; quality local đã có 50/50 |
| UI-01 | Playground cần kiểm tra lặp trạng thái/lỗi UI trên trình duyệt thật | Trung bình | AI-05; kiểm tra trước khi sửa |
| REPO-01 | Repository mới; lịch sử cũ đã được làm sạch secret, baseline tag `baseline-p0-20261207` | Thông tin | Không push bundle lịch sử cũ chứa secret |
