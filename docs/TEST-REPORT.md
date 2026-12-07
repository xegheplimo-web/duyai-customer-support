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

## Chưa chạy / chưa xác nhận

- **GitHub Actions**: workflow đã cấu hình nhưng chưa có kết quả run trên GitHub tại thời điểm ghi baseline; phải cập nhật link run thật sau khi push.
- **E2E Playwright**: kịch bản `app/tests/e2e/ui_walkthrough.py` đã chạy thủ công trước đó; **NOT RUN trong CI**.
- **AI quality với model thật trên CI**: local đã chạy thật qua OpenRouter-compatible provider; CI cần secret và ngân sách, nếu thiếu phải ghi **NOT RUN**, không được báo PASS.
- **Chatwoot thật + domain production**: chưa có DNS/HTTPS/SMTP; xem `docs/KNOWN-ISSUES.md`.

## Lệnh tái lập trên máy dev

```bash
cd F:/duyai-ai/app
export PATH="/c/Program Files/Tesseract-OCR:$PATH"
../.venv-test/Scripts/python -m pytest -q --junitxml=../evidence/P0-03b-junit.xml

cd F:/duyai-ai
uvx ruff check app/duyai app/tests --select F
```

Quality gate AI cần API playground đang chạy và CSRF hợp lệ; harness nằm tại `scripts/quality/run_ai_quality.py`, không lưu cookie/token vào repo.
