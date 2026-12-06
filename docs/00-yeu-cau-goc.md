# YÊU CẦU PHÁT TRIỂN DUYAI CUSTOMER SUPPORT TRÊN NỀN TẢNG CHATWOOT

## 1. Mục tiêu sản phẩm

Xây dựng một ứng dụng trợ lý giao tiếp AI thông minh, hoạt động theo mô hình SaaS tự phục vụ.

Người dùng có thể tự đăng ký, kết nối các kênh nhắn tin, cung cấp dữ liệu, tùy chỉnh AI và sử dụng ngay mà không cần lập trình hoặc liên hệ quản trị viên để cài đặt thủ công.

Sản phẩm không chỉ phục vụ bán hàng mà còn hỗ trợ giao tiếp với khách hàng, bạn bè, người quen và đối tác trong phạm vi các nền tảng cho phép.

Nguyên tắc thiết kế:

**Đơn giản tối đa cho người dùng, thông minh và tự động hóa tối đa ở phía hệ thống.**

## 2. Kiến trúc nền tảng

Hệ thống Chatwoot hiện tại:

- Thư mục: `E:\chatwoot`
- Image: `chatwoot/chatwoot:v4.20.3-ce`
- PostgreSQL: `pgvector/pgvector:pg16`
- Redis: `redis:7-alpine`
- Chatwoot: `http://127.0.0.1:3000`

Hãy kiểm tra toàn bộ mã nguồn, container, API, database, giao diện và những chức năng đã triển khai trước khi thay đổi.

Ưu tiên sử dụng Chatwoot làm giao diện làm việc chính của người dùng.

Không xây dựng lại các chức năng quản lý hội thoại, danh bạ, phân quyền và kết nối kênh nếu Chatwoot đã đáp ứng được.

Phát triển bộ máy AI dưới dạng module hoặc dịch vụ độc lập để giảm phụ thuộc vào mã nguồn gốc và thuận tiện nâng cấp.

## 3. Đăng ký và tự thiết lập

Người dùng có thể tự thực hiện:

- Đăng ký và xác thực tài khoản.
- Khởi tạo không gian làm việc riêng.
- Đăng nhập.
- Kết nối các kênh nhắn tin.
- Cung cấp kiến thức cho AI.
- Thiết lập cách AI giao tiếp.
- Kiểm thử và kích hoạt AI.
- Quản lý gói sử dụng.

Xây dựng quy trình hướng dẫn thiết lập từng bước, có trạng thái kết nối và thông báo lỗi dễ hiểu.

Không yêu cầu người dùng thông thường phải hiểu API, webhook, prompt, embedding hoặc RAG.

## 4. Kho kiến thức AI thông minh

Bổ sung mục **Kho kiến thức AI** trong giao diện người dùng.

Cho phép tải lên hàng loạt:

- Hình ảnh sản phẩm.
- Hình ảnh bảng giá.
- Hình ảnh chứa văn bản.
- PDF.
- Word.
- Excel.
- TXT.
- Văn bản nhập trực tiếp.

AI phải tự động:

1. Nhận diện loại dữ liệu.
2. Đọc và phân tích hình ảnh.
3. Trích xuất văn bản.
4. Hiểu nội dung và ngữ cảnh.
5. Nhận diện sản phẩm.
6. Trích xuất giá, kích thước, chất liệu và thuộc tính.
7. Tự phân loại theo danh mục.
8. Phát hiện nội dung trùng lặp.
9. Phát hiện dữ liệu thiếu hoặc mâu thuẫn.
10. Tạo chỉ mục tìm kiếm và lưu trữ kiến thức.
11. Liên kết dữ liệu với nguồn gốc ban đầu.

Ví dụ: Người dùng tải lên 50 ảnh sản phẩm đệm hơi và một số văn bản mô tả. AI phải tự tổ chức kiến thức theo tên sản phẩm, kích thước, thương hiệu, giá bán, đặc điểm và công dụng.

Người dùng không phải tự phân loại thủ công.

## 5. Quản lý và cập nhật kiến thức

Người dùng có thể:

- Xem dữ liệu AI đã trích xuất.
- Sửa thông tin AI hiểu sai.
- Cập nhật bảng giá.
- Xóa hoặc thay thế tài liệu.
- Bật hoặc tắt từng nguồn kiến thức.
- Tìm kiếm sản phẩm và thông tin.
- Xem trạng thái xử lý dữ liệu.

Khi thông tin mới thay thế thông tin cũ, hệ thống phải cập nhật chỉ mục và tránh sử dụng dữ liệu hết hiệu lực.

Đối với giá bán, thông số quan trọng hoặc nội dung mâu thuẫn, AI phải yêu cầu xác nhận khi không đủ căn cứ.

## 6. Cài đặt AI chung

Bổ sung mục **Cài đặt AI** cho từng tài khoản.

Cho phép thiết lập:

- Tên trợ lý AI.
- Vai trò.
- Cách xưng hô.
- Phong cách giao tiếp.
- Ngôn ngữ.
- Mục tiêu giao tiếp.
- Nội dung được phép trả lời.
- Nội dung không được phép trả lời.
- Giờ hoạt động.
- Độ dài câu trả lời.
- Điều kiện chuyển cho người thật.
- Chế độ sử dụng bộ nhớ.

Cung cấp các mẫu cài đặt sẵn như:

- Nhân viên bán hàng.
- Chăm sóc khách hàng.
- Trợ lý cá nhân.
- Hỗ trợ đối tác.
- Tùy chỉnh theo nhu cầu.

Người dùng cũng có thể mô tả yêu cầu bằng ngôn ngữ tự nhiên để hệ thống tạo cấu hình phù hợp.

## 7. Cài đặt AI riêng cho từng liên hệ

Trong danh bạ và cửa sổ hội thoại, bổ sung mục **Cài đặt AI riêng**.

Cho phép tùy chỉnh:

- Phân loại mối quan hệ.
- Tên gọi và cách xưng hô.
- Phong cách giao tiếp riêng.
- Chỉ dẫn riêng cho AI.
- Thông tin cần ghi nhớ.
- Kiến thức được phép sử dụng.
- Thông tin không được tiết lộ.
- Giờ được phép trả lời.
- Bật hoặc tắt AI.

Ví dụ:

- Bạn bè: Giao tiếp thân mật.
- Khách hàng mới: Tư vấn chi tiết.
- Khách VIP: Chăm sóc theo chính sách riêng.
- Đối tác: Giao tiếp chuyên nghiệp.
- Người thân: Không tự động trả lời nếu chưa được bật riêng.

Nếu không có cấu hình riêng, sử dụng cấu hình mặc định của tài khoản.

Cấu hình riêng không được vượt qua các quy tắc bảo mật, quyền truy cập và giới hạn của hệ thống.

## 8. Chế độ hoạt động AI

Cung cấp bốn chế độ:

**Tắt AI:** Người dùng tự trả lời.

**Gợi ý:** AI đề xuất câu trả lời nhưng không gửi.

**Chờ duyệt:** AI tạo bản nháp để người dùng kiểm tra, chỉnh sửa và xác nhận gửi.

**Tự động:** AI trực tiếp trả lời trong phạm vi được cấp quyền.

Người dùng có thể chuyển đổi chế độ ngay trong cửa sổ hội thoại.

Khi người thật tiếp quản, AI phải ngừng tự động trả lời cho đến khi được kích hoạt lại theo quy tắc đã thiết lập.

## 9. Bộ nhớ thông minh

AI có thể sử dụng lịch sử trò chuyện được phép xử lý để ghi nhớ:

- Nhu cầu khách hàng.
- Sản phẩm từng quan tâm.
- Sở thích.
- Cách xưng hô.
- Nội dung trao đổi trước đó.
- Những yêu cầu chưa được giải quyết.

Phân biệt giữa bộ nhớ ngắn hạn, bộ nhớ dài hạn và thông tin do người dùng xác nhận.

Cho phép người dùng xem, sửa, tắt và xóa bộ nhớ riêng của từng liên hệ.

Không sử dụng dữ liệu hội thoại để huấn luyện mô hình nếu chưa có cơ sở pháp lý và sự đồng ý phù hợp.

## 10. Kết nối và đồng bộ

Nghiên cứu và triển khai các kênh:

- Website Chat.
- Zalo OA.
- Telegram.
- Facebook Messenger.
- Các kênh khác phù hợp.

Tự động đồng bộ liên hệ, tin nhắn và lịch sử trong phạm vi API được cấp quyền.

Chống trùng lặp dữ liệu và tin nhắn.

Không tự động hợp nhất liên hệ giữa nhiều kênh nếu chưa có căn cứ xác định đúng người.

Không sử dụng phương thức trái điều khoản nền tảng để truy cập danh bạ hoặc lịch sử cá nhân.

Báo cáo rõ những chức năng API hỗ trợ và không hỗ trợ.

## 11. Quy trình xử lý tin nhắn

Khi có tin nhắn đến, hệ thống phải:

1. Xác thực nguồn sự kiện.
2. Xác định tài khoản và liên hệ.
3. Kiểm tra quyền sử dụng AI.
4. Kiểm tra chế độ phản hồi.
5. Đọc cấu hình chung.
6. Đọc cấu hình riêng của liên hệ.
7. Truy xuất lịch sử và bộ nhớ được phép.
8. Tìm kiếm kiến thức liên quan.
9. Phân tích văn bản, hình ảnh hoặc tài liệu đính kèm nếu được hỗ trợ.
10. Tạo câu trả lời.
11. Kiểm tra căn cứ, nội dung và quy tắc.
12. Gửi, tạo bản nháp hoặc chuyển cho nhân viên.
13. Lưu nhật ký xử lý.

Phải chống gửi trùng, vòng lặp chatbot và xử lý sai thứ tự tin nhắn.

Không xử lý lại tin nhắn do chính bot gửi như một tin nhắn đến mới.

## 12. Kiểm soát chất lượng AI

AI không được tự bịa:

- Giá sản phẩm.
- Tồn kho.
- Chương trình khuyến mại.
- Chính sách bảo hành.
- Thông tin giao hàng.
- Cam kết với khách hàng.

Khi thiếu dữ liệu, AI phải hỏi lại hoặc chuyển cho người thật.

Cho phép người dùng đánh giá câu trả lời đúng hoặc sai, sửa câu trả lời và đề xuất cập nhật kiến thức.

AI không được tự thay đổi thông tin kinh doanh chính thức từ những nội dung khách hàng gửi đến.

Tách biệt dữ liệu tham khảo với chỉ dẫn điều khiển AI để chống prompt injection.

## 13. Khu vực kiểm thử AI

Bổ sung chức năng trò chuyện thử với AI trước khi kích hoạt.

Người dùng có thể:

- Giả lập tin nhắn khách hàng.
- Chọn một liên hệ để thử cấu hình riêng.
- Xem câu trả lời.
- Xem nguồn kiến thức AI đã sử dụng.
- Điều chỉnh cách giao tiếp.
- Kiểm tra sự khác biệt trước và sau khi thay đổi.

Tin nhắn thử nghiệm tuyệt đối không được gửi tới khách hàng thật.

## 14. Bảo mật và cách ly dữ liệu

Mỗi tài khoản phải có dữ liệu độc lập.

Bảo đảm cách ly:

- Kho kiến thức.
- Lịch sử hội thoại.
- Danh bạ.
- Cấu hình AI.
- Bộ nhớ.
- API key.
- Tài liệu và hình ảnh.
- Dữ liệu vector.

Kiểm tra quyền truy cập ở backend, không chỉ ở giao diện.

Mã hóa thông tin xác thực nhạy cảm.

Có cơ chế sao lưu, khôi phục, nhật ký, giới hạn truy cập và xóa dữ liệu.

## 15. Quản lý chi phí và thuê bao

Thiết kế khả năng quản lý:

- Gói sử dụng.
- Số lượng tin nhắn AI.
- Dung lượng kho kiến thức.
- Số lượng kênh kết nối.
- Mức tiêu thụ token.
- Chi phí xử lý hình ảnh.
- Giới hạn sử dụng.
- Cảnh báo sắp hết hạn mức.

Hệ thống phải có cơ chế ngăn chi phí AI tăng bất thường.

Thiết kế lớp Model Provider để có thể thay đổi mô hình AI mà không cần sửa lại toàn bộ hệ thống.

## 16. Thiết kế giao diện

Tận dụng tối đa giao diện Chatwoot hiện tại.

Chỉ bổ sung những mục thực sự cần thiết:

- Kho kiến thức AI.
- Cài đặt AI chung.
- Kiểm thử AI.
- Gói sử dụng.
- Cài đặt AI riêng trong hồ sơ liên hệ và hội thoại.

Ưu tiên giao diện tiếng Việt, dễ hiểu, hỗ trợ máy tính và điện thoại.

Ẩn các tùy chọn kỹ thuật nâng cao đối với người dùng phổ thông.

## 17. Thứ tự triển khai

**Giai đoạn 1: Nền tảng MVP**

- Kiểm tra hệ thống hiện tại.
- Đăng ký và cách ly tài khoản.
- Kho kiến thức hình ảnh và văn bản.
- Cài đặt AI chung.
- Cài đặt AI riêng từng liên hệ.
- Tích hợp Website Chat.
- Kiểm thử luồng AI hoàn chỉnh.
- Chuyển tiếp cho người thật.
- Giới hạn chi phí cơ bản.

**Giai đoạn 2: Mở rộng**

- Tích hợp các kênh có API phù hợp.
- Bộ nhớ thông minh.
- Xử lý tài liệu nâng cao.
- Cập nhật và quản lý phiên bản kiến thức.
- Thống kê chất lượng phản hồi.

**Giai đoạn 3: Thương mại hóa**

- Gói thuê bao.
- Thanh toán.
- Báo cáo chi phí.
- Hệ thống quản trị.
- Giám sát, sao lưu và phục hồi.

## 18. Yêu cầu nghiệm thu

Phải kiểm thử thực tế tối thiểu:

- Hai tài khoản độc lập không truy cập được dữ liệu của nhau.
- Hai liên hệ trong cùng tài khoản nhận câu trả lời theo cấu hình khác nhau.
- AI đọc đúng hình ảnh bảng giá.
- AI sử dụng đúng bảng giá mới khi cập nhật.
- AI không bịa thông tin khi thiếu dữ liệu.
- Tin nhắn đến nhiều lần không gây gửi trùng.
- Người thật có thể tiếp quản AI.
- Tắt AI thì không phát sinh tin nhắn tự động.
- Chế độ thử nghiệm không gửi tin nhắn thật.
- Khách hàng mới có thể tự hoàn thành thiết lập.

## 19. Yêu cầu Claude tự chủ thực hiện

Không thực hiện máy móc theo tài liệu này.

Hãy chủ động:

- Kiểm tra kiến trúc và mã nguồn thực tế.
- Xác định chức năng đã có và chức năng còn thiếu.
- Kiểm tra khả năng tương thích với Chatwoot Community Edition.
- Nghiên cứu thư viện và mã nguồn mở phù hợp.
- Phản biện các yêu cầu chưa hợp lý.
- Đề xuất phương án đơn giản hơn nếu có.
- Hạn chế thay đổi mã nguồn gốc.
- Chia nhỏ nhiệm vụ theo thứ tự phụ thuộc.
- Viết kiểm thử và kiểm tra trực tiếp giao diện.
- Báo cáo bằng chứng thực tế thay vì chỉ báo cáo đã hoàn thành.

Trước khi thay đổi lớn, hãy sao lưu và xây dựng phương án rollback.

Không tự ý mở rộng phạm vi sản phẩm hoặc xây dựng lại toàn bộ dashboard khi chưa chứng minh được sự cần thiết.

Mục tiêu cuối cùng là một sản phẩm thực sự hoạt động, khách hàng tự sử dụng được, dễ bảo trì, kiểm soát được chi phí và có khả năng thương mại hóa.