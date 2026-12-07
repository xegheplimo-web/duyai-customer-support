# Kiểm toán chức năng — DuyAI Customer Support

Ngày: 2026-12-07 · Phạm vi: những gì đang có trong repo và bằng chứng chạy được,
không đánh giá theo mô tả trong tài liệu.

| Chức năng | Trạng thái | Bằng chứng / khoảng trống |
|---|---|---|
| Webhook Chatwoot → pipeline → gửi trả lời | DONE | `tests/e2e/mock_chatwoot_server.py` + `ui_walkthrough.py`; e2e-mock CI run `47772200001` PASS (assert có tin gửi thật) |
| Chống gửi trùng / debounce | DONE | `test_integration.py`, `test_unit.py`; e2e chat hai lượt |
| Giữ ngữ cảnh nhiều lượt | DONE nội bộ | `test_ai_context.py`; prompt giữ 30 tin; PR #12 |
| Cập nhật fact khách khi đổi tên/địa chỉ | DONE nội bộ | Test mới `test_customer_facts_use_latest_value_for_each_label`; mỗi nhãn lấy giá trị mới nhất |
| Chống bịa/giá cũ | DONE nội bộ | `guard.py`, `_mask_stale`; case #46 live pass; live 53 case, 42/43 normal trên KB production (case #3 thiếu sản phẩm 99×190), 0 critical; final3 trên KB test 43/43 |
| Chuyển người thật / ngoài giờ | DONE | `test_nghiem_thu.py`; handoff case trong bộ 53 |
| Kho kiến thức ảnh/PDF/Word/Excel | DONE | `test_knowledge.py`, `test_unit.py`; upload + OCR trong E2E |
| Cấu hình bằng mô tả tự nhiên | DONE | `POST /config/from-text`; UI `#btnNl`; test API |
| Xem lịch sử cấu hình | DONE | `GET /config/history`; UI hiển thị |
| Hoàn tác cấu hình một bước | DONE | UI lịch sử có nút **Dùng ngay** cho admin (`PUT /config`); nút nạp vào biểu mẫu vẫn giữ |
| Nhập bằng giọng nói | PARTIAL | Nút 🎙 dùng Web Speech API, điền vào `#nlDesc`; chưa test micro thật trong CI |
| Chính sách chưa có dữ liệu (COD, VAT…) | DONE nội bộ | Rule 12 prompt + test `test_prompt_requires_unknown_policy_handoff`; case #29 handoff PASS |
| Billing / hạn mức | DONE nội bộ | `test_billing.py`, `test_security_p0.py` |
| E2E Playwright desktop + mobile | DONE | Workflow `.github/workflows/e2e.yml`; 17 ảnh artifact; 390×844 |
| AI Quality với model thật trong CI | BLOCKED | Job `ai-quality` cần secret/phiên thật; local live 53 case: 42/43 normal trên KB production (thiếu 99×190), 0 critical; CI vẫn NOT RUN |
| Production HTTPS/DNS/SMTP | BLOCKED | Thiếu Cloudflare token hợp lệ/DNS/SMTP; P0-01 |
| Merge PR | BLOCKED (quyền owner) | PR #1, #10, #11, #12, #13 chưa merge; trợ lý chỉ push |

## Kết luận ngắn

- Lõi hội thoại, chống bịa giá, memory, kho kiến thức, cấu hình tự nhiên và E2E mock
  đã có bằng chứng chạy thật.
- Ba khoảng trống còn lại: kiểm thử micro thật, cổng AI-quality với model thật, và
  production HTTPS/DNS/SMTP — hai cổng sau cần quyền hoặc credential bên ngoài.
- Không mở rộng sang POS/quảng cáo/CRM; mọi thay đổi tiếp theo chỉ trong phạm vi
  chatbot bán hàng hiện tại.
