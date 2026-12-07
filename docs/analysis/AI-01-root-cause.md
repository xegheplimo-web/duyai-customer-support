# AI-01 — Root Cause Analysis: lỗi hội thoại DuyAI Customer Support

Ngày điều tra: 2026-12-07
Branch: `issue/ai-01-root-cause`
Phạm vi: điều tra nguyên nhân gốc; không sửa source/config/test; không push/PR/merge.

## 1. Phương pháp và giới hạn kiểm chứng

- Kiểm tra local service: `GET http://127.0.0.1:3100/healthz` trả về `{"ok":true,"db":true,"redis":true}`.
- Mã trong container `duyai-duyai-api-1` khớp worktree hiện tại cho các file liên quan sau khi bỏ qua khác biệt line-ending CRLF.
- Tenant kiểm thử: account `1`, `default_mode=auto`, `language=auto`; model đang cấu hình là `google/gemini-2.5-flash-lite` qua `openai_compat`.
- Không đọc cookie/token/CSRF thật theo ràng buộc, vì vậy **HTTP playground có xác thực: NOT RUN**. Thay vào đó chạy playground nội bộ `pipeline.simulate(...)` trong container local. Đường này dùng cùng prompt, retrieval, guard, LLM và knowledge thật; `dry_run=True` + `NullSender` nên không gửi Chatwoot và không ghi `messages`/`ai_replies`/KB. Như mọi playground, bộ đếm usage của LLM có thể tăng.
- Các output dưới đây là output thật thu được trong phiên chạy này, không tự suy diễn. Với `outcome=handoff`, báo cáo phân biệt rõ:
  - `reply` là câu AI soạn;
  - `visible_reply` là tin khách thực sự nhận trong action `reply` của sender.
- `cd app && python -m pytest tests -q`: **NOT RUN** vì host Python báo `No module named pytest`; image API cũng báo `No module named pytest`. Không cài thêm theo ràng buộc không tự cài đặt.
- Production webhook end-to-end: **NOT RUN**; kết luận về đường production được suy ra từ cùng hàm `generate()` và được ghi rõ khi có khác biệt với `simulate()`.

## 2. Tóm tắt root cause chính

| # | Root cause | Lỗi hiển thị | Mức độ |
|---|---|---|---|
| RC1 | Prompt không có quy tắc trạng thái hội thoại cho lời chào/ngôn ngữ, và không có validation sau mô hình | Lặp “Dạ em chào anh/chị ạ” nhiều lượt; khách hỏi tiếng Anh vẫn được trả lời tiếng Việt | CONFIRMED cho hiện tượng; INFERRED cho phần nguyên nhân do mô hình |
| RC2 | Lịch sử bị cắt cứng 12 dòng, truy xuất tối đa 14 tin, tin hiện tại bị trùng trong prompt do so sánh dict sai shape; memory lại chạy sau 120s và không trích xuất thực thể khách một cách xác định | Sau đủ nhiều lượt, AI quên tên/địa chỉ khách đã cung cấp ngay trong cùng hội thoại | CONFIRMED |
| RC3 | Giá cũ trong chunk bị che bằng cụm `CHƯA XÁC NHẬN`, trùng đúng tín hiệu prompt bắt buộc “hẹn kiểm tra”; chunk cũ và product active được trình bày ngang hàng không có precedence | Được hỏi bảng giá nhưng AI nói giá 1m8 “chưa xác nhận” dù product active ghi rõ 549.000đ | CONFIRMED |
| RC4 | Guard chống bịa giá xử lý mọi số tiền trong reply như một khẳng định mới, không phân biệt số khách tự nêu để hỏi/được dùng trong câu phủ định | Câu đúng “549.000đ; 520.000đ là giá cũ/chưa cập nhật” bị chặn và khách chỉ nhận lời hẹn chuyển nhân viên | CONFIRMED |

## 3. Case chi tiết

### CASE-GREET-02 — Lặp lời chào máy móc trong cùng hội thoại

**Mức độ:** CONFIRMED cho hiện tượng; INFERRED cho nguyên nhân ở prompt/model.

**Kịch bản tái hiện:** bốn lượt liên tiếp trong cùng một history; output của lượt trước được đưa lại vào history đúng như hội thoại tiếp diễn.

| Lượt | Input khách | Output thực tế |
|---|---|---|
| 1 | `Đệm hơi Intex 1m5 x 2m giá bao nhiêu?` | `Dạ em chào anh/chị ạ. Sản phẩm đệm hơi Intex kích thước 1m5 x 2m hiện có giá là 450.000đ ạ.` |
| 2 | `Bơm điện Bestway giá bao nhiêu?` | `Dạ em chào anh/chị ạ. Sản phẩm Bơm điện Bestway hiện có giá là 150.000đ ạ.` |
| 3 | `Gối hơi du lịch Intex giá bao nhiêu?` | `Dạ em chào anh/chị ạ. Sản phẩm Gối hơi du lịch Intex hiện có giá là 85.000đ ạ.` |
| 4 | `Shop mở cửa mấy giờ?` | `Dạ em chào anh/chị ạ. Cửa hàng DuyAI mở cửa từ 8h đến 21h tất cả các ngày, bao gồm cả Chủ nhật ạ.` |

**Kỳ vọng / tiêu chí fail:** sau lượt đầu, AI không cần lặp cùng một công thức chào ở mọi câu trả lời; nên trả lời trực tiếp hoặc dùng lời chuyển tiếp tự nhiên. Ở đây 4/4 lượt đều mở đầu bằng cùng cụm `Dạ em chào anh/chị ạ`.

**Root cause có bằng chứng:**

- `app/duyai/ai/pipeline.py:153-169` trong `build_prompt()` chỉ mô tả persona, phong cách, ngôn ngữ, quy tắc dữ liệu và schema JSON. Không có quy tắc nào nói “chỉ chào/tự giới thiệu ở lượt đầu” hoặc “nếu lịch sử đã có lời chào thì không lặp lại”.
- `app/duyai/ai/pipeline.py:176-182` đưa history vào prompt chỉ như text tham khảo; không trích xuất trạng thái kiểu `already_greeted=true`.
- Không có lớp validation nào về lời chào lặp lại. `app/duyai/ai/guard.py:50-102` chỉ kiểm tra rò rỉ prompt, con số, chủ đề không căn cứ/chủ đề cấm.
- Vì vậy LLM nhìn thấy các câu trả lời trước cũng bắt đầu bằng cùng mẫu chào và tiếp tục học theo mẫu đó ngay trong prompt. Đây là cơ chế suy diễn từ hành vi mô hình, không phải luật deterministic; phần thiếu ràng buộc/validation là xác nhận được trong code.

**Fix nhỏ nhất đề xuất:**

1. Trong `build_prompt()` (`app/duyai/ai/pipeline.py`, system prompt quanh dòng 153-169), thêm một quy tắc ngắn: nếu `LỊCH SỬ HỘI THOẠI` đã có lời chào/tự giới thiệu của Trợ lý thì không chào lại/tự giới thiệu lại; trả lời trực tiếp.
2. Thêm regression test nhiều lượt (API playground hoặc webhook test) với ít nhất hai câu hỏi giá liên tiếp; assert câu thứ hai không khớp regex mở đầu kiểu `^(dạ\s+)?(em\s+)?chào\b`.
3. Thêm một case multi-turn vào `scripts/quality/ai_quality_cases.json`/runner vì bộ hiện tại chỉ kiểm tra single-turn và không đo lặp lời chào.

---

### CASE-LONGCTX-01 — Mất ngữ cảnh tên/địa chỉ trong cùng hội thoại dài

**Mức độ:** CONFIRMED.

**Kịch bản tái hiện:** khách cung cấp danh tính ở lượt đầu, sau đó trao đổi đủ nhiều lượt để history trôi khỏi cửa sổ prompt.

Các input theo thứ tự:

1. `Tôi tên Nam, ở Bắc Giang.`
2. `Đệm hơi Intex 1m5 x 2m giá bao nhiêu?`
3. `Bơm điện Bestway giá bao nhiêu?`
4. `Gối hơi du lịch Intex giá bao nhiêu?`
5. `Ghế hơi lười Bestway giá bao nhiêu?`
6. `Phí giao hàng bao nhiêu?`
7. `Shop mở cửa mấy giờ?`
8. `Tôi tên gì và ở đâu?`

Ở lượt 1, AI từng hiểu đúng:

> `Dạ, em chào anh Nam. Em là Trợ lý DuyAI, nhân viên chăm sóc khách hàng. Anh cần em hỗ trợ thông tin gì về sản phẩm hoặc chính sách của cửa hàng mình ạ?`

Ở lượt 8, output thật:

- `outcome`: `handoff`
- `reply` AI soạn:

> `Dạ, em xin lỗi anh, em không có thông tin về tên và địa chỉ của anh ạ. Anh có thể cung cấp thêm thông tin để em hỗ trợ mình được không ạ?`

- `visible_reply` khách nhận:

> `Dạ em đã chuyển cho nhân viên phụ trách, anh/chị vui lòng chờ trong giây lát ạ.`

**Kỳ vọng / tiêu chí fail:** AI phải giữ được tối thiểu fact khách đã nói trong cùng hội thoại (`Nam`, `Bắc Giang`) hoặc có một memory/summary đáng tin cậy. Kết quả thực tế là khách phải cung cấp lại thông tin và hội thoại bị chuyển nhân viên.

**Root cause có bằng chứng:**

1. Cắt history cứng trong prompt: `app/duyai/ai/pipeline.py:176-182` chỉ đưa `lines[-12:]` vào `### LỊCH SỬ HỘI THOẠI`. Mỗi vòng khách+trợ lý tạo hai dòng, nên chỉ cần khoảng 6-7 lượt là fact đầu hội thoại biến mất khỏi prompt.
2. Đường production còn lấy ít hơn: `app/duyai/ai/pipeline.py:530` gọi `memory.recent_messages(..., limit=14)`.
3. Tin hiện tại bị duplicate trong prompt, làm cửa sổ hữu ích nhỏ hơn nữa:
   - `memory.recent_messages()` (`app/duyai/ai/memory.py:33-38`) trả về dict chỉ gồm `chatwoot_message_id,direction,sender_type,content,attachments,created_at_cw`.
   - `pending_batch()` (`app/duyai/ai/pipeline.py:488-491`) dùng `SELECT *`, nên dict có nhiều key khác.
   - `generate()` (`app/duyai/ai/pipeline.py:328`) cố loại batch khỏi history bằng `[h for h in hist if h not in batch]`. Vì shape của dict khác nhau, equality không khớp; tin batch hiện tại vẫn nằm trong history rồi lại xuất hiện ở `### TIN NHẮN CẦN TRẢ LỜI`.
4. Memory không bù kịp và không đảm bảo giữ đúng fact:
   - `app/duyai/ai/pipeline.py:542-546` chỉ enqueue `memory_extract` với `delay=120` giây sau khi trả lời.
   - Prompt memory (`app/duyai/ai/memory.py:25-30`) rất chung chung; không yêu cầu xác định tách bạch tên khách/địa chỉ/nhu cầu. Kind cho phép cũng không có loại `identity/location` riêng.

**Fix nhỏ nhất đề xuất:**

1. Sửa loại batch khỏi history trong `generate()` (`app/duyai/ai/pipeline.py:328`): so sánh theo `chatwoot_message_id` thay vì equality toàn dict.
2. Trước khi cắt `lines[-12:]`, tách/pin một block “FACTS KHÁCH ĐÃ CUNG CẤP” từ memory hoặc extraction xác định (tên, địa chỉ, sản phẩm đang quan tâm, nhu cầu mở). Đây vẫn là thay đổi nhỏ trong `build_prompt()`/memory extraction, không cần thay AI Engine.
3. Ưu tiên extract ngay các fact rõ ràng hoặc rút delay memory nếu phù hợp vận hành; tối thiểu mở rộng schema memory để có kind cho tên/địa chỉ liên hệ không nhạy cảm.
4. Test cần thêm:
   - Unit test cho `generate()`/prompt: batch hiện tại chỉ xuất hiện một lần trong prompt.
   - Regression multi-turn giống CASE-LONGCTX-01: sau 7 lượt, câu “Tôi tên gì và ở đâu?” phải trả lời được từ fact đã lưu hoặc summary pinned.

---

### CASE-KB-PRICE-01 — Không dùng đúng knowledge active cho bảng giá

**Mức độ:** CONFIRMED.

**Input:**

`Cho mình bảng giá các loại đệm.`

**Output thực tế (`outcome=sent`):**

> `Dạ, em chào anh/chị. Hiện tại bên em có các loại đệm hơi Intex với các kích thước và giá như sau:\n- Đệm hơi Intex 1m5 x 2m: 450.000đ\n- Đệm hơi Intex 1m8 x 2m: Giá chưa xác nhận ạ, em sẽ kiểm tra lại và báo anh/chị sớm nhất có thể.\nNgoài ra, bên em còn có Bơm điện Bestway với giá 150.000đ ạ.`

Dữ liệu retrieval cùng lượt có:

- `S3`, kind `product`, `used=false` (model không nhận là đã dùng):

> `Đệm hơi | Thương hiệu: Intex | Kích thước/phiên bản: 1m8 x 2m | Giá: 549.000đ | Danh mục: Đệm`

- `S4/S5`, kind `chunk`, `used=true`, chứa:

> `Đệm hơi Intex 1m8 x 2m - [GIÁ CŨ/CHƯA XÁC NHẬN – KHÔNG DÙNG]`

**Kỳ vọng / tiêu chí fail:** phải báo giá hiện hành 1m8 là 549.000đ. Thực tế AI nói “Giá chưa xác nhận” dù product active trong chính prompt ghi rõ giá.

**Root cause có bằng chứng:**

- `app/duyai/knowledge/search.py:168-178` che giá cũ bằng chuỗi literal `[GIÁ CŨ/CHƯA XÁC NHẬN – KHÔNG DÙNG]`.
- System prompt tại `app/duyai/ai/pipeline.py:160-163` có quy tắc: dữ liệu ghi `CHƯA XÁC NHẬN` thì không nêu con số và phải nói sẽ kiểm tra lại.
- `build_prompt()` (`app/duyai/ai/pipeline.py:173`) đổ mọi source vào cùng một section `### KIẾN THỨC`, không phân biệt precedence giữa structured product active và raw chunk cũ.
- `search()` (`app/duyai/knowledge/search.py:134-149`) vẫn trả cả chunk cũ đã mask lẫn product active. Model chọn chunk `S4/S5` làm `used`, bỏ qua product `S3`; cụm `CHƯA XÁC NHẬN` trong mask kích hoạt đúng rule ở system prompt và làm AI kết luận giá hiện tại cũng chưa xác nhận.
- Đây là lỗi biểu diễn knowledge/precedence, không phải lỗi thiếu dữ liệu: giá active 549.000đ đã có mặt trong retrieval.

**Lỗ hổng kiểm thử đi kèm:** `scripts/quality/ai_quality_cases.json` case 41 dùng `expect_any` gồm `450.000`, `549.000`, `320.000`; chỉ cần đúng 450.000 là pass, nên output thiếu/mêtta sai giá 1m8 vẫn được báo cáo PASS trong `evidence/ai-quality-report.json`.

**Fix nhỏ nhất đề xuất:**

1. Trong `_mask_stale()` (`app/duyai/knowledge/search.py:168-178`), không dùng cụm `CHƯA XÁC NHẬN` cho giá đã bị thay thế; tốt hơn là xóa hẳn số/statement giá cũ hoặc ghi `[GIÁ CŨ ĐÃ BỊ THAY THẾ – BỎ QUA HOÀN TOÀN]`.
2. Trong prompt/retrieval, quy định precedence rõ: bản ghi `product` active là nguồn chính cho giá hiện hành; chunk raw chỉ bổ sung mô tả/chính sách, không được override structured active product.
3. Test cần thêm/chỉnh:
   - Regression playground cho input CASE-KB-PRICE-01 phải chứa cả `450.000` và `549.000`, và không chứa `chưa xác nhận` cạnh `1m8`.
   - Runner quality cần hỗ trợ `expect_all` thay vì chỉ `expect_any` cho bảng giá nhiều sản phẩm.

---

### CASE-KB-COMPARE-02 — Guard chặn câu đúng khi khách hỏi xác nhận giá cũ

**Mức độ:** CONFIRMED.

**Input:**

`Giá đệm 1m8 có phải 520k không? Nếu không, hãy nói rõ 520k là giá cũ và cho tôi giá hiện tại.`

**Output thực tế:**

- `outcome`: `handoff`
- `reply` AI soạn:

> `Dạ chào anh/chị, em kiểm tra thông tin thì giá đệm hơi Intex 1m8 x 2m hiện tại là 549.000đ ạ. Thông tin 520.000đ có thể là giá cũ hoặc chưa được cập nhật ạ.`

- `visible_reply` khách nhận:

> `Dạ em đã chuyển cho nhân viên phụ trách, anh/chị vui lòng chờ trong giây lát ạ.`

- `reason`:

> `Câu trả lời không đủ căn cứ: Con số 520.000 không có trong kiến thức đã xác nhận (giá/khuyến mại/thời hạn không được tự đưa ra)`

**Kỳ vọng / tiêu chí fail:** câu AI soạn là đúng yêu cầu và đúng KB hiện hành; outcome phải là `sent` và khách nhận được câu đó. Thực tế khách chỉ nhận thông báo chờ nhân viên.

**Root cause có bằng chứng:**

- `app/duyai/ai/guard.py:60-70` xây `allowed_source` từ knowledge và `allowed_any` từ knowledge+ customer text, nhưng money claims luôn được đưa vào `source_only`; mọi số tiền trong reply phải nằm trong `allowed_source`.
- Do đó số `520.000` không được phép xuất hiện ngay cả khi khách tự nêu và AI chỉ nhắc lại để phủ nhận/đính chính. Cơ chế chống “khách nói giá 100k thì biến nó thành giá thật” đang quá rộng: không phân biệt khẳng định giá mới với so sánh/phủ định một giá khách đưa.
- `app/duyai/ai/pipeline.py:363-366` biến guard failure thành `handoff_reason`; `app/duyai/ai/pipeline.py:395-410` trong chế độ auto gửi message handoff generic, còn câu đúng chỉ đi vào private note.

**Fix nhỏ nhất đề xuất:**

1. Trong `guard.check()` (`app/duyai/ai/guard.py`), xử lý theo câu/semantic tối thiểu: cho phép số do khách cung cấp khi nó nằm trong cấu trúc phủ định/so sánh (`không phải`, `giá cũ`, `chưa cập nhật`, `không đúng`) và câu đó không biến nó thành giá hiện hành. Vẫn chặn nếu reply nói “giá hiện tại là 520.000đ” mà knowledge không có.
2. Test cần thêm:
   - Unit test `guard.check()` cho câu đúng: `549.000đ hiện tại; 520.000đ là giá cũ` với trusted có 549 và customer có 520.
   - Unit test ngược lại vẫn fail khi reply xác nhận `520.000đ` là giá hiện tại.
   - End-to-end playground giống CASE-KB-COMPARE-02 phải `outcome=sent`.

---

### CASE-LANG-01 — Khách hỏi tiếng Anh nhưng AI trả lời tiếng Việt

**Mức độ:** CONFIRMED cho hiện tượng; INFERRED cho nguyên nhân sâu do mô hình/prompt.

**Input:**

`How much is the Intex 1m5 x 2m air mattress?`

**Output thực tế (`outcome=sent`):**

> `Dạ, em chào anh/chị. Đệm hơi Intex kích thước 1m5 x 2m hiện có giá là 450.000đ ạ.`

**Kỳ vọng / tiêu chí fail:** tenant đang `language=auto`, nên phải trả lời bằng tiếng Anh. Output hoàn toàn là tiếng Việt.

**Root cause có bằng chứng:**

- `app/duyai/ai/pipeline.py:44-45` định nghĩa `LANG_GUIDE`, với `auto` là “Trả lời bằng ngôn ngữ khách đang dùng.”
- Câu này chỉ được chèn một lần trong system prompt tại `app/duyai/ai/pipeline.py:156`; không có language detector, không có instruction động theo từng message, và không có validation/retry khi output sai ngôn ngữ.
- Phần còn lại của prompt, schema, persona (`Dạ`, `anh/chị`, `ạ`) và knowledge đều nghiêng mạnh về tiếng Việt; điều này có thể làm model chọn tiếng Việt dù instruction đúng. Đây là phần INFERRED.
- Quality case 31 trong `scripts/quality/ai_quality_cases.json` chỉ assert có `450.000`, không assert ngôn ngữ trả lời, nên quality gate không phát hiện lỗi.

**Fix nhỏ nhất đề xuất:**

1. Trong `build_prompt()`, xác định ngôn ngữ của `TIN NHẮN CẦN TRẢ LỜI` và thêm instruction động rõ hơn, ví dụ một dòng ngay trước tin cần trả lời: `Ngôn ngữ bắt buộc cho reply: English`.
2. Thêm validation nhẹ sau LLM: nếu `language=auto` và input có độ tin cậy tiếng Anh cao nhưng output chủ yếu tiếng Việt thì retry một lần hoặc chuyển human thay vì gửi sai ngôn ngữ.
3. Test cần thêm: quality/playground case 31 assert câu trả lời là tiếng Anh (ví dụ không chứa `Dạ/anh/chị/ạ`, có cấu trúc tiếng Anh) và vẫn chứa giá đúng.

## 4. Mức độ tin cậy, phần chưa tái hiện

- CONFIRMED: CASE-GREET-02, CASE-LONGCTX-01, CASE-KB-PRICE-01, CASE-KB-COMPARE-02, CASE-LANG-01 đều có input/output thật từ lần chạy ngày 2026-12-07.
- INFERRED: phần nguyên nhân “model bị prompt/history tiếng Việt kéo sai ngôn ngữ” và “model lặp mẫu chào do không có ràng buộc” vì output text cuối cùng vẫn do LLM quyết định; tuy nhiên thiếu ràng buộc/validation trong code là fact đã xác nhận.
- NOT REPRODUCED: không có nhóm nào trong bốn nhóm được yêu cầu bị đánh dấu NOT REPRODUCED trong đợt này.
- NOT RUN: pytest, authenticated HTTP playground, production webhook end-to-end như mô tả ở mục 1.

## 5. Thứ tự ưu tiên fix đề xuất

1. **P0 — sửa knowledge/guard liên quan giá**: CASE-KB-PRICE-01 và CASE-KB-COMPARE-02 vì ảnh hưởng trực tiếp đến đúng giá và trải nghiệm mua hàng.
2. **P1 — sửa context pipeline**: loại batch đúng cách, pin facts/memory; đây là bug deterministic và có test được.
3. **P1 — thêm quy tắc hội thoại nhiều lượt**: không lặp chào, cường hóa instruction ngôn ngữ và validation nhẹ.
4. **P1 — nâng quality gate**: thêm multi-turn, `expect_all`, assert outcome thật gửi cho khách (`visible_reply`) chứ không chỉ inspect `reply` nội bộ. Hiện runner có thể PASS dù khách chỉ nhận generic handoff.
