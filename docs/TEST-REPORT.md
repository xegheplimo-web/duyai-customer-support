# Test Report

Cập nhật: 2026-12-07 (Asia/Ho_Chi_Minh)<br>
Baseline commit: `290e142` (sau khi làm sạch lịch sử Git).

## Kết quả đã chạy thật trên máy

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| Toàn bộ pytest | **82 passed**, 0 failed/error/skipped | log local ngày 2026-12-07 (`-o addopts=''`) |
| Bộ 53 tình huống AI | **43/43 normal PASS**, 0 critical fail, `passed=true` | `evidence/p2-live-final3.json` |
| Lint Python | `ruff check app/duyai app/tests --select F` → All checks passed | log phiên |
| Clean checkout | `git archive HEAD` → pytest exit 0; docker build exit 0 | log phiên |
| Bảo mật | 12 test P0 security pass; gitleaks lịch sử 0 finding | `evidence/P0-02-security-dr.md` |
| Chatwoot thật | Rails login 200; 3 hội thoại; backup restore 2/6/40 | `evidence/P0-02-security-dr.md` |
| Docker image | `duyai/customer-support:1.0.0` build + healthz `{ok:true...}` | log phiên |
| GitHub Actions run `47772200001` | **e2e-mock PASS 2m33s**; run `47772199994`: quality/integration/security/build PASS | https://github.com/xegheplimo-web/duyai-customer-support/pull/13 |

## Chưa chạy / chưa xác nhận

- **E2E Playwright**: đã tự động trong CI bằng mock Chatwoot (`e2e-mock`); run `47772200001` PASS; desktop + mobile 390×844. Chưa chạy với Chatwoot production/secret thật.
- **AI quality với model thật trên CI**: job `ai-quality` là manual gate; chưa cấu hình secret/phiên DuyAI; trạng thái **NOT RUN**. Local đã chạy thật 53 case: 43/43 trên KB test, 42/43 trên KB production (thiếu 99×190), 0 critical.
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
