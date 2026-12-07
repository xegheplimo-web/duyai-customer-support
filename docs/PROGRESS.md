# Progress

Cập nhật: 2026-12-07 (Asia/Ho_Chi_Minh)<br>
Baseline GitHub: tag `baseline-p0-20261207`, commit `290e142` (sau khi làm sạch lịch sử).

| Hạng mục | Trạng thái | Bằng chứng / commit |
|---|---|---|
| Repository private | DONE | https://github.com/xegheplimo-web/duyai-customer-support |
| Baseline an toàn | DONE | `baseline-p0-20261207`; gitleaks 0 finding |
| P0-02 backup/restore | PASS nội bộ | `evidence/P0-02-security-dr.md`; backup `20261207-104548` |
| P0-03 test/lint/clean build | PASS nội bộ | **82 passed**; `evidence/P0-03b-junit.xml` (lần chạy cũ) |
| P0-03 quality 53 case | PASS nội bộ (P1+P2) | 43/43 normal, 0 critical fail; `evidence/p2-live-final3.json` |
| P0-01 production | PARTIAL | `chat.duyai.app` + `ai.duyai.app` đã HTTPS qua Cloudflare Tunnel; còn SMTP production và Cloudflare Access; xem `docs/DEPLOYMENT.md` |
| GitHub Issues | DONE | #2–#9: P0-01..03, AI-01..05; https://github.com/xegheplimo-web/duyai-customer-support/issues |
| GitHub Actions | PASS (E2E mock; AI Quality skipped) | run `47772200001`: `e2e-mock` PASS 2m33s; quality/integration/security/build PASS |
| Branch protection | ON | PR bắt buộc; 5 required checks (quality/integration/security/build/e2e-mock); strict; no force push/delete; conversation resolution; review count 0 vì repo solo, owner duyệt thủ công |
| E2E Playwright CI | PASS (mock Chatwoot) | `.github/workflows/e2e.yml`, run `47772200001`; Chromium desktop + 390×844, 17 ảnh artifact; không dùng secret thật |
| AI-01 Root Cause Analysis | READY_FOR_REVIEW | Issue #5; commit `bb2cb27`; PR #10; 5 case CONFIRMED; chưa merge |
| AI-04 Conversation Benchmark | READY_FOR_REVIEW | PR #11; runner chỉ chấm action `reply`, 53 case, test 10/10; live 43/43 |
| AI-03 Memory & Context | READY_FOR_REVIEW | PR #12; 10 test hồi quy; live 53 case, 42/43 normal trên KB production (0 critical), 43/43 trên KB test |
| AI-02 Pydantic AI | DEFER | Chưa có bằng chứng framework là nguyên nhân; chỉ POC sau AI-03 |
| AI-05 Playground UI | PASS nội bộ (không tái hiện lỗi) | Chromium desktop + 390px: không tràn ngang, control hiển thị; xem Issue #9 |
| AI Quality CI | NOT RUN | Job `ai-quality` là manual gate; chưa có secret/phiên DuyAI trong CI |


## Quy ước cập nhật

- Mỗi lần merge/hoàn thành task: ghi commit SHA, thời điểm, số test PASS/FAIL/SKIP, link Actions run.
- Không ghi “PASS” nếu chỉ có code hoặc CI mock; phải có output thật hoặc ghi rõ NOT RUN.
- Không đưa token, cookie, mật khẩu, dump hay dữ liệu khách hàng vào file này.
