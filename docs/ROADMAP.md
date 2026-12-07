# Roadmap

GitHub Issues là nguồn theo dõi tiến độ chính thức. File này là bản đồ mục tiêu, không thay thế Issue.

## P0 — Điều kiện vận hành nội bộ

| ID | Mục tiêu | Trạng thái | Bằng chứng |
|---|---|---|---|
| P0-01 | Production Deployment: HTTPS, domain, SMTP, vận hành | BLOCKED | `evidence/P0-01-production-blocked.md` |
| P0-02 | Security & Disaster Recovery: secret, backup, restore | PASS nội bộ | `evidence/P0-02-security-dr.md` |
| P0-03 | Automated Quality Gate: test, lint, clean build, 50 case | PASS nội bộ; E2E CI partial | `evidence/P0-03-quality-gate.md` |

## AI — Chất lượng AI trong phạm vi P0-03

| ID | Mục tiêu | Trạng thái | Ghi chú |
|---|---|---|---|
| AI-01 | Root Cause Analysis lỗi hội thoại hiện tại | TODO | Phân tích trước khi thay engine |
| AI-02 | Pydantic AI Integration POC | TODO | Chỉ thay nếu A/B chứng minh cải thiện |
| AI-03 | Conversation Memory & Context nhiều lượt | TODO | Không lặp lời chào, giữ ngữ cảnh khách |
| AI-04 | Conversation Quality Benchmark | DONE nội bộ | 50/50 case; xem `evidence/ai-quality-report.json` |
| AI-05 | Playground UI Fix | TODO | Kiểm tra lỗi UI/lặp trạng thái bằng browser thật |

## Nguyên tắc

- Không thay AI Engine nếu POC không chứng minh cải thiện trên cùng bộ case.
- Không mở đăng ký công khai, không deploy production, không tiếp cận khách hàng ngoài phạm vi được duyệt.
- Mỗi Issue phải có tiêu chí nghiệm thu, commit SHA và bằng chứng kiểm thử.
