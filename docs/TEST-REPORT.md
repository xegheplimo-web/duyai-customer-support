# Test Report

Cập nhật: 2026-12-07 (Asia/Ho_Chi_Minh)<br>
Baseline commit: `290e142` (sau khi làm sạch lịch sử Git).

## Kết quả đã chạy thật trên máy

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| Toàn bộ pytest | **62 passed**, 0 failed/error/skipped | `evidence/P0-03b-junit.xml` |
| Bộ 50 tình huống AI | **50/50 PASS**; normal 40/40; critical 0 fail | `evidence/ai-quality-report.json` |
| Lint Python | `ruff check app/duyai app/tests --select F` → All checks passed | log phiên |
| Clean checkout | `git archive HEAD` → pytest exit 0; docker build exit 0 | log phiên |
| Bảo mật | 12 test P0 security pass; gitleaks lịch sử 0 finding | `evidence/P0-02-security-dr.md` |
| Chatwoot thật | Rails login 200; 3 hội thoại; backup restore 2/6/40 | `evidence/P0-02-security-dr.md` |
| Docker image | `duyai/customer-support:1.0.0` build + healthz `{ok:true...}` | log phiên |
| GitHub Actions run `47749847352` | **quality PASS; integration PASS; security PASS; build PASS; e2e SKIPPED; ai-quality SKIPPED** | https://github.com/xegheplimo-web/duyai-customer-support/actions/runs/47749847352 |
| CI pytest artifact | **62 tests, 0 failures, 0 errors, 0 skipped** | artifact `pytest-evidence/ci-junit.xml` của run trên |

## Chưa chạy / chưa xác nhận

- **E2E Playwright**: job `e2e` hiện là manual gate (`workflow_dispatch` + `E2E_ENABLED`) và chưa có Chatwoot host/secret trong CI; trạng thái **NOT RUN**, không phải PASS. Kịch bản local `app/tests/e2e/ui_walkthrough.py` đã chạy thủ công trước đó.
- **AI quality với model thật trên CI**: job `ai-quality` là manual gate (`AI_QUALITY_ENABLED`); chưa cấu hình secret/phiên DuyAI; trạng thái **NOT RUN**. Local đã chạy thật 50/50 qua OpenRouter-compatible provider; không báo PASS cho CI.
- **Chatwoot thật + domain production**: chưa có DNS/HTTPS/SMTP; xem `docs/KNOWN-ISSUES.md`.
- **AI-01**: đã có báo cáo root cause (`bb2cb27`, PR #10); trạng thái READY_FOR_REVIEW; chưa merge và chưa sửa AI Engine.

## Lệnh tái lập trên máy dev

```bash
cd F:/duyai-ai/app
export PATH="/c/Program Files/Tesseract-OCR:$PATH"
../.venv-test/Scripts/python -m pytest -q --junitxml=../evidence/P0-03b-junit.xml

cd F:/duyai-ai
uvx ruff check app/duyai app/tests --select F
```

Quality gate AI cần API playground đang chạy và CSRF hợp lệ; harness nằm tại `scripts/quality/run_ai_quality.py`, không lưu cookie/token vào repo.
