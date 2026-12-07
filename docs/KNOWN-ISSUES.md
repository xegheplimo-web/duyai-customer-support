# Known issues

Cập nhật: 2026-12-07.

| ID | Vấn đề | Mức độ | Trạng thái / hành động |
|---|---|---|---|
| P0-01 | Production domain/HTTPS đã mở cho `chat.duyai.app` và `ai.duyai.app`; còn thiếu SMTP production và Cloudflare Access | Partial | Xem `docs/DEPLOYMENT.md`; không thay đổi apex `duyai.app` |
| CI-E2E | Playwright E2E đã chạy tự động trong GitHub Actions bằng mock Chatwoot | Đã xử lý | `e2e-mock` PASS `47772200001`; vẫn cần một làn Chatwoot thật khi có môi trường |
| CI-AI | Quality gate AI cần API key/ngân sách trong CI | Cao | Nếu thiếu secret phải ghi NOT RUN; local 53 case: 42/43 trên KB production (thiếu 99×190), 43/43 trên KB test |
| BACKUP-01 | Backup chưa mã hóa offsite; retention tự động chưa có | Trung bình | Backup local ACL; cần mã hóa trước khi đưa ra ngoài máy |
| BACKUP-02 | Task Scheduler dùng principal Interactive; có thể không chạy khi user logoff | Trung bình | Chuyển sang tài khoản dịch vụ hoặc xác nhận lịch vận hành |
| RESTORE-01 | Chưa diễn tập toàn cụm Chatwoot + DuyAI bằng compose cô lập có webhook/traffic thật | Trung bình | Đã restore DB + Rails + DuyAI health; còn full-cluster drill |
| UI-01 | Playground đã kiểm tra desktop + 390×844, không tái hiện defect | Đã đóng | Issue #9 |
| REPO-01 | Repository mới; lịch sử cũ đã được làm sạch secret, baseline tag `baseline-p0-20261207` | Thông tin | Không push bundle lịch sử cũ chứa secret |
