# Real-provider answer quality — bench300 149 câu (08/12/2026)

## Thiết lập

- Provider: OpenRouter, `google/gemini-2.5-flash-lite`.
- Harness: `app/tests/test_external_answer_quality.py` (test gated, không chạy mặc định).
- Mỗi câu: `/kb/search` thật trong app → top chunk → PII redaction → provider → chấm
  theo `expect_any`/`reference_answer` (containment, đã chuẩn hoá dấu tiếng Việt).
- Không gửi reference answer, gold page hay raw PII cho provider.
- Không dùng Chatwoot production; hai tenant test 921/922, KB từ
  `testdata/generated/` (gitignored).

## Kết quả

| Chỉ số | Giá trị |
|---|---:|
| Câu đánh giá | 149/149 |
| Provider error | 0 |
| Answer đạt | 11 |
| Answer pass rate | **7,38 %** |
| Retrieval doc hit | 123/149 = **82,55 %** |
| Retrieval page hit | 18/149 = **12,08 %** |
| Dev pass | 7/85 = 8,24 % |
| Acceptance pass | 4/64 = 6,25 % |

Report đầy đủ (answer đã redact): `F:/duyai-ai-testdata/external/answer-quality-149.json`.

## Diễn giải

Đây là **kết quả âm tính có kiểm chứng**, không phải lỗi harness:

- Doc hit cao nhưng page hit rất thấp: top 10 chunk thường đúng tài liệu nhưng không chứa
  đoạn evidence cần trả lời. Provider sau đó trả lời "không tìm thấy" hoặc trả lời sai.
- Pass rate 7,38 % thấp hơn rất xa ngưỡng acceptance; không được hạ ngưỡng hay bỏ case
  khó để làm xanh.
- Chấm điểm dùng containment bảo thủ, chưa phải semantic judge; vì vậy con số này là
  **upper-bound-ish cho một số câu**, nhưng không đủ để tuyên bố chất lượng.
- Kết luận: vấn đề chính hiện tại là **retrieval/context đưa vào model**, không phải
  model generation. Cần sửa chunking/ranking/context selection và đo lại trước khi
  dùng bất kỳ quality gate nào.

## Lệnh chạy

```bash
export OPENROUTER_API_KEY=...
export DUYAI_REAL_PROVIDER=1
export DUYAI_REAL_PROVIDER_MODEL='google/gemini-2.5-flash-lite'
export DUYAI_REAL_PROVIDER_OUT='F:/duyai-ai-testdata/external/answer-quality-149.json'
export DUYAI_EXTERNAL_DATA_DIR='F:/duyai-ai-testdata/external'

.venv-test/Scripts/python -m pytest \
  app/tests/test_external_answer_quality.py::test_openrouter_answer_quality_on_bench300 \
  -q -o addopts='' -s
```

Không chạy lệnh này trên production; test dùng tenant test và KB tạm.
