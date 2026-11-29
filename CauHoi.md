# Bộ câu hỏi bảo vệ: Backend, Frontend, Cơ sở dữ liệu

Tài liệu ôn bảo vệ cho phần còn lại của hệ thống TechShopping (POY). Phần AI (khuyến nghị, chatbot, RAG) có file riêng:
[AI_Service/CauHoi.md](AI_Service/CauHoi.md).

> **Phần G (câu hỏi về chức năng và luồng dữ liệu, Q110–Q204)** là phần hội đồng thường tập trung hỏi: mỗi chức năng chạy thế nào, dữ liệu đi qua đâu, ai được làm, lỗi giữa chừng thì sao. Nên học phần G trước, rồi mới tới các phần kỹ thuật. **Phần H (Q205–Q269)** là câu hỏi về khu nội bộ: nhân viên, quản lý chi nhánh, ADMIN.

Thông tin lấy từ [readme.md](readme.md), `backend/Tech/`, `frontend/`, `database/` và `docker-compose.yml`. Khi một con số có thể đổi
theo dữ liệu (số bảng, số test), hãy mở lại file nguồn trước ngày bảo vệ.

> Nguyên tắc trả lời: (1) nói thẳng điểm yếu trước khi hội đồng chỉ ra; (2) mọi lựa chọn đều có lý do; (3) khi đó là lựa chọn
> thiết kế đánh đổi (ví dụ lưu token ở `localStorage`) thì nêu cả mặt được lẫn mặt mất.

---

## A. Tóm tắt hệ thống (đọc trước)

### A1. Kiến trúc

```
Trình duyệt ──► nginx (giao diện tĩnh + chuyển tiếp /api, /uploads)
                   │
                   ▼
              Spring Boot (REST API /api/v1) ──► PostgreSQL 16 + pgvector
                   │                         └─► Redis 7 (cache đọc, refresh token, giới hạn tốc độ)
                   ▼
              AI Service (FastAPI) ──► Ollama (Qwen3 8B)
```

| Thành phần | Công nghệ | Vai trò |
|---|---|---|
| Frontend | HTML, CSS, JavaScript thuần (không framework) | Khu khách (`customer/`, `auth/`, trang chủ) và khu nội bộ (`admin/`), gọi API bằng `fetch` |
| Backend | Spring Boot 4.0.8, Java 21, Spring Security (OAuth2 resource server, JWT), Spring Data JPA | Nghiệp vụ, phân quyền, REST `/api/v1`, Swagger tự sinh |
| Cơ sở dữ liệu | PostgreSQL 16 + pgvector | 73 bảng trong `techshopping.sql`, tổng 78 bảng nghiệp vụ + 4 view khi cộng migration |
| Cache | Redis 7 | Cache đọc, refresh token, khoá đăng nhập, giới hạn tốc độ |
| Triển khai | Docker Compose | `postgres`, `redis`, `backend`, `ai-service`, `frontend` (nginx) |

### A2. Bốn vai trò

| Vai trò | Làm được |
|---|---|
| `CUSTOMER` | Mua hàng, giỏ, đơn của mình, bảo hành / trả hàng, đánh giá |
| `STAFF` | Xử lý đơn, trả góp, hậu mãi, tồn kho của **chi nhánh được gán**; không xem doanh thu |
| `BRANCH_MANAGER` | Như STAFF + doanh thu chi nhánh + tuyển / quản lý nhân viên chi nhánh mình (tối đa 1 quản lý mỗi chi nhánh) |
| `ADMIN` | Toàn hệ thống; với đơn, trả góp, hậu mãi chỉ **xem và điều phối** (đổi chi nhánh xử lý), không trực tiếp xử lý |

### A3. Các luồng quan trọng

- **Đơn hàng:** `PENDING → CONFIRMED → SHIPPING → DELIVERED`; `CANCELLED` từ `PENDING` hoặc `CONFIRMED`. Khách chỉ huỷ được khi `PENDING`. Xác nhận đơn trừ kho chi nhánh, huỷ đơn đã xác nhận hoàn kho. Mọi lần đổi trạng thái ghi `order_status_history` và phát sự kiện gửi email.
- **Thanh toán:** COD, chuyển khoản VietQR (webhook kiểu SePay, khớp mã `DH` + 8 số và đúng số tiền), thẻ quốc tế Stripe Checkout (chỉ khoá thử), trả góp 0% (đối tác mô phỏng, đơn từ 3.000.000đ, kỳ hạn 3 / 6 / 9 / 12).
- **Giá:** server quyết định, lấy giá thấp hơn giữa giảm thủ công và khuyến mãi đang chạy. Thứ tự giảm: khuyến mãi sản phẩm → combo → voucher → điểm. Phí giao mặc định 30.000đ, ADMIN đặt phí riêng từng tỉnh, nhận tại cửa hàng miễn phí.
- **Tích điểm:** 1 điểm / 10.000đ tiền hàng thực trả, nhân hệ số hạng (Thành viên / Bạc 50 triệu / Vàng 150 triệu / Kim cương 300 triệu); dùng 1 điểm = 1.000đ, tối đa 10% giá trị hàng.
- **Bảo mật:** JWT access 30 phút (HS256), refresh token 7 ngày lưu Redis, sai mật khẩu 5 lần trong 15 phút thì khoá 15 phút.

---

## B. Câu hỏi về Backend

### B1. Kiến trúc và công nghệ

**Q1. Vì sao chọn Spring Boot, Java 21?**
Hệ sinh thái trưởng thành cho nghiệp vụ nhiều ràng buộc (giao dịch, bảo mật, JPA, kiểm tra dữ liệu), Spring Security có sẵn OAuth2 resource server cho JWT, Swagger tự sinh tài liệu, và kiểm thử tích hợp bằng MockMvc. Java 21 có kiểu `record`, `switch` biểu thức (dùng trong `OrderStatus.canMoveTo`), luồng ảo nếu cần mở rộng.

**Q2. Kiến trúc phân tầng ra sao?**
`controller` (nhận request, kiểm tra đầu vào) → `service` (nghiệp vụ, giao dịch) → `repository` (Spring Data JPA) → `entity`. Giữa controller và service dùng `dto` (request / response) và `mapper`, nên entity không lộ ra ngoài API. Thư mục `config`, `security`, `cache`, `exception` chứa phần cắt ngang.

**Q3. Vì sao tách DTO với entity?**
Entity phản ánh bảng và có quan hệ lazy; trả thẳng ra API dễ lộ trường nhạy cảm (mật khẩu băm, giá vốn), gây lỗi lazy-loading và gắn chặt API với cấu trúc bảng. DTO cho phép kiểm soát chính xác trường nào ra / vào, và đổi bảng mà không vỡ API.

**Q4. Vì sao `ddl-auto: validate` chứ không `update`?**
Cấu trúc database do `techshopping.sql` và các file `migrations/` quản lý có chủ đích; Hibernate chỉ **kiểm tra** entity khớp bảng, thiếu bảng / cột thì không khởi động (đã gặp: thiếu bảng `user_preferences` làm test lỗi). `update` tự sửa schema nguy hiểm trên dữ liệu thật và khó kiểm soát.

**Q5. Có dùng Flyway / Liquibase không?**
Không. Migration là các file SQL chạy lại được nhiều lần (idempotent) đặt trong `database/migrations/`, thứ tự ghi ở `migrations/README.md`. Đây là điểm yếu: không có bảng theo dõi phiên bản migration đã chạy, phải làm tay. Nâng cấp tự nhiên là chuyển sang Flyway.

**Q6. API được tài liệu hoá thế nào?**
springdoc-openapi tự sinh từ controller: Swagger UI ở `/swagger-ui.html`, đặc tả ở `/v3/api-docs`.

**Q7. Cấu hình bí mật quản lý thế nào?**
Mọi khoá nằm ở biến môi trường (`JWT_SECRET`, `STRIPE_SECRET_KEY`, mật khẩu SMTP...), đọc qua `application.yml` với `${...}`; file `.env` không commit, chỉ có `.env.example`. JWT secret để trống thì ứng dụng không chạy. ADMIN đầu tiên tạo từ `ADMIN_EMAIL / ADMIN_USERNAME / ADMIN_PASSWORD` chỉ khi **chưa có ADMIN nào**.

**Q8. Backend xử lý lỗi thống nhất thế nào?**
`GlobalExceptionHandler` bắt `BusinessException`, `ResourceNotFoundException`, `TooManyRequestsException` và lỗi kiểm tra dữ liệu, trả JSON cùng một khuôn với mã lỗi (`ErrorCode`). Lỗi bảo mật 401 / 403 có `RestAuthenticationEntryPoint` và `RestAccessDeniedHandler` trả cùng khuôn nên frontend chỉ cần một cách xử lý.

**Q9. Phân trang và sắp xếp xử lý ra sao?**
`default-page-size: 20`, `max-page-size: 100` (chặn client xin 1 triệu dòng). Thuộc tính sắp xếp không tồn tại trả lỗi `MALFORMED_REQUEST` thay vì lỗi 500.

### B2. Bảo mật và phân quyền

**Q10. Luồng đăng nhập và JWT hoạt động thế nào?**
Đăng nhập đúng thì cấp **access token** (JWT, HS256, 30 phút) và **refresh token** (chuỗi ngẫu nhiên 32 byte, 7 ngày). Request sau gửi `Authorization: Bearer <access>`. Hết hạn thì frontend gọi `/auth/refresh` đổi lấy cặp token mới.

**Q11. Vì sao access token ngắn, refresh token dài?**
Access token bị lộ thì thời gian lợi dụng chỉ tối đa 30 phút; refresh token dài để khách không phải đăng nhập lại liên tục, và refresh token **thu hồi được** vì nằm ở phía server.

**Q12. Refresh token lưu ở đâu, có an toàn không?**
Lưu trong **Redis**, khoá là SHA-256 của token (không lưu token thô), nên lộ dump Redis cũng không dùng được. Có thêm tập token của từng người dùng để thu hồi hàng loạt.

**Q13. Refresh token xoay vòng (rotation) là gì?**
Mỗi lần đổi token, token cũ bị xoá bằng `GETDEL` (nguyên tử) và cấp token mới. Token cũ chỉ dùng **một lần**, dùng lại bị `INVALID_TOKEN`. Nhờ vậy kẻ trộm token đã bị người dùng thật dùng trước thì không dùng được.

**Q14. Làm sao thu hồi phiên khi đổi vai trò, khoá tài khoản, đổi mật khẩu?**
Gọi thu hồi tất cả refresh token của người dùng đó. Ngoài ra quyền được kiểm **ở mọi request, đọc vai trò và phân công chi nhánh từ database**, không tin vào nội dung token, nên đổi vai trò có hiệu lực ngay dù access token cũ chưa hết hạn.

**Q15. Vì sao không tin vai trò trong JWT?**
JWT đã ký không sửa được nhưng **không thu hồi được** trước khi hết hạn. Nếu tin claim vai trò, nhân viên bị hạ quyền vẫn làm được việc cũ đến 30 phút. Đọc từ database tốn thêm một truy vấn nhưng đúng ngay.

**Q16. Chống dò mật khẩu thế nào?**
Sai mật khẩu 5 lần trong 15 phút thì khoá tài khoản 15 phút (`LoginAttemptLimiter`, khoá Redis theo hash định danh, không lưu email thô). Đăng ký và refresh có giới hạn theo IP. Mật khẩu băm BCrypt.

**Q17. Vì sao khoá theo tài khoản mà không chỉ theo IP?**
Kẻ tấn công có thể đổi IP; khoá theo tài khoản chặn dò một tài khoản từ nhiều IP. Nhược điểm: kẻ xấu cố ý nhập sai để khoá nạn nhân (DoS tài khoản), nên thời gian khoá ngắn (15 phút) và có giới hạn theo IP đi kèm.

**Q18. Quên mật khẩu hoạt động thế nào?**
Gửi email chứa liên kết có hạn 30 phút, **dùng một lần**; đặt lại xong thì kết thúc mọi phiên đang đăng nhập.

**Q19. Đăng nhập Google xử lý thế nào?**
Chỉ chấp nhận email đã được Google xác minh; gắn vào tài khoản cùng email hoặc tạo khách mới. Tài khoản nhân sự không dùng Google (tránh việc ai đó có email trùng lấy quyền nội bộ).

**Q20. Tài khoản nhân viên khởi tạo thế nào, có an toàn không?**
Tạo bằng **mật khẩu tạm**: phải đổi ở lần đăng nhập đầu, hết hạn sau 7 ngày (`PasswordChangeRequiredFilter` chặn mọi API khác cho đến khi đổi). Với ADMIN mới, mật khẩu tạm là chuỗi ngẫu nhiên hiện đúng một lần, và tạo ADMIN phải gõ lại tên đăng nhập để xác nhận. Không bao giờ tắt hay xoá ADMIN cuối cùng.

**Q21. Ma trận phân quyền được thực thi ở đâu?**
Hai lớp: (1) `SecurityConfig` theo đường dẫn (ví dụ `/api/v1/admin/**` chỉ ADMIN, `/api/v1/admin/orders/**` cho STAFF / BRANCH_MANAGER / ADMIN, `/api/v1/branch/**` chỉ BRANCH_MANAGER, mọi đường dẫn còn lại không khai báo bị **từ chối**); (2) trong service, kiểm tra **phạm vi chi nhánh** (nhân viên chỉ thấy đơn / kho chi nhánh mình). Có kịch bản kiểm thử gọi hàng chục hành động bằng năm kiểu người gọi để so với luật.

**Q22. Vì sao cần kiểm tra trong service chứ không chỉ ở `SecurityConfig`?**
`SecurityConfig` chỉ biết **vai trò**, không biết **dữ liệu nào thuộc ai**. Nhân viên chi nhánh A gọi đúng API được phép nhưng với mã đơn của chi nhánh B thì service phải từ chối. Khách chỉ xem được đơn của chính mình (hỏi đơn của người khác trả 404, không lộ sự tồn tại).

**Q23. CSRF có bật không?**
Tắt, vì API **không dùng cookie phiên** (stateless, xác thực bằng header `Authorization`); CSRF chỉ nguy hiểm khi trình duyệt tự gắn thông tin đăng nhập (cookie). Đổi lại phải chống XSS cẩn thận (Q70).

**Q24. CORS cấu hình thế nào?**
Cấu hình qua `CorsProperties`. Khi chạy qua nginx, trình duyệt chỉ thấy một địa chỉ (nginx chuyển `/api` sang backend) nên **không cần CORS**; CORS chỉ cần khi mở giao diện ở cổng khác lúc phát triển.

**Q25. Nhật ký thao tác (audit log) ghi gì?**
Mọi yêu cầu **ghi** thành công của nhân viên, quản lý, ADMIN: ai (tên, vai trò), lúc nào, làm gì, trên đối tượng nào, IP, dữ liệu đã gửi (che mật khẩu, mã thẻ, CCCD, token). Yêu cầu bị từ chối hoặc lỗi và các lần chỉ xem không ghi. Chỉ ADMIN xem được; nhật ký chỉ thêm, không có thao tác sửa / xoá.

**Q26. Vì sao audit log che dữ liệu nhạy cảm?**
Chính nhật ký sẽ thành nơi lộ dữ liệu nếu ghi nguyên văn. `SensitiveData` che các trường đã biết trước khi lưu.

**Q27. Webhook ngân hàng được xác thực thế nào?**
Nhà cung cấp gửi khoá bí mật (`Authorization: Apikey <key>` hoặc `X-Webhook-Secret`); khoá trống thì webhook **tắt**. Stripe dùng chữ ký `whsec_` và chống gửi lại sau 5 phút. Không có xác thực thì ai cũng giả được "tiền đã về".

**Q28. Upload ảnh có kiểm tra gì?**
Giới hạn 5 MB mỗi file (6 MB mỗi request); loại file được xác định bằng **12 byte đầu của nội dung** (chữ ký file), không tin đuôi file hay `Content-Type` do client gửi; tên file lưu là UUID ngẫu nhiên (không dùng tên gốc, tránh ghi đè và path traversal); tài khoản chỉ được dùng ảnh do chính hệ thống lưu (không nhận URL tuỳ ý làm ảnh đại diện). Tomcat đọc bỏ phần còn lại của upload quá lớn để client nhận JSON 413 thay vì ngắt kết nối.

**Q29. Chống SQL injection ra sao?**
Dùng Spring Data JPA và truy vấn có tham số (`:name`), không nối chuỗi SQL từ dữ liệu người dùng.

### B3. Đơn hàng, tồn kho, giao dịch

**Q30. Làm sao tránh bán vượt tồn kho khi hai người đặt cùng lúc?**
Khi xác nhận đơn, khoá các dòng tồn kho của chi nhánh bằng `SELECT … FOR UPDATE` (`PESSIMISTIC_WRITE`) trước khi trừ. Hai giao dịch cùng sản phẩm phải xếp hàng, người sau thấy số đã trừ.

**Q31. Khoá bi quan hay lạc quan, vì sao?**
Bi quan, vì tồn kho là nơi **tranh chấp cao** và sai là hậu quả nặng (bán hàng không có). Khoá lạc quan (`@Version`) hợp khi ít xung đột; ở đây sẽ phải thử lại nhiều. Khoá bi quan thêm chi phí chờ nhưng đơn giản và đúng.

**Q32. Có nguy cơ deadlock không, xử lý thế nào?**
Khi khoá nhiều dòng, truy vấn sắp xếp theo `variant_id` (`order by i.id.variantId`) nên mọi giao dịch khoá theo **cùng một thứ tự**, loại deadlock do khoá chéo.

**Q33. Đơn giao tận nhà được gán chi nhánh thế nào?**
Tự gán cho chi nhánh **khớp địa chỉ giao nhất (so khớp chữ quận / thành phố, không dùng bản đồ; xem Q123) mà còn đủ hàng cho cả đơn** (`NearestStoreResolver`). Hết hàng ở mọi chi nhánh đang mở thì sản phẩm hiện "Hết hàng". ADMIN đổi được chi nhánh của đơn đang chờ.

**Q34. Vì sao trừ kho lúc xác nhận chứ không lúc đặt?**
Đơn chuyển khoản / thẻ chưa thanh toán có thể bị bỏ; trừ lúc đặt sẽ giữ hàng vô thời hạn. Đánh đổi: giữa lúc đặt và xác nhận hàng có thể hết (khi đó nhân viên liên hệ khách). Đây là quyết định nghiệp vụ.

**Q35. Giá tiền được tính ở đâu, có tin giá từ client không?**
Không. Giá hiển thị và giá tính tiền **do server quyết định** (giá thấp hơn giữa giảm thủ công và khuyến mãi đang chạy, rồi combo, voucher, điểm). Client chỉ gửi mã sản phẩm / phiên bản / số lượng. Đơn đã đặt **giữ nguyên giá** dù sau đó đổi giá.

**Q36. Vì sao dùng `decimal` thay vì `double` cho tiền?**
`double` có sai số nhị phân (0,1 + 0,2 ≠ 0,3). Tiền dùng `decimal(15, 2)` trong database và `BigDecimal` trong Java.

**Q37. Thứ tự áp dụng giảm giá là gì và vì sao quan trọng?**
Khuyến mãi sản phẩm → combo → voucher → điểm. Voucher tính trên giá **đã** khuyến mãi, không giảm phí ship; điểm tối đa 10% giá trị hàng. Thứ tự quyết định số tiền cuối, nên phải cố định và có test.

**Q38. Voucher kiểm tra những điều kiện nào?**
Phạm vi (toàn bộ hoặc theo danh mục), đơn tối thiểu, mức giảm tối đa, tổng lượt, lượt mỗi khách, thời hạn. Đơn huỷ trước khi giao thì trả lại lượt (`voucher_usages`). Trang thanh toán hiện lý do khi mã chưa đủ điều kiện.

**Q39. Huỷ đơn xử lý gì?**
Đổi trạng thái `CANCELLED`, hoàn kho nếu đã xác nhận, trả lượt voucher, hoàn điểm đã dùng; đơn đã thanh toán mà huỷ thì trừ lại điểm đã tích và chi tiêu; thanh toán chờ hoàn tiền nếu tiền đã về; phát email.

**Q40. Trả hàng xử lý ra sao?**
Trong 7 ngày kể từ khi giao: duyệt → nhận hàng (chọn món còn bán được thì cộng lại kho) → hoàn tiền **đúng số đã trả** (kể cả phần giảm combo, voucher). Hoàn điểm đã dùng và trừ điểm đã tích tương ứng.

**Q41. Bảo hành tính thế nào?**
Phiếu bảo hành **sinh khi đơn được giao**, theo số tháng bảo hành của sản phẩm; yêu cầu bảo hành chỉ nhận khi còn hạn.

**Q42. Chuyển khoản tự động khớp đơn thế nào?**
Webhook nhận nội dung chuyển khoản, đọc mã `DH` + 8 số; khớp mã **và đúng số tiền** thì đơn thành "đã nhận tiền". Giao dịch lạ (sai tiền, đơn đã huỷ, không có mã) giữ ở trang Đối soát để ADMIN gán tay hoặc bỏ qua (kèm lý do).

**Q43. Webhook được gửi hai lần thì sao (idempotent)?**
Mỗi giao dịch ngân hàng được lưu vào `bank_transactions` kèm trạng thái (`MATCHED / UNMATCHED / REVIEW / RESOLVED / IGNORED`); Stripe có chống gửi lại sau 5 phút. **Chưa kiểm chứng trong lúc soạn tài liệu** việc cùng một giao dịch gửi hai lần có bị tính hai lần không: hãy đọc `BankTransactionServiceImpl` trước khi trả lời chắc chắn.

**Q44. Trả góp "mô phỏng" nghĩa là gì?**
Đối tác (thẻ tín dụng, công ty tài chính) chưa kết nối thật; có cổng chung để trả lời hồ sơ và tự quyết sau vài giây (cấu hình `auto-decide-seconds`). Kết quả đi qua **cùng đoạn code** với webhook thật `POST /payments/installment/webhook`, nên thay bằng đối tác thật chỉ cần gọi webhook đó.

**Q45. Thanh toán Stripe giải quyết khi chạy máy cá nhân không có webhook thế nào?**
Khi khách quay về trang cửa hàng, backend **hỏi lại Stripe** phiên đã trả chưa. Khi có tên miền công khai thì webhook xác nhận cả khi khách đóng trình duyệt. Chỉ ghi nhận đã trả khi đúng số tiền và đơn vị tiền.

**Q46. Vì sao Stripe chỉ ở chế độ thử?**
Stripe không mở tài khoản người bán ở Việt Nam và không chuyển tiền về ngân hàng Việt Nam. Không có khoá thì hình thức "Thẻ quốc tế" **tự ẩn**.

**Q47. Giá vốn và lợi nhuận tính thế nào?**
Giá vốn **bình quân gia quyền** theo phiên bản, tính trên tồn kho mọi chi nhánh, cập nhật khi phiếu nhập hoàn tất. Khi đơn được xác nhận, giá vốn của từng dòng được **chốt lại** để báo cáo lợi nhuận không đổi về sau dù nhập thêm hàng giá khác. Báo cáo nói rõ số sản phẩm chưa có giá vốn.

**Q48. Phiếu nhập hàng và chuyển kho có luồng thế nào?**
Nhập: `DRAFT → COMPLETED / CANCELLED`; nháp sửa / huỷ tự do, chỉ khi hoàn tất mới cộng kho và ghi sổ. Chuyển kho: `DRAFT → IN_TRANSIT → RECEIVED / CANCELLED`; gửi hàng thì kho gửi giảm ngay (không đủ thì không gửi và báo dòng thiếu), nhận hàng thì kho nhận tăng, huỷ khi đang chuyển trả hàng về kho gửi. Mọi bước ghi `stock_movements` kèm mã phiếu.

**Q49. Hoa hồng nhân viên tính thế nào?**
Mặc định 1% tổng đơn (`SALES_COMMISSION_RATE`) cho nhân viên xác nhận đơn đã giao, lưu ở `sales_records`.

**Q50. Điểm tích luỹ và hạng tính ra sao?**
1 điểm / 10.000đ tiền hàng **thực trả** × hệ số hạng. Cộng khi đơn đã thanh toán (chuyển khoản xác nhận, thẻ đã trả, trả góp được duyệt) hoặc khi giao với COD. Hạng đã đạt **không bị hạ**; ADMIN hạ ngưỡng thì khách đủ điều kiện được nâng ngay. Ngưỡng và hệ số lưu ở `loyalty_tiers` nên chỉnh được không cần sửa code.

### B4. Email, tác vụ nền, cache

**Q51. Vì sao email gửi sau khi giao dịch commit?**
`OrderMailListener` dùng `@TransactionalEventListener(AFTER_COMMIT)`. Nếu gửi trong giao dịch mà giao dịch sau đó bị huỷ, khách nhận email về đơn không tồn tại; ngược lại mail lỗi không được làm hỏng đơn. Gửi chạy trên **luồng riêng**.

**Q52. Mỗi email có được ghi lại không?**
Có, bảng `email_log` với trạng thái `SENT / FAILED / SKIPPED`. Không gửi tới địa chỉ thử nghiệm (`.test`, `.invalid`...).

**Q53. Chống dùng email làm công cụ spam người khác thế nào?**
Mỗi địa chỉ nhận chỉ vài chục mail mỗi giờ (cửa sổ 1 giờ, đếm ở Redis); liên kết theo dõi đơn chứa mã ngẫu nhiên 64 ký tự và chỉ hiện tiến trình + sản phẩm, không có số điện thoại hay địa chỉ chi tiết.

**Q54. Có tác vụ định kỳ nào?**
Hai tác vụ `@Scheduled`: `StockAlertJob` (mặc định mỗi 10 phút) gửi email "có hàng lại" cho người đã đăng ký; `WishlistPriceAlertJob` (mỗi giờ) so giá hiện tại với mốc đã lưu của sản phẩm yêu thích, giảm thì gom các sản phẩm của cùng một khách vào một email rồi hạ mốc.

**Q55. Redis cache dùng cho gì, có cache sai dữ liệu không?**
Cache đọc cho danh mục, thương hiệu, trang chi tiết sản phẩm, phiên bản, ảnh, thông số, báo cáo. Khoá có **số phiên bản** (`cache:<tên>:<ver>:<khoá>`): xoá cả nhóm chỉ cần tăng số phiên bản, mục cũ tự hết hạn. Việc xoá chạy **sau khi giao dịch commit**, nên không ai nạp lại cache bằng dòng cũ. **Tồn kho luôn đọc mới**, không cache.

**Q56. Redis chết thì sao?**
Mọi lỗi Redis hoặc JSON được ghi log rồi **đọc thẳng database**; cache không bao giờ làm sập cửa hàng. Nhưng refresh token nằm ở Redis nên **đăng nhập mới / làm mới token sẽ lỗi** khi Redis chết; đây là điểm phụ thuộc cần nêu.

**Q57. Vì sao dùng Redis cho giới hạn tốc độ mà không dùng bộ nhớ trong ứng dụng?**
Giới hạn theo IP / tài khoản phải **dùng chung** giữa nhiều bản backend; bộ nhớ trong chỉ đúng khi chạy một bản. Redis cũng tự hết hạn khoá.

### B5. Kiểm thử và chất lượng

**Q58. Có bao nhiêu test, loại nào?**
903 test JUnit đạt (133 lớp), gồm test đơn vị (Mockito) và test tích hợp với **database thật** (`techshopping_test`) qua MockMvc, phủ xác thực, phân quyền, giỏ hàng, đơn hàng, thanh toán, trả góp, tồn kho, khuyến mãi, hậu mãi, đánh giá, báo cáo, nhập Excel, cache, giới hạn tốc độ.

**Q59. Vì sao test tích hợp dùng database thật mà không H2?**
H2 khác PostgreSQL ở khoá, kiểu dữ liệu, ràng buộc `CHECK`, truy vấn native (`ON CONFLICT`...). Hệ thống dùng đúng các tính năng này nên test trên PostgreSQL mới đáng tin.

**Q60. Test có bắt được lỗi thật chưa?**
Có: ví dụ lần chạy 27/11 ra 403 lỗi vì database kiểm thử thiếu bảng `user_preferences` (Hibernate `validate` báo thiếu bảng). Lỗi nằm ở **môi trường**, chạy migration thì 903 / 903 đạt. Cũng cho thấy `validate` có tác dụng.

**Q61. Kiểm thử phân quyền thế nào?**
Ngoài test từng controller, có kịch bản "ma trận quyền": gọi hàng chục hành động quan trọng bằng năm kiểu người gọi (chưa đăng nhập, khách, nhân viên, quản lý, ADMIN) và so với luật.

**Q62. Có kiểm thử hiệu năng / tải chưa?**
Chưa có kiểm thử tải chính thức. Nên thừa nhận, và nói các biện pháp đã có: cache đọc, chỉ mục, phân trang tối đa 100, giới hạn tốc độ. Đây là điểm cần làm tiếp (ví dụ k6 / JMeter).

---

## C. Câu hỏi về Frontend

### C1. Công nghệ và kiến trúc

**Q63. Vì sao dùng HTML / CSS / JS thuần mà không React, Vue?**
Không cần bước build, triển khai chỉ là file tĩnh qua nginx, không phụ thuộc framework, và nhóm kiểm soát hoàn toàn mã. Đổi lại: phải tự quản lý trạng thái và cập nhật DOM, dễ lặp mã, khó mở rộng hơn khi giao diện phức tạp. Với quy mô đồ án (≈ 19 trang khách, ≈ 31 trang nội bộ) là chấp nhận được; nêu rõ đây là đánh đổi.

**Q64. Mã JavaScript được tổ chức thế nào?**
`js/core/` dùng chung (`api.js` gọi API và quản lý đăng nhập, `ui.js` dựng thẻ sản phẩm / escape, `cart-store.js`, `order-store.js`, `layout.js` nạp phần dùng chung, `vn-address.js`), `js/customer/` mỗi trang một file, `js/admin/` cho khu nội bộ. Phần giao diện lặp (header, footer, sidebar) nằm ở `partials/` và được nạp bằng JS.

**Q65. Trang gọi API thế nào, có xử lý hết hạn token không?**
Một hàm `sendRequest` trong `api.js`. Gặp **401**, gọi `refreshTokens()`; nhiều request cùng gặp 401 chỉ **dùng chung một lần làm mới** (`refreshInProgress`), tránh gọi `/auth/refresh` nhiều lần, vì refresh token xoay vòng chỉ dùng một lần. Làm mới được thì gửi lại request, không được thì xoá phiên và về trang đăng nhập.

**Q66. Vì sao phải dùng chung một lần làm mới?**
Nếu năm request cùng nhận 401 và mỗi cái gọi refresh, cái đầu thành công làm token cũ mất hiệu lực, bốn cái sau thất bại và đẩy khách ra đăng nhập lại. Dùng chung một Promise tránh lỗi này.

**Q67. Token lưu ở đâu, có an toàn không?**
Lưu ở `localStorage` (khoá `poy_...`). Ưu: đơn giản, dùng được qua nhiều tab, không bị CSRF vì không phải cookie. Nhược: **mã JavaScript chèn vào được (XSS) sẽ đọc được token**. Giảm rủi ro bằng cách escape mọi dữ liệu người dùng đưa vào giao diện (Q70), access token ngắn (30 phút), refresh token xoay vòng và thu hồi được. Phương án an toàn hơn: refresh token trong cookie `HttpOnly` + `SameSite`; đây là hướng cải thiện.

**Q68. Nếu `localStorage` bị chặn (chế độ riêng tư)?**
Mã bọc truy cập trong `try/catch` và bỏ qua lỗi; trang vẫn dùng được nhưng không nhớ trạng thái.

**Q69. Giỏ hàng lưu ở đâu?**
Trên **server theo tài khoản** (bảng `carts`, `cart_items`), nên đăng nhập máy khác vẫn thấy. Backend khoá giỏ khi sửa để thao tác đồng thời không làm hỏng. Sản phẩm đã xem gần đây (tối đa 10) lưu ở trình duyệt vì không cần đồng bộ.

### C2. Bảo mật giao diện

**Q70. Chống XSS thế nào?**
Mọi dữ liệu người dùng đưa vào HTML đều qua `escapeHtml` (thay `& < > " '`). Có kịch bản kiểm thử trình duyệt kiểm tra an toàn trước chèn mã độc. Backend cũng không tin dữ liệu đầu vào (kiểm tra bằng `jakarta.validation`).

**Q71. Ẩn nút theo vai trò ở giao diện có đủ bảo mật không?**
Không, đó chỉ là tiện dụng. Quyền thật được kiểm ở **backend trên mọi request**; ai gọi thẳng API mà không có quyền đều bị 403.

**Q72. Frontend có thấy khoá bí mật nào không?**
Không. Khoá Stripe bí mật, khoá webhook, JWT secret, khoá AI đều chỉ ở backend. Trình duyệt **không gọi thẳng AI Service**, mọi request đi qua backend.

**Q73. Thanh toán thẻ có để lộ số thẻ cho cửa hàng không?**
Không: khách được đưa sang **trang Stripe Checkout**, cửa hàng không bao giờ thấy số thẻ. Stripe chỉ đưa khách về địa chỉ thuộc nguồn được phép.

### C3. Trải nghiệm và hiệu năng

**Q74. Giao diện có responsive không?**
Có: bố cục kiểm thử ở nhiều kích thước màn hình; trên điện thoại menu tài khoản là hàng tab cuộn ngang, danh mục là ngăn kéo, thư viện ảnh vuốt được.

**Q75. Chatbot hiển thị chữ hiện dần bằng gì?**
`fetch` đọc luồng **Server-Sent Events** từ `POST /api/v1/chat/stream`: sự kiện `session`, nhiều `delta` / `status`, cuối là `done`. AI hỏng thì widget tự trả lời theo từ khoá.

**Q76. Làm sao gợi ý mua kèm / tương tự hiện nhanh mà không làm chậm trang?**
Khu gợi ý ở trang chủ chỉ gọi API khi sắp vào màn hình; lỗi hoặc rỗng thì **ẩn cả khu** thay vì hiện khung trống. Backend chỉ chờ AI tối đa 3 giây rồi trả danh sách dự phòng.

**Q77. SEO được xử lý thế nào cho trang chỉ có JavaScript?**
Có `robots.txt`, `sitemap.xml` (nginx chuyển tới backend `/api/v1/seo/...`) và thẻ SEO / JSON-LD cho trang sản phẩm. Hạn chế: trang dựng ở client nên công cụ tìm kiếm không chạy JS sẽ thấy ít hơn so với dựng phía server.

**Q78. Có hỗ trợ giảm chuyển động không?**
Có: màn hình mở đầu hiệu ứng không hiện khi hệ điều hành bật "giảm chuyển động" (`prefers-reduced-motion`) và có nút Bỏ qua.

**Q79. Có kiểm thử giao diện không?**
Có kịch bản chạy trên trình duyệt Edge không giao diện (điều khiển qua Chrome DevTools Protocol) cho trang khách, giỏ hàng, thanh toán (kể cả thẻ quốc tế với một Stripe giả chạy cục bộ), từng trang quản trị, bố cục nhiều kích thước và an toàn chèn mã độc. Chưa dùng framework chuẩn như Playwright; nên thừa nhận.

**Q80. Trang so sánh sản phẩm hoạt động ra sao?**
Chọn tối đa 4 sản phẩm **cùng danh mục**, một bảng hiện giá (đánh dấu rẻ nhất), thương hiệu, đánh giá, bảo hành, tồn kho và từng thông số, tô nổi dòng khác nhau, có chế độ chỉ hiện điểm khác nhau. Giới hạn cùng danh mục để so sánh có nghĩa.

---

## D. Câu hỏi về Cơ sở dữ liệu

### D1. Thiết kế

**Q81. Vì sao chọn PostgreSQL?**
Giao dịch ACID, khoá hàng (`FOR UPDATE`), ràng buộc `CHECK`, `JSONB`, truy vấn `ON CONFLICT`, và tiện ích mở rộng **pgvector** để lưu embedding cho RAG ngay trong cùng một database, không cần vector database riêng.

**Q82. Cơ sở dữ liệu có bao nhiêu bảng, chia nhóm thế nào?**
`techshopping.sql` tạo 73 bảng; cộng migration thành 78 bảng nghiệp vụ và 4 view. Nhóm: người dùng và vai trò, sản phẩm (danh mục, thương hiệu, phiên bản, ảnh, thông số, bộ lọc, nhu cầu), giỏ hàng, đơn hàng và lịch sử trạng thái, thanh toán / trả góp / chuyển khoản, chi nhánh - nhân viên - tồn kho - nhập hàng - chuyển kho, khuyến mãi - voucher - combo - điểm tích luỹ, hậu mãi, đánh giá, liên hệ, hành vi và chatbot (`user_interactions`, `recommendations`, `chat_*`, `kb_chunks`), nhật ký (`audit_logs`, `email_log`).

**Q83. Sản phẩm và phiên bản thiết kế thế nào?**
`products` giữ thông tin chung; `product_variants` là từng phiên bản (dung lượng, RAM, màu) có giá, tồn kho theo phiên bản; `product_images` có cột `color` (rỗng = ảnh chung); thông số ở `product_specifications` và bộ lọc ở `product_filter_values`. Sản phẩm chỉ khác RAM / bộ nhớ được **gộp một sản phẩm nhiều phiên bản**.

**Q84. Vì sao tách `attributes / attribute_values / category_attributes` thay vì thêm cột cho từng thông số?**
Mỗi danh mục có thông số khác nhau (điện thoại có chip, camera; laptop có CPU, card đồ hoạ). Thêm cột cho từng loại sẽ thừa nhiều cột NULL và phải sửa schema khi thêm danh mục. Mô hình thuộc tính động thêm danh mục / thông số mà không đổi bảng. Đánh đổi: truy vấn lọc phức tạp hơn một chút (nên có bảng `product_filter_values` đã chuẩn hoá để lọc nhanh).

**Q85. Tồn kho lưu thế nào?**
Bảng `inventory (store_id, variant_id, quantity)` khoá chính ghép, **mỗi chi nhánh có tồn riêng theo từng phiên bản**; mọi thay đổi ghi `stock_movements` (nhập, bán, hoàn, chuyển đi / đến) để truy vết.

**Q86. Vì sao có `order_items` lưu cả tên, giá vào bảng mà không chỉ tham chiếu sản phẩm?**
Để **đơn đã đặt giữ nguyên** thông tin tại thời điểm mua dù sau này đổi giá, đổi tên, hoặc xoá sản phẩm; hoá đơn và báo cáo không đổi theo thời gian. Giá vốn từng dòng cũng được chốt khi xác nhận.

**Q87. Vì sao có `order_status_history`?**
Truy vết mọi lần đổi trạng thái (ai, lúc nào) và là **điểm duy nhất** để phát email, nên không bỏ sót hay gửi trùng.

**Q88. Quan hệ nhiều - nhiều được mô hình hoá thế nào?**
Bảng trung gian: `user_roles`, `product_needs`, `promotion_products`, `voucher_categories`, `combo_items`, `employee_assignments`, `return_items`... Bảng trung gian có khoá chính ghép hoặc ràng buộc `UNIQUE` để không trùng.

**Q89. Dữ liệu có chuẩn hoá đến dạng nào?**
Chủ yếu 3NF. Có **phi chuẩn hoá có chủ đích**: tên / giá trong `order_items`, tổng chi tiêu và điểm trên hồ sơ khách (`customer_profiles`), điểm đánh giá trung bình của sản phẩm. Lý do: giữ lịch sử bất biến và tránh tính lại từ đầu mỗi lần đọc; được cập nhật trong cùng giao dịch với thay đổi gốc.

**Q90. Ràng buộc toàn vẹn ở mức database gồm những gì?**
Khoá ngoại, `UNIQUE`, `NOT NULL` và nhiều `CHECK`: ví dụ `quantity > 0`, `unit_cost >= 0`, `status in (...)` cho phiếu nhập / chuyển kho / giao dịch ngân hàng, `from_store_id <> to_store_id`, `point_multiplier` từ 1 đến 5, loại hành vi ∈ {VIEW, CLICK, LIKE, ADD_TO_CART, PURCHASE}, và `num_nonnulls(warranty_request_id, maintenance_id, return_request_id) = 1` (ảnh hậu mãi gắn đúng một loại yêu cầu).

**Q91. Vì sao đặt ràng buộc ở database mà không chỉ ở code?**
Code có thể có lỗi hoặc có đường đi khác (script, migration, thao tác tay); `CHECK` và khoá ngoại là **lớp bảo vệ cuối cùng** bảo đảm dữ liệu không bao giờ sai, dù lỗi nằm ở đâu.

**Q92. Xoá dữ liệu thế nào, có xoá mềm không?**
Người dùng **xoá mềm** (giữ lịch sử đơn, đánh giá, nhật ký). Nhà cung cấp đã có phiếu không xoá được, chỉ ngừng hợp tác. Nhật ký thao tác chỉ thêm, không sửa / xoá.

### D2. Truy vấn, chỉ mục, hiệu năng

**Q93. Có chỉ mục nào, chọn theo tiêu chí gì?**
`techshopping.sql` có khoảng 99 câu lệnh tạo chỉ mục. Chỉ mục đặt trên cột dùng để lọc / nối / sắp xếp thường xuyên (khoá ngoại, trạng thái đơn, ngày tạo, `user_interactions(user_id, product_id, interaction_type, timestamp)`, `recommendations(user_id, created_at)`), `UNIQUE` cho ràng buộc nghiệp vụ, **HNSW** cho vector, GIN cho `search_tsv` của `kb_chunks` và cho `to_tsvector` tên sản phẩm (tìm kiếm văn bản).

**Q94. Chỉ mục có cái giá gì?**
Tăng tốc đọc nhưng làm chậm ghi và tốn dung lượng, nên chỉ tạo chỉ mục phục vụ truy vấn thật.

**Q95. pgvector dùng thế nào, HNSW là gì?**
Bảng `kb_chunks` có cột `embedding vector(384)`; tìm bằng khoảng cách cosine `<=>`. **HNSW** là chỉ mục đồ thị phân tầng cho tìm láng giềng gần đúng, nhanh hơn quét toàn bộ.

**Q96. Tìm kiếm văn bản tiếng Việt xử lý ra sao?**
Cột `search_tsv` cho full-text search PostgreSQL: bỏ dấu (`unaccent`), trọng số tên sản phẩm cao hơn nội dung, bỏ từ dừng, khớp tiền tố. Dùng cho tìm kiếm từ khoá; phần hiểu nghĩa do vector đảm nhiệm (phần AI).

**Q97. Báo cáo doanh thu có nặng không, tối ưu thế nào?**
Truy vấn tổng hợp theo chi nhánh / ngày / danh mục / phương thức thanh toán / nhân viên, kết quả cache ở Redis (`report`) và tự xoá khi dữ liệu đổi; dữ liệu theo chi nhánh được giới hạn ở service nên quản lý chỉ tính chi nhánh mình.

**Q98. Vấn đề N+1 truy vấn xử lý thế nào?**
Một số repository dùng `join fetch` / `@EntityGraph` (ví dụ nhóm hậu mãi) và truy vấn có chọn lọc cho danh sách, DTO phẳng cho báo cáo, và `open-in-view: false` để lazy-loading không lén chạy ngoài giao dịch (lỗi sẽ lộ sớm trong test).

### D3. Dữ liệu, vận hành

**Q99. Dữ liệu sản phẩm lấy từ đâu?**
Crawl từ Thế Giới Di Động (`Raw_data/`), làm sạch rồi nạp; mã sản phẩm dạng `TGDD-<id nguồn>` nên **nạp lại chỉ cập nhật**, không nhân đôi. Các sản phẩm chỉ khác RAM / bộ nhớ được gộp thành một sản phẩm nhiều phiên bản; danh mục cào theo trang chi tiết có đủ tổ hợp phiên bản × màu và ảnh riêng theo màu.

**Q100. Có vấn đề pháp lý khi crawl không?**
Đây là dữ liệu dùng cho đồ án học tập, không thương mại. Nên nói rõ mục đích học thuật, không phân phối lại, và nếu triển khai thật phải thay bằng dữ liệu của chính cửa hàng hoặc có thoả thuận. Trả lời trung thực, đừng né.

**Q101. Dữ liệu mẫu thật hay giả?**
Catalogue sản phẩm là **thật** (crawl). Khách, đơn hàng, đánh giá, hành vi là **dữ liệu mẫu / mô phỏng** (email `@example.test`, 2.400 khách và ~3.000 đơn 05–10/2026, mật khẩu chung `SampleOnly123!` chỉ dùng demo). Backend không gửi email tới địa chỉ thử nghiệm. Vì vậy mọi con số kinh doanh chỉ là minh hoạ.

**Q102. Backup và phục hồi?**
Dữ liệu ở volume Docker của PostgreSQL. Chưa có quy trình sao lưu tự động trong dự án; khi triển khai thật cần `pg_dump` định kỳ hoặc sao lưu volume + kiểm tra khôi phục. Nên thừa nhận đây là phần chưa làm.

**Q103. Giao dịch (transaction) dùng ở đâu, mức cô lập nào?**
`@Transactional` ở tầng service cho các thao tác nhiều bước (đặt đơn, xác nhận, huỷ, trả hàng, hoàn tất phiếu nhập, chuyển kho). Mức cô lập mặc định của PostgreSQL (READ COMMITTED), kết hợp khoá hàng tường minh (`FOR UPDATE`) ở chỗ tranh chấp thay vì nâng mức cô lập.

**Q104. Vì sao dùng READ COMMITTED mà không SERIALIZABLE?**
SERIALIZABLE đúng nhất nhưng dễ báo lỗi tuần tự hoá và phải thử lại, giảm thông lượng. Chỉ vài điểm tranh chấp thật (tồn kho, giỏ, lượt voucher) nên khoá đúng chỗ đủ an toàn và rẻ hơn.

---

## E. Câu hỏi tổng hợp, "khó chịu"

**Q105. Điểm yếu lớn nhất của phần backend / frontend / database?**
(1) Token lưu `localStorage` (rủi ro XSS) thay vì cookie `HttpOnly`; (2) không có Flyway nên migration chạy tay; (3) chưa có kiểm thử tải và quy trình sao lưu; (4) frontend thuần JS lặp mã và dựng ở client; (5) Redis chết thì làm mới token lỗi; (6) dữ liệu khách, đơn là mẫu, chưa có người dùng thật.

**Q106. Nếu tăng lên 100.000 khách thì chỗ nào nghẽn trước?**
Tồn kho (khoá hàng khi xác nhận đơn) và các báo cáo tổng hợp; hướng xử lý: giữ khoá ngắn, thêm chỉ mục / bảng tổng hợp cho báo cáo, đọc từ bản sao (replica), chạy nhiều bản backend sau nginx (phiên stateless và Redis dùng chung nên mở rộng ngang được), tách tác vụ gửi email sang hàng đợi.

**Q107. Hệ thống đã sẵn sàng chạy thật chưa?**
Chức năng đầy đủ và được kiểm thử, nhưng để chạy thật cần: đổi mọi khoá mặc định (`AI_INTERNAL_KEY`, mật khẩu mẫu), xoá dữ liệu mẫu và mô phỏng, cấu hình HTTPS, SMTP thật, sao lưu, giám sát, và kết nối cổng thanh toán / đối tác trả góp thật.

**Q108. Đóng góp riêng của em là gì?**
Hệ thống bán lẻ nhiều chi nhánh hoàn chỉnh (đơn, kho đa chi nhánh, nhập hàng, chuyển kho, giá vốn, trả góp, hậu mãi, hạng thành viên, voucher, combo), phân quyền bốn vai trò kiểm ở backend theo dữ liệu, thanh toán nhiều hình thức có đối soát, nhật ký thao tác, cache có phiên bản, 903 test; cùng phần AI (khuyến nghị + chatbot) tích hợp an toàn.

**Q109. Một câu tóm tắt cho hội đồng?**
"Hệ thống là nền tảng bán lẻ thiết bị công nghệ nhiều chi nhánh: backend Spring Boot phân quyền bốn vai trò kiểm ở mọi request, JWT ngắn hạn kèm refresh token xoay vòng, tồn kho an toàn trước tranh chấp nhờ khoá hàng có thứ tự, thanh toán nhiều hình thức có đối soát tự động; dữ liệu trên PostgreSQL với ràng buộc ở mức database; giao diện thuần HTML/CSS/JS qua nginx; toàn bộ đóng gói bằng Docker Compose và có 903 test tự động."

---

## F. Bảng tra nhanh

| Chủ đề | Giá trị | Ghi chú |
|---|---|---|
| Access token | 30 phút, HS256 | `app.jwt.access-token-ttl` |
| Refresh token | 7 ngày, lưu Redis dạng SHA-256, dùng một lần | xoay vòng bằng `GETDEL` |
| Khoá đăng nhập | 5 lần sai / 15 phút → khoá 15 phút | theo tài khoản; đăng ký, refresh giới hạn theo IP |
| Phân trang | mặc định 20, tối đa 100 | |
| Upload ảnh | 5 MB / file, 6 MB / request | |
| Phí giao mặc định | 30.000đ, ADMIN đặt phí riêng từng tỉnh | nhận tại cửa hàng miễn phí |
| Trả góp | đơn từ 3.000.000đ, 3 / 6 / 9 / 12 tháng | đối tác mô phỏng |
| Trả hàng | trong 7 ngày | hoàn đúng số đã trả |
| Điểm | 1 điểm / 10.000đ × hệ số hạng; dùng tối đa 10% | 1 điểm = 1.000đ |
| Hạng | Bạc 50 triệu / Vàng 150 triệu / Kim cương 300 triệu | ADMIN chỉnh được |
| Hoa hồng | 1% tổng đơn | `SALES_COMMISSION_RATE` |
| Email theo dõi đơn | mã ngẫu nhiên 64 ký tự | không cần đăng nhập |
| Tác vụ nền | cảnh báo có hàng mỗi 10 phút; báo giảm giá yêu thích mỗi giờ | `@Scheduled` |
| Chờ AI | 3 giây (khuyến nghị), 240 giây (chatbot) | quá hạn → dự phòng |
| Test backend | 903 đạt (133 lớp) | database `techshopping_test` |

---

## G. Câu hỏi về chức năng và luồng dữ liệu (hội đồng hỏi "nó chạy thế nào")

Phần này đóng vai hội đồng khó tính, hỏi theo từng **chức năng**: chức năng đó làm gì, dữ liệu đi qua những đâu, ai được làm, lỗi giữa chừng thì sao. Cách trả lời nên theo thứ tự: (1) ai bấm gì trên giao diện, (2) gọi API nào, (3) backend kiểm gì và ghi gì vào bảng nào, (4) việc phụ (email, thông báo, cache) chạy lúc nào, (5) nếu lỗi giữa chừng thì còn lại gì.

> Các câu dưới lấy từ [readme.md](readme.md) mục 3–4 và từ mã nguồn (`OrderServiceImpl`, `OrderStockLifecycle`, `OrderPaymentLifecycle`, `BankTransactionServiceImpl`, `CardPaymentServiceImpl`, `AfterSalesServiceImpl`). Tên bảng / tên lớp chỉ dùng khi đã mở file nguồn kiểm lại; chỗ nào em không chắc thì nói "em xin phép mở mã nguồn" thay vì đoán.

### G0. Mẫu trả lời "dữ liệu đi qua đâu" (học thuộc một luồng làm khuôn)

```
Khách bấm "Đặt hàng"
  → frontend: POST /api/v1/orders (kèm access token)  [qua nginx]
  → backend: kiểm quyền (CUSTOMER) → khoá giỏ hàng (SELECT … FOR UPDATE) → kiểm từng dòng còn bán được
  → tạo đơn PENDING, gán chi nhánh (chưa trừ kho)
  → tính tiền trên server: tổng hàng → giảm combo → voucher → điểm → cộng phí giao
  → lưu đơn + ghi lượt dùng voucher + ghi điểm đã dùng + ghi lịch sử trạng thái + tạo bản ghi thanh toán
  → ghi hành vi PURCHASE cho khuyến nghị → xoá các dòng trong giỏ    (tất cả trong MỘT giao dịch)
  → sau khi giao dịch commit: phát sự kiện → gửi email "đã đặt" ở luồng riêng
  → trả đơn về giao diện
```

**Q110. Khi khách bấm "Đặt hàng", chuyện gì xảy ra từng bước?**
Giao diện gọi `POST /orders`. Backend chạy **một giao dịch**: (1) nạp khách và kiểm hình thức thanh toán hợp lệ; (2) kiểm kiểu nhận hàng (giao tận nhà cần địa chỉ, nhận tại cửa hàng cần chọn cửa hàng); (3) khoá giỏ hàng của khách bằng `SELECT … FOR UPDATE`; (4) kiểm mọi dòng còn bán được; (5) tạo đơn `PENDING`, gán chi nhánh; (6) chụp từng dòng thành `order_items` (giá lúc đặt); (7) tính giảm: combo → voucher → điểm; (8) cộng phí giao; (9) kiểm điều kiện thanh toán (ví dụ trả góp từ 3.000.000đ); (10) lưu đơn, ghi lượt dùng voucher, ghi điểm đã dùng, ghi lịch sử trạng thái, tạo bản ghi thanh toán / hồ sơ trả góp; (11) ghi hành vi mua cho phần khuyến nghị; (12) xoá giỏ. Một bước lỗi thì cả giao dịch lui lại, không có đơn nửa chừng.

**Q111. Đặt hàng có trừ kho ngay không?**
**Không.** Đặt hàng chỉ **chọn chi nhánh** (kiểm đủ hàng tại thời điểm đặt), kho chỉ bị trừ khi nhân viên **xác nhận đơn** (`CONFIRMED`). Lý do: đơn chuyển khoản / thẻ / trả góp có thể không bao giờ được trả; trừ kho sớm sẽ giữ hàng của khách không trả tiền. Đổi lại: giữa lúc đặt và lúc xác nhận, hàng có thể bị đơn khác lấy mất, khi đó xác nhận trả lỗi `INSUFFICIENT_STOCK` kèm danh sách dòng thiếu và ADMIN đổi chi nhánh xử lý.

**Q112. Hai người cùng đặt chiếc máy cuối cùng thì sao?**
Cả hai đều đặt được (đặt không trừ kho). Khi nhân viên xác nhận, khoá hàng tồn kho (`FOR UPDATE`, sắp theo mã phiên bản) làm hai lần xác nhận **xếp hàng**: đơn xác nhận trước trừ kho, đơn sau thấy không đủ nên nhận lỗi `INSUFFICIENT_STOCK` và vẫn ở `PENDING` để đổi chi nhánh hoặc huỷ. Điểm yếu cần nói thẳng: khách thứ hai chỉ biết hết hàng ở bước xác nhận chứ không phải lúc đặt.

**Q113. Khách bấm "Đặt hàng" hai lần liên tiếp (hoặc mạng chậm bấm lại) có ra hai đơn không?**
Không. Giỏ bị khoá khi đặt; lần gửi thứ hai phải chờ rồi thấy giỏ đã rỗng nên báo giỏ trống. Đây chính là lý do khoá giỏ ngay đầu giao dịch.

**Q114. Giá do ai quyết định, tại sao không tin giá từ trình duyệt?**
Do **server**. Request đặt hàng không mang giá; server đọc giỏ, tính lại giá từng phiên bản (lấy thấp hơn giữa giá giảm thủ công và khuyến mãi đang chạy), rồi áp combo, voucher, điểm. Nếu tin giá từ trình duyệt thì khách sửa request là mua 1đ. Đơn đã đặt **giữ nguyên giá** dù sau đó khuyến mãi đổi.

**Q115. Thứ tự giảm giá là gì và vì sao?**
Khuyến mãi sản phẩm → combo → voucher → điểm; phí giao tính riêng, không bị giảm. Voucher tính % trên giá đã khuyến mãi (không giảm phí ship); điểm tính sau voucher, tối đa 10% phần hàng còn lại. Thứ tự cố định để cùng một giỏ luôn ra cùng một số và để các mức trần (10% điểm, mức giảm tối đa của voucher) có nghĩa rõ ràng.

**Q116. Giỏ hàng lưu ở đâu? Khách chưa đăng nhập có giỏ không?**
Giỏ lưu **trên server theo tài khoản** (không phải localStorage), nên đổi máy vẫn còn. Đặt hàng, giỏ, thanh toán yêu cầu đăng nhập. Điểm cần nói: khách vãng lai không có giỏ trên server; "sản phẩm đã xem" thì lưu ở trình duyệt.

**Q117. Giỏ có sản phẩm bị ngừng bán hoặc hết hàng giữa chừng thì sao?**
Khi đặt, mỗi dòng được kiểm `isPurchasable`; còn dòng không mua được thì đặt bị từ chối kèm danh sách mã phiên bản, khách phải bỏ các dòng đó. Nút "Mua lại" ở lịch sử đơn thêm sản phẩm với **giá hiện tại** và báo sản phẩm nào không còn bán.

**Q118. Đơn có những trạng thái nào, ai được chuyển?**
`PENDING → CONFIRMED → SHIPPING → DELIVERED`, và `CANCELLED` từ `PENDING` hoặc `CONFIRMED`. Khách chỉ tự huỷ khi `PENDING`. Nhân viên / quản lý chi nhánh xử lý; ADMIN chỉ xem và điều phối (đổi chi nhánh của đơn đang chờ). Mọi lần đổi trạng thái đi qua **một điểm ghi** `order_status_history`, nơi đó cũng phát sự kiện gửi email.

**Q119. Có thể xác nhận đơn khi khách chưa trả tiền không?**
Tuỳ hình thức: **COD** xác nhận được ngay (tiền thu khi giao). **Chuyển khoản / thẻ**: bắt buộc khoản thanh toán đã `PAID`, nếu chưa thì lỗi `PAYMENT_REQUIRED`. **Trả góp**: hồ sơ phải được đối tác duyệt (`APPROVED` hoặc `SETTLED`), nếu không thì `INSTALLMENT_NOT_APPROVED`.

**Q120. Huỷ đơn thì hàng, tiền, voucher, điểm đi đâu?**
- **Kho:** chỉ đơn đã `CONFIRMED` mới có trừ kho; huỷ thì hoàn **đúng những gì đã trừ** (đọc lại các dòng `OUT` trong sổ kho, ghi dòng `RETURN`), về đúng chi nhánh đã trừ.
- **Tiền:** khoản chờ trả thì chuyển `CANCELLED` (và đóng phiên Stripe nếu có); khoản đã trả thì chuyển `REFUND_PENDING` chờ hoàn; trả góp chưa được đối tác chuyển tiền thì chỉ `CANCELLED` và rút hồ sơ khỏi đối tác.
- **Voucher:** trả lại lượt dùng.
- **Điểm:** hoàn điểm đã dùng; nếu đơn đã trả tiền thì trừ lại điểm đã tích và chi tiêu đã cộng.
- **Email:** gửi mail "đã huỷ".

**Q121. Sau khi giao, tiền COD vào hệ thống lúc nào?**
Khi đơn sang `DELIVERED`, nếu là COD và khoản thanh toán đang `PENDING` thì chuyển `PAID`, ghi người xác nhận và giờ, đồng thời **tích điểm** (điểm của đơn COD chỉ tính lúc giao). Đơn chuyển khoản / thẻ / trả góp đã tích điểm từ lúc được xác nhận đã trả.

**Q122. Đơn giao tận nhà được gán chi nhánh nào, nếu không chi nhánh nào đủ cả đơn?**
Chọn chi nhánh **khớp địa chỉ giao nhất (theo quận / thành phố, xem Q123) mà còn đủ hàng cho cả đơn** (`NearestStoreResolver`). Không chi nhánh đang mở nào đủ cả đơn thì đặt hàng bị từ chối `OUT_OF_STOCK` kèm các dòng thiếu; hệ thống **không tách một đơn thành nhiều đơn**. Hạn chế cần nêu: một giỏ nhiều món mà mỗi chi nhánh chỉ có một phần thì khách phải bỏ bớt món.

**Q123. "Gần nhất" được tính bằng gì, có dùng bản đồ không?**
**Không dùng bản đồ hay khoảng cách thật.** Dự án không có dịch vụ bản đồ (giống thanh toán, phần này là mô phỏng), nên "gần nhất" là **so khớp chữ** của địa chỉ giao với quận / thành phố của chi nhánh (`NearestStoreResolver`): địa chỉ nêu cả quận và thành phố của chi nhánh = 3 điểm, chỉ quận = 2, chỉ thành phố = 1. So sánh không dấu, không phân biệt hoa thường, khớp **nguyên từ** ("Quận 1" không khớp "Quận 10"), có mở rộng viết tắt (Q.1 / Q1, TP, HCM / TPHCM / Sài Gòn → Hồ Chí Minh, HN → Hà Nội). Hoà điểm thì chọn chi nhánh **còn nhiều hàng hơn** của các phiên bản trong đơn, rồi tới chi nhánh có mã nhỏ nhất. Chỉ xét các chi nhánh **đang mở và đủ hàng cho cả đơn**.
Điểm yếu cần nói thẳng: địa chỉ viết sai chính tả hoặc không nêu quận thì điểm bằng 0 và đơn rơi về chi nhánh theo tồn kho / mã nhỏ nhất, không phải chi nhánh thật sự gần. ADMIN đổi được chi nhánh của đơn `PENDING`. Hướng nâng cấp: dùng API địa chỉ / bản đồ để lấy toạ độ và tính khoảng cách.

**Q123b. Vậy nói "gần nhất" trong báo cáo có đúng không?**
Nên diễn đạt chính xác hơn là "**chi nhánh khớp địa chỉ giao nhất (theo quận / thành phố) và còn đủ hàng**". Nếu hội đồng hỏi về khoảng cách thực tế thì trả lời: đây là xấp xỉ theo khu vực hành chính, chưa dùng toạ độ.

**Q124. Khách đổi ý ở trang thanh toán QR, bấm Back, có mất giỏ không?**
Không. Đơn chuyển khoản / thẻ chưa trả có nút **Huỷ thanh toán**: đơn bị huỷ, voucher trả lượt, và **đúng các sản phẩm của đơn quay lại giỏ**. Nếu khách bấm Back, giỏ và trang đặt hàng nhắc "Đơn DH… đang chờ thanh toán" với hai lựa chọn: tiếp tục thanh toán hoặc huỷ đơn lấy lại giỏ.

**Q125. Đơn chuyển khoản treo mãi không trả thì sao?**
Đơn nằm `PENDING` với khoản thanh toán `PENDING`; khách tự huỷ được, nhân viên cũng huỷ được. Điểm yếu cần nói thẳng: hệ thống **chưa có tác vụ tự huỷ** đơn quá hạn thanh toán (em đã kiểm mã: chỉ có hai tác vụ `@Scheduled`, là cảnh báo có hàng mỗi 10 phút và báo giảm giá yêu thích mỗi giờ). Trang QR có đếm ngược hạn nhưng đó chỉ là phần hiển thị; đơn treo thì khách hoặc nhân viên huỷ tay. Hướng cải tiến: thêm tác vụ định kỳ huỷ đơn chuyển khoản / thẻ `PENDING` quá N giờ (trả voucher, điểm và sản phẩm về giỏ như nút Huỷ thanh toán).

### G1. Tài khoản và đăng nhập

**Q126. Đăng ký, đăng nhập đi qua những đâu?**
Giao diện → `POST /auth/register` hoặc `/auth/login` → backend băm / kiểm mật khẩu, kiểm khoá đăng nhập (Redis đếm lần sai) → trả access token (JWT 30 phút) + refresh token (7 ngày, **lưu băm SHA-256 trong Redis**, dùng một lần). Mỗi request sau đó mang access token; hết hạn thì giao diện gọi refresh, token cũ bị `GETDEL` nên không dùng lại được.

**Q127. Vì sao quyền kiểm ở backend và đọc từ database chứ không tin vai trò trong token?**
Vì đổi vai trò, chuyển chi nhánh, khoá tài khoản phải có hiệu lực ngay, trong khi JWT còn hạn tới 30 phút. Backend đọc vai trò và chi nhánh được gán từ database ở mọi request, và các thao tác nhạy cảm (đổi vai trò, chuyển chi nhánh, cho nghỉ, khoá) còn **thu hồi phiên** của người đó.

**Q128. Quên mật khẩu hoạt động thế nào, có lộ thông tin không?**
Khách nhập email → hệ thống gửi email chứa liên kết đặt lại, **hạn 30 phút, dùng một lần**; đặt lại xong thì **kết thúc mọi phiên đang đăng nhập**. Token ngẫu nhiên, **chỉ lưu bản băm SHA-256 trong Redis** với hạn 30 phút (không nằm trong database nên lộ database cũng không lộ token); yêu cầu mới thì token cũ bị xoá. Chống liệt kê tài khoản: hàm yêu cầu **luôn trả về như nhau** dù email có tồn tại, bị khoá hay vượt giới hạn (lý do bỏ qua chỉ ghi vào nhật ký email), và email gửi ở luồng riêng nên thời gian phản hồi không lộ gì. Có giới hạn số yêu cầu mỗi giờ cho mỗi email. **Chỉ tài khoản khách** tự đặt lại được; tài khoản nhân sự phải xin mật khẩu từ quản lý.

**Q129. Đăng nhập bằng Google đi qua đâu, ai xác minh?**
Trình duyệt lấy `credential` (ID token) từ Google → gửi lên backend → **backend xác minh chữ ký RS256 bằng khoá công khai của Google, kiểm issuer, audience và hạn** (không tin giao diện). Chỉ khi email do Google **đã xác minh** thì mới gắn vào tài khoản cùng email hoặc tạo tài khoản khách mới. Tài khoản nhân sự (STAFF, BRANCH_MANAGER, ADMIN) **không dùng được Google**.

**Q130. Nếu ai đó tạo sẵn tài khoản bằng email của người khác rồi người thật đăng nhập Google?**
Vì Google chỉ được gắn khi email đã được Google xác minh, người thật đăng nhập bằng Google sẽ vào chính tài khoản mang email đó. Điểm yếu cần nói thẳng: **đăng ký thường không bắt xác minh email** (em đã kiểm mã: chỉ luồng Google kiểm `emailVerified`). Nên nếu kẻ xấu đăng ký trước bằng email của người khác, rồi người thật đăng nhập Google bằng email đó, họ vào đúng tài khoản ấy và kẻ xấu vẫn dùng được mật khẩu đã đặt. Hướng sửa: gửi email xác minh lúc đăng ký, hoặc khi gắn Google thì buộc đặt lại mật khẩu.

**Q131. Tài khoản nhân viên được tạo thế nào?**
Do ADMIN hoặc Quản lý chi nhánh tuyển (không tự đăng ký). Mật khẩu là **mật khẩu tạm**: phải đổi ở lần đăng nhập đầu và hết hạn sau 7 ngày; tạo ADMIN thì mật khẩu tạm là chuỗi ngẫu nhiên hiện **đúng một lần**, kèm bước gõ lại tên đăng nhập để xác nhận. Hệ thống **không bao giờ** tắt hay xoá ADMIN cuối cùng.

**Q132. Một người vừa là khách vừa là nhân viên được không?**
Không. Mỗi tài khoản nội bộ có **đúng một** vai trò và không bao giờ đồng thời là khách hàng.

### G2. Sản phẩm, tìm kiếm, so sánh, yêu thích

**Q133. Một "sản phẩm" và một "phiên bản" khác nhau thế nào, giá và tồn kho nằm ở đâu?**
Sản phẩm là mặt hàng chung (tên, thương hiệu, danh mục, mô tả, thông số); **phiên bản** (dung lượng / RAM / màu) mới là đơn vị có **giá, tồn kho, giá vốn**. Giỏ, đơn, tồn kho, phiếu nhập đều theo mã phiên bản. Thẻ sản phẩm hiện nút phiên bản và đổi giá theo phiên bản.

**Q134. Bộ lọc thông số (RAM, chip, CPU…) lấy dữ liệu từ đâu?**
Từ bảng thông số theo danh mục (thuộc tính và giá trị thuộc tính), ADMIN khai báo khi thêm sản phẩm. Lọc theo "nhu cầu" (gaming, học tập – văn phòng, đồ hoạ) dùng bảng nhu cầu gắn với sản phẩm. Điểm yếu: chất lượng lọc phụ thuộc dữ liệu thông số được nhập đầy đủ; sản phẩm thiếu thông số sẽ không hiện khi lọc.

**Q135. Tìm kiếm sản phẩm hoạt động thế nào?**
Tìm theo từ khoá trên tên / thương hiệu kết hợp bộ lọc danh mục, hãng, khoảng giá, có phân trang. Đây là tìm kiếm văn bản của database, **không phải** tìm ngữ nghĩa; tìm theo ý ("máy chơi game dưới 20 triệu") là việc của **trợ lý AI** (RAG + công cụ).

**Q136. Trang chi tiết sản phẩm được cache, vậy giá và tồn kho có bị cũ không?**
Redis cache các dữ liệu đọc nhiều (danh mục, thương hiệu, trang chi tiết, báo cáo) và **tự xoá khi dữ liệu liên quan đổi**. **Tồn kho luôn đọc mới**, không cache. Redis lỗi thì đọc thẳng database. Rủi ro: khuyến mãi tới giờ bắt đầu / kết thúc thì giá hiển thị phụ thuộc cách khoá cache gắn với thời gian; nên mở lại phần cache khuyến mãi nếu hội đồng hỏi.

**Q137. So sánh sản phẩm: tối đa mấy sản phẩm, dữ liệu lấy đâu?**
Tối đa **4 sản phẩm cùng danh mục**; bảng so sánh lấy giá, thương hiệu, đánh giá, bảo hành, tồn kho và từng thông số, tô nổi dòng khác nhau, có chế độ chỉ hiện điểm khác nhau. Giới hạn cùng danh mục vì khác danh mục không có thông số chung để so.

**Q138. Danh sách yêu thích và email báo giảm giá chạy thế nào?**
Khi khách thả tim, hệ thống lưu sản phẩm và **mốc giá lúc đó**. **Mỗi giờ** một tác vụ định kỳ so giá bán hiện tại (đã tính khuyến mãi) với mốc: thấp hơn thì gom các sản phẩm giảm của cùng một khách vào **một email** rồi hạ mốc xuống; giá tăng lại thì nâng mốc lên để lần giảm sau lại được báo. Email dùng chung đường gửi, giới hạn và nhật ký với email đơn hàng.

**Q139. "Báo khi có hàng" hoạt động thế nào?**
Phiên bản hết hàng ở **mọi** chi nhánh có nút đăng ký; một tác vụ chạy **mỗi 10 phút** kiểm phiên bản đã có hàng lại và gửi **một** email cho người đăng ký.

**Q140. Sản phẩm đã xem lưu ở đâu, có đồng bộ giữa các máy không?**
Lưu **trên trình duyệt**, tối đa 10 sản phẩm, hiện giá mới nhất khi mở lại; **không đồng bộ** giữa các máy. Còn hành vi xem / bấm dùng cho khuyến nghị thì được gửi về server khi khách đã đăng nhập.

### G3. Khuyến mãi, combo, voucher

**Q141. Khuyến mãi theo thời gian được áp thế nào, có chồng nhiều chương trình không?**
Chương trình có thời gian bắt đầu / kết thúc, giảm theo phần trăm hoặc số tiền, có thể đặt mức riêng cho từng sản phẩm. Khi tính giá, hệ thống lấy **giá thấp hơn** giữa giá giảm thủ công và giá khuyến mãi đang chạy, không cộng dồn nhiều lớp. Giỏ hiển thị tên khuyến mãi đang áp.

**Q142. Combo mua kèm hoạt động thế nào, dữ liệu đi đâu?**
ADMIN tạo combo: một sản phẩm chính + các món kèm, mỗi món có mức giảm riêng, có thời hạn và bật / tạm dừng. Giỏ đủ món thì **tự giảm** (kể cả thêm riêng lẻ); bỏ sản phẩm chính thì món kèm về giá thường. Khi đặt đơn, phần giảm được chia vào từng dòng (`comboDiscount`) và ghi các combo đã áp vào đơn; chi tiết đơn hiện nhãn combo và dòng "Giảm combo", báo cáo doanh thu có bảng theo combo. Mỗi sản phẩm chính chỉ cho giảm **một món kèm cùng loại**.

**Q143. Voucher kiểm những điều kiện nào, kiểm ở đâu?**
Ở backend khi đặt đơn: mã còn hiệu lực, đơn tối thiểu, phạm vi (toàn bộ hoặc theo danh mục), tổng lượt, **lượt mỗi khách**; giảm % có **mức giảm tối đa**; tính trên giá đã khuyến mãi, không giảm phí ship. Giao diện chỉ hiện gợi ý (mã chưa đủ điều kiện có lý do). Lượt dùng được ghi cùng giao dịch đặt đơn (`recordUse`); đơn huỷ trước khi giao thì trả lại lượt (`releaseFor`).

**Q144. Hai khách cùng dùng voucher chỉ còn 1 lượt thì sao?**
Không vượt được. `applyToOrder` **khoá dòng voucher** (`SELECT … FOR UPDATE`, `findByIdForUpdate`) rồi mới kiểm điều kiện và tăng `usedCount`, nên hai giao dịch đặt hàng cùng mã **xếp hàng**: người đến sau thấy hết lượt và nhận lỗi `VOUCHER_NOT_APPLICABLE`. Lượt mỗi khách đếm theo các lần dùng chưa được trả (`releasedAt` rỗng). Cùng kiểu khoá bi quan với tồn kho (Q30).

**Q145. Phí giao hàng tính thế nào?**
Mặc định **30.000đ cho mọi đơn giao tận nhà** (không còn ngưỡng miễn phí); ADMIN đặt phí riêng cho **từng tỉnh / thành** (0đ = miễn phí tỉnh đó); nhận tại cửa hàng miễn phí. Trang thanh toán hiện đúng phí ngay khi khách chọn tỉnh / thành, và server tính lại khi đặt.

### G4. Thanh toán

**Q146. COD hoạt động thế nào?**
Đơn tạo với khoản thanh toán `PENDING`; nhân viên giao hàng thu tiền; khi đơn sang `DELIVERED`, khoản thanh toán chuyển `PAID` (ghi người xác nhận) và điểm được tích. Phiếu giao hàng in ra có **số tiền cần thu**.

**Q147. Chuyển khoản VietQR: dữ liệu đi từ ngân hàng về đơn qua đâu?**
```
Khách quét QR (nội dung = mã đơn DH + 8 số)
  → ngân hàng / dịch vụ trung gian gọi webhook của cửa hàng (định dạng kiểu SePay, kèm khoá bí mật)
  → backend: chỉ nhận giao dịch tiền VÀO; bỏ qua nếu mã giao dịch đã có (chống gửi lặp)
  → kiểm số tài khoản nhận đúng của cửa hàng; đọc mã đơn trong nội dung
  → khoá đơn (FOR UPDATE); kiểm: đơn dùng chuyển khoản, đang chờ, ĐÚNG số tiền
  → khớp: khoản thanh toán thành PAID, giao dịch MATCHED, phát mail "đã nhận thanh toán"
  → không khớp: giao dịch giữ ở trang Đối soát (REVIEW / UNMATCHED) để ADMIN gán hoặc bỏ qua
```
Tiền về **một** tài khoản của công ty; doanh thu theo chi nhánh vẫn tính từ đơn đã giao.

**Q148. Khách chuyển thiếu / thừa tiền, hoặc ghi sai nội dung thì sao?**
Hệ thống **không tự xác nhận**: giao dịch được lưu với trạng thái cần xem xét và lý do (ví dụ "Số tiền chuyển X khác số tiền của đơn Y", "Nội dung chuyển khoản không có mã đơn hàng", "đơn đã thanh toán trước đó (có thể chuyển thừa)", "đơn đã huỷ cần hoàn tiền"). ADMIN gán thủ công vào đơn (có thể chấp nhận số tiền khác, kèm lý do) hoặc bỏ qua (bắt buộc ghi lý do); mọi thao tác ghi nhật ký.

**Q149. Webhook bị gửi lặp hoặc bị giả mạo thì sao?**
Lặp: mỗi giao dịch có mã ngoài (`externalId`), nếu đã có thì bỏ qua và trả OK (idempotent). Giả mạo: webhook xác thực bằng **khoá bí mật**; giao dịch có số tài khoản không phải của cửa hàng bị xếp `UNMATCHED`. Giới hạn: ở chế độ trình diễn có ô "giả lập ngân hàng báo tiền" và tự xác nhận sau một phút; phải **tắt** khi chạy thật (em đã nêu ở Q107).

**Q150. Thanh toán thẻ Stripe: dữ liệu đi qua đâu?**
```
Đặt đơn xong → giao diện gọi tạo phiên Checkout → backend tạo phiên Stripe (VND, mã đơn) hoặc dùng lại phiên còn mở
  → khách sang trang của Stripe, nhập thẻ (Stripe giữ dữ liệu thẻ, hệ thống không thấy số thẻ)
  → Stripe đưa khách về trang thanh toán của cửa hàng (địa chỉ phải thuộc nguồn được phép)
  → backend HỎI LẠI Stripe phiên đã trả chưa (chạy được cả khi không có webhook, ví dụ máy cá nhân)
  → nếu web công khai: webhook Stripe (kiểm chữ ký, chống gửi lại sau 5 phút) xác nhận cả khi khách đóng trình duyệt
  → chỉ ghi PAID khi đúng số tiền và đơn vị tiền
```
Đơn bị huỷ thì phiên Stripe bị đóng; nếu tiền vẫn về thì khoản chuyển sang chờ hoàn tiền. Hình thức này chỉ dùng **khoá thử** (thẻ 4242…, không trừ tiền thật) vì Stripe không mở tài khoản người bán ở Việt Nam; không có khoá thì hình thức bị ẩn.

**Q151. Vì sao không tin trang "thành công" mà Stripe chuyển về?**
Vì địa chỉ đó khách sửa được. Backend phải **hỏi Stripe** phiên đã trả chưa và kiểm đúng số tiền / đơn vị rồi mới ghi `PAID`; webhook thêm lớp kiểm chữ ký.

**Q152. Trả góp 0%: luồng từ đặt hàng đến nhận tiền?**
Khách chọn đối tác (thẻ tín dụng kèm ngân hàng phát hành, hoặc công ty tài chính chỉ cần CCCD) và kỳ hạn (3 / 6 / 9 / 12 tháng, mỗi đối tác có khoảng giá trị đơn riêng; đơn từ 3.000.000đ) → hệ thống tạo hồ sơ trả góp `PENDING_APPROVAL` và gửi đối tác qua cổng chung → đối tác trả kết quả bằng webhook: **duyệt** thì đơn coi như đã thanh toán, cửa hàng mới được xác nhận; **từ chối** thì khách gửi cho đối tác khác hoặc đổi cách thanh toán → giao hàng xong, đối tác chuyển tiền, nhân viên ghi nhận (`SETTLED`). Cửa hàng chịu **phí đối tác** (phần trăm giá trị đơn theo kỳ hạn, chốt lúc duyệt) và nhận số còn lại. Đối tác trong đồ án là **mô phỏng**, cổng chung giúp thay bằng đối tác thật.

**Q153. Đơn trả góp bị huỷ sau khi đối tác đã duyệt thì sao?**
Hồ sơ chuyển `CANCELLED` và được **rút khỏi đối tác**. Chỉ khi đối tác **đã chuyển tiền** (`SETTLED`) cửa hàng mới nợ khoản hoàn (`REFUND_PENDING`); chưa chuyển thì không có tiền để hoàn.

**Q154. Hoàn tiền thực hiện thế nào, hệ thống có tự chuyển tiền không?**
Không tự chuyển. Khoản thanh toán sang `REFUND_PENDING`; nhân viên hoàn tiền ngoài hệ thống (khách có thể gửi tài khoản nhận hoàn khi huỷ) rồi bấm **xác nhận đã hoàn**, hệ thống ghi người làm và giờ. Hệ thống quản lý **trạng thái và sổ sách** chứ không kết nối ngân hàng để chi tiền.

**Q155. Một đơn có thể có nhiều khoản thanh toán không?**
Đơn có một khoản thanh toán chính; riêng trả góp có thêm hồ sơ trả góp gắn với đơn (truy vấn tách khoản chính bằng điều kiện `installmentPayment` rỗng). Không hỗ trợ thanh toán chia nhiều phương thức cho một đơn.

### G5. Tồn kho, nhập hàng, chuyển kho

**Q156. Tồn kho được tổ chức thế nào?**
Mỗi **chi nhánh có tồn kho riêng theo từng phiên bản**; mọi biến động ghi vào **sổ kho** (loại: nhập, xuất theo đơn, hoàn lại, chuyển đi / chuyển đến, kèm mã đơn hoặc mã phiếu và người làm). Nhờ sổ kho, huỷ đơn hoàn đúng số đã trừ và có thể đối chiếu lại tồn.

**Q157. Nhập hàng và giá vốn tính thế nào?**
Nhân viên lập **phiếu nhập** nhiều dòng cho chi nhánh mình (nhà cung cấp, phiên bản, số lượng, giá nhập). Phiếu **nháp** sửa / huỷ tự do; khi **hoàn tất** mới cộng tồn kho, ghi sổ kho kèm mã phiếu và cập nhật **giá vốn bình quân gia quyền** của phiên bản (tính trên tồn kho của mọi chi nhánh). Khi đơn được xác nhận, **giá vốn của từng dòng được chốt** vào dòng đơn để báo cáo lợi nhuận không thay đổi về sau.

**Q158. Vì sao chốt giá vốn lúc xác nhận chứ không tính lúc xem báo cáo?**
Vì giá vốn bình quân đổi sau mỗi lần nhập; nếu tính lúc xem báo cáo thì lợi nhuận của đơn cũ thay đổi theo từng phiếu nhập mới. Chốt lúc xác nhận cho số **bất biến**. Đổi lại: đơn xác nhận trước khi có giá vốn thì thiếu giá vốn, nên báo cáo nêu rõ **số sản phẩm chưa có giá vốn** và lợi nhuận chỉ tính trên phần đã biết.

**Q159. Chuyển kho giữa hai chi nhánh đi qua những bước nào?**
Chi nhánh gửi lập phiếu (nháp chỉ chi nhánh gửi thấy) → **gửi hàng**: tồn kho chi nhánh gửi **giảm ngay** (không đủ hàng thì không gửi và báo từng dòng thiếu) → chi nhánh nhận **xác nhận nhận hàng**: tồn kho của họ tăng. Huỷ phiếu đang chuyển thì hàng **về lại chi nhánh gửi**. Mọi bước ghi sổ kho với loại chuyển đi / chuyển đến (không tính là hàng nhập, nên không làm sai giá vốn).

**Q160. Hàng đang "trên đường" chuyển kho nằm ở đâu?**
Đã trừ khỏi chi nhánh gửi và chưa cộng vào chi nhánh nhận, tức nằm ở trạng thái phiếu **đang chuyển**; trong thời gian đó không chi nhánh nào bán được. Đây là đánh đổi chấp nhận để không bán trùng.

**Q161. Nhập sản phẩm từ Excel có an toàn không?**
Có bước **kiểm trước toàn bộ file**; nếu có lỗi thì **không ghi gì cả** (tất cả hoặc không), nên không có chuyện nhập được nửa file. Trang Tồn kho cũng có nhập kho từ Excel; trước khi khẳng định cùng cơ chế "tất cả hoặc không" cho phần này, nên mở `service/excel` kiểm lại.

**Q162. Cảnh báo sắp hết hàng gửi cho ai, lúc nào?**
Khi xác nhận đơn trừ kho, hệ thống kiểm mức trước / sau và tạo **thông báo nội bộ** (chuông ở thanh trên) tới đúng nhân viên của chi nhánh đó hoặc nhóm chung; mỗi người có trạng thái đã đọc riêng. Cảnh báo sắp hết / hết hàng cũng hiện ở trang Tồn kho.

### G6. Hậu mãi (bảo hành, bảo trì, trả hàng)

**Q163. Bảo hành dựa trên dữ liệu nào?**
**Phiếu bảo hành** được sinh khi đơn **được giao**, theo số tháng bảo hành của sản phẩm. Khách chỉ gửi yêu cầu bảo hành khi **còn hạn** và chỉ với đơn của chính mình.

**Q164. Trả hàng hoàn tiền: luồng và điều kiện?**
Trong **7 ngày kể từ ngày giao** (so với `deliveredAt`; quá hạn bị từ chối với lý do rõ). Khách gửi yêu cầu kèm ảnh → nhân viên **duyệt** → **nhận hàng** (chọn món còn bán được để **cộng lại kho**) → **hoàn tiền**. Số hoàn là **đúng số khách đã trả** (sau voucher, điểm, combo), không phải giá niêm yết.

**Q165. Trả hàng thì điểm, voucher, combo xử lý ra sao?**
Điểm đã dùng được **hoàn lại** và điểm đã tích tương ứng **bị trừ**; số hoàn tiền tính theo số đã trả thực nên phần giảm combo / voucher không bị hoàn dư.

**Q166. Vì sao trả hàng phải chọn "món còn bán được" mới cộng lại kho?**
Hàng khách trả có thể hỏng hoặc đã mở; cộng thẳng vào kho sẽ bán lại hàng lỗi. Nhân viên kiểm từng món, món đạt mới nhập lại tồn.

**Q167. Bảo trì có mất phí không?**
Có thể mất phí (khác bảo hành). Yêu cầu có trạng thái, ghi chú xử lý và lý do từ chối; khách theo dõi ở trang "Yêu cầu dịch vụ".

### G7. Điểm tích luỹ và hạng thành viên

**Q168. Điểm được tích khi nào, tính thế nào?**
**1 điểm / 10.000đ tiền hàng thực trả**, nhân hệ số hạng, tích khi đơn **đã thanh toán**: chuyển khoản được xác nhận, thẻ đã trả, trả góp được duyệt; **COD thì khi giao**. Dùng: 1 điểm = 1.000đ, **tối đa 10%** giá trị hàng (tính sau voucher).

**Q169. Vì sao tích điểm theo "tiền thực trả" chứ không theo giá niêm yết?**
Để không thể "lách" bằng cách dùng voucher / điểm rồi vẫn tích điểm trên phần được giảm (vòng lặp tự tạo điểm). Phí giao không tính điểm.

**Q170. Hạng được xét thế nào, có bị hạ không?**
Theo **tổng chi tiêu** (Bạc 50 triệu, Vàng 150 triệu, Kim cương 300 triệu; ADMIN chỉnh được, hạ ngưỡng thì khách đủ điều kiện được nâng ngay). **Hạng đã đạt không bị hạ**, kể cả khi sau đó đơn bị huỷ / trả. Hệ quả cần nêu: có thể có khách giữ hạng dù chi tiêu thực giảm; đây là lựa chọn để tránh "đang là Vàng bỗng thành Bạc".

**Q171. Huỷ đơn đã trả tiền thì điểm xử lý thế nào?**
Hoàn điểm đã **dùng** cho khách và **trừ lại** điểm đã tích cùng khoản chi tiêu đã cộng của đơn đó.

### G8. Đánh giá, hỏi đáp, liên hệ, email, thông báo

**Q172. Ai được đánh giá, "Đã mua hàng" kiểm thế nào?**
Khách đã đăng nhập; nhãn "Đã mua hàng" và "Phân loại hàng" **suy ra từ đơn đã giao của chính người viết**, không do người viết tự khai. 1–5 sao, tối đa 5 ảnh, viết nhiều đánh giá cho một sản phẩm.

**Q173. Đánh giá giả, đánh giá xấu được xử lý thế nào?**
Đánh giá **hiện ngay** khi gửi (không duyệt trước) để khách thấy phản hồi tức thì; ADMIN **ẩn** đánh giá vi phạm kèm lý do (người viết thấy lý do) hoặc hiện lại, và điểm sản phẩm **tính lại ngay**. Điểm sản phẩm chỉ tính từ đánh giá thật. Điểm yếu: không duyệt trước nên đánh giá xấu có thể hiện trong thời gian chờ ADMIN xử lý.

**Q174. Mục "Hỏi đáp" khác đánh giá thế nào?**
Khách đã đăng nhập đặt câu hỏi (giới hạn mỗi ngày); câu hỏi chỉ hiện **công khai sau khi nhân viên trả lời**; nhân viên cũng ẩn được câu hỏi. Có thông báo nội bộ tới nhân viên khi có câu hỏi mới.

**Q175. Form liên hệ có bị spam được không?**
Có giới hạn số lần gửi **theo IP và theo email**; tin vào hộp "Liên hệ khách hàng" của nhân viên, có ghi chú xử lý và lý do từ chối.

**Q176. Email đơn hàng gửi thế nào để không làm hỏng đơn?**
Mọi đổi trạng thái đi qua một điểm ghi lịch sử, phát **sự kiện**; mail chỉ được dựng và gửi **sau khi giao dịch commit**, trên **luồng riêng**: đơn bị huỷ giao dịch thì không gửi mail, mail lỗi thì **không làm hỏng đơn**. Mỗi mail ghi vào `email_log` (đã gửi / thất bại / bỏ qua). Mail chỉ chứa mã đơn, sản phẩm, tiền, nơi nhận ở mức phường / tỉnh hoặc tên cửa hàng, **không có số điện thoại hay địa chỉ chi tiết**.

**Q177. Khách không đăng nhập vẫn xem được đơn qua email, vậy có lộ dữ liệu?**
Liên kết chứa **mã ngẫu nhiên 64 ký tự** (không đoán được), chỉ mở trang theo dõi công khai với **tiến trình và sản phẩm**, không có thông tin cá nhân. Ai có liên kết xem được: là đánh đổi để khách xem nhanh không cần đăng nhập.

**Q178. Có giới hạn gửi mail để tránh bị lợi dụng không?**
Có: một địa chỉ nhận tối đa vài chục mail mỗi giờ, để không ai bị làm phiền bằng cách nhập email của họ vào ô liên hệ khi đặt hàng.

**Q179. Thông báo nội bộ (chuông) đến đúng người bằng cách nào?**
Mỗi thông báo gắn với **chi nhánh** (hoặc chung); nhân viên chỉ thấy thông báo của chi nhánh mình và nhóm chung; mỗi người có trạng thái đã đọc riêng. Loại thông báo: đơn mới, đơn khách huỷ, hàng sắp hết, yêu cầu hậu mãi, phiếu chuyển kho, câu hỏi sản phẩm.

### G9. Phân quyền theo chức năng, báo cáo, nhật ký

**Q180. ADMIN có xử lý đơn hàng được không? Vì sao?**
**Không**, chỉ **xem và điều phối** (đổi chi nhánh xử lý của đơn đang chờ). Việc xử lý (xác nhận, giao, ghi nhận tiền, trả góp, hậu mãi, liên hệ) thuộc nhân viên và quản lý của chi nhánh. Lý do: **tách quyền** để người quản trị hệ thống không đồng thời là người chạm vào tiền / hàng của từng đơn.

**Q181. Nhân viên chi nhánh A có xem được đơn chi nhánh B không?**
Không. Backend lọc theo **chi nhánh được gán** của người gọi (đọc từ database) ở mọi truy vấn, không dựa vào việc giao diện ẩn nút. Kiểm tra bằng **ma trận quyền** (gọi hàng chục hành động bằng 5 kiểu người gọi và so với luật).

**Q182. Doanh thu nhân viên có xem được không?**
Không: STAFF không xem doanh thu; BRANCH_MANAGER xem doanh thu **chi nhánh mình**; ADMIN xem mọi chi nhánh.

**Q183. Doanh thu được tính từ đâu, theo ngày nào?**
Từ các đơn **đã giao** (doanh thu theo chi nhánh lấy từ đơn đã giao, kể cả khi tiền chuyển khoản về một tài khoản chung). Báo cáo theo chi nhánh, ngày, danh mục, phương thức thanh toán, nhân viên (kèm hoa hồng **1% tổng đơn**), top sản phẩm; xuất Excel. Có giá vốn hàng bán, lợi nhuận gộp, biên lợi nhuận.

**Q184. Hoa hồng nhân viên tính ra sao, có công bằng không?**
Ghi **lúc đơn được giao** (`SalesRecorder`), cho **nhân viên đã xác nhận đơn**, bằng **1% tổng tiền của đơn** (`app.sales.commission-rate`, mặc định 0,01), lưu trong `sales_records`. Điểm yếu cần nói thẳng: em không thấy mã đảo hoặc sửa hoa hồng khi đơn bị **trả hàng**, nên hoa hồng đã ghi không tự bị trừ (xem Q244).

**Q185. Nhật ký thao tác ghi những gì, có sửa được không?**
Mọi yêu cầu **ghi dữ liệu thành công** của nhân viên, quản lý và ADMIN thành một dòng: ai (tên, vai trò), lúc nào, làm gì, trên đối tượng nào, IP, **dữ liệu đã gửi (đã che mật khẩu, mã thẻ, CCCD, token)**. Yêu cầu bị từ chối / lỗi và các lần chỉ xem **không** để lại dòng. Chỉ ADMIN xem; nhật ký **chỉ thêm, không có thao tác sửa hay xoá**.

**Q186. Nhật ký có làm chậm yêu cầu không, và nếu ghi nhật ký lỗi thì thao tác có thành công không?**
Nhật ký ghi bởi một **bộ lọc chạy sau** controller (`AuditLogFilter`): thao tác chính đã xong, và chỉ ghi khi phản hồi là 2xx với yêu cầu POST / PUT / PATCH / DELETE của tài khoản nhân sự. Việc ghi là **đồng bộ** (thêm một lần ghi database cho mỗi yêu cầu ghi dữ liệu nên tốn thêm một chút thời gian) và có bắt lỗi: nếu ghi nhật ký lỗi thì **thao tác chính vẫn thành công** nhưng **dòng nhật ký bị mất**. Đây là điểm yếu cần nói thẳng: nhật ký ưu tiên không chặn nghiệp vụ nên không bảo đảm tuyệt đối "mọi thao tác đều có dấu vết". Hướng cải tiến: ghi trong cùng giao dịch với thao tác, hoặc dùng hàng đợi có thử lại.

**Q187. Đối soát chuyển khoản dùng để làm gì?**
Là **nhật ký tiền về**: mọi giao dịch ngân hàng gửi webhook được lưu (kể cả giao dịch lạ), với trạng thái khớp / cần xem / không khớp. Giúp phát hiện chuyển thừa, thiếu, sai nội dung, đơn đã huỷ mà vẫn nhận tiền; ADMIN gán thủ công hoặc bỏ qua có lý do.

### G10. Khuyến nghị và trợ lý AI (góc nhìn chức năng)

**Q188. Khuyến nghị "Gợi ý dành cho bạn" lấy dữ liệu từ đâu?**
Giao diện ghi **hành vi** (xem, bấm, thêm giỏ, mua, thích) về backend; backend lưu vào bảng hành vi và AI Service đọc bảng này để huấn luyện (mỗi ngày) và để tính gợi ý. Khi khách mở trang, giao diện gọi backend, backend gọi **AI Service** (có thời hạn chờ 3 giây); AI trả danh sách sản phẩm kèm **lý do**, backend kiểm sản phẩm còn bán rồi trả về. AI chậm hoặc ngừng thì backend dùng **danh sách dự phòng** để trang không trống.

**Q189. Khách mới chưa có hành vi được gợi ý gì?**
Được hỏi **bảng hỏi sở thích**: loại sản phẩm (bắt buộc), tầm giá, hãng, nhu cầu và mô tả thêm bằng chữ. Sau khi đăng ký / đăng nhập mà chưa có hành vi và chưa trả lời thì chuyển tới trang trả lời. Khách chưa đăng nhập vẫn trả lời được (lưu ở trình duyệt, gửi kèm yêu cầu). Phần mô tả tự do được **phân tích cục bộ, không gọi LLM**, hiện cho khách xác nhận những gì hệ thống hiểu; còn cụm chưa hiểu thì **không lưu** cho tới khi khách sửa.

**Q190. Nếu khách mô tả "RAM 16GB dưới 20 triệu" mà không có sản phẩm nào khớp thì sao?**
Hệ thống **không tự nới lỏng yêu cầu**; trả số lượng sản phẩm còn lại sau từng điều kiện (ví dụ "CPU i7: 3 → 1", "GPU RTX 4060: 1 → 0") để khách tự quay lại sửa. Nếu AI không sẵn sàng, backend trả **lỗi 503** thay vì đưa danh sách phổ biến không tuân theo yêu cầu.

**Q191. Mục "Mua kèm" và "Nâng cấp" trên trang sản phẩm khác nhau thế nào?**
**Mua kèm:** phụ kiện / sản phẩm thường mua cùng (luật cùng đơn, "khách mua A cũng mua B", quan hệ phụ kiện), có lọc tương thích (đúng đời máy, đúng cổng sạc). **Nâng cấp:** bản cao hơn cùng danh mục, giá cao hơn tối đa 30%, không kém ở thông số nào và tốt hơn ít nhất một thông số; mỗi thẻ có **lý do hiển thị**. Số liệu đo (nâng cấp chỉ 7% sản phẩm có gợi ý, mua kèm chưa hơn "bán chạy nhất") có trong `AI_Service/CauHoi.md`; **nên nói thẳng** thay vì để hội đồng tự phát hiện.

**Q192. Chatbot trả lời "đơn hàng của tôi đâu rồi" bằng dữ liệu nào, có xem được đơn người khác không?**
Chatbot gọi **công cụ** (tra đơn, giỏ, bảo hành…) bằng **chính token của khách**, nên backend vẫn kiểm quyền như một request bình thường; hỏi đơn của người khác thì backend trả 404 và công cụ trả `NOT_FOUND`. Khách chưa đăng nhập hỏi đơn / giỏ thì được mời đăng nhập. Việc **thêm giỏ hoặc huỷ đơn** luôn cần khách **bấm xác nhận**, mô hình không tự thực hiện.

**Q193. Chatbot bịa giá hoặc chính sách thì sao?**
Lời nhắc hệ thống yêu cầu chỉ dùng dữ liệu từ công cụ / RAG; **giá luôn lấy hiện tại từ backend**, chính sách lấy từ kho tri thức đã mã hoá (RAG). Có bộ kiểm 30 câu tự động (cụm từ bắt buộc / bị cấm + giám khảo LLM). Hạn chế: mô hình ngôn ngữ nhỏ chạy cục bộ nên đôi lúc trả lời chậm hoặc sai; chi tiết ở `AI_Service/CauHoi.md`.

**Q194. Lịch sử chat lưu ở đâu, ai xem được?**
Hội thoại được lưu để giữ ngữ cảnh; ADMIN có trang **Lịch sử chatbot** để theo dõi chất lượng. Có giới hạn số tin theo tài khoản và theo IP.

### G11. Câu hỏi tình huống ("nếu… thì sao?")

**Q195. Đang giữa lúc đặt hàng thì backend sập, có bị trừ tiền mà không có đơn không?**
Đặt đơn là **một giao dịch database**: sập giữa chừng thì lui lại, không có đơn nửa vời. Với thanh toán thẻ, đơn được tạo **trước**, rồi mới sang trang Stripe; nên không có chuyện trả tiền mà chưa có đơn, và nếu tiền về sau khi đơn bị huỷ thì khoản chuyển sang chờ hoàn tiền.

**Q196. Redis chết thì chức năng nào hỏng?**
Cache đọc thì **đọc thẳng database** (chậm hơn nhưng đúng). Nhưng **làm mới token** và **giới hạn tốc độ / khoá đăng nhập** phụ thuộc Redis nên refresh lỗi; khách phải đăng nhập lại khi access token hết hạn (đã nêu ở Q105).

**Q197. AI Service chết thì cửa hàng còn bán được không?**
Còn. Mua bán, thanh toán, kho không phụ thuộc AI. Khuyến nghị dùng danh sách dự phòng; chatbot báo tạm ngưng (503). Riêng chức năng cần AI như xem trước yêu cầu trong bảng hỏi sở thích sẽ báo lỗi.

**Q198. Khách đổi địa chỉ / số điện thoại sau khi đặt thì đơn có đổi theo không?**
Không. Đơn **chụp** thông tin người nhận tại lúc đặt (`recipientName`, `shippingAddress`…); đổi hồ sơ sau đó không ảnh hưởng đơn đã đặt. Giống giá: đơn là bản chốt tại thời điểm đặt.

**Q199. Sản phẩm bị xoá hoặc đổi giá sau khi đã có đơn thì lịch sử đơn thế nào?**
Dòng đơn lưu **giá và số lượng lúc đặt** nên đổi giá sau đó không làm đổi đơn cũ; sản phẩm đã có đơn thì nên **ngừng bán** thay vì xoá. Người dùng bị **xoá mềm**, không xoá cứng, nên đơn và nhật ký không mất chủ.

**Q200. Nhân viên nghỉ việc thì đơn họ đã xử lý và quyền của họ ra sao?**
Cho nghỉ thì **thu hồi phiên đăng nhập** ngay (theo quy tắc chung của hệ thống) và giữ lại hồ sơ cùng lịch sử phân công; nhật ký thao tác và hoa hồng vẫn gắn tên họ.

**Q201. Một chi nhánh đóng cửa thì đơn và tồn kho ở đó thế nào?**
Chi nhánh đóng không còn được chọn khi gán đơn; tồn kho còn lại cần **chuyển kho** sang chi nhánh khác. Đơn `PENDING` của chi nhánh đó ADMIN **đổi chi nhánh xử lý** được (đây chính là lý do ADMIN có quyền điều phối).

**Q202. Khách bị khoá tài khoản đang có đơn thì sao?**
Khoá thu hồi phiên đăng nhập nên khách không thao tác tiếp được; đơn đã đặt vẫn được nhân viên xử lý bình thường; email theo dõi đơn vẫn mở được vì không cần đăng nhập.

**Q203. Chức năng nào em tự đánh giá là yếu nhất, nếu cho thêm một tuần thì sửa gì?**
Nên trả lời thẳng: (1) **chưa có tác vụ tự huỷ đơn chưa thanh toán quá hạn**, và **đăng ký thường chưa xác minh email**; (2) hoàn tiền vẫn **làm tay ngoài hệ thống**, chưa nối ngân hàng; (3) đối tác trả góp và ngân hàng chuyển khoản là **mô phỏng / trình diễn**; (4) **một đơn không tách được** khi các chi nhánh mỗi nơi chỉ có một phần hàng; (5) đặt hàng không giữ hàng nên người đặt sau có thể thấy hết hàng lúc xác nhận, và "chi nhánh gần nhất" chỉ **so khớp chữ quận / thành phố**, chưa dùng bản đồ; (6) nâng cấp chỉ 7% sản phẩm có gợi ý và mua kèm chưa hơn bán chạy trên dữ liệu mô phỏng.

**Q204. Làm sao chứng minh các chức năng trên chạy đúng?**
**922 test** backend (đơn vị và tích hợp với database thật qua MockMvc) bao gồm xác thực, phân quyền, giỏ hàng, đơn hàng, thanh toán, trả góp, tồn kho, khuyến mãi, hậu mãi, đánh giá, báo cáo, nhập Excel, cache và giới hạn tốc độ; kịch bản trình duyệt tự động cho từng khu vực; **ma trận quyền** so 5 kiểu người gọi với luật. Nên mở sẵn một luồng chạy thật để demo: đặt đơn chuyển khoản → giả lập tiền về → xác nhận → giao → in hoá đơn.

### G12. Checklist "em xin phép mở mã nguồn" (đọc lại trước ngày bảo vệ)

Các câu trên có chỗ em chủ động ghi "mở file kiểm lại" vì chưa xác minh hết trong mã; nên đọc các file sau để trả lời chắc chắn:

| Câu hỏi hội đồng có thể hỏi | File cần đọc |
|---|---|
| Hoa hồng ghi lúc nào, cho ai (Q184, Q243) | `service/impl/order/SalesRecorder.java` (đã kiểm: ghi lúc giao cho người xác nhận, không bị đảo khi trả hàng) |
| Nhập kho từ Excel có "tất cả hoặc không" như nhập sản phẩm không (Q161) | `service/excel`, `service/impl/inventory` |
| Tìm kiếm sản phẩm khớp theo những trường nào (Q135) | `repository/product/ProductFilterSpecifications.java` |

Các câu đã **kiểm trong mã** và trả lời chắc được: không có tác vụ tự huỷ đơn quá hạn (Q125); quên mật khẩu không lộ email tồn tại và token chỉ lưu bản băm trong Redis (Q128); đăng ký thường không xác minh email (Q130); voucher khoá dòng khi dùng lượt cuối (Q144); nhật ký ghi đồng bộ sau thao tác và lỗi ghi bị bỏ qua (Q186).

---

## H. Câu hỏi về chức năng khu nội bộ (nhân viên, quản lý chi nhánh, ADMIN)

Phần này tiếp nối phần G nhưng hỏi về **khu nội bộ**: ai làm được gì, thao tác chạm vào dữ liệu nào, quyền được kiểm ở đâu, và việc gì tự chạy phía sau. Cách trả lời nên theo thứ tự: (1) vai trò nào được làm, (2) backend kiểm quyền và phạm vi chi nhánh thế nào, (3) ghi vào bảng nào, (4) việc phụ tự chạy (email, thông báo, nhật ký, sổ kho), (5) làm sai thì bị chặn ra sao.

> Các câu dưới lấy từ [readme.md](readme.md) mục 2–4 và từ mã nguồn (`StoreAccessGuard`, `AdminOrderServiceImpl`, `OrderStockLifecycle`, `OrderPaymentLifecycle`, `SalesRecorder`, `EmployeeHiringServiceImpl`, `AdminUserServiceImpl`, `ReportServiceImpl`, `AuditLogFilter`). Chỗ nào ghi "cần mở file…" là chỗ em chưa xác minh hết trong mã.

### H0. Khuôn trả lời: một thao tác nội bộ đi qua đâu

```
Nhân viên bấm "Xác nhận đơn" ở trang Đơn hàng
  → frontend: PATCH trạng thái đơn (kèm access token)
  → bộ lọc bảo mật: giải token, nạp vai trò + chi nhánh được gán TỪ DATABASE
  → StoreAccessGuard.processingScope: ADMIN bị chặn (chỉ xem); STAFF / quản lý chỉ vào đơn của chi nhánh mình
  → khoá đơn (SELECT … FOR UPDATE) → kiểm luồng trạng thái hợp lệ
  → xác nhận: kiểm đã thanh toán / trả góp đã duyệt → chốt giá vốn từng dòng → khoá tồn kho → trừ kho + ghi sổ kho (OUT)
  → ghi lịch sử trạng thái → phát sự kiện (email, thông báo cho chi nhánh)
  → sau khi phản hồi 2xx: bộ lọc nhật ký ghi một dòng (ai, làm gì, IP, dữ liệu đã che)
```

### H1. Phạm vi quyền: STAFF, BRANCH_MANAGER, ADMIN

**Q205. Nhân viên chi nhánh A có xem hoặc sửa được đơn chi nhánh B không, kiểm ở đâu?**
Không. `StoreAccessGuard` đọc vai trò và **phân công chi nhánh hiện tại** (`employee_assignments`, bản ghi chưa kết thúc) từ database ở mỗi request; STAFF và quản lý chỉ vào được đơn của chi nhánh đó, ngoài ra trả 403 `ACCESS_DENIED`. Nhân viên **chưa được gán chi nhánh** thì 403 `NO_ACTIVE_STORE_ASSIGNMENT`. Nghĩa là giao diện ẩn nút chỉ là tiện lợi; chặn thật nằm ở backend.

**Q206. ADMIN vào trang Đơn hàng thì làm được gì?**
Xem mọi đơn và **đổi chi nhánh xử lý** của đơn `PENDING`. Mọi thao tác xử lý (đổi trạng thái, ghi nhận tiền, hoàn tiền, trả góp, hậu mãi, liên hệ) bị chặn bằng 403 `ADMIN_READ_ONLY`, **kể cả khi tài khoản đó đồng thời có quyền STAFF**. Lý do: tách quyền điều hành khỏi quyền chạm vào tiền và hàng.

**Q207. Quản lý chi nhánh khác nhân viên ở điểm nào?**
Giống nhân viên về xử lý đơn / kho / hậu mãi trong chi nhánh mình, **thêm** xem doanh thu và báo cáo của chi nhánh mình và quản lý nhân viên chi nhánh mình (tuyển STAFF, sửa hồ sơ, cho nghỉ). Báo cáo xác định bằng **vai trò** chứ không bằng nhãn chức danh; nhân viên thường xem báo cáo bị 403.

**Q208. Một nhân viên chuyển sang chi nhánh khác thì đơn cũ và quyền cũ ra sao?**
ADMIN gán nhân viên sang chi nhánh mới: phân công cũ **kết thúc**, phân công mới mở (lịch sử phân công được giữ), và **phiên đăng nhập bị thu hồi** để quyền mới có hiệu lực ngay. Từ đó họ không còn thấy đơn chi nhánh cũ. Đơn họ đã xác nhận vẫn gắn tên họ trong lịch sử trạng thái và nhật ký.

**Q209. Làm sao biết quyền đang đúng, ví dụ nhân viên không gọi được API doanh thu bằng Postman?**
Quyền kiểm ở backend theo dữ liệu, không theo token; có **ma trận quyền** tự động gọi hàng chục hành động bằng 5 kiểu người gọi (chưa đăng nhập, khách, nhân viên, quản lý, ADMIN) và so với luật. Nên mở sẵn một lần chạy ma trận quyền để cho hội đồng xem.

**Q210. Nếu tài khoản nhân viên bị lộ mật khẩu thì thiệt hại tối đa là gì?**
Chỉ trong **chi nhánh của họ** (đơn, kho, hậu mãi của chi nhánh), không xem doanh thu, không đụng sản phẩm / giá / khuyến mãi (việc của ADMIN). Mọi thao tác ghi dữ liệu của họ có **nhật ký** (ai, giờ, IP, dữ liệu đã che), ADMIN khoá tài khoản thì phiên bị thu hồi ngay.

### H2. Xử lý đơn hàng

**Q211. Nhân viên đổi trạng thái đơn thì hệ thống làm gì ở từng trạng thái?**
Khoá đơn (`FOR UPDATE`, nên nhân viên và khách huỷ cùng lúc cũng không đè nhau), kiểm bước chuyển hợp lệ (`canMoveTo`), rồi:
- **→ CONFIRMED:** kiểm đã thanh toán (chuyển khoản / thẻ) hoặc trả góp đã được đối tác duyệt; **chốt giá vốn** từng dòng; khoá tồn kho và trừ kho theo chi nhánh, ghi sổ kho `OUT`; có thể tạo cảnh báo sắp hết hàng.
- **→ DELIVERED:** ghi `deliveredAt`; COD thì khoản thanh toán thành `PAID` và tích điểm; **phát hành phiếu bảo hành**; **ghi bản ghi doanh số và hoa hồng**.
- **→ CANCELLED:** ghi `cancelledAt`; xử lý khoản thanh toán (chờ → huỷ, đã trả → chờ hoàn); hoàn kho đúng số đã trừ; trả lượt voucher; hoàn điểm.
- Mọi bước đều ghi **lịch sử trạng thái** (ai, lúc nào) và phát sự kiện gửi email.

**Q212. Nhân viên có thể nhảy trạng thái (PENDING thẳng sang DELIVERED) không?**
Không: `canMoveTo` chỉ cho luồng `PENDING → CONFIRMED → SHIPPING → DELIVERED` và `CANCELLED` từ `PENDING` / `CONFIRMED`; sai thì lỗi `INVALID_ORDER_STATUS`. Lặp lại cùng trạng thái chỉ dùng để cập nhật mã vận đơn.

**Q213. Mã vận đơn nhập ở đâu, có kiểm gì không?**
Nhập kèm khi đổi trạng thái (trường `trackingNumber`), cắt khoảng trắng, để trống thì xoá mã. Hệ thống **chưa kết nối đơn vị vận chuyển**: mã chỉ để khách và nhân viên tra, không tự cập nhật trạng thái giao.

**Q214. Hai nhân viên cùng bấm xác nhận một đơn thì sao?**
Đơn bị khoá khi xử lý nên hai yêu cầu xếp hàng; yêu cầu thứ hai thấy đơn đã `CONFIRMED` nên bị từ chối vì bước chuyển không hợp lệ, không trừ kho hai lần.

**Q215. ADMIN đổi chi nhánh của đơn trong trường hợp nào?**
Chỉ đơn **`PENDING`** (đơn đã xác nhận đã trừ kho nên không đổi), chi nhánh mới phải **đang mở**. Dùng khi chi nhánh cũ báo `INSUFFICIENT_STOCK` lúc xác nhận. Với đơn nhận tại cửa hàng, địa chỉ nhận **đi theo chi nhánh mới** để khách thấy nơi lấy hàng đúng.

**Q216. Đơn giao tận nhà có in được phiếu giao hàng và hoá đơn không?**
Có. Nhân viên in **hoá đơn** và **phiếu giao hàng** từ trang Đơn hàng; phiếu giao của đơn COD có **số tiền cần thu** khi giao. Khách có thể ghi thông tin xuất hoá đơn công ty (tên, mã số thuế, địa chỉ) ở trang thanh toán.

**Q217. Nhân viên ghi nhận "đã nhận tiền" thủ công khi nào, có rủi ro gì?**
Dùng khi tiền đã về mà webhook không khớp (hoặc ở chế độ trình diễn). Hệ thống ghi **ai xác nhận và lúc nào**, kèm mã giao dịch; chỉ khoản đang `PENDING` mới xác nhận được, nên không xác nhận hai lần. Rủi ro: nhân viên xác nhận khống; giảm bằng nhật ký thao tác và trang Đối soát cho ADMIN so tiền về thật với đơn.

**Q218. Hoàn tiền thực hiện thế nào ở khu nội bộ?**
Khoản `REFUND_PENDING` hiện cho nhân viên; sau khi họ hoàn tiền **ngoài hệ thống** (chuyển khoản trả khách), bấm xác nhận để ghi người làm và giờ. Hệ thống không tự chuyển tiền. Khoản chỉ được xác nhận hoàn khi đang đúng trạng thái chờ hoàn.

### H3. Trả góp (khu nội bộ)

**Q219. Hồ sơ trả góp do ai xét, nhân viên làm gì?**
**Đối tác** xét hồ sơ (ở đây mô phỏng, trả lời qua cổng chung). Nhân viên **theo dõi** hồ sơ của chi nhánh mình và xem đối tác đang xét. Có "bảng điều khiển đối tác" cho nhân viên **trả lời thay đối tác mô phỏng** (duyệt hoặc từ chối kèm lý do), nhưng chỉ khi bật chế độ trình diễn (tắt thì lỗi `SIMULATOR_DISABLED`); với đối tác thật, kết quả đến qua webhook. Duyệt thì đơn coi như đã thanh toán và mới xác nhận được.

**Q220. Phí đối tác và số tiền thực nhận tính khi nào, ai chỉnh được?**
**Lúc đối tác duyệt**, hệ thống chốt `feePercent`, `feeAmount`, `netAmount` theo bảng phí của đối tác và kỳ hạn (3 / 6 / 9 / 12 tháng); sau đó đổi bảng phí **không làm đổi** hồ sơ đã chốt. ADMIN chỉnh điều kiện và bảng phí từng đối tác. Số thực nhận = giá trị đơn trừ phí; cửa hàng nhận sau khi giao hàng và đối tác chuyển tiền.

**Q221. "Ghi nhận khi đối tác chuyển tiền" để làm gì?**
Chuyển hồ sơ sang `SETTLED` (đối tác đã trả cửa hàng). Chỉ từ lúc đó huỷ đơn mới phát sinh khoản **phải hoàn** (`REFUND_PENDING`); trước đó huỷ chỉ là rút hồ sơ, không có tiền để hoàn.

**Q222. Hồ sơ bị từ chối thì khách làm gì?**
Gửi lại cho đối tác khác (hồ sơ được nộp lại) hoặc đổi cách thanh toán. Nhân viên thấy trạng thái và lý do từ chối.

### H4. Kho: tồn kho, nhập hàng, chuyển kho

**Q223. Nhân viên nhập kho bằng cách nào, có sửa số tồn trực tiếp được không?**
Nhập kho qua **phiếu nhập** (nhà cung cấp, phiên bản, số lượng, giá nhập). Phiếu nháp sửa / huỷ tự do; chỉ khi **hoàn tất** mới cộng tồn kho, ghi sổ kho kèm mã phiếu và cập nhật **giá vốn bình quân gia quyền**. Mục tiêu là mọi thay đổi tồn đều có chứng từ và dòng sổ kho, không có chỗ "gõ số tồn".

**Q224. Giá vốn bình quân được tính thế nào, ví dụ?**
Giá vốn mới = (tồn hiện có × giá vốn cũ + số nhập × giá nhập) ÷ (tồn hiện có + số nhập), tính trên **tồn của mọi chi nhánh**. Ví dụ tồn 10 giá vốn 10 triệu, nhập thêm 10 giá 12 triệu → giá vốn mới 11 triệu. Khi đơn được **xác nhận**, giá vốn của từng dòng được chốt để lợi nhuận đơn đó không đổi về sau.

**Q225. Nhà cung cấp có xoá được không?**
Chỉ ADMIN quản lý. **Không xoá được nhà cung cấp đã có phiếu**, chỉ chuyển sang "ngừng hợp tác" để giữ nguyên chứng từ cũ.

**Q226. Chuyển kho giữa hai chi nhánh: quyền và luồng ra sao?**
Chi nhánh **gửi** lập phiếu (nháp chỉ chi nhánh gửi thấy) → **gửi hàng** (tồn chi nhánh gửi giảm ngay; không đủ hàng thì không gửi và báo từng dòng thiếu) → chi nhánh **nhận** xác nhận (tồn chi nhánh nhận tăng). Huỷ phiếu đang chuyển trả hàng về chi nhánh gửi. ADMIN làm được mọi bước. Sổ kho ghi loại chuyển đi / chuyển đến, **không tính là hàng nhập** nên giá vốn không bị méo.

**Q227. Nếu chi nhánh nhận không bao giờ bấm xác nhận thì hàng treo mãi?**
Có thể, vì phiếu ở trạng thái đang chuyển cho tới khi có người xác nhận hoặc huỷ. Em chưa thấy tác vụ nhắc hoặc tự đóng phiếu quá hạn. Đây là điểm yếu: nên có nhắc việc / cảnh báo phiếu quá hạn.

**Q228. Cảnh báo sắp hết hàng được tạo khi nào, gửi cho ai?**
Khi xác nhận đơn trừ kho, hệ thống so tồn **trước và sau** và tạo thông báo nội bộ tới nhân viên của chi nhánh đó; trang Tồn kho hiện cảnh báo sắp hết / hết hàng. Tác vụ định kỳ mỗi 10 phút là **email báo khách khi có hàng lại**, không phải cảnh báo nội bộ.

**Q229. Nhập kho từ Excel có an toàn không?**
Có chức năng nhập kho từ Excel ở trang Tồn kho; nhập **sản phẩm** từ Excel thì kiểm trước toàn bộ file và có lỗi thì không ghi gì. Với nhập kho, cần mở `StockImportService` để khẳng định có cùng cơ chế "tất cả hoặc không" và mỗi dòng có ghi sổ kho.

### H5. Hậu mãi (khu nội bộ)

**Q230. Nhân viên xử lý yêu cầu bảo hành, bảo trì, trả hàng thế nào?**
Có ba hộp việc có lọc và ghi chú xử lý. Bảo hành / bảo trì: tiếp nhận, xử lý, hoàn tất hoặc từ chối kèm lý do. **Trả hàng:** duyệt → nhận hàng (chọn từng món còn bán được để cộng lại kho) → hoàn tiền. Chỉ nhân viên của **chi nhánh của đơn** xử lý; ADMIN chỉ xem.

**Q231. Phiếu bảo hành sinh ra khi nào, dựa vào đâu?**
Khi đơn sang `DELIVERED` (`warrantyIssuer.issueFor`), theo số tháng bảo hành của sản phẩm, tính từ ngày giao. Khách chỉ gửi yêu cầu khi phiếu còn hạn.

**Q232. Trả hàng quá 7 ngày thì sao, nhân viên có ghi đè được không?**
Yêu cầu bị từ chối vì quá `7 ngày kể từ ngày nhận hàng` (so với `deliveredAt`). Em chưa thấy chức năng cho nhân viên ghi đè hạn 7 ngày; đây là quy tắc cứng ở backend.

**Q233. Hoàn tiền trả hàng tính ra sao nếu đơn có voucher, combo, điểm?**
Hoàn **đúng số khách đã trả** (sau giảm), không phải giá niêm yết; điểm đã dùng được hoàn và điểm đã tích tương ứng bị trừ.

### H6. Nhân sự và tài khoản

**Q234. Ai tuyển ai, có giới hạn nào?**
**Quản lý chi nhánh chỉ được tuyển nhân viên (STAFF) vào chi nhánh mình** (cố tuyển vai trò khác thì `ROLE_NOT_ASSIGNABLE`). **ADMIN** tuyển được nhân viên hoặc quản lý ở mọi chi nhánh và tạo ADMIN khác. Chi nhánh phải **đang mở**; email, tên đăng nhập, mã nhân viên không được trùng. Mỗi chi nhánh tối đa **một** quản lý.

**Q235. Mật khẩu của tài khoản vừa tuyển được cấp thế nào?**
**Mật khẩu tạm**: phải đổi ở lần đăng nhập đầu và **hết hạn sau 7 ngày**. Tạo ADMIN thì mật khẩu tạm là chuỗi ngẫu nhiên hiện **đúng một lần**. Tài khoản nhân sự không tự "quên mật khẩu" bằng email (chỉ khách mới tự đặt lại); phải xin quản lý cấp lại.

**Q236. Làm sao không tự khoá mình ra khỏi hệ thống?**
Hệ thống từ chối **tắt, xoá hoặc hạ quyền ADMIN duy nhất còn hoạt động** (`LAST_ADMIN`). Không đổi vai trò của tài khoản quản trị viên khác; muốn tạo ADMIN phải gõ lại tên đăng nhập để xác nhận.

**Q237. Đổi STAFF ↔ BRANCH_MANAGER do ai, vì sao tách khỏi việc tuyển?**
Chỉ ADMIN, ở trang Người dùng & phân quyền. Tuyển thẳng quản lý chỉ ADMIN làm, còn nâng một nhân viên sẵn có lên quản lý thì đi qua đổi vai trò để có **dấu vết rõ** và để áp quy tắc "một quản lý mỗi chi nhánh".

**Q238. "Cho nghỉ" khác "khoá tài khoản" khác "xoá" thế nào?**
**Cho nghỉ:** hồ sơ nhân viên không còn hoạt động, phân công kết thúc, không gán lại chi nhánh được; **khoá:** tài khoản không đăng nhập được, có thể mở lại; **xoá mềm:** ẩn khỏi danh sách nhưng dữ liệu liên quan (đơn, nhật ký) còn nguyên. Cả ba đều **thu hồi phiên** ngay.

**Q239. Lịch sử phân công nhân viên để làm gì?**
Cho biết nhân viên thuộc chi nhánh nào trong từng khoảng thời gian, phục vụ phân quyền theo chi nhánh hiện tại và đối chiếu báo cáo doanh số / hoa hồng sau này khi nhân viên đã chuyển nơi.

**Q240. Tài khoản khách muốn thành nhân viên thì sao?**
Không được: tài khoản nội bộ **không bao giờ đồng thời là khách**; tạo hồ sơ nhân viên cho tài khoản đang có vai trò khách bị chặn (`CUSTOMER_ACCOUNT_NOT_ELIGIBLE`). Phải tạo tài khoản mới cho nhân sự.

### H7. Báo cáo, hoa hồng, dashboard

**Q241. Doanh thu tính từ đâu, vào ngày nào?**
Doanh thu = đơn **`DELIVERED`** theo `delivered_at`; hoàn tiền = yêu cầu trả hàng **`REFUNDED`** theo ngày hoàn tất (`completed_at`). Nghĩa là đơn đặt tháng này nhưng giao tháng sau tính vào doanh thu tháng sau, và hoàn tiền trừ vào kỳ hoàn tất chứ không vào kỳ của đơn gốc.

**Q242. Lợi nhuận gộp tính thế nào, có "làm đẹp" số không?**
Giá vốn của từng dòng là giá vốn **đã chốt lúc xác nhận**. Dòng chưa có giá vốn bị **loại khỏi cả giá vốn lẫn doanh thu so sánh** và được đếm riêng ("số sản phẩm chưa có giá vốn") để biên lợi nhuận **không bị bóp méo**. Doanh thu của phần có giá vốn tính trên giá sau voucher và combo.

**Q243. Hoa hồng nhân viên ghi lúc nào, cho ai, tính trên số nào?**
Ghi **lúc đơn được giao**, cho **nhân viên đã xác nhận đơn** (lần xác nhận gần nhất trong lịch sử trạng thái), bằng **1% tổng tiền của đơn** (`app.sales.commission-rate`, mặc định 0,01, làm tròn đồng). Tổng tiền gồm cả phí giao và đã trừ giảm giá. Nếu người xác nhận không có hồ sơ nhân viên hoặc đơn không có chi nhánh thì **không ghi** doanh số (có cảnh báo trong nhật ký hệ thống).

**Q244. Đơn bị trả hàng có làm giảm hoa hồng không?**
Em không thấy mã đảo hoặc sửa bản ghi hoa hồng khi trả hàng: bản ghi doanh số cố định tại lúc giao. Báo cáo có thể trừ hoàn tiền theo nhân viên, nhưng **hoa hồng đã ghi không tự bị trừ**. Đây là điểm yếu cần nói thẳng; hướng sửa: ghi bút toán hoa hồng âm khi trả hàng hoàn tất.

**Q245. Vì sao hoa hồng tính cho người xác nhận chứ không phải người giao hàng?**
Vì người xác nhận là người chốt đơn (kiểm thanh toán, giữ hàng) và dữ liệu "ai xác nhận" có sẵn trong lịch sử trạng thái. Hệ thống không theo dõi người giao thực tế vì giao hàng ở đây không có tài khoản shipper.

**Q246. Tổng quan (dashboard) mỗi vai trò thấy gì?**
ADMIN: doanh thu toàn hệ thống, đơn cần xử lý, hàng sắp hết, so sánh chi nhánh. Quản lý: số liệu chi nhánh. Nhân viên: "**Việc của tôi hôm nay**" (chỉ bộ đếm công việc, **không có tiền**). Phân quyền xem số tiền kiểm ở backend theo vai trò, không chỉ ẩn ở giao diện.

**Q247. Xuất Excel báo cáo có bị lộ dữ liệu không?**
Chỉ ADMIN (mọi chi nhánh) và quản lý (chi nhánh mình) xuất được; phạm vi lấy từ vai trò ở backend. File gồm đơn đã giao, khách, người xác nhận, phương thức thanh toán, tổng tiền và số đã hoàn. Dữ liệu cá nhân của khách trong file cần được cân nhắc khi chia sẻ; nên nêu đây là điểm cần chính sách sử dụng nội bộ.

### H8. Quản trị danh mục, giá, khuyến mãi (ADMIN)

**Q248. Ai được sửa sản phẩm, giá, khuyến mãi, voucher, combo?**
Chỉ **ADMIN**. Nhân viên và quản lý chi nhánh không sửa được giá hay chương trình khuyến mãi; việc của họ là xử lý đơn và kho. Lý do: giá và khuyến mãi ảnh hưởng toàn hệ thống nên không giao cho nhân sự chi nhánh.

**Q249. Voucher đã dùng có xoá hoặc sửa mã được không?**
Mã bị **khoá** khi từng có đơn nào dùng (kể cả đơn đã huỷ) và voucher đó **không xoá được**, để lịch sử đơn luôn tra lại được mã đã áp. Muốn ngừng dùng thì tạm dừng.

**Q250. Nhập sản phẩm hàng loạt từ Excel hoạt động thế nào?**
**Kiểm trước toàn bộ file** (thương hiệu, danh mục, thông số, giá…); có lỗi thì **không ghi gì** và trả danh sách lỗi theo dòng, để không nhập nửa file. Đây là thao tác ghi dữ liệu nên có trong nhật ký.

**Q251. Phí giao theo tỉnh cấu hình ở đâu, đổi có ảnh hưởng đơn cũ không?**
ADMIN đặt phí riêng từng tỉnh / thành (0đ = miễn phí tỉnh đó), mặc định 30.000đ. Đơn **đã đặt giữ nguyên phí** lúc đặt; chỉ đơn mới theo phí mới.

**Q252. Cấu hình hạng thành viên đổi có ảnh hưởng khách đang có hạng không?**
ADMIN sửa ngưỡng chi tiêu và hệ số điểm của 4 hạng. **Hạ ngưỡng** thì khách đủ điều kiện được nâng hạng ngay. **Hạng đã đạt không bị hạ** kể cả khi tăng ngưỡng.

**Q253. Ẩn đánh giá của khách có minh bạch không?**
ADMIN ẩn đánh giá vi phạm **kèm lý do** (người viết thấy lý do), hiện lại được, và điểm sản phẩm **tính lại ngay**. Thao tác có trong nhật ký. Không xoá hẳn nên không mất dấu vết.

**Q254. Hỏi đáp sản phẩm do ai trả lời, ai duyệt?**
Nhân viên trả lời hoặc ẩn câu hỏi. Câu hỏi chỉ hiện **công khai sau khi có trả lời**; có thông báo nội bộ khi có câu hỏi mới.

**Q255. Tin liên hệ của khách đi đâu?**
Form liên hệ lưu thành **tin liên hệ**; nhân viên xử lý trong hộp "Liên hệ khách hàng" (ghi chú xử lý, lý do từ chối). Form có giới hạn số lần gửi theo IP và email để chống spam.

### H9. Nhật ký thao tác, đối soát, thông báo, theo dõi AI

**Q256. Nhật ký thao tác dùng để làm gì và ai xem?**
Truy vết "ai đã làm gì, khi nào, từ đâu, với dữ liệu nào" cho mọi yêu cầu **ghi** thành công của nhân sự. **Chỉ ADMIN xem**, có lọc theo đối tượng, loại thao tác, người thao tác, khoảng ngày và xem chi tiết từng dòng. Nhật ký **chỉ thêm, không có thao tác sửa hay xoá**. Dữ liệu nhạy cảm (mật khẩu, mã thẻ, CCCD, token) được **che** trước khi lưu.

**Q257. Nhật ký có đủ để chứng minh một vụ gian lận không?**
Khá đủ cho thao tác ghi thành công, nhưng **không bảo đảm tuyệt đối**: việc ghi chạy sau thao tác chính và lỗi ghi bị bỏ qua nên có thể mất dòng (đã nêu ở Q186); các lần chỉ **xem** dữ liệu không được ghi, nên không truy được "ai đã xem thông tin khách".

**Q258. Trang Đối soát chuyển khoản dành cho ai, dùng khi nào?**
Cho ADMIN xem và xử lý giao dịch ngân hàng **không tự khớp** (sai số tiền, thiếu mã đơn, đơn đã huỷ, chuyển thừa). ADMIN **gán** giao dịch vào đơn (có thể chấp nhận số tiền khác, kèm lý do) hoặc **bỏ qua** (bắt buộc ghi lý do). Có ô giả lập "ngân hàng báo tiền" **chỉ ở chế độ trình diễn**, phải tắt khi chạy thật.

**Q259. Thông báo nội bộ gửi tới đúng người bằng cách nào?**
Mỗi thông báo gắn với chi nhánh hoặc nhóm chung; nhân viên chỉ thấy thông báo chi nhánh mình và nhóm chung, **trạng thái đã đọc riêng** từng người. Loại: đơn mới, đơn khách huỷ, hàng sắp hết, yêu cầu hậu mãi, phiếu chuyển kho, câu hỏi sản phẩm.

**Q260. Trang "Gợi ý sản phẩm" của ADMIN cho xem gì, chạy lại được không?**
Hiện mô hình đang dùng, kết quả đánh giá offline (Precision / Recall / NDCG theo α) có **chạy lại được**, và tỉ lệ bấm / chuyển đổi của từng khu gợi ý trên web. Chạy lại đánh giá mất vài phút và dùng dữ liệu hiện có trong database; số liệu trên dữ liệu mô phỏng chỉ để so sánh mô hình với nhau (xem `AI_Service/CauHoi.md`).

**Q261. Lịch sử chatbot (ADMIN) có xem được nội dung riêng tư của khách không?**
Có: ADMIN xem được các phiên chat để theo dõi chất lượng trả lời; trong đó có thể có dữ liệu khách nhắc tới (mã đơn, tên). Nên nêu rõ đây là điểm cần **chính sách quyền riêng tư** (thông báo cho khách, giới hạn người xem); ở đây chỉ ADMIN xem và thao tác xem cũng chưa có nhật ký truy cập.

### H10. Tình huống khu nội bộ ("nếu… thì sao?")

**Q262. Nhân viên xác nhận nhầm đơn rồi, làm sao quay lại?**
Không có "hoàn tác" xác nhận; hướng xử lý là **huỷ đơn** (từ `CONFIRMED` được phép): kho được hoàn đúng số đã trừ (dòng `RETURN` trong sổ kho), voucher và điểm được trả, khoản thanh toán đã nhận chuyển sang chờ hoàn.

**Q263. Nhân viên giao hàng xong nhưng quên chuyển sang DELIVERED thì sao?**
Đơn vẫn ở `SHIPPING`: chưa có doanh thu, chưa có phiếu bảo hành, chưa ghi hoa hồng, COD chưa `PAID`, chưa tích điểm. Chưa có tác vụ nhắc hoặc tự chuyển, nên phụ thuộc kỷ luật nhân viên; trang "Việc của tôi hôm nay" giúp thấy đơn tồn.

**Q264. Quản lý chi nhánh bị nghỉ đột xuất, chi nhánh không có ai xem doanh thu thì sao?**
ADMIN xem được doanh thu mọi chi nhánh và nâng một nhân viên lên quản lý (đổi vai trò) khi cần, vẫn giữ quy tắc một quản lý mỗi chi nhánh.

**Q265. ADMIN duy nhất quên mật khẩu thì sao?**
Tài khoản nhân sự **không** có luồng quên mật khẩu qua email (chỉ khách). Nếu còn ADMIN khác thì họ cấp lại; nếu chỉ có một ADMIN thì phải can thiệp ở mức database / vận hành. Đây là rủi ro vận hành cần nêu và giải quyết bằng quy trình (luôn có ít nhất hai ADMIN).

**Q266. Một chi nhánh bị đóng cửa tạm thời thì đơn và kho ra sao?**
Chi nhánh đóng không còn được chọn khi gán đơn và không tuyển / gán nhân viên vào đó được (`Chi nhánh đang tạm đóng`). Đơn `PENDING` ADMIN chuyển sang chi nhánh khác; tồn kho còn lại cần **chuyển kho** đi.

**Q267. Nhân viên cố sửa dữ liệu qua Postman bằng token của họ thì sao?**
Backend kiểm vai trò và chi nhánh từ database ở mọi request nên API ngoài phạm vi (đơn chi nhánh khác, báo cáo, sửa giá) trả 403; hành động ghi hợp lệ vẫn bị **ghi nhật ký**. Khoá tài khoản thì token còn hạn cũng không dùng được vì phiên bị thu hồi.

**Q268. Điểm yếu lớn nhất của khu nội bộ?**
(1) Hoàn tiền, vận chuyển, trả góp, ngân hàng đều **mô phỏng / làm tay**, chưa nối dịch vụ thật; (2) hoa hồng **không bị đảo** khi trả hàng; (3) nhật ký thao tác **có thể mất dòng** khi ghi lỗi và không ghi lượt xem; (4) phiếu chuyển kho và đơn `SHIPPING` **không có nhắc quá hạn**; (5) chưa có xác thực hai lớp cho ADMIN; (6) chỉ có một cơ chế khôi phục ADMIN duy nhất qua vận hành.

**Q269. Nếu thêm một tuần, em sẽ làm gì cho khu nội bộ?**
Ưu tiên: tác vụ nhắc / tự đóng phiếu và đơn quá hạn; bút toán hoa hồng âm khi trả hàng; ghi nhật ký cùng giao dịch với thao tác (hoặc hàng đợi có thử lại); xác thực hai lớp cho ADMIN; nối cổng hoàn tiền và vận chuyển thật.

### H11. Checklist "mở file kiểm lại" cho phần H

| Câu hội đồng có thể hỏi | File cần đọc |
|---|---|
| Nhập kho từ Excel có "tất cả hoặc không" (Q229) | `service/impl/inventory/StockImportService.java` |
| Báo cáo có trừ hoàn tiền theo nhân viên thế nào (Q244) | `repository/report`, `service/impl/report/ReportServiceImpl.java` |
| Xem chat của ADMIN có ghi nhật ký truy cập (Q261) | `controller/chat/AdminChatController.java`, `AuditLogFilter` |
| Phiếu chuyển kho quá hạn có nhắc (Q227) | tìm `@Scheduled` (hiện chỉ có `StockAlertJob`, `WishlistPriceAlertJob`) |
| Cách khôi phục khi mất ADMIN (Q265) | tài liệu vận hành, `database/` |

Các câu đã **kiểm trong mã**: ADMIN chỉ đọc khi xử lý đơn (`ADMIN_READ_ONLY`); khoá đơn và luồng `canMoveTo`; các việc chạy khi xác nhận, giao, huỷ (Q211); hoa hồng ghi lúc giao cho người xác nhận (Q243); doanh thu theo `delivered_at` và hoàn tiền theo `completed_at` (Q241); không tắt / xoá / hạ ADMIN cuối (Q236); quản lý chỉ tuyển STAFF (Q234).
