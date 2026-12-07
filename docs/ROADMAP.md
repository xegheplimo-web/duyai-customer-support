# Roadmap

GitHub Issues là nguồn theo dõi tiến độ chính thức. File này là bản đồ mục tiêu, không thay thế Issue.

## P0 — Điều kiện vận hành nội bộ

| ID | Mục tiêu | Trạng thái | Bằng chứng |
|---|---|---|---|
| P0-01 | Production Deployment: HTTPS, domain, SMTP, vận hành | PARTIAL | `chat.duyai.app` + `ai.duyai.app` đã HTTPS; còn SMTP/Access; xem `docs/DEPLOYMENT.md` |
| P0-02 | Security & Disaster Recovery: secret, backup, restore | PASS nội bộ | `evidence/P0-02-security-dr.md` |
| P0-03 | Automated Quality Gate: test, lint, clean build, E2E, quality | PASS nội bộ; AI Quality CI NOT RUN | 82 test; live 43/43 trên KB test, 42/43 trên KB production (thiếu 99×190), 0 critical; `e2e-mock` PASS `47772200001` |

## AI — Chất lượng AI trong phạm vi P0-03

| ID | Mục tiêu | Trạng thái | Ghi chú |
|---|---|---|---|
| AI-01 | Root Cause Analysis lỗi hội thoại hiện tại | READY_FOR_REVIEW | 5 case CONFIRMED; PR #10; commit `bb2cb27` |
| AI-02 | Pydantic AI Integration POC | DEFER | Chưa có bằng chứng framework là nguyên nhân; chỉ POC sau AI-03 |
| AI-03 | Conversation Memory & Context nhiều lượt | READY_FOR_REVIEW | PR #12; 10 test hồi quy; live 43/43 KB test, 42/43 KB production (thiếu 99×190), 0 critical fail |
| AI-04 | Conversation Quality Benchmark | READY_FOR_REVIEW | PR #11; 53 case; live 43/43; 10 test runner |
| AI-05 | Playground UI Fix | CLOSED — không tái hiện defect | Chromium desktop + 390×844; Issue #9 |

## Nguyên tắc

- Không thay AI Engine nếu POC không chứng minh cải thiện trên cùng bộ case.
- Không mở đăng ký công khai, không deploy production, không tiếp cận khách hàng ngoài phạm vi được duyệt.
- Mỗi Issue phải có tiêu chí nghiệm thu, commit SHA và bằng chứng kiểm thử.
