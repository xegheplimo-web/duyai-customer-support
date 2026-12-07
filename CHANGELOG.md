# Changelog

Mọi thay đổi đáng kể được ghi theo [Keep a Changelog](https://keepachangelog.com/vi/1.0.0/).
Dự án dùng version sản phẩm trong `app/duyai/__init__.py` và tag Git cho từng mốc.

## [1.0.0] — 2026-12-07

### Added
- Dịch vụ DuyAI Customer Support chạy cạnh Chatwoot: FastAPI API, worker Redis, multi-tenant theo account Chatwoot.
- RAG trên ảnh bảng giá, PDF, Word, Excel, TXT; tìm kiếm lai và chống dùng giá cũ/mâu thuẫn.
- Pipeline 13 bước, kiểm tra căn cứ chống bịa, chống gửi trùng, chuyển nhân viên, nhật ký chất lượng.
- Playground, tab Trợ lý AI trong Chatwoot, giao diện tiếng Việt responsive.
- Backup/restore toàn bộ dữ liệu Chatwoot + DuyAI, gồm PostgreSQL, Redis, cấu hình, storage và uploads.
- 62 kiểm thử tự động; bộ 50 tình huống chất lượng AI có nhãn; quality gate thật qua playground.
- GitHub repository private, GitHub Issues, CI nhiều tầng và tài liệu vận hành.

### Security
- Siết ACL file secret, `.env` và thư mục backup trên Windows.
- Chặn SSRF/IDOR/CSRF/webhook sai account; retry JSON một lần với excerpt đã redact.
- Quét secret toàn bộ lịch sử Git bằng gitleaks trước khi push; baseline sạch.

### Known limitations
- Chưa có production hostname/DNS/SMTP; P0-01 đang bị chặn bởi quyền Cloudflare và thông tin miền.
- E2E Playwright chưa tự động trong CI; hiện là kịch bản thủ công có bằng chứng.
- Chưa diễn tập toàn cụm Chatwoot + DuyAI bằng compose cô lập có traffic thật.
