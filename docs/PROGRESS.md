# Progress

Cập nhật: 2026-12-07 (Asia/Ho_Chi_Minh)<br>
Baseline GitHub: tag `baseline-p0-20261207`, commit `290e142` (sau khi làm sạch lịch sử).

| Hạng mục | Trạng thái | Bằng chứng / commit |
|---|---|---|
| Repository private | DONE | https://github.com/xegheplimo-web/duyai-customer-support |
| Baseline an toàn | DONE | `baseline-p0-20261207`; gitleaks 0 finding |
| P0-02 backup/restore | PASS nội bộ | `evidence/P0-02-security-dr.md`; backup `20261207-104548` |
| P0-03 test/lint/clean build | PASS nội bộ | 62 passed; `evidence/P0-03b-junit.xml` |
| P0-03 quality 50 case | PASS nội bộ | 50/50, critical 0; `evidence/ai-quality-report.json` |
| P0-01 production | BLOCKED | Thiếu Cloudflare token/DNS/SMTP; xem `evidence/P0-01-production-blocked.md` |
| GitHub Issues | IN PROGRESS | Tạo sau khi repository ổn định |
| GitHub Actions | IN PROGRESS | Workflow CI đang được chuẩn hóa |
| E2E Playwright CI | NOT RUN | Kịch bản thủ công đã có; chưa chạy trong CI |
| AI-01..AI-05 | TODO/IN PROGRESS | Xem `docs/ROADMAP.md` |

## Quy ước cập nhật

- Mỗi lần merge/hoàn thành task: ghi commit SHA, thời điểm, số test PASS/FAIL/SKIP, link Actions run.
- Không ghi “PASS” nếu chỉ có code hoặc CI mock; phải có output thật hoặc ghi rõ NOT RUN.
- Không đưa token, cookie, mật khẩu, dump hay dữ liệu khách hàng vào file này.
