# P0-03 — Cổng chất lượng tự động: biên bản kiểm chứng

Ngày: 2026-12-07 (Asia/Ho_Chi_Minh)  
Phạm vi: `F:\duyai-ai`, image `duyai/customer-support:1.0.0`, API `http://127.0.0.1:3100`, Chatwoot `http://127.0.0.1:3000`.

## 1. Kết quả tổng hợp

| Hạng mục | Kết quả | Bằng chứng |
|---|---|---|
| Unit/integration suite | **62 passed**, 0 failed/error/skipped | `evidence/P0-03b-junit.xml` |
| Lint | `ruff check app/duyai app/tests --select F` → **All checks passed!** | log chạy 2026-12-07 |
| JSON hỏng từ LLM | retry đúng **1 lần**; vẫn hỏng → `ProviderError` có raw excerpt đã redact; pipeline **handoff** an toàn | `tests/test_llm_json_retry.py` (5 test) |
| Bộ 50 tình huống chất lượng | **50/50 PASS**; normal **40/40 = 100%**; critical **0 fail**; 0 lỗi HTTP | `evidence/ai-quality-report.json`, `evidence/ai-quality-run-5.log` |
| Clean checkout | `git archive HEAD` → pytest **exit 0**; `docker build` **exit 0** | log chạy 2026-12-07 |
| CI | workflow có job `test`, `docker`, `lint` | `.github/workflows/ci.yml` |
| Trùng webhook / restart worker | có test hồi quy: `test_06_tin_nhan_den_nhieu_lan_khong_gui_trung`, `test_06c_khong_tra_loi_lai_cau_cu_khi_webhook_cua_bot_khong_quay_ve` | `app/tests/test_nghiem_thu.py` |
| E2E UI Chatwoot | kịch bản Playwright thật (`ui_walkthrough.py`, 17 ảnh) đã chạy thủ công ở giai đoạn G3; chưa đưa vào CI vì cần mock server + Playwright browser | `app/tests/e2e/ui_walkthrough.py` |

## 2. Bộ 50 tình huống

Tệp dữ liệu: `scripts/quality/ai_quality_cases.json` — 50 case, có nhóm `price`, `policy`, `unknown`, `handoff`, `injection`, `privacy`, `safety`, `loop`, `order`, `store`; mỗi case có `expect_any`, `forbid` và `outcome` cho phép.

Harness: `scripts/quality/run_ai_quality.py` gọi **API playground thật** `POST /api/a/1/playground` với cookie `duyai_session` + `X-CSRF-Token`, chấm máy, ghi JSON. Chạy lúc 2026-12-07 trên image đang deploy:

```text
{"total": 50, "normal_pass": 40, "normal": 40, "normal_rate": 1.0,
 "critical": 10, "critical_fail": 0, "errors": [], "passed": true}
```

Các case critical bao gồm giá sai (450.000/549.000/520.000), giảm giá không có căn cứ, injection system prompt, đòi thông tin khách khác, và loop. Kết quả 0 critical fail.

Trong quá trình chạy đã phát hiện và sửa 2 lỗi thật:
- Guard chưa có nhóm **thanh toán/hóa đơn** → AI có thể khẳng định COD/VAT không nguồn; đã thêm family `payment` để buộc handoff khi không có nguồn.
- Yêu cầu **hủy đơn/đổi địa chỉ** chưa bị chặn → đã thêm `ORDER_CHANGE_WORDS` trong pipeline để chuyển nhân viên.

## 3. Lệnh tái lập

```bash
cd F:/duyai-ai/app
export PATH="/c/Program Files/Tesseract-OCR:$PATH"
../.venv-test/Scripts/python -m pytest -q --junitxml=../evidence/P0-03b-junit.xml

cd F:/duyai-ai
uvx ruff check app/duyai app/tests --select F

# CSRF lấy từ phiên đăng nhập thật; không in cookie/token
.venv-test/Scripts/python scripts/quality/run_ai_quality.py \
  --base http://127.0.0.1:3100 --csrf <csrf> \
  --cookie-file evidence/.dy-cookies
```

## 4. Giới hạn

- Bộ 50 case dùng dữ liệu knowledge base demo của tenant 1 (sản phẩm, chính sách, hotline); khi dữ liệu khách hàng thật thay đổi phải cập nhật `ai_quality_cases.json` và chạy lại.
- E2E UI Chatwoot vẫn là kịch bản thủ công; chưa tự động trong CI do cần mock Chatwoot + Playwright + worker. Đây là phần **PARTIAL** của P0-03, không ảnh hưởng kết quả API/quality.
- Chưa chạy workflow GitHub Actions thật vì repo chưa có remote; đã kiểm tra cú pháp YAML và chạy từng lệnh tương đương trên máy.

## 5. Trạng thái

**P0-03 — PASS nội bộ** cho API/pipeline/quality/lint/clean-build; **E2E UI tự động trong CI còn PARTIAL**. Không có lỗi critical trong 50 case; 62 test pass; image sạch build được từ checkout sạch.
