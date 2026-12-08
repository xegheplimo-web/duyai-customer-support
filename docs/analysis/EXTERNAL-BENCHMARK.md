# Dữ liệu kiểm thử AI từ nguồn tiếng Việt bên ngoài

Ngày khảo sát: 07/12/2026. Phạm vi: bộ dữ liệu kiểm thử cho DuyAI Customer Support,
không phải kho kiến thức production của khách hàng.

## 1. Quyết định chọn nguồn

Chỉ bốn nguồn dưới đây được đưa vào pipeline kiểm thử. Dữ liệu gốc nằm ngoài repo
(mặc định `F:/duyai-ai-testdata/external`, hoặc `DUYAI_EXTERNAL_DATA_DIR`), không
commit lên GitHub. Các nguồn bị loại không được tải, kể cả khi có thể tải thủ công.

| Nguồn | Giấy phép | Quyết định | Vai trò |
|---|---|---|---|
| `daudaudinang/vn-enterprise-rag-bench300` | CC BY-SA 4.0 | Dùng | Tài liệu doanh nghiệp đa định dạng + câu hỏi có đáp án và vị trí bằng chứng |
| `5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat` | Apache-2.0 | Dùng có giới hạn | Hội thoại nhiều lượt; nội dung thực tế thiên về FAQ linh kiện tản nhiệt, không dùng làm đáp án sự thật |
| `thanhhoangnvbg/empathAI-dpo-vi` | MIT | Dùng có giới hạn | Cặp chosen/rejected về khiếu nại, hoàn tiền, chống bịa trạng thái đơn; dùng kiểm tra an toàn/handoff, không dùng làm đáp án tự động |
| `nrl-ai/vn-ocr-documents-eval` | CC0-1.0 / Public Domain (các config đã chọn) | Dùng | Ảnh scan hoá đơn, hợp đồng, văn bản thật có ground-truth text |
| `ura-hcmut/Vietnamese-Customer-Support-QA` (CSConDa) | CC BY-NC 4.0, gated | **Loại** | Phi thương mại; chưa có quyền phù hợp |
| `GreenNode/VieDocOCR-Benchmark`, `GreenNode/GreenOCR-Dataset` | other/mixed, gated | **Loại** | Chưa xác định quyền thương mại |
| VOER | từng tài liệu | **Loại** | Giấy phép không đồng nhất, chưa có phép tái sử dụng thương mại |
| `sailor2/Vietnamese_RAG` | Apache-2.0 | **Hoãn** | Nguồn gốc ZALO Legal QA/BKNewsCorpus và nhãn do model sinh chưa xác minh; chưa cần |
| `lienlt10/awesome-vietnamese-datasets` | danh mục | Chỉ tham khảo | Không phải dataset nguồn |

Ghi công: khi chia sẻ lại nội dung Bench300 phải giữ CC BY-SA 4.0 và ghi nguồn
`daudaudinang/vn-enterprise-rag-bench300`. Không đưa dữ liệu kiểm thử vào kho kiến thức
production của khách hàng.

## 2. Dữ liệu đã tải

Tổng khoảng 140 MB, ngoài repo:

| Thư mục | Nội dung | Kích thước |
|---|---|---|
| `vn-enterprise-rag-bench300/` | 10 tài liệu gốc (PDF, DOCX, XLSX, PPTX, HTML, PDF scan), `pages.jsonl`, `questions.jsonl`, `manifest.jsonl`, `facts.jsonl` | ~111 MB |
| `5cd-ecommerce/` | `ecommerce_multiturn.json` | 8,4 MB |
| `empathai/` | SFT/DPO dev + test | 5,7 MB |
| `nrl-ocr/` | 9 ảnh scan thật, 3 hoá đơn + 3 hợp đồng tổng hợp, metadata | 15 MB |
| `manifest.generated.json` | Nguồn, giấy phép, kích thước, sha256 từng tệp | 16 KB |

Tải lại (idempotent, bỏ qua tệp đã có):

```bash
python scripts/quality/fetch_external_corpus.py --root F:/duyai-ai-testdata/external
python scripts/quality/fetch_external_corpus.py --list
```

`fetch_external_corpus.py` chỉ chấp nhận các nguồn `approved`, từ chối nguồn
non-commercial/gated. Manifest dùng để kiểm tra toàn vẹn và tái lập.

### Audit trước commit

```bash
python scripts/quality/audit_external_corpus.py \
  --root F:/duyai-ai-testdata/external \
  --repo . \
  --json-out evidence/external-audit.json \
  --md-out evidence/external-audit.md
```

Audit kiểm tra manifest/giấy phép/checksum, PII trong text nguồn (mask khi in),
doc/câu hỏi trùng giữa dev/acceptance, và việc dữ liệu ngoài/generated bị Git track.
Kết quả 07/12: license/checksum **OK**, `doc_overlap=[]`, `question_exact=[]`,
Git hygiene **OK**; PII regex phát hiện nhiều email/điện thoại/mã số thuế/tài khoản
trong dữ liệu nguồn → trạng thái **REVIEW**, không phải PASS. Raw data và generated
vẫn nằm ngoài Git; không commit dữ liệu nguồn hoặc file sinh chứa PII.

## 3. Tách dev / acceptance

Bench300 được chia theo **tài liệu**, không chia theo câu hỏi, để tránh dùng cùng
tài liệu cho cả phát triển và nghiệm thu:

| Split | Tài liệu | Số câu | Tenant |
|---|---|---|---|
| dev | L01, L02, L05, L06, L114 | 85 | `bench300-dev` |
| acceptance | L03, L10, L100, L105, L110 | 64 | `bench300-acceptance` |

Chỉ nhận câu hỏi mà toàn bộ `evidence[].doc_id` nằm trong tập tài liệu của split.
Hai tập tài liệu rời nhau; KB của mỗi split chứa **toàn bộ trang** của 5 tài liệu trong
split đó (1.159 trang cho cả hai), đánh dấu `[[Lxx page N]]`. Tổng 149 câu, có `answer`,
`evidence`, `category`, `retrieval_type`, `answerable`; câu `unanswerable`/`false_premise`
được giữ nguyên.

Các bộ hội thoại:

- EmpathAI: dev = `sft_dev` + `dpo_dev`, acceptance = `sft_test` + `dpo_test`;
  giữ `reference_answer`, `rejected_reference` (DPO), system gốc chỉ để tham chiếu.
- 5CD: chưa có split chính thức, chia 70/30 theo hash id ổn định; giữ toàn bộ lượt
  và `reference_reply`. Đây là smoke hội thoại, **không** dùng làm đáp án đúng.
- NRL OCR: giữ ảnh gốc + ground-truth text; không tự sinh câu hỏi.

## 4. Định dạng tài liệu

Bench300 có PDF text, PDF scan, DOCX, XLSX, PPTX, HTML. Phần benchmark này **không sửa
parser runtime**: nó chỉ dùng text đã có trong `pages.jsonl`. Hỗ trợ PPTX/HTML được tách
sang nhánh `feature/pptx-html-extractor` để review/merge độc lập:

- PPTX: đọc `ppt/slides/slideN.xml` bằng `zipfile` + `xml.etree`, không thêm dependency;
  chặn `<!DOCTYPE`/`<!ENTITY` trước khi parse để tránh XXE/billion-laughs.
- HTML: `html.parser`, bỏ `script/style/noscript`, gộp text.
- PDF scan: giữ nguyên cơ chế render trang thành ảnh để vision/OCR xử lý.

Nhánh parser đã có test định dạng cơ bản nhưng **chưa đủ** để merge: còn thiếu giới hạn
kích thước giải nén/số entry/thời gian xử lý và test ZIP bomb/path traversal/resource
exhaustion/stored XSS. Không merge runtime parser trước khi có security gate tương ứng.

## 5. Benchmark retrieval đã chạy

Chạy trên PostgreSQL + Redis test thật, `LLM_PROVIDER=fake`, `EMBED_PROVIDER=hash`
(đây là kiểm tra harness/retrieval, **không** phải đánh giá chất lượng model production):

Đây là retrieval trên text do `build_bench300_kb()` dựng từ `pages.jsonl` và nạp qua
`POST /kb/text`; **chưa** phải luồng upload file gốc → parser → chunk → index. Parser
PPTX/HTML chỉ được kiểm thử riêng bằng tệp synthetic; tenant isolation cũng mới kiểm
tra qua `/kb/text` + `/kb/search`, chưa qua upload/citation/cache/vector store. Vì vậy
các số dưới đây là **retrieval regression baseline**, không phải bằng chứng ingestion
end-to-end hay production readiness.

| Split | Câu | Doc hit | Doc hit rate | MRR | Page hit rate |
|---|---:|---:|---:|---:|---:|
| dev | 85 | 67 | 78,82 % | 0,5299 | 12,94 % |
| acceptance | 64 | 56 | 87,50 % | 0,6570 | 9,38 % |

Lần chạy trên là sau khi tách parser khỏi benchmark (07/12/2026).

Lệnh:

```bash
DUYAI_EXTERNAL_DATA_DIR=F:/duyai-ai-testdata/external \
DUYAI_RUN_EXTERNAL_FULL=1 \
.venv-test/Scripts/python -m pytest \
  app/tests/test_external_bench.py::test_bench300_full_retrieval_benchmark -q -o addopts=''
```

Diễn giải: tài liệu đúng được tìm thấy trong top 10 ở 79–88 % câu; MRR ~0,53–0,66.
Đây là baseline trên **toàn bộ 1.159 trang** của 10 tài liệu, không phải chỉ các trang
bằng chứng, nên phản ánh đúng hơn retrieval thật. MRR/page hit có thể lệch nhỏ giữa các
lần chạy do thứ hạng tie; doc-hit là chỉ số ổn định để gate. Page hit rất thấp vì `search()`
cắt text nguồn còn 1.200 ký tự và chỉ trả top 10; không nên dùng page-hit làm tiêu chí duy nhất.
Đây là baseline để cải tiến retrieval, không phải kết luận sản phẩm đã đạt.

## 6. Xuất case cho harness hiện có

```bash
python scripts/quality/build_external_cases.py \
  --root F:/duyai-ai-testdata/external \
  --source bench300 \
  --out testdata/generated/bench300_cases.json \
  --kb-out testdata/generated/bench300_kb.json
```

Case Bench300 có thêm `tenant`, `split`, `reference_answer`, `expect_source_ids`,
`expect_pages`; `run_ai_quality.py` đã hỗ trợ `expect_source_ids` và `--account-map`:

```bash
python scripts/quality/run_ai_quality.py \
  --base http://127.0.0.1:3100 \
  --cases testdata/generated/bench300_cases.json \
  --account-map '{"bench300-dev": 101, "bench300-acceptance": 102}'
```

Không chạy lệnh này trên production khi chưa tạo tenant test và kho kiến thức tương ứng.
`testdata/external/` và `testdata/generated/` đã nằm trong `.gitignore`.

## 7. Giới hạn và việc chưa làm

- Đã chạy **answer quality thật** trên 149 câu với provider và retrieval thật (xem kết quả
  real-provider bên dưới); đây là kết quả âm tính, chưa dùng làm acceptance gate.
  Muốn đánh giá câu trả lời phải dùng provider thật, tenant test, và tiêu chí
  groundedness/guard; không dùng mock AI để tuyên bố nghiệm thu.
- Tesseract trên máy chỉ có `eng` + `osd`, thiếu `vie.traineddata`; OCR hiện mất dấu.
  Cần cài language data tiếng Việt hoặc dùng vision model trước khi đánh giá OCR.
- 5CD không phải hội thoại CSKH thương mại điện tử đúng nghĩa; không dùng để kết luận
  chất lượng tư vấn sản phẩm.
- Chưa đưa dữ liệu vào production; chưa tạo tenant thật trên production.
- Chưa chạy toàn bộ 3.333 Empath + 1.482 5CD; đây là kho tham chiếu, không phải
  benchmark pass/fail. Chỉ chọn mẫu có mục tiêu khi có tiêu chí đánh giá rõ.
- Đã audit PII/provenance/checksum và gold-answer leakage ở mức manifest + text nguồn
  (`evidence/external-audit.md`); PII đang **REVIEW** vì regex phát hiện nhiều email/điện thoại/
  mã số thuế/tài khoản. Chưa có Data Provenance Registry đầy đủ cho từng đoạn trích.
- Đã chạy **real-provider 149 câu** với OpenRouter `google/gemini-2.5-flash-lite` trên
  tenant test và KB gitignored, PII đã che trước khi gửi. Kết quả: **11/149 câu đạt
  (7,38 %)**, doc hit 123/149 (82,55 %), page hit 18/149 (12,08 %), 0 provider error.
  Đây là **kết quả âm tính**: context retrieval thường không chứa evidence cần trả lời.
  Chi tiết: `evidence/external-answer-quality-20261208.md`; report ngoài repo ở
  `F:/duyai-ai-testdata/external/answer-quality-149.json`.
- Tập acceptance 64 câu đã được chạy và xem kết quả; nó không còn là blind holdout.
  Đã tạo **blind acceptance mới** từ 30 câu / 32 tài liệu bench300 ngoài 10 tài liệu
  dev/acceptance; kết quả vẫn âm tính (xem mục 10). Không dùng acceptance cũ làm
  nghiệm thu cuối.
- Gate `doc_hit_rate >= 0,70` chỉ là **retrieval regression floor** cho harness;
  không phải quality gate production. Chưa có answer correctness, groundedness,
  citation precision hay abstention metrics.

## 8. Đánh giá độc lập từ GPT (07/12/2026)

GPT được cung cấp báo cáo đã kiểm chứng và đã phản biện lại; verdict:
**NO-GO cho acceptance, CONDITIONAL GO cho benchmark phát triển**. Các điểm chính:

- Kết quả 75–88 % chỉ là retrieval trên text đã trích xuất; full benchmark dùng
  `/kb/text`, chưa chứng minh upload file gốc → parser → chunk → index.
- Tập acceptance 64 câu đã được xem kết quả, không còn blind holdout; cần blind
  acceptance mới nếu muốn dùng làm nghiệm thu cuối.
- Parser PPTX/HTML là thay đổi runtime; cần test ZIP bomb, path traversal, XXE,
  resource limit, malformed file, external resource và stored XSS trước khi merge.
- Cần audit PII/provenance/gold-answer leakage; manifest SHA-256 chưa đủ.
- OCR cần `vie.traineddata`, CER/WER và critical-field exact match; chưa đạt.
- Thứ tự đề xuất: audit PII/provenance → tách parser khỏi benchmark →
  commit/draft PR → test upload E2E → real-provider answer quality → blind acceptance.

Đây là ý kiến phản biện bên ngoài, không phải kết quả đã kiểm chứng độc lập; các
kết luận về code trong mục 5 đã được đối chiếu trực tiếp với `test_external_bench.py`.

## 9. Upload E2E trên nhánh parser (07/12/2026)

Phần parser runtime đã được tách sang nhánh `feature/pptx-html-extractor`:

- `fe0012f`: thêm extractor PPTX/HTML bằng stdlib, test định dạng cơ bản.
- `494e9fb`: test upload E2E `app/tests/test_upload_formats_e2e.py` cho PDF/DOCX/XLSX/PPTX/HTML;
  chạy qua `/kb/upload` → parser → chunk → index → `/kb/search`, kiểm tra status, evidence
  `source_ref`, tenant isolation và việc bỏ `<script>`.
- `56faa5d`: giới hạn số entry, tổng dung lượng giải nén, kích thước slide; chặn path traversal;
  test entry flood, slide quá lớn và HTML bỏ script/style.
- Kết quả: **9 passed** cho test extractor/upload; full suite nhánh parser **124 passed**.
- E2E phát hiện thiếu ràng buộc DB cho `documents.kind`; migration `004_document_formats.sql`
  bổ sung `pptx`/`html`. Đây là lý do phải chạy endpoint thật, không chỉ unit-test extractor.
- Nhánh parser **chưa merge**: cần review security tập trung (ZIP/resource/XML/UI rendering)
  trước khi merge runtime.

PR benchmark #16 giữ trạng thái draft; test upload E2E không thay đổi kết luận retrieval
và không biến acceptance thành quality gate.

## 10. Blind acceptance độc lập (08/12/2026)

- Sinh từ 30 câu / 32 tài liệu bench300 **không** thuộc 10 tài liệu dev/acceptance;
  script `scripts/quality/build_blind_cases.py`; case SHA-256 `f3cf1a706e15`.
- Chạy trên tenant test 930, KB tạm, không đưa câu hỏi/đáp án vào repo; PII đã che.
- Kết quả retrieval: doc hit **15/30 = 50,00 %**, page hit **3/30 = 10,00 %**.
- Kết quả answer quality với OpenRouter `google/gemini-2.5-flash-lite`: **2/30 = 6,67 %**,
  0 provider error.
- Đây là kết quả âm tính độc lập; xác nhận phải sửa retrieval/context trước khi bàn
  đến acceptance. Chi tiết: `evidence/external-blind-acceptance-20261208.md`.

