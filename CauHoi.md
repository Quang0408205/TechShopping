# Bộ câu hỏi bảo vệ: Backend, Frontend, Cơ sở dữ liệu

Tài liệu ôn bảo vệ cho phần còn lại của hệ thống TechShopping (POY). Phần AI (khuyến nghị, chatbot, RAG) có file riêng:
[AI_Service/CauHoi.md](AI_Service/CauHoi.md).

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
Tự gán cho chi nhánh **gần địa chỉ nhất mà còn đủ hàng cho cả đơn** (`NearestStoreResolver`). Hết hàng ở mọi chi nhánh đang mở thì sản phẩm hiện "Hết hàng". ADMIN đổi được chi nhánh của đơn đang chờ.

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
