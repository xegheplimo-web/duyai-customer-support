# Blind acceptance — bench300 tài liệu chưa dùng (08/12/2026)

## Thiết lập

- Nguồn: `daudaudinang/vn-enterprise-rag-bench300` (CC BY-SA 4.0), các tài liệu
  **không** thuộc 10 tài liệu dev/acceptance đã dùng.
- Sinh bằng `scripts/quality/build_blind_cases.py`; 30 câu / 32 tài liệu; mỗi tài liệu
  tối đa một câu để tránh trùng; SHA-256 của file case: `f3cf1a706e15`.
- Câu hỏi/đáp án không in ra terminal và không đưa vào repo; `testdata/generated/` đã
  gitignored. Đây là holdout độc lập, không dùng để chỉnh prompt/retrieval.
- Chạy qua tenant test 930; PII trong context được che bằng `redact_pii` trước khi gửi
  provider.

## Kết quả

| Chỉ số | Giá trị |
|---|---:|
| Case | 30 |
| Tài liệu KB | 32 |
| Retrieval doc hit | 15/30 = **50,00 %** |
| Retrieval page hit | 3/30 = **10,00 %** |
| Answer đạt (provider thật) | 2/30 = **6,67 %** |
| Provider | OpenRouter `google/gemini-2.5-flash-lite` |
| Provider error | 0 |

Report ngoài repo (answer đã redact): `F:/duyai-ai-testdata/external/blind-answer-quality-30.json`.

## Kết luận

Kết quả blind xác nhận vấn đề không phải do acceptance cũ bị “nhìn trước”: retrieval
doc hit chỉ 50 %, page hit 10 %, answer pass 6,67 %. Không được dùng kết quả này để
tuyên bố nghiệm thu; cũng không hạ ngưỡng để làm xanh. Việc cần làm là sửa retrieval/
chunking/context selection và đo lại trên cùng blind set (hoặc blind set mới) trước khi
đánh giá lại.

## Lệnh chạy

```bash
.venv-test/Scripts/python scripts/quality/build_blind_cases.py --count 30

export DUYAI_RUN_BLIND=1
export DUYAI_BLIND_PROVIDER=1
export OPENROUTER_API_KEY=...
export DUYAI_BLIND_OUT='F:/duyai-ai-testdata/external/blind-answer-quality-30.json'
.venv-test/Scripts/python -m pytest app/tests/test_blind_acceptance.py -q -o addopts='' -s
```

Không chạy trên production; test dùng tenant test và KB tạm.
