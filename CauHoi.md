# Bộ câu hỏi bảo vệ: Nghiệp vụ, PostgreSQL và Redis

Tài liệu ôn bảo vệ hệ thống TechShopping (POY). Phần AI (khuyến nghị, chatbot, RAG) có file riêng: [AI_Service/CauHoi.md](AI_Service/CauHoi.md).

**Cách dùng:** học theo thứ tự A → B → C (hiểu nghiệp vụ), D → E → F (hiểu dữ liệu), rồi luyện G (câu hỏi nghiệp vụ) và H (câu hỏi PostgreSQL + Redis). Mục I là danh sách điểm yếu nên tự nói trước và các file cần mở khi hội đồng hỏi sâu.

**Hai cách nói.** Mỗi nghiệp vụ ở B và C đều có hai khối:
- **Nói kỹ thuật:** dùng khi hội đồng hỏi chuyên môn (API, giao dịch, khoá, bảng, sự kiện, bảo mật).
- **Nói đời thường:** dùng khi giải thích cho người không rành công nghệ, kể như chuyện ở một cửa hàng.

**Nguồn và độ tin cậy.** Viết lại từ [docs/claude_context.md](docs/claude_context.md), [readme.md](readme.md), `database/techshopping.sql` + `database/migrations/`, `docker-compose.yml`, `application.yml` và mã nguồn backend (`security/RefreshTokenService`, `cache/ReadCache`, các `*RateLimiter`, `service/impl/...`). Tên bảng, cột, ràng buộc, khoá Redis, thời hạn (TTL) ở D và E được đối chiếu trực tiếp với các file đó. Chỗ nào chưa đọc lại mã thì ghi "xem lại mã". Các con số có thể đổi theo dữ liệu (số bảng, số test, giá trị cấu hình): mở lại file nguồn trước ngày bảo vệ.

> Nguyên tắc trả lời: (1) nói thẳng điểm yếu trước khi hội đồng chỉ ra; (2) mọi lựa chọn đều có lý do; (3) khi là lựa chọn đánh đổi thì nêu cả mặt được lẫn mặt mất; (4) không chắc thì nói "em xin phép mở mã nguồn", đừng đoán.

---

## A. Tóm tắt hệ thống

### A1. Kiến trúc

```
Trình duyệt ──► nginx (giao diện tĩnh + chuyển tiếp /api, /uploads)
                   │
                   ▼
              Spring Boot (REST /api/v1) ──► PostgreSQL 16 + pgvector   (dữ liệu nghiệp vụ, nguồn sự thật)
                   │                    └─► Redis 7                     (cache đọc, refresh token, bộ đếm giới hạn)
                   ▼
              AI Service (FastAPI) ──► Ollama (Qwen3 8B)
```

| Thành phần | Công nghệ | Vai trò |
|---|---|---|
| Frontend | HTML, CSS, JavaScript thuần | Khu khách (`customer/`, `auth/`, trang chủ) và khu nội bộ (`admin/`), gọi API bằng `fetch` |
| Backend | Spring Boot 4, Java 21, Spring Security (JWT), Spring Data JPA | Toàn bộ nghiệp vụ và phân quyền |
| PostgreSQL 16 + pgvector | `postgres_data` volume | Nơi **lưu bền** mọi dữ liệu nghiệp vụ và kho tri thức vector của chatbot |
| Redis 7 | `redis:7-alpine` | Dữ liệu **tạm thời, mất được**: cache đọc, refresh token, token đặt lại mật khẩu, bộ đếm chống lạm dụng |
| AI Service | Python 3.11, FastAPI | Khuyến nghị và chatbot, chỉ backend gọi vào (khoá nội bộ) |
| Triển khai | Docker Compose | `postgres`, `redis`, `backend`, `ai-service`, `frontend` (nginx) |

### A2. Bốn vai trò và ma trận quyền

Tài khoản nội bộ có **đúng một** vai trò và không bao giờ đồng thời là khách. Quyền được kiểm ở backend trên **mọi** request, đọc vai trò và phân công chi nhánh từ database chứ không tin vai trò trong token.

| Việc | CUSTOMER | STAFF | BRANCH_MANAGER | ADMIN |
|---|---|---|---|---|
| Mua hàng, giỏ, đơn của mình, hậu mãi của mình | ✅ | — | — | — |
| Xem đơn / trả góp / hậu mãi / tồn kho | chỉ của mình | chi nhánh mình | chi nhánh mình | mọi chi nhánh |
| **Xử lý** đơn, thanh toán, trả góp, hậu mãi, tin liên hệ | — | ✅ | ✅ | ❌ chỉ xem |
| Đổi chi nhánh xử lý của đơn `PENDING` | — | — | — | ✅ |
| Nhập kho, phiếu nhập, chuyển kho | — | chi nhánh mình | chi nhánh mình | mọi chi nhánh |
| Doanh thu, báo cáo, xuất Excel | — | ❌ | chi nhánh mình | mọi chi nhánh |
| Tuyển và quản lý nhân sự | — | — | chỉ STAFF, vào chi nhánh mình | STAFF / quản lý mọi chi nhánh, tạo ADMIN |
| Sản phẩm, danh mục, thương hiệu, khuyến mãi, voucher, combo, chi nhánh, phí giao, hạng thành viên, người dùng, nhật ký, đối soát | — | — | — | ✅ |

### A3. Các luồng quan trọng (tóm tắt)

- **Đơn hàng:** `PENDING → CONFIRMED → SHIPPING → DELIVERED`; `CANCELLED` từ `PENDING` hoặc `CONFIRMED`. Đặt hàng **không trừ kho**; xác nhận mới trừ kho chi nhánh; huỷ đơn đã xác nhận hoàn kho.
- **Thanh toán:** COD, chuyển khoản VietQR (webhook, khớp mã `DH` + 8 số và đúng số tiền), thẻ Stripe (khoá thử), trả góp 0% (đối tác mô phỏng, đơn từ 3.000.000đ).
- **Giá:** server quyết định; thứ tự giảm: khuyến mãi sản phẩm → combo → voucher → điểm; phí giao tính riêng (mặc định 30.000đ).
- **Điểm:** 1 điểm / 10.000đ tiền hàng thực trả × hệ số hạng; dùng 1 điểm = 1.000đ, tối đa 10% giá trị hàng.
- **Bảo mật:** JWT access 30 phút, refresh token 7 ngày (lưu băm trong Redis), sai mật khẩu 5 lần trong 15 phút thì khoá 15 phút.

---

## B. Nghiệp vụ theo từng vai trò

### B1. CUSTOMER (khách hàng)

**Nói kỹ thuật**
- *Nguồn gốc tài khoản:* tự đăng ký (`POST /auth/register`) hoặc đăng nhập Google; tạo `users` + `user_roles` (CUSTOMER) + `customer_profiles` (điểm, tổng chi tiêu, hạng).
- *Được làm:*
  1. Duyệt, lọc, tìm sản phẩm (cả khi chưa đăng nhập); yêu thích (`wishlist_items`), so sánh tối đa 4 sản phẩm cùng danh mục; sản phẩm đã xem lưu ở trình duyệt.
  2. Giỏ hàng (`carts` / `cart_items`, lưu trên server), đặt hàng (`POST /orders`) với địa chỉ giao hoặc nhận tại cửa hàng, voucher, điểm, thông tin xuất hoá đơn công ty.
  3. Thanh toán bốn hình thức; **Huỷ thanh toán** (đơn chuyển khoản / thẻ chưa trả: sản phẩm quay lại giỏ); tự huỷ đơn khi còn `PENDING` (đơn chuyển khoản đã trả thì phải nhập tài khoản nhận hoàn).
  4. Xem đơn của mình (lọc, tìm), "Mua lại", theo dõi đơn không cần đăng nhập qua liên kết trong email.
  5. Hậu mãi: yêu cầu bảo hành (còn hạn), bảo trì, trả hàng trong 7 ngày, kèm ảnh; theo dõi và huỷ yêu cầu.
  6. Đánh giá (1–5 sao, tối đa 5 ảnh, nhãn "Đã mua hàng"), bấm "Hữu ích", đặt câu hỏi sản phẩm, đăng ký "báo khi có hàng", gửi form liên hệ.
  7. Điểm và hạng thành viên (xem thẻ thành viên, lịch sử điểm); khuyến nghị cá nhân hoá (kèm bảng hỏi sở thích); chat với trợ lý AI.
  8. Quản lý hồ sơ, ảnh đại diện, đổi mật khẩu; quên mật khẩu qua email.
- *Không được làm:* xem đơn / hậu mãi của người khác (trả 404 / 403), vào khu `admin/`, tự gán điểm hay giá. Chatbot dùng đúng token của khách nên không vượt quyền.
- *Bảng chính:* `users`, `customer_profiles`, `carts`, `cart_items`, `orders`, `order_items`, `payments`, `installment_orders`, `wishlist_items`, `warranty_requests`, `maintenance_requests`, `return_requests`, `reviews`, `product_questions`, `stock_subscriptions`, `contact_requests`, `loyalty_transactions`, `user_interactions`, `user_preferences`, `chat_sessions`.

**Nói đời thường**
Khách là người đi mua sắm. Họ xem hàng, thả tim món thích, bỏ vào giỏ, trả tiền theo cách mình chọn (nhận hàng rồi trả, chuyển khoản, quẹt thẻ hoặc trả góp). Mua xong họ theo dõi đơn, được tích điểm lên hạng, và nếu máy lỗi thì gửi yêu cầu bảo hành hoặc trả hàng trong 7 ngày. Họ có thể chấm sao và hỏi cửa hàng, hoặc chat với trợ lý. Khách chỉ thấy đồ của chính mình, không thấy gì của khách khác và không vào được khu nhân viên.

---

### B2. STAFF (nhân viên chi nhánh)

**Nói kỹ thuật**
- *Nguồn gốc tài khoản:* do ADMIN hoặc quản lý chi nhánh tuyển (`employees` + `employee_assignments`), mật khẩu tạm (phải đổi lần đầu, hết hạn 7 ngày). Phải có **một phân công đang hiệu lực** (`NO_ACTIVE_STORE_ASSIGNMENT` nếu chưa có).
- *Được làm (phạm vi chi nhánh mình, `StoreAccessGuard`):*
  1. **Xử lý đơn:** xem đơn, đổi trạng thái theo luồng (`PATCH /admin/orders/{id}/status`), nhập mã vận đơn, in hoá đơn và phiếu giao hàng.
  2. **Tiền:** ghi nhận đã nhận tiền (`POST …/payment/confirm`) và xác nhận đã hoàn tiền (`…/payment/refund`).
  3. **Trả góp:** theo dõi hồ sơ, xem đối tác; ghi nhận kỳ thu (`POST /admin/installments/{id}/periods/{number}/pay`) và việc đối tác chuyển tiền; ở chế độ trình diễn mới trả lời thay đối tác (duyệt / từ chối).
  4. **Hậu mãi:** hộp bảo hành, bảo trì, đổi trả: tiếp nhận, xử lý, hoàn tất hoặc từ chối kèm lý do; trả hàng: duyệt, nhận hàng (chọn món cộng lại kho), hoàn tiền.
  5. **Kho:** xem tồn chi nhánh, nhập kho (phiếu nhập nhiều dòng, Excel), lập và xử lý phiếu chuyển kho; nhận cảnh báo hàng sắp hết.
  6. **Chăm sóc khách:** trả lời / ẩn câu hỏi sản phẩm, xử lý tin liên hệ (ghi chú, lý do từ chối).
  7. **Thông báo (chuông)** của chi nhánh; dashboard "Việc của tôi hôm nay" (chỉ bộ đếm, không có tiền).
- *Không được làm:* xem doanh thu / báo cáo / xuất Excel; sửa sản phẩm, giá, khuyến mãi, voucher; vào đơn của chi nhánh khác (`ACCESS_DENIED`); quản lý nhân sự. Mọi thao tác ghi bị ghi nhật ký (`audit_logs`).
- *Dữ liệu sinh ra:* `order_status_history` (ai, lúc nào), `stock_movements` (sổ kho), `sales_records` (doanh số, hoa hồng 1% cho **người đã xác nhận đơn**), `warranties` (khi giao), `staff_notification_reads`.

**Nói đời thường**
Nhân viên là người đứng quầy ở một cửa hàng cụ thể. Họ nhận đơn mới, kiểm tiền đã về chưa, xác nhận để giữ hàng, giao đi, ghi "đã giao". Họ nhập hàng vào kho, xử lý bảo hành, trả lời câu hỏi và tin nhắn của khách. Họ chỉ làm việc trong cửa hàng của mình và không xem được số tiền doanh thu toàn cửa hàng. Mỗi đơn họ chốt xong được 1% hoa hồng.

---

### B3. BRANCH_MANAGER (quản lý chi nhánh)

**Nói kỹ thuật**
- *Nguồn gốc:* ADMIN tuyển hoặc nâng từ STAFF; tối đa **một** quản lý mỗi chi nhánh.
- *Được làm:* **mọi việc của STAFF** trong chi nhánh mình, thêm:
  1. **Doanh thu và báo cáo chi nhánh mình** (theo ngày, danh mục, phương thức thanh toán, nhân viên kèm hoa hồng, top sản phẩm, combo; giá vốn, lợi nhuận gộp, biên lợi nhuận), xuất Excel, báo cáo hàng nhập kho.
  2. **Quản lý nhân viên chi nhánh mình:** tuyển STAFF (`ROLE_NOT_ASSIGNABLE` nếu cố tuyển vai trò khác), sửa hồ sơ, cho nghỉ (thu hồi phiên).
  3. Dashboard số liệu chi nhánh.
- *Không được làm:* tuyển quản lý hoặc ADMIN, đổi vai trò, khoá tài khoản (việc của ADMIN); xem chi nhánh khác; sửa sản phẩm, giá, khuyến mãi.
- *Phân biệt với STAFF:* báo cáo xác định bằng **vai trò**, không bằng nhãn chức danh; STAFF gọi API báo cáo bị 403.

**Nói đời thường**
Quản lý là "cửa hàng trưởng": làm được mọi việc nhân viên làm, và còn xem được cửa hàng bán được bao nhiêu, lời bao nhiêu, nhân viên nào chốt nhiều đơn. Họ được tuyển và cho thôi việc nhân viên của cửa hàng mình, nhưng không quyết định giá bán hay khuyến mãi (việc của công ty).

---

### B4. ADMIN (quản trị viên)

**Nói kỹ thuật**
- *Nguồn gốc:* tài khoản khởi tạo từ `.env` (`ADMIN_USERNAME`, `ADMIN_PASSWORD`) hoặc ADMIN khác tạo (gõ lại tên đăng nhập để xác nhận, mật khẩu tạm ngẫu nhiên hiện một lần). Hệ thống không cho tắt, xoá hoặc hạ **ADMIN cuối cùng** (`LAST_ADMIN`).
- *Với đơn, trả góp, hậu mãi, liên hệ:* chỉ **xem và điều phối** (đổi chi nhánh xử lý đơn `PENDING`, chi nhánh mới phải đang mở). Mọi thao tác xử lý khác bị `ADMIN_READ_ONLY` kể cả khi tài khoản đó có thêm quyền STAFF. Lý do: tách người quản trị khỏi việc chạm vào tiền và hàng.
- *Quản trị danh mục và giá:* sản phẩm (phiên bản, thông số, ảnh, nhập Excel kiểm trước toàn file), danh mục, thương hiệu; khuyến mãi, voucher, combo; phí giao theo tỉnh; hạng thành viên (ngưỡng, hệ số); điều kiện và bảng phí của đối tác trả góp.
- *Quản trị tổ chức:* chi nhánh, nhân viên (mọi chi nhánh), người dùng (lọc, khoá, đổi vai trò STAFF ↔ BRANCH_MANAGER, xoá mềm, tạo ADMIN), nhà cung cấp, đánh giá (ẩn / hiện kèm lý do).
- *Kho:* xem mọi chi nhánh, nhập kho và chuyển kho ở mọi chi nhánh.
- *Tài chính:* báo cáo toàn hệ thống, insights chiến lược, xuất Excel; **đối soát chuyển khoản** (gán giao dịch lạ vào đơn hoặc bỏ qua có lý do), giả lập "ngân hàng báo tiền" ở chế độ trình diễn.
- *Giám sát:* **nhật ký thao tác** (`audit_logs`, chỉ ADMIN xem, chỉ thêm), trang Gợi ý sản phẩm (đánh giá mô hình), Lịch sử chatbot.
- *Thu hồi phiên:* đổi vai trò, chuyển chi nhánh, cho nghỉ, khoá đều xoá refresh token của người đó trong Redis.

**Nói đời thường**
Quản trị viên là "ban giám đốc": đưa hàng lên kệ, đặt giá, phát khuyến mãi, mở chi nhánh, tuyển và nâng chức nhân sự, xem toàn bộ báo cáo, soi lại ai đã làm gì trong cuốn nhật ký. Nhưng để người điều hành không đồng thời đụng vào tiền và hàng của từng đơn, quản trị viên chỉ xem và điều phối đơn (ví dụ chuyển đơn sang cửa hàng còn hàng); việc xác nhận, giao, thu tiền là của nhân viên cửa hàng.

---

## C. Các nghiệp vụ lõi và luồng hoạt động

> C1–C17 là 17 nhóm nghiệp vụ; mục **C20** (cuối phần C) tách chúng thành 62 nghiệp vụ con, mỗi việc có hai cách nói.

### C0. Bản đồ nghiệp vụ

| # | Nghiệp vụ | Ai tham gia | Bảng / lớp chính (để tra mã) |
|---|---|---|---|
| C1 | Tài khoản, đăng ký, đăng nhập, quên mật khẩu | Khách, nhân sự | `users`, `PasswordResetService`, Redis |
| C2 | Danh mục sản phẩm: xem, lọc, tìm, so sánh, yêu thích, đã xem | Khách, ADMIN (nhập liệu) | `products`, `product_variants`, `product_images`, `ProductFilterSpecifications` |
| C3 | Giá và ưu đãi: khuyến mãi, combo, voucher, điểm, phí giao | ADMIN cấu hình, khách hưởng | khuyến mãi, combo, voucher, phí giao theo tỉnh |
| C4 | Giỏ hàng | Khách | `carts`, `cart_items` |
| C5 | Đặt hàng và chọn chi nhánh xử lý | Khách | `OrderServiceImpl`, `NearestStoreResolver` |
| C6 | Thanh toán: COD, VietQR, thẻ Stripe, trả góp, hoàn tiền | Khách, nhân viên, ngân hàng, đối tác | `payments`, `OrderPaymentLifecycle`, `BankTransactionServiceImpl`, `CardPaymentServiceImpl`, `InstallmentDecisionServiceImpl` |
| C7 | Vòng đời đơn: xác nhận, giao, huỷ | Nhân viên, quản lý chi nhánh, ADMIN (xem, điều phối) | `AdminOrderServiceImpl`, `OrderStockLifecycle`, `order_status_history` |
| C8 | Tồn kho, nhập hàng, chuyển kho, giá vốn | Nhân viên, quản lý, ADMIN | tồn kho, sổ kho, `StockImportService` |
| C9 | Hậu mãi: bảo hành, bảo trì, trả hàng | Khách, nhân viên | `AfterSalesServiceImpl`, phiếu bảo hành |
| C10 | Điểm tích luỹ và hạng thành viên | Khách, ADMIN cấu hình | điểm, hạng thành viên |
| C11 | Đánh giá, hỏi đáp, liên hệ | Khách, nhân viên, ADMIN | đánh giá, hỏi đáp, `contact_requests` |
| C12 | Email và thông báo nội bộ | Hệ thống | `email_log`, sự kiện đơn, thông báo |
| C13 | Khuyến nghị và trợ lý AI | Khách, ADMIN theo dõi | `AI_Service`, bảng hành vi, pgvector |
| C14 | Nhân sự, phân công, phân quyền | ADMIN, quản lý chi nhánh | `employee_assignments`, `StoreAccessGuard` |
| C15 | Báo cáo, hoa hồng, dashboard, nhật ký, đối soát | ADMIN, quản lý | `ReportServiceImpl`, `SalesRecorder`, `AuditLogFilter` |
| C16 | Quản trị danh mục và cấu hình (ADMIN) | ADMIN | sản phẩm, khuyến mãi, phí giao, hạng |
| C17 | Việc chạy nền, cache, bảo mật chung | Hệ thống | `StockAlertJob`, `WishlistPriceAlertJob`, Redis |

Bốn vai trò dùng xuyên suốt: `CUSTOMER` (khách), `STAFF` (nhân viên chi nhánh), `BRANCH_MANAGER` (quản lý chi nhánh), `ADMIN` (quản trị; với đơn, trả góp, hậu mãi chỉ **xem và điều phối**).

---

### C1. Tài khoản, đăng ký, đăng nhập, quên mật khẩu

**Nói kỹ thuật**
1. *Đăng ký:* `POST /auth/register` → chuẩn hoá email, kiểm trùng, băm mật khẩu, tạo `users` vai trò `CUSTOMER`. Đăng ký và làm mới token bị giới hạn tốc độ theo IP (Redis).
2. *Đăng nhập:* `POST /auth/login` → kiểm khoá đăng nhập (Redis đếm lần sai; sai 5 lần trong 15 phút thì khoá 15 phút) → trả **access token JWT 30 phút (HS256)** và **refresh token 7 ngày**; refresh token chỉ lưu **bản băm SHA-256 trong Redis**, dùng một lần (`GETDEL`).
3. *Mỗi request sau:* bộ lọc bảo mật giải token rồi **đọc vai trò và chi nhánh từ database** (không tin vai trò trong token) nên khoá tài khoản hoặc đổi quyền có hiệu lực ngay. Hết hạn thì giao diện gọi `POST /auth/refresh`.
4. *Google:* trình duyệt gửi ID token → backend xác minh chữ ký RS256, issuer, audience, hạn → chỉ khi email do Google **đã xác minh** mới gắn vào tài khoản cùng email hoặc tạo tài khoản khách mới. Nhân sự không dùng Google.
5. *Quên mật khẩu:* nhập email → tạo token ngẫu nhiên, lưu **bản băm** trong Redis hạn 30 phút, gửi mail ở luồng riêng → đặt lại xong thì **kết thúc mọi phiên**. Hàm yêu cầu luôn trả về như nhau dù email có tồn tại hay không (chống dò tài khoản); lý do bỏ qua (không có email, bị khoá, tài khoản nhân sự, vượt giới hạn mỗi giờ) chỉ ghi vào nhật ký email. Chỉ tài khoản **khách** tự đặt lại được.
6. *Hồ sơ:* `GET/PUT /users/me`, `/users/me/profile`, đổi mật khẩu `PUT /users/me/password`, ảnh đại diện `POST /uploads/avatar` (Cloudinary nếu có khoá, không thì lưu trên máy chủ; ảnh cũ bị xoá khi đổi), địa chỉ mặc định lưu trong `customer_profiles`.

**Nói đời thường**
Khách tự lập tài khoản bằng email, hoặc bấm "Đăng nhập bằng Google" cho nhanh. Giống làm thẻ khách hàng ở cửa hàng: có thẻ thì cửa hàng nhớ giỏ hàng và đơn của mình. Gõ sai mật khẩu quá nhiều lần thì hệ thống tạm "khoá cửa" vài phút để kẻ gian không dò mật khẩu. Quên mật khẩu thì cửa hàng gửi một đường link vào email, link chỉ có hiệu lực nửa tiếng và chỉ dùng một lần; đổi xong thì mọi thiết bị đang đăng nhập đều bị đăng xuất. Nhân viên không tự lập tài khoản: quản lý cấp tài khoản với mật khẩu tạm, lần đầu đăng nhập phải đổi ngay.

**Điểm cần nói thẳng:** đăng ký thường **không bắt xác minh email**; nếu Redis chết thì làm mới token và khoá đăng nhập hỏng (khách phải đăng nhập lại khi token hết hạn).

---

### C2. Danh mục sản phẩm: xem, lọc, tìm, so sánh, yêu thích

**Nói kỹ thuật**
- **Mô hình dữ liệu:** *sản phẩm* (tên, thương hiệu, danh mục, mô tả, thông số) có nhiều *phiên bản* (dung lượng / RAM / màu); **giá, tồn kho, giá vốn nằm ở phiên bản**. Ảnh có thể gắn theo màu (`product_images.color`, rỗng là ảnh chung).
- **Duyệt và lọc:** tab danh mục, lọc thương hiệu, khoảng giá, từ khoá, phân trang; lọc thông số theo danh mục (RAM, chip, pin, CPU, card đồ hoạ…) từ bảng thuộc tính; lọc theo nhu cầu (gaming, học tập – văn phòng, đồ hoạ…). Tìm kiếm là **tìm văn bản của database**, không phải tìm ngữ nghĩa.
- **Giá hiển thị:** server lấy giá thấp hơn giữa giá giảm thủ công và giá khuyến mãi đang chạy. Chi tiết sản phẩm, danh mục, thương hiệu, báo cáo được **cache Redis** và tự xoá khi dữ liệu đổi; **tồn kho luôn đọc mới**.
- **Còn hàng hay không:** hết hàng ở mọi chi nhánh đang mở thì hiện "Hết hàng", không đặt được.
- **So sánh:** tối đa 4 sản phẩm cùng danh mục; bảng giá, thương hiệu, đánh giá, bảo hành, tồn kho, thông số; tô nổi dòng khác nhau.
- **Yêu thích:** lưu sản phẩm cùng **mốc giá** lúc thả tim (email báo giảm giá ở C17).
- **Đã xem:** lưu **trên trình duyệt**, tối đa 10, không đồng bộ giữa máy; riêng hành vi xem / bấm gửi về server (khi đã đăng nhập) để phục vụ khuyến nghị (C13).
- **SEO:** `robots.txt`, sitemap, thẻ SEO và JSON-LD cho trang sản phẩm; trang nội dung chính sách nạp sẵn.

**Nói đời thường**
Giống đi dạo trong siêu thị điện máy: khách lọc theo hãng, tầm giá, cấu hình, hoặc theo nhu cầu ("máy chơi game", "máy văn phòng"). Mỗi máy có nhiều lựa chọn (bản 128GB, 256GB, màu đen, màu trắng), mỗi lựa chọn có giá và số hàng riêng. Muốn cân nhắc thì "bỏ vào cân" tối đa 4 máy cùng loại để xem hơn kém chỗ nào. Thích món nào thì thả tim để lưu lại, món đó giảm giá thì cửa hàng báo qua email. Máy nào hết hàng ở mọi cửa hàng thì ghi "Hết hàng".

**Điểm cần nói thẳng:** lọc thông số phụ thuộc dữ liệu được nhập đủ; sản phẩm thiếu thông số sẽ không hiện khi lọc.

---

### C3. Giá và ưu đãi: khuyến mãi, combo, voucher, điểm, phí giao

**Nói kỹ thuật**
- **Nguyên tắc:** giá do **server** quyết định, request đặt hàng không mang giá. Thứ tự giảm cố định: **khuyến mãi sản phẩm → combo → voucher → điểm**, rồi cộng phí giao (phí giao không bị giảm, không tính điểm).
- **Khuyến mãi:** chương trình có thời gian, giảm % hoặc số tiền, có mức riêng từng sản phẩm; lấy **giá thấp hơn** giữa giảm thủ công và khuyến mãi, không cộng dồn nhiều lớp.
- **Combo:** một sản phẩm chính + các món kèm, mỗi món một mức giảm, có thời hạn, bật / tạm dừng. Giỏ đủ món thì tự giảm (kể cả thêm riêng lẻ); bỏ món chính thì món kèm về giá thường; mỗi sản phẩm chính cho giảm một món kèm cùng loại. Khi đặt đơn, phần giảm chia vào từng dòng (`comboDiscount`).
- **Voucher:** kiểm ở backend: còn hiệu lực, đơn tối thiểu, phạm vi (toàn bộ / theo danh mục), tổng lượt, **lượt mỗi khách**; giảm % có mức giảm tối đa; tính trên giá đã khuyến mãi. `applyToOrder` **khoá dòng voucher** (`SELECT … FOR UPDATE`) nên hai người đặt cùng lúc với lượt cuối sẽ xếp hàng. Voucher đã từng có đơn dùng thì **khoá và không xoá được**.
- **Điểm:** 1 điểm = 1.000đ, dùng tối đa 10% giá trị hàng (tính sau voucher).
- **Phí giao:** mặc định **30.000đ** cho mọi đơn giao tận nhà; ADMIN đặt riêng từng tỉnh / thành (0đ = miễn phí); nhận tại cửa hàng miễn phí. Trang thanh toán làm mới phí khi chọn tỉnh, server tính lại lúc đặt; đơn đã đặt giữ nguyên phí.
- **Đã đặt thì chốt:** đơn lưu giá, giảm giá, phí giao lúc đặt; đổi khuyến mãi sau đó không đổi đơn cũ.

**Nói đời thường**
Cửa hàng có bốn loại "giảm": giảm theo đợt khuyến mãi, giảm khi mua combo (mua máy kèm ốp lưng, tai nghe thì rẻ hơn), mã voucher, và điểm thưởng. Hệ thống tự tính từ trên xuống dưới theo một thứ tự cố định để cùng một giỏ hàng luôn ra cùng một số tiền. Tiền ship tính riêng, mặc định 30.000đ, nhận tại cửa hàng thì khỏi tốn ship. Khách không sửa được giá bằng cách chỉnh trang web vì giá do cửa hàng tính. Mua rồi thì giá giữ nguyên, hôm sau cửa hàng có đổi giá cũng không ảnh hưởng.

---

### C4. Giỏ hàng

**Nói kỹ thuật**
`GET/DELETE /cart`, `POST /cart/items`, `PUT/DELETE /cart/items/{variantId}`. Giỏ **lưu trên server theo tài khoản** (`carts`, `cart_items`, theo mã phiên bản), cần đăng nhập. Mỗi lần xem giỏ, server tính lại giá, khuyến mãi, combo; dòng ngừng bán / hết hàng bị đánh dấu. Thông tin nhận hàng (giao tận nhà hoặc nhận tại cửa hàng) nhập trong một cửa sổ ngay ở giỏ. "Mua lại" ở lịch sử đơn thêm sản phẩm với **giá hiện tại** và báo món nào không còn bán.

**Nói đời thường**
Giỏ hàng như xe đẩy trong siêu thị nhưng cửa hàng giữ hộ: đăng nhập ở máy nào cũng thấy lại giỏ của mình. Cửa hàng luôn tính lại tiền theo giá mới nhất. Muốn mua lại đơn cũ thì bấm "Mua lại", món nào hết bán sẽ được báo.

**Điểm cần nói thẳng:** khách vãng lai không có giỏ trên server.

---

### C5. Đặt hàng và chọn chi nhánh xử lý

**Nói kỹ thuật**
`POST /orders` chạy **một giao dịch**:
1. nạp khách, kiểm hình thức thanh toán; kiểm kiểu nhận hàng (giao tận nhà cần địa chỉ, nhận tại cửa hàng cần chọn cửa hàng);
2. **khoá giỏ** (`SELECT … FOR UPDATE`) và kiểm mọi dòng còn bán được (chống đặt trùng khi bấm hai lần);
3. **chọn chi nhánh:** `NearestStoreResolver` chọn chi nhánh đang mở, **đủ hàng cho cả đơn**, khớp địa chỉ nhất (so khớp chữ quận / thành phố, không dùng bản đồ): quận + thành phố 3 điểm, quận 2, thành phố 1; hoà thì chọn nơi còn nhiều hàng hơn rồi mã nhỏ nhất. Đơn nhận tại cửa hàng thì khách chọn. Không chi nhánh nào đủ cả đơn thì từ chối `OUT_OF_STOCK`, **không tách đơn**;
4. tạo đơn `PENDING`, chụp từng dòng vào `order_items` (giá lúc đặt), chụp thông tin người nhận;
5. tính giảm (combo → voucher → điểm) + phí giao; kiểm điều kiện thanh toán (trả góp từ 3.000.000đ);
6. lưu đơn, ghi lượt dùng voucher, điểm đã dùng, lịch sử trạng thái, bản ghi thanh toán / hồ sơ trả góp, hành vi `PURCHASE`, rồi **xoá giỏ**;
7. sau khi commit: phát sự kiện gửi mail "đã đặt" ở luồng riêng.

Một bước lỗi thì cả giao dịch lui lại; **đặt hàng không trừ kho** (chỉ kiểm đủ hàng). Thông tin hoá đơn công ty (tên, mã số thuế, địa chỉ) được ghi kèm nếu khách nhập.

**Nói đời thường**
Khi khách bấm "Đặt hàng", cửa hàng làm một loạt việc liền một mạch: kiểm giỏ, chọn cửa hàng gần địa chỉ và còn đủ hàng, tính tiền, ghi đơn, rồi dọn giỏ. Việc nào hỏng thì huỷ cả mẻ chứ không để đơn dở dang. Lúc đặt, hàng chưa bị lấy ra khỏi kho; chỉ khi nhân viên xác nhận mới giữ hàng thật, vì có khách đặt rồi không trả tiền, giữ hàng sớm thì hàng nằm không. Đổi lại, hiếm khi hai người cùng đặt chiếc cuối cùng thì người xác nhận sau sẽ được báo hết hàng.

**Điểm cần nói thẳng:** "gần nhất" chỉ là khớp chữ quận / thành phố; đặt không giữ hàng; chưa có tác vụ tự huỷ đơn chuyển khoản / thẻ treo quá hạn (khách hoặc nhân viên huỷ tay).

---

### C6. Thanh toán

Mỗi đơn có một khoản thanh toán chính (`payments`); trả góp có thêm hồ sơ trả góp. Bốn hình thức và phần huỷ / hoàn tiền:

#### C6a. COD (trả khi nhận hàng)
**Kỹ thuật:** khoản thanh toán `PENDING` khi đặt; nhân viên giao và thu tiền; khi đơn sang `DELIVERED` thì khoản chuyển `PAID` (ghi người xác nhận, giờ) và **tích điểm lúc này**. Phiếu giao hàng in ra có số tiền cần thu.
**Đời thường:** khách nhận hàng rồi mới trả tiền cho người giao. Cửa hàng chỉ ghi "đã thu tiền" khi giao xong.

#### C6b. Chuyển khoản VietQR
**Kỹ thuật:** trang thanh toán hiện QR với nội dung = mã đơn (`DH` + 8 số), đếm ngược hạn, nút sao chép. Ngân hàng / dịch vụ trung gian gọi webhook (định dạng kiểu SePay, xác thực khoá bí mật): chỉ nhận tiền **vào**; trùng `externalId` thì bỏ qua (idempotent); sai số tài khoản nhận → `UNMATCHED`; đọc mã đơn trong nội dung → khoá đơn → kiểm đúng hình thức, đang chờ, **đúng số tiền** → khoản `PAID`, giao dịch `MATCHED`, mail "đã nhận thanh toán". Không khớp (thiếu / thừa tiền, sai nội dung, đơn đã huỷ) thì giữ ở trang **Đối soát** để ADMIN gán tay (có thể chấp nhận số tiền khác kèm lý do) hoặc bỏ qua (bắt buộc lý do). Tiền về **một** tài khoản công ty; doanh thu chi nhánh vẫn tính từ đơn đã giao. Chế độ trình diễn: tự xác nhận sau 1 phút và có ô giả lập tiền về (phải tắt khi chạy thật).
**Đời thường:** khách quét mã QR, nội dung chuyển khoản là mã đơn. Khi ngân hàng báo "có tiền về với mã đơn này, đúng số tiền", đơn tự được ghi nhận đã trả. Trường hợp lạ (chuyển thiếu, ghi sai nội dung) thì cửa hàng không tự quyết mà để quản trị viên xem lại.

#### C6c. Thẻ quốc tế (Stripe, chế độ thử)
**Kỹ thuật:** đặt đơn xong → backend tạo phiên Stripe Checkout (VND, mã đơn) hoặc dùng lại phiên còn mở → khách sang trang Stripe (hệ thống không thấy số thẻ) → quay về trang cửa hàng (địa chỉ phải thuộc nguồn cho phép) → backend **hỏi lại Stripe** phiên đã trả chưa; có webhook (kiểm chữ ký, chống gửi lại sau 5 phút) thì xác nhận cả khi khách đóng trình duyệt. Chỉ ghi `PAID` khi đúng số tiền và đơn vị tiền. Đơn bị huỷ thì đóng phiên; tiền vẫn về thì chuyển `REFUND_PENDING`. Chỉ dùng **khoá thử** (thẻ 4242…); không có khoá thì hình thức bị ẩn.
**Đời thường:** khách được chuyển sang cổng thanh toán của Stripe để nhập thẻ; cửa hàng không bao giờ thấy số thẻ. Cửa hàng không tin lời "đã thanh toán" từ trang quay về mà tự hỏi lại Stripe cho chắc. Phần này chỉ chạy thử, không trừ tiền thật.

#### C6d. Trả góp 0%
**Kỹ thuật:** đơn từ 3.000.000đ, kỳ hạn 3 / 6 / 9 / 12 (mỗi đối tác có khoảng giá trị đơn riêng); khách chọn đối tác: thẻ tín dụng (kèm ngân hàng phát hành) hoặc công ty tài chính (CCCD). Tạo hồ sơ `PENDING_APPROVAL` → gửi đối tác qua **cổng chung** → kết quả về bằng webhook: **duyệt** thì lúc đó chốt `feePercent`, `feeAmount`, `netAmount` (đổi bảng phí sau không ảnh hưởng hồ sơ đã chốt) và đơn coi như đã thanh toán, được phép xác nhận; **từ chối** thì khách nộp lại đối tác khác hoặc đổi cách trả → giao hàng xong, đối tác chuyển tiền, nhân viên ghi nhận `SETTLED`. Huỷ đơn: hồ sơ `CANCELLED` và rút khỏi đối tác; chỉ khi đã `SETTLED` mới phát sinh khoản phải hoàn. Đối tác là **mô phỏng** (trả lời thay chỉ khi bật chế độ trình diễn).
**Đời thường:** khách chia nhỏ tiền trả mỗi tháng, không lãi. Công ty tài chính hoặc ngân hàng xét hồ sơ; được duyệt thì cửa hàng giao hàng, việc thu tiền hằng tháng của khách là việc của đối tác. Đổi lại, cửa hàng trả đối tác một khoản phí nên nhận về ít hơn giá trị đơn một chút.

#### C6e. Huỷ thanh toán và hoàn tiền
**Kỹ thuật:** đơn chuyển khoản / thẻ chưa trả có nút **Huỷ thanh toán**: đơn `CANCELLED`, trả lượt voucher, **đúng các sản phẩm của đơn quay lại giỏ**. Khoản đã trả mà huỷ thì `REFUND_PENDING`; nhân viên hoàn tiền **ngoài hệ thống** rồi bấm xác nhận (ghi người, giờ). Khách huỷ đơn chuyển khoản **đã trả** phải nhập tài khoản nhận hoàn (`REFUND_ACCOUNT_REQUIRED`; số tài khoản được che trong dữ liệu).
**Đời thường:** khách đổi ý ở trang QR thì bấm "Huỷ thanh toán", sản phẩm tự quay lại giỏ. Tiền đã trả mà huỷ thì cửa hàng ghi "chờ hoàn" và nhân viên chuyển lại cho khách bằng tay.

**Điểm cần nói thẳng:** hoàn tiền, ngân hàng, trả góp đều **mô phỏng / làm tay**, chưa nối dịch vụ thật.

---

### C7. Vòng đời đơn hàng

**Nói kỹ thuật**
Trạng thái: `PENDING → CONFIRMED → SHIPPING → DELIVERED`; `CANCELLED` từ `PENDING` hoặc `CONFIRMED`. `canMoveTo` chặn nhảy bước (`INVALID_ORDER_STATUS`). Mọi bước **khoá đơn** (`FOR UPDATE`) nên hai người cùng bấm sẽ xếp hàng, đi qua **một điểm ghi** `order_status_history` (ai, lúc nào) và phát sự kiện gửi email.
- **→ CONFIRMED:** kiểm đã thanh toán (chuyển khoản / thẻ `PAID`) hoặc trả góp đã duyệt (`PAYMENT_REQUIRED`, `INSTALLMENT_NOT_APPROVED`); **chốt giá vốn** từng dòng; khoá tồn kho (sắp theo mã phiên bản) và **trừ kho**, ghi sổ kho `OUT`; thiếu hàng thì `INSUFFICIENT_STOCK`, đơn vẫn `PENDING`; có thể tạo cảnh báo sắp hết hàng.
- **→ SHIPPING:** nhập mã vận đơn (chỉ để tra cứu, chưa nối đơn vị vận chuyển).
- **→ DELIVERED:** ghi `deliveredAt`; COD thành `PAID` và tích điểm; **phát hành phiếu bảo hành**; **ghi doanh số và hoa hồng** cho người đã xác nhận.
- **→ CANCELLED** (khách chỉ tự huỷ khi `PENDING`): hoàn kho đúng số đã trừ (dòng `RETURN`), xử lý khoản thanh toán (chờ → huỷ, đã trả → chờ hoàn), trả lượt voucher, hoàn điểm đã dùng (đơn đã trả thì trừ lại điểm đã tích và chi tiêu), mail "đã huỷ".
- **ADMIN** chỉ xem và **đổi chi nhánh của đơn `PENDING`** (chi nhánh mới phải đang mở); mọi thao tác xử lý khác bị `ADMIN_READ_ONLY`. Nhân viên chỉ vào đơn chi nhánh mình (`StoreAccessGuard`).
- In **hoá đơn** và **phiếu giao hàng** (COD có số tiền cần thu); khách xem tiến trình qua trang theo dõi công khai (mã ngẫu nhiên 64 ký tự trong email).

**Nói đời thường**
Đơn đi qua các chặng như một kiện hàng: *Mới đặt* → *Cửa hàng xác nhận* (đã giữ hàng trong kho) → *Đang giao* → *Đã giao*. Chỉ nhân viên của cửa hàng nhận đơn mới được "đẩy" đơn sang chặng kế tiếp, không ai nhảy cóc được. Mỗi chặng đều có ghi ai làm lúc nào, và khách nhận email báo từng bước. Đơn bị huỷ thì hàng về kho, mã giảm giá và điểm thưởng được trả lại khách. Quản trị viên không trực tiếp xử lý đơn mà chỉ nhìn tổng thể và chuyển đơn sang cửa hàng khác khi cửa hàng cũ hết hàng.

**Điểm cần nói thẳng:** đơn `SHIPPING` quên chuyển sang `DELIVERED` thì chưa có doanh thu, bảo hành, hoa hồng và không có nhắc việc.

---

### C8. Tồn kho, nhập hàng, chuyển kho, giá vốn

**Nói kỹ thuật**
- **Tồn kho theo chi nhánh × phiên bản.** Mọi biến động ghi **sổ kho** (nhập, xuất theo đơn, hoàn lại, chuyển đi / chuyển đến, kèm mã đơn / phiếu, người làm); không có chỗ "gõ trực tiếp số tồn".
- **Nhập hàng:** ADMIN quản lý nhà cung cấp (đã có phiếu thì chỉ "ngừng hợp tác", không xoá). Nhân viên lập **phiếu nhập** nhiều dòng (nhà cung cấp, phiên bản, số lượng, giá nhập). Phiếu **nháp** sửa / huỷ tự do; **hoàn tất** mới cộng tồn, ghi sổ kho và cập nhật **giá vốn bình quân gia quyền** = (tồn × giá vốn cũ + nhập × giá nhập) ÷ (tồn + nhập), tính trên tồn mọi chi nhánh. Khi đơn được xác nhận, giá vốn từng dòng được **chốt** để lợi nhuận không đổi về sau.
- **Chuyển kho:** chi nhánh gửi lập phiếu (nháp chỉ chi nhánh gửi thấy) → **gửi** (tồn gửi giảm ngay, không đủ thì báo từng dòng thiếu) → chi nhánh nhận **xác nhận** (tồn nhận tăng); huỷ phiếu đang chuyển thì hàng về chi nhánh gửi; sổ kho ghi loại chuyển (không tính là hàng nhập nên giá vốn không méo). ADMIN làm được mọi bước.
- **Nhập kho từ Excel** và **nhập sản phẩm từ Excel:** kiểm trước toàn bộ file, có lỗi thì **không ghi gì** (với nhập kho: xem lại `StockImportService` để khẳng định).
- **Cảnh báo:** khi xác nhận đơn trừ kho, so tồn trước / sau và tạo thông báo nội bộ tới nhân viên chi nhánh; trang Tồn kho hiện sắp hết / hết hàng.
- **Báo khi có hàng:** khách đăng ký ở phiên bản hết hàng ở mọi chi nhánh; tác vụ `StockAlertJob` chạy **mỗi 10 phút**, có hàng lại thì gửi **một** email.

**Nói đời thường**
Mỗi cửa hàng có kho riêng và một cuốn sổ ghi mọi lần hàng vào ra: nhập từ nhà cung cấp, bán ra, khách huỷ trả lại, chuyển sang cửa hàng khác. Không ai được tự sửa con số tồn mà không có chứng từ. Khi nhập hàng, cửa hàng tính giá vốn trung bình (10 cái giá 10 triệu cộng 10 cái giá 12 triệu thì giá vốn trung bình 11 triệu) để biết lời lỗ. Hàng chuyển giữa hai cửa hàng thì có phiếu: bên gửi xuất kho, bên nhận kiểm đủ rồi mới nhập kho; hàng đang trên đường không bán được ở đâu cả để khỏi bán trùng. Món nào hết hàng thì khách đăng ký "báo khi có hàng lại".

**Điểm cần nói thẳng:** phiếu chuyển kho treo (bên nhận không bấm) chưa có nhắc quá hạn.

---

### C9. Hậu mãi: bảo hành, bảo trì, trả hàng

**Nói kỹ thuật**
- **Phiếu bảo hành** sinh khi đơn `DELIVERED`, theo số tháng bảo hành của sản phẩm, tính từ ngày giao. Khách gửi `POST /warranty-requests` chỉ khi còn hạn và với đơn của mình; kèm ảnh (`POST /uploads/service-images`).
- **Bảo trì:** `POST /maintenance-requests`, có thể mất phí.
- **Trả hàng hoàn tiền:** `POST /return-requests` trong **7 ngày kể từ `deliveredAt`** (quy tắc cứng). Nhân viên chi nhánh của đơn: **duyệt → nhận hàng (chọn từng món còn bán được mới cộng lại kho) → hoàn tiền**. Số hoàn là **đúng số khách đã trả** (sau voucher, điểm, combo); điểm đã dùng hoàn lại, điểm đã tích tương ứng bị trừ.
- Khách theo dõi / huỷ ở trang Yêu cầu dịch vụ (`GET /service-requests/mine`, `POST /service-requests/{type}/{id}/cancel`). Nhân viên có ba hộp việc (bảo hành, bảo trì, đổi trả) với ghi chú xử lý và lý do từ chối. ADMIN chỉ xem.

**Nói đời thường**
Mua máy xong, cửa hàng cấp "phiếu bảo hành" có thời hạn. Máy lỗi trong thời hạn thì khách gửi yêu cầu kèm ảnh, nhân viên tiếp nhận và xử lý. Muốn trả máy thì trong 7 ngày kể từ lúc nhận; nhân viên kiểm hàng, món nào còn bán lại được thì nhập kho lại, rồi hoàn đúng số tiền khách thực sự đã trả (không phải giá niêm yết, vì khách có thể đã dùng mã giảm giá).

**Điểm cần nói thẳng:** hoa hồng nhân viên đã ghi lúc giao **không tự bị trừ** khi đơn bị trả hàng.

---

### C10. Điểm tích luỹ và hạng thành viên

**Nói kỹ thuật**
- **Tích:** 1 điểm / 10.000đ tiền hàng **thực trả** (sau giảm, không tính phí giao) nhân hệ số hạng. Thời điểm tích: chuyển khoản được xác nhận, thẻ đã trả, trả góp được duyệt; **COD khi giao**.
- **Dùng:** 1 điểm = 1.000đ, tối đa 10% giá trị hàng (sau voucher), chọn ở trang đặt hàng.
- **Hạng:** Thành viên → Bạc 50 triệu → Vàng 150 triệu → Kim cương 300 triệu **tổng chi tiêu**; ADMIN chỉnh ngưỡng và hệ số, hạ ngưỡng thì khách đủ điều kiện được nâng ngay; **hạng đã đạt không bị hạ**.
- **Huỷ / trả hàng:** hoàn điểm đã dùng; đơn đã trả tiền thì trừ lại điểm đã tích và chi tiêu đã cộng.
- Giao diện: thẻ thành viên theo màu hạng, tiến độ lên hạng, tab "Hạng & điểm" với lịch sử điểm.

**Nói đời thường**
Mua càng nhiều, điểm càng nhiều, giống thẻ thành viên ở cửa hàng: cứ 10.000đ tích 1 điểm, hạng cao thì được nhân điểm. Điểm đổi lại thành tiền giảm giá khi mua tiếp (1 điểm = 1.000đ, nhưng chỉ giảm tối đa 10% giá trị hàng). Điểm chỉ tính trên số tiền khách thực trả để không ai "lách" bằng cách dùng điểm rồi lại tích điểm tiếp. Đã lên hạng thì giữ hạng, kể cả khi sau đó có đơn bị huỷ.

---

### C11. Đánh giá, hỏi đáp, liên hệ

**Nói kỹ thuật**
- **Đánh giá:** `POST /reviews` (1–5 sao, nhận xét, tối đa 5 ảnh, được viết nhiều đánh giá cho một sản phẩm); nhãn "Đã mua hàng" và "Phân loại hàng" **suy ra từ đơn đã giao** của chính người viết. Hiện ngay (không duyệt trước); nút **Hữu ích**, lọc theo sao / có ảnh. Điểm sản phẩm chỉ tính từ đánh giá thật, tính lại sau mỗi thay đổi. ADMIN **ẩn** đánh giá vi phạm kèm lý do (người viết thấy lý do) hoặc hiện lại (`PATCH /admin/reviews/{id}/visibility`).
- **Hỏi đáp:** khách đã đăng nhập đặt câu hỏi (giới hạn mỗi ngày); câu hỏi chỉ hiện công khai **sau khi nhân viên trả lời**; nhân viên cũng ẩn được; có thông báo nội bộ khi có câu hỏi mới.
- **Liên hệ:** `POST /contact-requests` (không cần đăng nhập), giới hạn số lần theo IP và email; nhân viên xử lý ở hộp "Liên hệ khách hàng" (ghi chú, lý do từ chối).

**Nói đời thường**
Khách đã mua máy mới được ghi nhận là "đã mua hàng" khi chấm sao và đăng ảnh thật. Ai còn nghi ngờ trước khi mua thì đặt câu hỏi, cửa hàng trả lời rồi mới hiện cho mọi người cùng xem. Muốn nhắn riêng cho cửa hàng thì dùng form liên hệ. Bài đánh giá có lời lẽ vi phạm thì quản trị viên ẩn đi và nói rõ lý do chứ không xoá lặng lẽ.

---

### C12. Email và thông báo nội bộ

**Nói kỹ thuật**
- **Email đơn hàng:** mọi đổi trạng thái đi qua một điểm ghi lịch sử, phát **sự kiện**; mail được dựng và gửi **sau khi giao dịch commit**, trên **luồng riêng** (đơn lui giao dịch thì không gửi, mail lỗi không làm hỏng đơn). Mỗi mail ghi `email_log` (đã gửi / thất bại / bỏ qua). Mốc: đã đặt, đã nhận thanh toán, đã xác nhận, đang giao / sẵn sàng tại cửa hàng, đã giao, đã huỷ. Mail chỉ chứa mã đơn, sản phẩm, tiền, nơi nhận mức phường / tỉnh hoặc tên cửa hàng, **không có số điện thoại hay địa chỉ chi tiết**. Giới hạn số mail mỗi địa chỉ mỗi giờ; không gửi tới địa chỉ thử nghiệm (`.test`, `.invalid`).
- **Theo dõi đơn công khai:** liên kết trong mail có mã ngẫu nhiên 64 ký tự, chỉ hiện tiến trình và sản phẩm.
- **Thông báo nội bộ (chuông):** gắn với chi nhánh hoặc nhóm chung, trạng thái **đã đọc riêng từng người**. Loại: đơn mới, đơn khách huỷ, hàng sắp hết, yêu cầu hậu mãi, phiếu chuyển kho, câu hỏi sản phẩm.

**Nói đời thường**
Mỗi lần đơn sang bước mới, khách nhận một email báo tin, có đường link xem tiến trình mà không cần đăng nhập. Email gửi "chạy nền" nên có lỗi mạng cũng không làm hỏng đơn. Bên trong cửa hàng, nhân viên có "cái chuông": có đơn mới, có khách huỷ, có hàng sắp hết thì chuông báo đúng cho nhân viên của cửa hàng đó; ai đọc rồi thì chỉ riêng người đó thấy là đã đọc.

---

### C13. Khuyến nghị và trợ lý AI

**Nói kỹ thuật**
- **Thu thập hành vi:** xem, bấm, thêm giỏ, mua, thích được ghi vào bảng hành vi (mua được ghi trong giao dịch đặt hàng).
- **Cập nhật 30/11 (nhánh Yle):** gợi ý *Tương tự* mặc định dùng cosine; *Mua kèm* xếp theo luật kết hợp (confidence, lift); công thức cũ chỉ còn làm baseline offline. Số đo trong `AI_Service/README.md` là lần đo 29/11, cần chạy lại.
- **Khuyến nghị (AI Service, FastAPI):** mô hình lai giữa lọc theo nội dung (đặc trưng sản phẩm) và ALS (hành vi), **huấn luyện lại mỗi ngày**. Backend gọi AI (thời hạn chờ 3 giây), AI trả danh sách kèm lý do, backend kiểm sản phẩm còn bán rồi trả về. AI chậm / ngừng thì dùng **danh sách dự phòng** (phổ biến, cùng danh mục). Bốn khu: dành cho bạn, tương tự, **mua kèm** (quan hệ phụ kiện, có lọc tương thích), **nâng cấp** (cùng danh mục, giá cao hơn tối đa 30%, không kém thông số nào).
- **Khách mới:** bảng hỏi sở thích (loại sản phẩm bắt buộc, tầm giá, hãng, nhu cầu, mô tả tự do phân tích cục bộ không gọi LLM); không có sản phẩm khớp thì trả số lượng còn lại sau từng điều kiện chứ không tự nới lỏng.
- **Chatbot (RAG + Function Calling):** chính sách được cắt đoạn, mã hoá vector (`multilingual-e5-small`), lưu pgvector; mô hình ngôn ngữ (Ollama + Qwen3 8B) truy hồi đoạn liên quan và gọi công cụ (tìm sản phẩm, chi tiết, tra đơn, giỏ, bảo hành, tìm cửa hàng) **bằng chính token của khách**, nên backend vẫn kiểm quyền như request bình thường. Thêm giỏ / huỷ đơn luôn cần khách **bấm xác nhận**. Câu trả lời hiện dần, hội thoại được lưu, giới hạn tin theo tài khoản và IP. Mô hình ngừng thì chatbot tự trả lời theo từ khoá hoặc báo tạm ngưng (503).
- **ADMIN theo dõi:** trang **Gợi ý sản phẩm** (mô hình đang dùng, Precision / Recall / NDCG chạy lại được, tỉ lệ bấm / chuyển đổi từng khu) và trang **Lịch sử chatbot**.

**Nói đời thường**
Cửa hàng ghi nhớ khách hay xem gì, mua gì để gợi ý món hợp ý, kèm lời giải thích ("vì bạn đã xem…"). Khách mới chưa có gì để gợi ý thì được hỏi vài câu về sở thích. Trợ lý chat như một nhân viên tư vấn trực cả ngày: hỏi chính sách bảo hành thì trả lời theo tài liệu của cửa hàng; hỏi "đơn của tôi đâu" thì tra đúng đơn của chính khách đó (không xem được đơn người khác); việc quan trọng như thêm giỏ hay huỷ đơn thì luôn chờ khách bấm đồng ý. Nếu "bộ não AI" nghỉ thì cửa hàng vẫn bán bình thường, chỉ là gợi ý bớt thông minh.

**Điểm cần nói thẳng:** nâng cấp chỉ có gợi ý cho khoảng 7% sản phẩm và mua kèm chưa hơn "bán chạy nhất" trên dữ liệu mô phỏng (chi tiết `AI_Service/CauHoi.md`); mô hình nhỏ chạy cục bộ nên đôi lúc chậm / sai; ADMIN xem lịch sử chat nhưng chưa có nhật ký truy cập.

---

### C14. Nhân sự, phân công, phân quyền

**Nói kỹ thuật**
- **Bốn vai trò**; tài khoản nội bộ có **đúng một** vai trò, không đồng thời là khách.
- **Tuyển:** quản lý chi nhánh chỉ tuyển **STAFF** vào chi nhánh mình (`ROLE_NOT_ASSIGNABLE`); ADMIN tuyển STAFF / quản lý mọi chi nhánh và tạo ADMIN (gõ lại tên đăng nhập để xác nhận, mật khẩu tạm ngẫu nhiên hiện một lần). Chi nhánh phải đang mở; mỗi chi nhánh tối đa **một** quản lý.
- **Mật khẩu tạm:** phải đổi ở lần đăng nhập đầu, hết hạn sau 7 ngày. Nhân sự không có luồng quên mật khẩu qua email.
- **Phân công:** `employee_assignments`, mỗi nhân viên một phân công đang mở; chuyển chi nhánh thì kết thúc phân công cũ, mở mới, **thu hồi phiên** (lịch sử được giữ).
- **Đổi vai trò / khoá / cho nghỉ / xoá mềm:** ADMIN đổi STAFF ↔ BRANCH_MANAGER, khoá, xoá mềm; quản lý cho nhân viên chi nhánh mình nghỉ; **tất cả đều thu hồi phiên**. Không tắt / xoá / hạ **ADMIN cuối cùng** (`LAST_ADMIN`).
- **Kiểm quyền:** `StoreAccessGuard` đọc vai trò và chi nhánh hiện tại từ database ở mỗi request; ngoài phạm vi trả 403 (`ACCESS_DENIED`, `NO_ACTIVE_STORE_ASSIGNMENT`, `ADMIN_READ_ONLY`). Kiểm chứng bằng **ma trận quyền** (5 kiểu người gọi).

**Nói đời thường**
Ở cửa hàng thật, quản lý chi nhánh tuyển nhân viên cho chi nhánh mình, còn tổng giám đốc (ADMIN) lo toàn hệ thống. Mỗi nhân viên chỉ vào được "khu vực" của chi nhánh mình, như thẻ ra vào chỉ mở cửa tầng của mình. Nhân viên mới nhận mật khẩu tạm và phải đổi ngay. Đổi chỗ làm hay nghỉ việc thì thẻ cũ bị thu ngay, không phải chờ hết hạn. Hệ thống không bao giờ để mất người quản trị cuối cùng.

---

### C15. Báo cáo, hoa hồng, dashboard, nhật ký, đối soát

**Nói kỹ thuật**
- **Doanh thu** tính từ đơn `DELIVERED` theo `delivered_at`; hoàn tiền tính theo ngày hoàn tất (`completed_at`). STAFF không xem doanh thu; quản lý xem chi nhánh mình; ADMIN xem tất cả (kiểm ở backend theo vai trò).
- **Báo cáo:** theo chi nhánh, ngày, danh mục, phương thức thanh toán, nhân viên, top sản phẩm, combo; **giá vốn hàng bán, lợi nhuận gộp, biên lợi nhuận** (dòng chưa có giá vốn bị loại khỏi phép tính và đếm riêng); xuất Excel; báo cáo hàng nhập kho; panel **insights** chiến lược (`GET /admin/reports/insights`).
- **Hoa hồng:** `SalesRecorder` ghi lúc giao cho **nhân viên đã xác nhận đơn**, **1% tổng đơn** (`app.sales.commission-rate`), lưu `sales_records`.
- **Dashboard** theo vai trò: ADMIN toàn hệ thống; quản lý số liệu chi nhánh; nhân viên "Việc của tôi hôm nay" (chỉ bộ đếm, không có tiền).
- **Nhật ký thao tác** (`AuditLogFilter`): mọi request ghi (POST / PUT / PATCH / DELETE) **thành công** của nhân sự thành một dòng (ai, vai trò, giờ, hành động, đối tượng, IP, dữ liệu đã che mật khẩu / thẻ / CCCD / token); chỉ thêm, không sửa / xoá; chỉ ADMIN xem. Ghi đồng bộ sau thao tác, lỗi ghi bị bỏ qua nên có thể mất dòng; lượt chỉ xem không ghi.
- **Đối soát chuyển khoản:** nhật ký mọi giao dịch ngân hàng (khớp / cần xem / không khớp) để ADMIN gán hoặc bỏ qua có lý do (xem C6b).

**Nói đời thường**
Cuối tháng quản lý mở báo cáo xem cửa hàng bán được bao nhiêu, lời bao nhiêu, mặt hàng nào chạy. Doanh thu chỉ tính khi hàng đã giao tới tay khách, không tính lúc mới đặt. Nhân viên chốt được đơn thì được 1% hoa hồng. Mọi thao tác thay đổi dữ liệu của nhân viên đều được ghi vào "cuốn nhật ký" mà chỉ quản trị viên đọc và không ai sửa được, như camera ghi hình trong cửa hàng. Mỗi người chỉ thấy phần số liệu đúng chức vụ của mình: nhân viên không xem được tiền.

---

### C16. Quản trị danh mục và cấu hình (ADMIN)

**Nói kỹ thuật**
Chỉ ADMIN: sản phẩm (thêm sửa, ảnh tải lên, phiên bản, thông số theo danh mục, **nhập từ Excel** kiểm trước toàn file), danh mục, thương hiệu, khuyến mãi, voucher (đã dùng thì khoá), combo, chi nhánh, phí giao từng tỉnh, **hạng thành viên** (ngưỡng và hệ số), điều kiện và bảng phí từng đối tác trả góp, nhà cung cấp, đánh giá (ẩn / hiện), người dùng (lọc theo vai trò / trạng thái / ngày tạo, khoá, đổi vai trò, xoá mềm, tạo ADMIN). Mọi thao tác ghi vào nhật ký (C15) và xoá cache liên quan (C17). Sản phẩm đã có đơn nên **ngừng bán** thay vì xoá.

**Nói đời thường**
Quản trị viên là người "bày hàng và đặt giá": đưa sản phẩm lên kệ, đặt khuyến mãi, phát mã giảm giá, mở thêm chi nhánh, quy định phí ship từng tỉnh. Nhân viên chi nhánh không được đụng vào những việc này vì ảnh hưởng toàn hệ thống.

---

### C17. Việc chạy nền, cache, bảo mật chung

**Nói kỹ thuật**
- **Tác vụ định kỳ** (`@Scheduled`, backend chỉ có hai): `StockAlertJob` mỗi 10 phút (email báo có hàng lại); `WishlistPriceAlertJob` mỗi giờ (so giá hiện tại với mốc của danh sách yêu thích: giảm thì gom các sản phẩm của một khách vào một email rồi hạ mốc; tăng lại thì nâng mốc để lần giảm sau báo tiếp). **Huấn luyện lại khuyến nghị** chạy mỗi ngày ở AI Service.
- **Cache Redis:** danh mục, thương hiệu, chi tiết sản phẩm, báo cáo; tự xoá khi dữ liệu đổi; Redis lỗi thì đọc thẳng database; tồn kho không cache.
- **Bảo mật:** mật khẩu băm, JWT ngắn hạn + refresh có thể thu hồi, giới hạn tốc độ (đăng ký, refresh, liên hệ, chatbot, email), khoá đăng nhập, escape dữ liệu người dùng trên giao diện, che dữ liệu nhạy cảm trong nhật ký, trình duyệt không gọi thẳng AI Service (backend gọi kèm khoá nội bộ).
- **Triển khai:** Docker Compose gồm `postgres`, `redis`, `backend`, `ai-service`, `frontend` (nginx là cổng vào duy nhất, chuyển tiếp `/api`, `/uploads`).

**Nói đời thường**
Phía sau cửa hàng có hai "robot" làm việc đều đặn: một con cứ 10 phút xem món nào có hàng lại thì nhắn khách đã đăng ký, một con mỗi giờ xem món yêu thích nào giảm giá thì báo khách. Những dữ liệu hay xem được ghi nhớ sẵn cho trang web tải nhanh, và tự cập nhật khi có thay đổi. Hệ thống luôn chặn người lạ dò mật khẩu hay gửi quá nhiều yêu cầu.

**Điểm cần nói thẳng:** không có tác vụ tự huỷ đơn treo, nhắc phiếu chuyển kho quá hạn hay nhắc đơn `SHIPPING` quá lâu.

---

### C18. Ba luồng xuyên suốt để kể từ đầu đến cuối

#### C18a. Một đơn chuyển khoản trọn vẹn

| Bước | Nói kỹ thuật | Nói đời thường |
|---|---|---|
| 1 | Khách thêm vào giỏ (`POST /cart/items`), server tính giá, combo | Khách bỏ máy và ốp lưng vào giỏ, thấy giá đã giảm combo |
| 2 | `POST /orders`: khoá giỏ, chọn chi nhánh, tạo đơn `PENDING`, tính tiền, tạo khoản thanh toán `PENDING`, xoá giỏ, phát mail "đã đặt" sau commit | Khách bấm Đặt hàng; cửa hàng ghi đơn, chọn cửa hàng gần nhất còn đủ hàng, gửi email xác nhận |
| 3 | Trang QR với mã `DH` + 8 số | Khách quét mã QR để chuyển tiền |
| 4 | Webhook ngân hàng → khớp mã và số tiền → `PAID`, tích điểm, mail "đã nhận thanh toán" | Ngân hàng báo có tiền, đơn tự chuyển sang "đã thanh toán" |
| 5 | Nhân viên `PATCH …/status` → `CONFIRMED`: chốt giá vốn, trừ kho, ghi sổ kho `OUT` | Nhân viên xác nhận, hàng được giữ ra khỏi kho |
| 6 | → `SHIPPING` kèm mã vận đơn, mail "đang giao" | Hàng giao đi, khách nhận email kèm link theo dõi |
| 7 | → `DELIVERED`: phát phiếu bảo hành, ghi hoa hồng; doanh thu tính từ đây | Giao xong: khách có phiếu bảo hành, nhân viên có hoa hồng, đơn tính vào doanh thu |
| 8 | Khách đánh giá có nhãn "Đã mua hàng"; trong 7 ngày có thể gửi yêu cầu trả hàng | Khách chấm sao, hoặc trả máy trong 7 ngày nếu không ưng |

#### C18b. Một đơn bị huỷ sau khi đã xác nhận

| Nói kỹ thuật | Nói đời thường |
|---|---|
| `CONFIRMED → CANCELLED`: khoá đơn, hoàn kho đúng các dòng `OUT` bằng dòng `RETURN` về đúng chi nhánh, khoản `PAID → REFUND_PENDING`, trả lượt voucher, hoàn điểm đã dùng và trừ điểm đã tích, mail "đã huỷ" | Hàng được cất lại kho, mã giảm giá và điểm trả lại khách, tiền của khách được ghi "chờ hoàn" để nhân viên chuyển lại bằng tay |

#### C18c. Một yêu cầu trả hàng

| Nói kỹ thuật | Nói đời thường |
|---|---|
| Kiểm `deliveredAt` trong 7 ngày → nhân viên duyệt → nhận hàng, chọn món bán lại được để cộng kho (`RETURN`) → hoàn đúng số đã trả, hoàn điểm đã dùng, trừ điểm đã tích; hoàn tiền trừ vào doanh thu kỳ hoàn tất | Khách trả máy trong 7 ngày, nhân viên kiểm máy còn tốt thì nhập lại kho rồi trả lại đúng số tiền khách đã bỏ ra |

---

### C19. Những điểm yếu chung của nghiệp vụ (nên tự nói trước)

1. **Chưa nối dịch vụ thật:** hoàn tiền (làm tay), vận chuyển (chỉ có mã vận đơn), trả góp (đối tác mô phỏng), ngân hàng (webhook kiểu SePay, có chế độ giả lập), Stripe (chỉ khoá thử).
2. **Thiếu tác vụ tự động** (chỉ có 2 `@Scheduled`): không tự huỷ đơn chuyển khoản / thẻ treo, không nhắc phiếu chuyển kho, không nhắc đơn `SHIPPING` quá lâu.
3. **Đặt hàng không giữ hàng, không tách đơn;** "gần nhất" chỉ khớp chữ quận / thành phố.
4. **Đăng ký thường không xác minh email.**
5. **Hoa hồng không bị đảo khi trả hàng;** nhật ký thao tác có thể mất dòng và không ghi lượt xem.
6. **Khuyến nghị** nâng cấp / mua kèm chưa hơn đường cơ sở trên dữ liệu mô phỏng.
7. **Chưa có xác thực hai lớp cho ADMIN;** khôi phục ADMIN duy nhất phải qua vận hành.


---

### C20. Nghiệp vụ con (tách nhỏ từ các nhóm C1–C17)

Các nhóm C1–C17 gộp nhiều việc nhỏ. Phần này tách từng việc thành một nghiệp vụ riêng, mỗi việc có hai cách nói. Mã tham chiếu (ví dụ "thuộc C3") cho biết nhóm cha.

#### Nhóm tài khoản (thuộc C1)

**C20.1. Đăng ký tài khoản khách**
- *Kỹ thuật:* `POST /auth/register` → chuẩn hoá email, kiểm trùng email / tên đăng nhập, băm mật khẩu, tạo `users` + `user_roles` (CUSTOMER) + `customer_profiles` (điểm 0, hạng `MEMBER`). Giới hạn theo IP (Redis `ratelimit:…`, mặc định 10 lần / giờ). **Không xác minh email** (nói thẳng).
- *Đời thường:* khách điền email, tên, mật khẩu là có tài khoản và thẻ thành viên bậc thấp nhất. Một người không tạo hàng loạt tài khoản từ một máy được.

**C20.2. Đăng nhập, làm mới phiên, đăng xuất**
- *Kỹ thuật:* `POST /auth/login` trả access token JWT 30 phút và refresh token 7 ngày (lưu băm SHA-256 trong Redis); `POST /auth/refresh` đổi token, token cũ bị `GETDEL`; `POST /auth/logout` xoá token. Sai mật khẩu 5 lần trong 15 phút thì khoá 15 phút.
- *Đời thường:* đăng nhập như quẹt thẻ vào cửa; thẻ tạm có hạn nửa tiếng và tự gia hạn êm; bấm đăng xuất thì thẻ bị huỷ ngay.

**C20.3. Đăng nhập bằng Google**
- *Kỹ thuật:* backend xác minh ID token (chữ ký RS256, issuer, audience, hạn); chỉ gắn vào tài khoản cùng email khi Google đã xác minh email (`users.google_sub` unique); nhân sự không dùng được.
- *Đời thường:* bấm "Đăng nhập bằng Google", cửa hàng nhờ Google xác nhận "đúng người này" rồi cho vào, khỏi nhớ mật khẩu.

**C20.4. Quên mật khẩu**
- *Kỹ thuật:* token ngẫu nhiên, lưu băm trong Redis 30 phút, dùng một lần; đặt lại xong thì thu hồi mọi phiên; phản hồi luôn như nhau dù email có tồn tại hay không; giới hạn số yêu cầu mỗi giờ cho mỗi email; chỉ tài khoản khách.
- *Đời thường:* quên mật khẩu thì nhận email có đường link hiệu lực nửa tiếng; bấm vào, đặt mật khẩu mới, mọi máy khác tự đăng xuất.

**C20.5. Mật khẩu tạm của nhân sự**
- *Kỹ thuật:* `users.must_change_password`, `password_expires_at` (7 ngày); lần đầu đăng nhập bị buộc đổi; tạo ADMIN thì mật khẩu ngẫu nhiên hiện một lần.
- *Đời thường:* nhân viên mới nhận mật khẩu tạm như chìa khoá mượn, phải đổi sang chìa riêng ngay lần đầu, không đổi thì hết hạn.

**C20.6. Hồ sơ, đổi mật khẩu, ảnh đại diện**
- *Kỹ thuật:* `GET/PUT /users/me`, `/users/me/profile` (địa chỉ mặc định ở `customer_profiles`), `PUT /users/me/password` (thu hồi phiên), `POST /uploads/avatar` (Cloudinary nếu có khoá, cắt vuông quanh khuôn mặt, xoá ảnh cũ; không thì lưu trên máy chủ). Tài khoản chỉ dùng được ảnh do chính hệ thống lưu.
- *Đời thường:* khách tự sửa thông tin, đổi mật khẩu, đổi ảnh đại diện; địa chỉ đã lưu được điền sẵn khi mua.

#### Nhóm sản phẩm và duyệt hàng (thuộc C2)

**C20.7. Lọc và tìm sản phẩm**
- *Kỹ thuật:* tab danh mục, thương hiệu, khoảng giá, từ khoá, phân trang; lọc thông số theo danh mục (`product_filter_values`, `category_attributes`) và theo nhu cầu (`needs`, `product_needs`); gợi ý tìm kiếm có giới hạn theo IP (`ratelimit:suggest:`).
- *Đời thường:* khách thu hẹp từ hàng nghìn món xuống vài món hợp: "điện thoại Samsung, 10–15 triệu, 8GB RAM" hoặc "máy học tập – văn phòng".

**C20.8. Phiên bản và màu sắc**
- *Kỹ thuật:* `product_variants` (bộ nhớ, RAM, màu, giá, tồn); `product_images.color` để ảnh đổi theo màu được chọn; thông số riêng phiên bản (`product_specifications.variant_id`).
- *Đời thường:* chọn màu đỏ thì ảnh đổi sang máy màu đỏ; chọn bản 256GB thì giá đổi theo.

**C20.9. So sánh sản phẩm**
- *Kỹ thuật:* tối đa 4 sản phẩm cùng danh mục; bảng giá (đánh dấu rẻ nhất), thương hiệu, đánh giá, bảo hành, tồn kho, thông số; tô nổi dòng khác nhau, có chế độ chỉ hiện điểm khác nhau.
- *Đời thường:* bày bốn chiếc máy cạnh nhau để thấy ngay chiếc nào hơn ở đâu.

**C20.10. Yêu thích và báo giảm giá**
- *Kỹ thuật:* `wishlist_items` (unique `(user_id, product_id)`) lưu `price_at_add`, `last_alert_price`; `WishlistPriceAlertJob` mỗi giờ so giá hiện tại (đã tính khuyến mãi), giảm thì gom vào một email rồi hạ mốc, tăng lại thì nâng mốc.
- *Đời thường:* thả tim món thích, khi món đó rẻ đi cửa hàng nhắn email báo ngay.

**C20.11. Sản phẩm đã xem**
- *Kỹ thuật:* lưu ở trình duyệt, tối đa 10, hiện giá mới nhất; không đồng bộ giữa máy. Hành vi xem / bấm gửi về `user_interactions` khi đã đăng nhập.
- *Đời thường:* trang chủ nhớ giùm những món khách vừa mở để xem lại; máy khác thì không có.

**C20.12. Hỏi đáp sản phẩm**
- *Kỹ thuật:* `product_questions` (khách đã đăng nhập, giới hạn mỗi ngày); chỉ hiện công khai khi đã có trả lời và không bị ẩn; nhân viên trả lời hoặc ẩn; thông báo nội bộ khi có câu hỏi mới.
- *Đời thường:* khách hỏi "máy này có sạc nhanh không", nhân viên trả lời rồi câu hỏi mới hiện cho mọi người xem.

**C20.13. Báo khi có hàng lại**
- *Kỹ thuật:* `stock_subscriptions` (unique `(user_id, variant_id)`); chỉ mở khi phiên bản hết hàng ở mọi chi nhánh; `StockAlertJob` mỗi 10 phút gửi một email rồi xoá đăng ký.
- *Đời thường:* món hết hàng thì khách để lại "báo tôi", có hàng là nhận email, khỏi canh trang web.

**C20.14. Trang chính sách và SEO**
- *Kỹ thuật:* `content_pages` (slug, tiêu đề, nội dung HTML, `is_published`); `robots.txt`, sitemap, thẻ SEO và JSON-LD cho sản phẩm.
- *Đời thường:* các trang giới thiệu, điều khoản, chính sách bảo hành do cửa hàng soạn sẵn; Google dễ tìm thấy sản phẩm.

#### Nhóm giá và ưu đãi (thuộc C3)

**C20.15. Khuyến mãi theo đợt**
- *Kỹ thuật:* `promotions` + `promotion_products` (mức riêng từng sản phẩm); check thời gian (`end_date > start_date`), % không quá 100; lấy giá thấp hơn giữa giảm thủ công và khuyến mãi, không cộng dồn. Flash sale trang chủ chỉ hiện sản phẩm đang khuyến mãi thật.
- *Đời thường:* "giảm 10% tuần này cho dòng máy A": hết hạn thì giá tự trở lại như cũ.

**C20.16. Combo mua kèm**
- *Kỹ thuật:* `combos`, `combo_items` (PERCENT hoặc AMOUNT), `order_combos` (chụp tên combo); tự áp khi giỏ đủ món, bỏ món chính thì món kèm về giá thường; mỗi sản phẩm chính một món kèm cùng loại; trang Combo gợi ý món kèm từ quan hệ "thường mua cùng".
- *Đời thường:* mua máy kèm ốp lưng và kính cường lực thì ốp và kính được giảm giá, giỏ tự tính.

**C20.17. Voucher**
- *Kỹ thuật:* `vouchers` (`discount_percent`, `max_discount`, `min_order_amount`, `usage_limit`, `per_customer_limit`), `voucher_categories`, `voucher_usages` (`released_at` khi trả lượt); khoá dòng khi dùng; đã từng dùng thì không xoá.
- *Đời thường:* nhập mã giảm 10% cho đơn từ 5 triệu; mã hết lượt hoặc chưa đủ điều kiện sẽ báo rõ lý do.

**C20.18. Dùng điểm khi thanh toán**
- *Kỹ thuật:* chọn số điểm ở trang đặt hàng; 1 điểm = 1.000đ, tối đa 10% giá trị hàng sau voucher; ghi `orders.points_used`, `points_discount`, `loyalty_transactions` (`REDEEM`).
- *Đời thường:* đổi điểm tích lũy thành tiền để trừ vào đơn, nhưng không quá một phần mười giá trị hàng.

**C20.19. Phí giao hàng theo tỉnh**
- *Kỹ thuật:* `shipping_fee_rules` (unique theo tên tỉnh không phân biệt hoa thường); mặc định 30.000đ; 0đ = miễn phí tỉnh đó; nhận tại cửa hàng miễn phí; checkout làm mới phí khi chọn tỉnh, định kỳ 30 giây và kiểm lại trước khi gửi; đơn đã đặt giữ nguyên phí.
- *Đời thường:* chọn tỉnh nào thì thấy ngay tiền ship của tỉnh đó; đặt xong rồi thì cửa hàng đổi bảng phí cũng không ảnh hưởng.

#### Nhóm đặt hàng (thuộc C4, C5)

**C20.20. Nhận hàng tại cửa hàng hay giao tận nhà**
- *Kỹ thuật:* `orders.delivery_type` (`HOME_DELIVERY` / `PICKUP`); giao tận nhà cần địa chỉ (tỉnh, phường, địa chỉ chi tiết), nhận tại cửa hàng cần chọn cửa hàng và miễn phí; ADMIN đổi chi nhánh đơn `PICKUP` thì địa chỉ nhận đi theo chi nhánh mới.
- *Đời thường:* khách chọn ship về nhà (có phí) hoặc tự đến cửa hàng lấy (miễn phí).

**C20.21. Gán chi nhánh xử lý đơn**
- *Kỹ thuật:* `NearestStoreResolver` chấm điểm khớp chữ quận / thành phố, chỉ xét chi nhánh đang mở và đủ hàng cho cả đơn; không đủ thì `OUT_OF_STOCK`.
- *Đời thường:* cửa hàng tự chọn chi nhánh gần địa chỉ giao và còn đủ hàng để xử lý đơn.

**C20.22. Thông tin xuất hoá đơn công ty**
- *Kỹ thuật:* `orders.invoice_company`, `invoice_tax_code`, `invoice_address` (tuỳ chọn); khách in hoá đơn đơn mình, nhân viên in hoá đơn và phiếu giao hàng.
- *Đời thường:* khách mua cho công ty điền tên, mã số thuế để xuất hoá đơn; phiếu giao hàng ghi sẵn số tiền cần thu nếu trả khi nhận.

**C20.23. Theo dõi đơn không cần đăng nhập**
- *Kỹ thuật:* `orders.tracking_token` (64 ký tự ngẫu nhiên, unique) nằm trong liên kết email; trang công khai chỉ hiện tiến trình và sản phẩm.
- *Đời thường:* bấm vào link trong email là thấy đơn đang ở đâu, không cần mật khẩu.

**C20.24. Mua lại đơn cũ**
- *Kỹ thuật:* `OrderReorderService` thêm sản phẩm của đơn đã giao hoặc đã huỷ vào giỏ với **giá hiện tại**, báo món nào không còn bán.
- *Đời thường:* một cú bấm để mua lại bộ đồ cũ, giá là giá hôm nay.

**C20.25. Khách tự huỷ đơn**
- *Kỹ thuật:* chỉ khi `PENDING` (`POST /orders/{id}/cancel`); đơn chuyển khoản đã trả phải kèm tài khoản nhận hoàn (`REFUND_ACCOUNT_REQUIRED`); trả voucher, hoàn điểm, mail "đã huỷ".
- *Đời thường:* chưa xác nhận thì khách tự bỏ đơn được; đã trả tiền thì cho biết số tài khoản để cửa hàng chuyển lại.

#### Nhóm thanh toán (thuộc C6)

**C20.26. Đối soát chuyển khoản**
- *Kỹ thuật:* `bank_transactions` lưu mọi giao dịch webhook (`MATCHED / UNMATCHED / REVIEW / RESOLVED / IGNORED`); ADMIN gán vào đơn (có thể chấp nhận số tiền khác, kèm lý do) hoặc bỏ qua (bắt buộc lý do); có ô giả lập ngân hàng ở chế độ trình diễn.
- *Đời thường:* sổ ghi mọi lần ngân hàng báo có tiền; khoản lạ (chuyển thiếu, ghi sai nội dung) được quản trị viên xem lại thủ công.

**C20.27. Ghi nhận đã nhận tiền thủ công**
- *Kỹ thuật:* nhân viên `POST /admin/orders/{id}/payment/confirm`; chỉ khoản `PENDING`; ghi `confirmed_by` và giờ.
- *Đời thường:* tiền đã về mà hệ thống chưa tự nhận ra thì nhân viên tự xác nhận và có tên người xác nhận.

**C20.28. Hồ sơ trả góp và thu theo kỳ**
- *Kỹ thuật:* `installment_orders` (đối tác, kỳ hạn, phí, tiền thực nhận, `SETTLED`), `installment_payments` (từng kỳ, unique `(installment_id, payment_number)`); nhân viên ghi kỳ thu `POST /admin/installments/{id}/periods/{number}/pay`; ADMIN chỉnh đối tác và bảng phí (`installment_partners`, `installment_fee_rates`).
- *Đời thường:* mỗi đơn trả góp có lịch trả từng tháng; cửa hàng theo dõi kỳ nào đã thu, đối tác nào đã chuyển tiền.

**C20.29. Hoàn tiền và tài khoản nhận hoàn**
- *Kỹ thuật:* `payments.refund_bank / refund_account_number / refund_account_holder` (số tài khoản được che trong dữ liệu); `REFUND_PENDING → REFUNDED` do nhân viên xác nhận (`refunded_by`, `refunded_at`).
- *Đời thường:* tiền trả lại khách được nhân viên chuyển bằng tay rồi ghi vào hệ thống.

#### Nhóm kho (thuộc C8)

**C20.30. Nhà cung cấp**
- *Kỹ thuật:* `suppliers` do ADMIN quản lý; tên unique không phân biệt hoa thường; đã có phiếu thì chỉ chuyển "ngừng hợp tác".
- *Đời thường:* danh sách nơi cửa hàng nhập hàng; nhà cung cấp cũ không bị xoá vì chứng từ vẫn cần tra.

**C20.31. Phiếu nhập kho và giá vốn bình quân**
- *Kỹ thuật:* `purchase_receipts` (`DRAFT / COMPLETED / CANCELLED`), `purchase_receipt_items`; hoàn tất mới cộng `inventory`, ghi `stock_movements` (`IN`) kèm `receipt_id`, cập nhật `product_variants.average_cost`.
- *Đời thường:* nhập hàng có phiếu, phiếu nháp sửa thoải mái, bấm hoàn tất thì hàng mới vào kho và giá vốn được tính lại.

**C20.32. Nhập kho từ Excel**
- *Kỹ thuật:* `StockImportService` (xem lại mã để khẳng định "tất cả hoặc không" và việc ghi sổ kho từng dòng).
- *Đời thường:* nhập nhiều mặt hàng một lần từ file bảng tính thay vì gõ từng dòng.

**C20.33. Chuyển kho giữa chi nhánh**
- *Kỹ thuật:* `stock_transfers` (`DRAFT / IN_TRANSIT / RECEIVED / CANCELLED`), `stock_transfer_items`; gửi trừ bên gửi (`TRANSFER_OUT`), nhận cộng bên nhận (`TRANSFER_IN`), huỷ phiếu đang chuyển trả hàng về bên gửi.
- *Đời thường:* chi nhánh dư hàng gửi sang chi nhánh thiếu, có phiếu hai đầu xác nhận.

**C20.34. Cảnh báo sắp hết hàng**
- *Kỹ thuật:* khi xác nhận đơn, so tồn trước / sau và tạo `staff_notifications` cho chi nhánh đó; trang Tồn kho hiện sắp hết / hết hàng.
- *Đời thường:* chuông báo cho nhân viên biết món nào sắp hết để nhập thêm.

**C20.35. Chốt giá vốn dòng đơn**
- *Kỹ thuật:* lúc xác nhận ghi `order_items.unit_cost` từ `average_cost` hiện tại; báo cáo lợi nhuận dùng giá trị đã chốt.
- *Đời thường:* mỗi món bán ra ghi nhớ lúc đó mua vào giá bao nhiêu để tính lời lỗ đúng, không đổi về sau.

#### Nhóm hậu mãi (thuộc C9)

**C20.36. Phiếu bảo hành tự động**
- *Kỹ thuật:* sinh khi đơn `DELIVERED`, mỗi dòng đơn một phiếu (`warranties.order_item_id unique`), hạn theo `warranty_months` của sản phẩm.
- *Đời thường:* giao hàng xong là khách tự có phiếu bảo hành, không phải xin.

**C20.37. Yêu cầu bảo hành**
- *Kỹ thuật:* `warranty_requests` (`PENDING → RECEIVED → PROCESSING → COMPLETED` hoặc `REJECTED` kèm lý do hoặc `CANCELLED`); mỗi phiếu một yêu cầu đang mở; ảnh tối đa 5.
- *Đời thường:* máy lỗi trong hạn thì gửi ảnh và mô tả, nhân viên nhận máy, sửa, trả.

**C20.38. Yêu cầu bảo trì**
- *Kỹ thuật:* `maintenance_requests` (loại `CLEANING / SOFTWARE / REPAIR / OTHER`, `estimated_cost`, `actual_cost`).
- *Đời thường:* vệ sinh máy, cài lại phần mềm, sửa ngoài bảo hành, có thể mất phí và được báo giá trước.

**C20.39. Trả hàng hoàn tiền**
- *Kỹ thuật:* `return_requests` (`PENDING → APPROVED → RECEIVED → REFUNDED` hoặc `REJECTED / CANCELLED`, lý do `DEFECTIVE / NOT_AS_DESCRIBED / CHANGED_MIND / OTHER`), `return_items` (`restocked`); hạn 7 ngày từ `delivered_at`.
- *Đời thường:* trả máy trong 7 ngày, nhân viên duyệt, kiểm hàng, hoàn đúng số khách đã trả.

#### Nhóm điểm và hạng (thuộc C10)

**C20.40. Tích điểm**
- *Kỹ thuật:* `loyalty_transactions` loại `EARN`, `balance_after`; thời điểm tích: khi đơn đã thanh toán (COD thì khi giao); hệ số theo `loyalty_tiers`.
- *Đời thường:* mua xong, tiền trả thực tế được đổi ra điểm, hạng cao nhận nhiều điểm hơn.

**C20.41. Lên hạng thành viên**
- *Kỹ thuật:* so `customer_profiles.total_spent` với `loyalty_tiers.min_spent`; hạng đã đạt không bị hạ; ADMIN hạ ngưỡng thì khách đủ điều kiện được nâng ngay.
- *Đời thường:* chi tiêu đủ mốc thì lên Bạc, Vàng, Kim cương và giữ hạng luôn.

**C20.42. Hoàn và thu hồi điểm**
- *Kỹ thuật:* huỷ đơn hoặc trả hàng ghi `REDEEM_BACK` (trả điểm đã dùng) và `REVOKE` (trừ điểm đã tích), trừ lại `total_spent`.
- *Đời thường:* khách trả hàng thì điểm đã dùng được trả lại, điểm đã nhận từ đơn đó bị thu lại.

#### Nhóm đánh giá, liên hệ, thông báo (thuộc C11, C12)

**C20.43. Viết đánh giá có ảnh**
- *Kỹ thuật:* `POST /reviews`, ảnh qua `POST /uploads/review-images`, tối đa 5 (`review_images`, unique `(review_id, display_order)`); bình luận 10–2000 ký tự; `reviews.variant_label` chụp phân loại hàng đã mua.
- *Đời thường:* khách chấm sao, viết nhận xét, đính kèm ảnh thật; ai đã mua mới có nhãn "Đã mua hàng".

**C20.44. Nút "Hữu ích"**
- *Kỹ thuật:* `review_likes` khoá ghép `(review_id, user_id)` nên mỗi người một lượt.
- *Đời thường:* khách bấm để đánh dấu nhận xét có ích, đẩy nhận xét tốt lên.

**C20.45. Ẩn / hiện đánh giá**
- *Kỹ thuật:* `PATCH /admin/reviews/{id}/visibility`; ẩn bắt buộc có lý do (check `not is_hidden or hidden_reason is not null`); điểm sản phẩm tính lại.
- *Đời thường:* quản trị viên ẩn nhận xét vi phạm và nói rõ lý do cho người viết.

**C20.46. Form liên hệ**
- *Kỹ thuật:* `POST /contact-requests` (không cần đăng nhập), chủ đề `ORDER / PRODUCT / AFTER_SALES / PAYMENT / OTHER`; giới hạn 10 lần / IP, 3 lần / email mỗi giờ; xử lý `NEW → IN_PROGRESS → RESOLVED` (khi đóng phải có ghi chú).
- *Đời thường:* khách nhắn cho cửa hàng, nhân viên nhận, trả lời và đóng lại.

**C20.47. Email đơn hàng theo từng mốc**
- *Kỹ thuật:* mốc: đã đặt, đã nhận thanh toán, đã xác nhận, đang giao / sẵn sàng tại cửa hàng, đã giao, đã huỷ; `email_log`; giới hạn 12 mail / giờ / địa chỉ.
- *Đời thường:* mỗi bước của đơn khách nhận một email ngắn gọn.

**C20.48. Chuông thông báo nội bộ**
- *Kỹ thuật:* `staff_notifications` (`store_id` null = chung), `staff_notification_reads` khoá ghép `(notification_id, user_id)`.
- *Đời thường:* chuông báo cho đúng nhân viên của chi nhánh, đọc rồi thì chỉ người đó thấy "đã đọc".

#### Nhóm nhân sự (thuộc C14)

**C20.49. Tuyển nhân viên / quản lý**
- *Kỹ thuật:* `EmployeeHiringServiceImpl`: tạo `users` + `employees` + `employee_assignments`; quản lý chỉ tuyển STAFF vào chi nhánh mình; chi nhánh phải đang mở; mã nhân viên, email, tên đăng nhập không trùng; mỗi chi nhánh tối đa một quản lý.
- *Đời thường:* cấp tài khoản và chỗ làm cho người mới, kèm mật khẩu tạm.

**C20.50. Chuyển chi nhánh, cho nghỉ, khoá, xoá mềm**
- *Kỹ thuật:* chuyển chi nhánh đóng phân công cũ, mở mới (khoá hàng `employees` khi đổi), thu hồi phiên; cho nghỉ, khoá, xoá mềm cũng thu hồi phiên; không tắt ADMIN cuối.
- *Đời thường:* đổi chỗ làm hay nghỉ việc thì quyền cũ mất ngay, hồ sơ và lịch sử vẫn giữ.

**C20.51. Đổi vai trò STAFF ↔ BRANCH_MANAGER**
- *Kỹ thuật:* chỉ ADMIN, ở trang Người dùng & phân quyền; áp quy tắc một quản lý mỗi chi nhánh.
- *Đời thường:* thăng chức nhân viên lên quản lý (hoặc ngược lại) có dấu vết rõ ràng.

#### Nhóm báo cáo và giám sát (thuộc C15)

**C20.52. Doanh thu và lợi nhuận**
- *Kỹ thuật:* doanh thu từ đơn `DELIVERED` theo `delivered_at`; hoàn tiền theo `completed_at`; giá vốn từ `unit_cost`; dòng chưa có giá vốn bị loại và đếm riêng; xuất Excel.
- *Đời thường:* tiền chỉ tính khi hàng đã giao; lãi là doanh thu trừ giá vốn.

**C20.53. Hoa hồng nhân viên**
- *Kỹ thuật:* `SalesRecorder` ghi `sales_records` lúc giao, 1% tổng đơn, cho người đã xác nhận; mỗi đơn một dòng (`order_id unique`).
- *Đời thường:* chốt đơn thành công thì nhân viên được 1% giá trị đơn.

**C20.54. Dashboard theo vai trò**
- *Kỹ thuật:* ADMIN: doanh thu, đơn cần xử lý, hàng sắp hết, so sánh chi nhánh; quản lý: số liệu chi nhánh; nhân viên: bộ đếm việc, không tiền; panel insights `GET /admin/reports/insights`; cache báo cáo 5 phút.
- *Đời thường:* mở trang là thấy ngay việc cần làm hôm nay, mỗi chức vụ thấy phần phù hợp.

**C20.55. Nhật ký thao tác**
- *Kỹ thuật:* `AuditLogFilter` ghi `audit_logs` cho request ghi thành công của nhân sự, che dữ liệu nhạy cảm; chỉ ADMIN xem, có lọc.
- *Đời thường:* mọi thay đổi của nhân viên đều có dấu vết ai làm, lúc nào.

#### Nhóm quản trị (thuộc C16)

**C20.56. Quản lý sản phẩm, danh mục, thương hiệu**
- *Kỹ thuật:* thêm, sửa, ảnh tải lên, phiên bản, thông số; mỗi thay đổi xoá cache liên quan; sản phẩm đã có đơn thì ngừng bán thay vì xoá.
- *Đời thường:* quản trị viên đăng và sửa hàng trên kệ; hàng đã bán thì chỉ ngừng bán để giữ lịch sử.

**C20.57. Nhập sản phẩm từ Excel**
- *Kỹ thuật:* `ProductImportServiceImpl` kiểm trước toàn file (thương hiệu, danh mục, thông số, giá), có lỗi thì không ghi gì và trả lỗi theo dòng; sau khi ghi xoá cache sản phẩm.
- *Đời thường:* đưa nhiều sản phẩm lên cùng lúc từ file bảng tính; file sai thì không nhập chút nào để khỏi dở dang.

**C20.58. Cấu hình hạng thành viên**
- *Kỹ thuật:* sửa `loyalty_tiers.min_spent` và `point_multiplier` (check hệ số 1–5); hạ ngưỡng thì nâng hạng ngay.
- *Đời thường:* quản trị viên quyết định cần chi bao nhiêu thì lên hạng và hạng nào được nhân bao nhiêu điểm.

**C20.59. Điều phối đơn giữa chi nhánh**
- *Kỹ thuật:* `PATCH /admin/orders/{id}/store` (ADMIN, đơn `PENDING`, chi nhánh mới đang mở).
- *Đời thường:* chi nhánh này hết hàng thì quản trị viên chuyển đơn sang chi nhánh còn hàng.

#### Nhóm AI (thuộc C13)

**C20.60. Bảng hỏi sở thích (khách mới)**
- *Kỹ thuật:* `user_preferences` (mỗi dòng một lựa chọn: danh mục, thương hiệu, nhu cầu, tầm giá `LOW / MID / HIGH` hoặc yêu cầu tự do); phần tự do phân tích cục bộ không gọi LLM; khách chưa đăng nhập vẫn trả lời được; không có sản phẩm khớp thì báo số lượng còn lại sau từng điều kiện.
- *Đời thường:* khách mới được hỏi vài câu về sở thích để có gợi ý ngay.

**C20.61. Gợi ý Tương tự, Mua kèm, Nâng cấp (bản mới 30/11)**
- *Kỹ thuật:* Tương tự mặc định dùng **cosine** giữa hai vector thuộc tính (công thức weighted cũ chỉ còn để so offline); Mua kèm xếp theo luật kết hợp: quan hệ khai báo trước, rồi cặp cùng đơn, rồi "khách mua A cũng mua B", trong mỗi bậc xét confidence và lift; Nâng cấp: cùng danh mục, giá cao hơn tối đa 30%, không kém thông số nào và tốt hơn ít nhất một thông số.
- *Đời thường:* trang sản phẩm gợi ý máy giống nó, phụ kiện hay mua cùng, và bản cao cấp hơn thật sự mạnh hơn.

**C20.62. Chatbot gọi công cụ và hỏi RAG**
- *Kỹ thuật:* truy hồi đoạn chính sách từ `kb_chunks` (vector + từ khoá), công cụ tìm sản phẩm / tra đơn / giỏ / bảo hành / cửa hàng bằng token của khách; thêm giỏ hoặc huỷ đơn cần khách bấm xác nhận; giới hạn tin theo tài khoản và IP; ADMIN xem lịch sử chat.
- *Đời thường:* hỏi trợ lý như hỏi nhân viên tư vấn, nó tra đúng đơn của mình và không tự ý mua giùm.
---

## D. PostgreSQL: làm gì trong dự án và lưu dữ liệu thế nào

### D1. Vai trò của PostgreSQL

PostgreSQL 16 (image `pgvector/pgvector:pg16`) là **nguồn sự thật duy nhất** của hệ thống: mọi thứ cần tồn tại lâu dài (tài khoản, sản phẩm, giá, tồn kho, đơn, thanh toán, điểm, hậu mãi, nhật ký, kho tri thức chatbot) đều nằm ở đây. Nó làm bốn việc:

1. **Lưu bền dữ liệu nghiệp vụ** trong 78 bảng + 4 view (`techshopping.sql` tạo 73 bảng; migration thêm `product_questions`, `stock_subscriptions`, `content_pages`, `recommendation_evaluations`, `recommendation_evaluation_rows`).
2. **Bảo đảm toàn vẹn** bằng khoá ngoại, `unique`, `check`, chỉ mục duy nhất từng phần (partial unique index) để dữ liệu sai bị từ chối ngay cả khi mã ứng dụng có lỗi.
3. **Giao dịch và khoá dòng** (`SELECT … FOR UPDATE`) để đặt hàng, trừ kho, dùng voucher, đổi trạng thái đơn không bị đua nhau.
4. **Tìm kiếm văn bản và vector:** `pgvector` (cột `embedding vector(384)`, chỉ mục HNSW) và `unaccent` + `tsvector` cho tìm từ khoá không dấu của chatbot (RAG lai).

**Cấu hình cần nhớ**
- Hibernate chạy `ddl-auto: validate`: **chỉ kiểm** ánh xạ entity với bảng, **không tự tạo / sửa bảng**. Cấu trúc bảng do `database/techshopping.sql` quyết định.
- Script khởi tạo (`docker-entrypoint-initdb.d`) **chỉ chạy khi volume `postgres_data` còn trống**: tạo schema, database test `techshopping_test`, rồi nạp dữ liệu mẫu (chi nhánh, nhân viên, khuyến mãi, 2.400 khách, ~3.000 đơn…). Thay đổi cấu trúc về sau là các file `database/migrations/*.sql` chạy **tay theo thứ tự** (xem `database/migrations/README.md`), mỗi file viết để chạy lại được (`if not exists`).
- Không dùng Flyway / Liquibase: đơn giản nhưng phải kỷ luật khi áp migration.
- Kết nối bằng JDBC (`org.postgresql.Driver`), `open-in-view: false` (không giữ phiên Hibernate sau khi trả response).

### D2. Cách PostgreSQL lưu dữ liệu: quy ước chung

| Quy ước | Cách làm | Lý do / lưu ý |
|---|---|---|
| Khoá chính | `bigserial` / `serial` tự tăng; một số bảng khoá ghép (`inventory(store_id, variant_id)`, `user_roles`, `cart_items` unique `(cart_id, variant_id)`) | Khoá ghép chính là ràng buộc nghiệp vụ: mỗi chi nhánh × phiên bản đúng một dòng tồn |
| Tiền | `decimal(15, 2)` | Không dùng số thực, tránh sai số làm tròn |
| Thời gian | `timestamp` (không múi giờ), mặc định `current_timestamp` | Điểm yếu: không lưu múi giờ, cả hệ thống ngầm hiểu cùng một múi giờ |
| Trạng thái | `varchar` + `check (… in (…))` ở các bảng thanh toán, trả góp, hậu mãi, chuyển kho, phiếu nhập, giao dịch ngân hàng, liên hệ | Luồng đơn hàng (`orders.status`) do Java kiểm (`canMoveTo`); em chưa thấy `check` trạng thái trên `orders`, nên đó là điểm cần nói thẳng |
| "Chụp" dữ liệu | Đơn lưu **bản sao** tên, SĐT, địa chỉ người nhận (`orders`), giá, giảm giá, giá vốn từng dòng (`order_items`), tên combo (`order_combos.combo_name`), nhãn phân loại (`reviews.variant_label`) | Sửa hồ sơ, đổi giá, đổi tên sau này không làm đổi lịch sử |
| Xoá mềm | `users.deleted_at`, `products.deleted_at` | Giữ đơn, nhật ký, đánh giá còn chủ; sản phẩm đã có đơn nên ngừng bán (`is_active`) |
| Phân quyền | `roles`, `user_roles`, `employees`, `employee_assignments` | Vai trò và chi nhánh đọc từ đây ở mỗi request |
| Ràng buộc "tất cả hoặc không" | giao dịch Spring (`@Transactional`) + các khoá ngoại | Đặt hàng, xác nhận, huỷ đều là một giao dịch |
| Dữ liệu linh hoạt | `jsonb` (`kb_chunks.metadata`), `vector(384)` (`kb_chunks.embedding`), `tsvector` sinh tự động (`search_tsv`) | Chỉ dùng ở kho tri thức chatbot |

**Ràng buộc đáng nhớ (kể ra được khi hỏi "DB bảo vệ dữ liệu thế nào")**
- `uq_payments_order_main`: mỗi đơn **một** khoản thanh toán chính (`unique (order_id) where installment_payment_id is null`).
- `uq_payments_checkout_session`: một phiên Stripe không gắn hai khoản.
- `bank_transactions.external_id unique`: webhook gửi lặp không tạo hai dòng (idempotent).
- `uq_employee_assignments_active`: mỗi nhân viên **một** phân công đang hiệu lực (`where is_active and end_date is null`).
- `uq_warranty_requests_open`, `uq_maintenance_requests_open`: mỗi dòng đơn chỉ **một** yêu cầu bảo hành / bảo trì đang mở (`PENDING / RECEIVED / PROCESSING`).
- `voucher_usages.order_id unique`: mỗi đơn dùng voucher tối đa một dòng; `vouchers.code ~ '^[A-Z0-9_-]{3,30}$'`; `chk_vouchers_limits`.
- `inventory.quantity >= 0`: **kho không thể âm** ở mức DB; `stock_transfers check (from_store_id <> to_store_id)`.
- `reviews.rating between 1 and 5`, bình luận 10–2000 ký tự; `is_hidden` thì phải có `hidden_reason`.
- `chk_user_preferences_one_answer`: mỗi dòng sở thích đúng một lựa chọn; `service_request_images` đúng một chủ (`num_nonnulls(...) = 1`).
- `chk_installment_orders_citizen_id_digits` (CCCD chỉ số), `status <> 'REJECTED' or rejection_reason is not null` (từ chối phải có lý do, áp cho trả góp, bảo hành, bảo trì, đổi trả).
- `uq_users_google_sub`, `uq_orders_tracking_token`, `uq_shipping_fee_rules_province (lower(...))`, `uq_suppliers_name (lower(...))`.
- Chỉ mục từng phần cho báo cáo: `idx_orders_delivered_at where status = 'DELIVERED'`, `idx_return_requests_refunded_at where status = 'REFUNDED'`.

### D3. Các nhóm bảng và nhiệm vụ

| Nhóm | Bảng | Lưu gì và để làm gì |
|---|---|---|
| **Người dùng, phân quyền** | `roles`, `users`, `user_roles`, `customer_profiles`, `loyalty_tiers` | Tài khoản (email, `password_hash`, `is_active`, `must_change_password`, `password_expires_at`, `google_sub`, `deleted_at`); vai trò; hồ sơ khách (địa chỉ mặc định, `loyalty_points`, `total_spent`, `tier_code`); 4 hạng với ngưỡng và hệ số điểm |
| **Danh mục, sản phẩm** | `categories`, `brands`, `products`, `product_variants`, `product_images`, `product_specifications`, `attributes`, `attribute_values`, `category_attributes`, `variant_attribute_values`, `product_filter_values`, `needs`, `product_needs` | Sản phẩm chung; **phiên bản** (giá, `discount_price`, `average_cost` giá vốn bình quân, màu, bộ nhớ, RAM); ảnh theo màu; thông số chung hoặc riêng phiên bản (`variant_id`); thuộc tính lọc theo danh mục; nhu cầu (gaming, văn phòng…) |
| **Giỏ, đơn hàng** | `carts`, `cart_items`, `orders`, `order_items`, `order_status_history`, `email_log`, `wishlist_items` | Giỏ (mỗi user một giỏ, `user_id unique`); đơn với người nhận, địa chỉ, phí giao, `delivery_type` (`HOME_DELIVERY` / `PICKUP`), voucher, điểm dùng / tích, thông tin hoá đơn công ty, `tracking_token` (64 ký tự ngẫu nhiên); dòng đơn chụp giá, giảm voucher / combo / điểm, `unit_cost` chốt lúc xác nhận; lịch sử đổi trạng thái (ai, lúc nào); nhật ký email; yêu thích kèm `price_at_add`, `last_alert_price` |
| **Thanh toán, trả góp** | `payments`, `bank_transactions`, `installment_partners`, `installment_fee_rates`, `installment_orders`, `installment_payments` | Khoản thanh toán (`COD / BANK_TRANSFER / INSTALLMENT / CARD`; `PENDING / PAID / REFUND_PENDING / REFUNDED / CANCELLED`; tài khoản nhận hoàn; `checkout_session_id` Stripe); nhật ký tiền về từ ngân hàng (`MATCHED / UNMATCHED / REVIEW / RESOLVED / IGNORED`); đối tác, bảng phí theo kỳ hạn; hồ sơ trả góp (phí, tiền thực nhận, `SETTLED`); các kỳ thu |
| **Hậu mãi** | `warranties`, `warranty_requests`, `maintenance_requests`, `return_requests`, `return_items`, `service_request_images`, view `service_requests_view` | Phiếu bảo hành theo dòng đơn; ba loại yêu cầu với trạng thái và lý do từ chối; từng món trả (`restocked`: đã cộng lại kho chưa); ảnh đính kèm; view gộp ba loại để lọc / phân trang ở DB |
| **Chi nhánh, nhân sự, kho** | `stores`, `employees`, `employee_assignments`, `sales_records`, `inventory`, `stock_movements`, `suppliers`, `purchase_receipts`, `purchase_receipt_items`, `stock_transfers`, `stock_transfer_items` | Chi nhánh; hồ sơ nhân viên; lịch sử phân công; doanh số và hoa hồng mỗi đơn (`order_id unique`); **tồn kho** từng chi nhánh × phiên bản; **sổ kho** (`IN / OUT / ADJUSTMENT / RETURN / TRANSFER_OUT / TRANSFER_IN`, gắn đơn / phiếu / người làm); nhà cung cấp; phiếu nhập (`DRAFT / COMPLETED / CANCELLED`); phiếu chuyển (`DRAFT / IN_TRANSIT / RECEIVED / CANCELLED`) |
| **Giám sát, thông báo, cấu hình** | `audit_logs`, `staff_notifications`, `staff_notification_reads`, `shipping_fee_rules`, `content_pages` | Nhật ký thao tác (không khoá ngoại tới `users` để còn nguyên khi tài khoản bị xoá); chuông nội bộ theo chi nhánh; đã đọc riêng từng người; phí giao theo tỉnh; trang chính sách / giới thiệu |
| **Khuyến mãi** | `promotions`, `promotion_products`, `vouchers`, `voucher_categories`, `voucher_usages`, `combos`, `combo_items`, `order_combos`, `loyalty_transactions` | Chương trình có thời hạn và mức giảm từng sản phẩm; voucher (`used_count`, `per_customer_limit`); lượt dùng (`released_at` = đã trả lượt); combo; combo đã áp cho đơn; sổ điểm (`EARN / REDEEM / REDEEM_BACK / REVOKE / ADJUST`, kèm `balance_after`) |
| **Đánh giá, hỏi đáp, liên hệ** | `reviews`, `review_likes`, `review_images`, `product_questions`, `stock_subscriptions`, `contact_requests`, `support_tickets` | Đánh giá, lượt "Hữu ích", ảnh; câu hỏi sản phẩm (hiện công khai khi đã trả lời); đăng ký báo có hàng (unique `(user_id, variant_id)`); tin liên hệ (`NEW / IN_PROGRESS / RESOLVED`) |
| **Khuyến nghị, chatbot** | `user_interactions`, `recommendations`, `user_preferences`, `product_relations`, `recommendation_evaluations`, `recommendation_evaluation_rows`, `chat_sessions`, `chat_messages`, `kb_chunks` | Hành vi (`VIEW / CLICK / LIKE / ADD_TO_CART / PURCHASE`); nhật ký gợi ý (có `clicked_at`); bảng hỏi sở thích; quan hệ mua kèm / nâng cấp; kết quả đánh giá offline; phiên chat và tin nhắn; **kho tri thức vector** (`embedding vector(384)`, chỉ mục HNSW cosine, `search_tsv` GIN) |

> Ghi chú trung thực: `support_tickets` có trong schema nhưng em đã tìm trong `backend/Tech/src/main` và không thấy mã nào dùng (luồng liên hệ dùng `contact_requests`). Bảng này đang thừa.

**Bốn view**
`v_products_full` (sản phẩm + thương hiệu + danh mục, bỏ sản phẩm đã xoá mềm), `v_sales_by_store` (doanh số theo chi nhánh), `v_customer_stats` (thống kê khách), `service_requests_view` (gộp bảo hành, bảo trì, đổi trả). Báo cáo thật dùng truy vấn riêng ở `repository/report`; hai view thống kê là phụ trợ.

### D4. Ví dụ: một đơn chuyển khoản đi qua những bảng nào

| Bước | Bảng được ghi |
|---|---|
| Đặt hàng (`POST /orders`, một giao dịch) | đọc `carts` / `cart_items` (khoá giỏ), `product_variants`, `inventory` (chọn chi nhánh, chưa trừ), `promotions`, `combos`, `vouchers` (khoá dòng); ghi `orders`, `order_items`, `order_combos`, `voucher_usages`, `loyalty_transactions` (điểm dùng), `customer_profiles`, `payments` (`PENDING`), `order_status_history`, `user_interactions` (`PURCHASE`); xoá `cart_items` |
| Webhook ngân hàng | ghi `bank_transactions` (`MATCHED` hoặc `REVIEW` / `UNMATCHED`); `payments` → `PAID`; `loyalty_transactions` (`EARN`), `customer_profiles` (điểm, chi tiêu, hạng); `email_log` |
| Xác nhận đơn | khoá `orders`, `inventory`; ghi `order_items.unit_cost`, `inventory.quantity` giảm, `stock_movements` (`OUT`), `order_status_history`, `staff_notifications` nếu sắp hết |
| Giao hàng | `orders.delivered_at`, `warranties`, `sales_records` (hoa hồng), `order_status_history` |
| Mọi thao tác của nhân viên | `audit_logs` (sau khi phản hồi 2xx) |

### D5. Khoá, giao dịch và đồng thời

Khoá bi quan (`PESSIMISTIC_WRITE`, tức `SELECT … FOR UPDATE`) được dùng ở: giỏ (`CartRepository`, chống đặt trùng), đơn (`OrderRepository`, đổi trạng thái / huỷ), tồn kho (`InventoryRepository`, khoá các dòng của một chi nhánh theo thứ tự mã phiên bản để hai giao dịch không khoá chéo), voucher (`VoucherRepository`), sản phẩm (`ProductRepository`, theo thứ tự id), giao dịch ngân hàng, phiếu nhập, phiếu chuyển, chi nhánh, hồ sơ khách, nhân viên và ba loại yêu cầu hậu mãi. Lựa chọn: khoá bi quan vì tranh chấp (tồn kho, voucher lượt cuối) có thật và mất tiền / bán trùng nếu sai; đánh đổi là xếp hàng, chậm hơn một chút.

### D6. Chỉ mục và hiệu năng

Chỉ mục theo khoá ngoại và truy vấn thường gặp: `orders(user_id)`, `orders(status)`, `orders(store_id)`, `orders(order_date)`, `order_status_history(order_id, changed_at)`, `payments(order_id / status)`, `user_interactions(user_id, product_id, interaction_type, timestamp)`, `inventory(store_id)`, `stock_movements(store_id, created_at)`, `audit_logs(created_at desc / user_id / entity_type)`, `loyalty_transactions(user_id, id desc)`, `reviews(product_id, created_at desc)`, chỉ mục GIN `to_tsvector('english', name)` cho tên sản phẩm, HNSW cho vector. Báo cáo doanh thu dùng chỉ mục từng phần theo `delivered_at` để chỉ quét đơn đã giao.

### D7. Postgres không làm gì (nói thẳng)

- Không tự kiểm luồng trạng thái đơn (Java làm); không tự đảo hoa hồng khi trả hàng; không có phân vùng, sao lưu tự động hay replica trong cấu hình Docker này; `timestamp` không múi giờ; không có Flyway nên migration áp tay.

---

## E. Redis: làm gì trong dự án và lưu dữ liệu thế nào

### E1. Vai trò của Redis

Redis 7 (`redis:7-alpine`, chạy bằng `StringRedisTemplate`, mọi giá trị là chuỗi) giữ **dữ liệu tạm, mất được mà không mất nghiệp vụ**. Nó làm bốn việc:

1. **Cache đọc** cho dữ liệu đọc nhiều, ít đổi (danh mục, thương hiệu, trang sản phẩm, ảnh, phiên bản, thông số, báo cáo) để giảm tải PostgreSQL.
2. **Phiên đăng nhập có thể thu hồi:** lưu refresh token (dưới dạng băm).
3. **Token đặt lại mật khẩu** có hạn 30 phút, dùng một lần.
4. **Bộ đếm chống lạm dụng:** khoá đăng nhập, giới hạn đăng ký / làm mới token, liên hệ, chatbot, gợi ý tìm kiếm, và số email gửi tới mỗi địa chỉ.

Redis **không** lưu: đơn, tiền, kho, giỏ hàng, điểm (đều ở PostgreSQL). Backend cấu hình `SPRING_DATA_REDIS_HOST: redis`; compose không đặt mật khẩu cho Redis và có mở cổng `6379` ra máy chủ (chấp nhận được cho máy phát triển, cần chặn khi chạy thật).

### E2. Bảng khoá Redis

| Khoá | Kiểu | Hạn (TTL) | Nội dung | Ai ghi / đọc |
|---|---|---|---|---|
| `cache:<tên>:<phiên bản>:<khoá>` | chuỗi JSON | danh mục / thương hiệu 1 giờ (`catalog-ttl`); sản phẩm, phiên bản, ảnh, thông số 10 phút (`product-ttl`); báo cáo 5 phút (`report-ttl`) | Kết quả đã tính của truy vấn đọc | `ReadCache` |
| `cache:<tên>:ver` | số nguyên | không hạn | Số phiên bản của một nhóm cache; tăng lên để vô hiệu cả nhóm | `ReadCache.evictAll` |
| `auth:refresh:<SHA-256 của token>` | chuỗi | 7 ngày (`refreshTokenTtl`) | `userId` của chủ token | `RefreshTokenService` |
| `auth:user-refresh:<userId>` | tập hợp (set) | 7 ngày, gia hạn mỗi lần cấp | Các băm token của user, để thu hồi hàng loạt | `RefreshTokenService.revokeAll` |
| `auth:login-fail:<đối tượng>` | số đếm | 15 phút từ lần sai đầu | Số lần sai mật khẩu | `LoginAttemptLimiter` |
| `auth:login-lock:<đối tượng>` | chuỗi | 15 phút | Dấu "đang bị khoá" | `LoginAttemptLimiter` |
| `auth:password-reset:<băm token>` | chuỗi | 30 phút | `userId` | `PasswordResetService` |
| `auth:password-reset-user:<userId>` | chuỗi | 30 phút | Băm token hiện hành (để yêu cầu mới xoá token cũ) | `PasswordResetService` |
| `auth:password-reset-email:<…>` | số đếm | 1 giờ | Số lần yêu cầu đặt lại cho một email | `PasswordResetService` |
| `ratelimit:<tên>:<IP>` | số đếm | theo cấu hình (đăng ký 1 giờ, 10 lần / IP; làm mới token) | Giới hạn theo IP | `AuthRequestRateLimiter` |
| `ratelimit:suggest:<IP>` | số đếm | `suggest-window` (1 phút) | Giới hạn gợi ý tìm kiếm | `SearchRateLimiter` |
| `contact:ip:<IP>`, `contact:email:<…>` | số đếm | 1 giờ (10 lần / IP, 3 lần / email) | Giới hạn form liên hệ | `ContactRateLimiter` |
| `chat:user:<id>` / `chat:ip:<IP>` | số đếm | 1 giờ | Giới hạn tin nhắn chatbot | `ChatRateLimiter` |
| `mail:to:<SHA-256 của địa chỉ>` | số đếm | 1 giờ (mặc định tối đa 12 mail / địa chỉ) | Giới hạn số mail gửi tới một người | `MailRateLimiter` |

Đối tượng của khoá đăng nhập là `u<userId>` nếu có tài khoản, hoặc `x<băm của tên đăng nhập gõ vào>` nếu không có: phản hồi không tiết lộ tài khoản nào tồn tại.

### E3. Cách các cơ chế Redis hoạt động

**Cache đọc có phiên bản (`ReadCache`)**
1. Đọc: tra `cache:<tên>:<ver>:<khoá>`; có thì trả JSON; không có thì chạy truy vấn thật, lưu kèm TTL (kết quả `null` không lưu).
2. Vô hiệu một mục: xoá khoá đó; vô hiệu cả nhóm: **tăng `cache:<tên>:ver`**, các mục cũ không còn được tra tới và tự hết hạn.
3. Việc xoá chạy **sau khi giao dịch commit** (`afterCommit`) để người đọc khác không nạp lại dữ liệu cũ trong lúc giao dịch chưa xong.
4. Redis lỗi hoặc JSON lỗi: chỉ ghi log và **đọc thẳng PostgreSQL**; cache không thể làm cửa hàng ngừng bán. Tắt hẳn bằng `app.cache.enabled=false`.
5. Nhóm cache: `categories`, `brands`, `category-brands`, `product`, `variants`, `images`, `specs`, `report`. **Tồn kho không cache.**

**Refresh token**
- Cấp: sinh 32 byte ngẫu nhiên, trả cho trình duyệt bản gốc, **chỉ lưu SHA-256** làm khoá (lộ Redis cũng không dùng được token).
- Đổi: `consume` dùng `GETDEL` (đọc và xoá nguyên tử) nên **mỗi token dùng một lần** (xoay vòng); sau đó cấp token mới.
- Thu hồi: đăng xuất xoá một token; đổi mật khẩu, khoá tài khoản, đổi vai trò, chuyển chi nhánh, cho nghỉ gọi `revokeAll` xoá mọi token của user qua tập `auth:user-refresh:<id>`.
- Access token JWT (30 phút) **không** lưu trong Redis; việc kiểm quyền mỗi request đọc từ PostgreSQL.

**Khoá đăng nhập**
`INCR auth:login-fail:<đối tượng>`; lần đầu đặt hạn 15 phút; đủ 5 lần thì ghi `auth:login-lock:<đối tượng>` 15 phút, xoá bộ đếm và trả 429. Khi đang khoá, đúng mật khẩu cũng bị từ chối. Đăng nhập thành công thì xoá bộ đếm sai. **Redis lỗi thì cho đăng nhập qua** (chỉ log), tức bộ giới hạn "mở khi lỗi" để không chặn cửa hàng.

**Bộ đếm giới hạn**
Mẫu chung: `INCR key`; nếu kết quả là 1 thì `EXPIRE key <cửa sổ>`; vượt ngưỡng thì từ chối (429, kèm số phút còn lại). Đây là *cửa sổ cố định* đơn giản, không phải cửa sổ trượt.

**Đặt lại mật khẩu**
Yêu cầu: token ngẫu nhiên → lưu `auth:password-reset:<băm>` → xoá token cũ nếu có (qua `auth:password-reset-user`) → gửi mail ở luồng riêng. Đặt lại: `GETDEL` token (dùng một lần) → đổi mật khẩu → `revokeAll` mọi phiên.

### E4. Điều gì xảy ra khi Redis mất hoặc khởi động lại

| Thành phần | Hậu quả |
|---|---|
| Cache đọc | Tự nạp lại từ PostgreSQL, chậm hơn một lúc, không sai |
| Refresh token | Mất hết: mọi khách phải đăng nhập lại khi access token (30 phút) hết hạn |
| Token đặt lại mật khẩu đang chờ | Mất; khách yêu cầu lại |
| Bộ đếm khoá đăng nhập, giới hạn tốc độ | Về 0; có thể thử mật khẩu lại ngay; mail / liên hệ được gửi lại từ đầu cửa sổ |
| Đơn, tiền, kho, giỏ, điểm | **Không ảnh hưởng** (không nằm trong Redis) |

Compose không gắn volume đặt tên cho Redis; coi Redis là bộ nhớ tạm, đừng đặt dữ liệu nghiệp vụ vào đó.

---

## F. PostgreSQL và Redis phân vai thế nào

| Dữ liệu | Ở đâu | Vì sao |
|---|---|---|
| Đơn, thanh toán, tồn kho, điểm, tài khoản, hậu mãi, nhật ký | PostgreSQL | Cần bền vững, toàn vẹn, truy vấn quan hệ, giao dịch |
| Danh mục, trang sản phẩm, báo cáo đã tính | Redis (cache) + PostgreSQL (gốc) | Đọc nhiều, chấp nhận cũ tối đa 10 phút – 1 giờ, tự xoá khi đổi |
| Refresh token | Redis | Cần hết hạn tự động, thu hồi nhanh, tra theo khoá; mất thì chỉ đăng nhập lại |
| Bộ đếm lạm dụng | Redis | `INCR` + `EXPIRE` nguyên tử, nhanh, không cần lưu bền |
| Tồn kho, giá | PostgreSQL (luôn đọc mới) | Sai lệch gây bán trùng / sai tiền |
| Vector chatbot | PostgreSQL (pgvector) | Cùng một database, không thêm hệ thống vector riêng |

Nguyên tắc: **PostgreSQL là nguồn sự thật; Redis chỉ tăng tốc và giữ trạng thái ngắn hạn.** Mất Redis thì mất tiện lợi, không mất dữ liệu.

---

## G. Câu hỏi bảo vệ về nghiệp vụ

Mỗi câu có đáp án ngắn để nói; chỗ đánh dấu **(nói thẳng)** là điểm yếu nên tự nêu trước.

### G1. Vai trò và phân quyền

**Q1. Hệ thống có mấy vai trò, mỗi vai trò làm được gì?**
Bốn vai trò: CUSTOMER mua hàng và hậu mãi của mình; STAFF xử lý đơn, trả góp, hậu mãi, kho của chi nhánh được gán; BRANCH_MANAGER như STAFF cộng doanh thu chi nhánh và quản lý nhân viên chi nhánh; ADMIN toàn hệ thống nhưng với đơn, trả góp, hậu mãi chỉ xem và điều phối. Chi tiết ở A2, B1–B4.

**Q2. Vì sao ADMIN không được xử lý đơn?**
Để tách quyền: người điều hành hệ thống không đồng thời chạm vào tiền và hàng của từng đơn. ADMIN chỉ đổi chi nhánh xử lý của đơn `PENDING`; thao tác khác trả 403 `ADMIN_READ_ONLY`, kể cả khi tài khoản đó có thêm quyền STAFF.

**Q3. Nhân viên chi nhánh A có xem được đơn chi nhánh B không?**
Không. `StoreAccessGuard` đọc vai trò và phân công chi nhánh hiện tại từ database ở mỗi request; ngoài phạm vi trả 403 `ACCESS_DENIED`; chưa được gán chi nhánh thì `NO_ACTIVE_STORE_ASSIGNMENT`. Giao diện ẩn nút chỉ là tiện lợi, chặn thật nằm ở backend.

**Q4. Vì sao đọc quyền từ database ở mỗi request mà không tin vai trò trong token?**
Vì đổi vai trò, chuyển chi nhánh, khoá tài khoản phải có hiệu lực ngay, trong khi access token còn hạn tới 30 phút. Đổi lại mỗi request tốn thêm một truy vấn quyền.

**Q5. Quản lý chi nhánh khác nhân viên ở đâu, ai tuyển ai?**
Quản lý xem doanh thu và báo cáo chi nhánh mình, tuyển STAFF và cho nhân viên chi nhánh mình nghỉ. Quản lý chỉ tuyển STAFF vào chi nhánh mình (`ROLE_NOT_ASSIGNABLE`); ADMIN tuyển STAFF hoặc quản lý ở mọi chi nhánh và tạo ADMIN. Mỗi chi nhánh tối đa một quản lý.

**Q6. Làm sao không tự khoá mình ra khỏi hệ thống?**
Hệ thống từ chối tắt, xoá hoặc hạ quyền ADMIN cuối cùng đang hoạt động (`LAST_ADMIN`). **(nói thẳng)** Nếu ADMIN duy nhất quên mật khẩu thì tài khoản nhân sự không có luồng quên mật khẩu qua email; phải nhờ ADMIN khác hoặc can thiệp ở mức vận hành.

**Q7. Nhân viên nghỉ việc hoặc chuyển chi nhánh thì quyền ra sao?**
Phân công cũ kết thúc, phân công mới mở (lịch sử giữ), và refresh token của họ bị xoá khỏi Redis nên quyền mới có hiệu lực ngay. Nhật ký thao tác và hoa hồng cũ vẫn mang tên họ.

### G2. Đặt hàng và giá

**Q8. Khi khách bấm "Đặt hàng", chuyện gì xảy ra?**
Một giao dịch duy nhất: khoá giỏ, kiểm từng dòng còn bán được, chọn chi nhánh đủ hàng, tạo đơn `PENDING` chụp giá lúc đặt, tính combo → voucher → điểm → phí giao, ghi voucher / điểm / lịch sử / khoản thanh toán / hành vi mua, xoá giỏ; sau commit mới gửi email. Lỗi bước nào thì lui cả giao dịch. Xem C5.

**Q9. Đặt hàng có trừ kho không? Hai người cùng đặt chiếc cuối cùng thì sao?**
Không trừ kho khi đặt; chỉ khi nhân viên xác nhận. Cả hai đều đặt được; khi xác nhận, khoá tồn kho xếp hàng hai lần xác nhận: đơn đầu trừ kho, đơn sau nhận `INSUFFICIENT_STOCK` và ở lại `PENDING` để ADMIN đổi chi nhánh hoặc huỷ. **(nói thẳng)** Khách thứ hai chỉ biết hết hàng ở bước xác nhận.

**Q10. Vì sao không tin giá từ trình duyệt?**
Request đặt hàng không mang giá; server đọc giỏ và tính lại giá từng phiên bản (lấy thấp hơn giữa giá giảm thủ công và khuyến mãi đang chạy). Nếu tin giá từ trình duyệt thì khách sửa request mua 1đ. Đơn đã đặt giữ nguyên giá.

**Q11. Thứ tự giảm giá và vì sao cố định?**
Khuyến mãi sản phẩm → combo → voucher → điểm; phí giao tính riêng, không giảm, không tính điểm. Cố định để cùng một giỏ luôn ra cùng một số và để các mức trần (điểm tối đa 10%, giảm tối đa của voucher) có nghĩa rõ.

**Q12. Hai khách cùng dùng voucher chỉ còn một lượt thì sao?**
`VoucherRepository` khoá dòng voucher (`FOR UPDATE`) rồi mới kiểm điều kiện và tăng `used_count`, nên hai giao dịch xếp hàng; người sau nhận `VOUCHER_NOT_APPLICABLE`. Lượt mỗi khách đếm các dòng `voucher_usages` chưa có `released_at`.

**Q13. Chi nhánh xử lý đơn được chọn thế nào, có dùng bản đồ không?**
Không dùng bản đồ. `NearestStoreResolver` chọn chi nhánh đang mở, **đủ hàng cho cả đơn**, khớp chữ quận / thành phố của địa chỉ giao nhất (quận + thành phố 3 điểm, quận 2, thành phố 1); hoà thì chọn nơi còn nhiều hàng hơn rồi mã nhỏ nhất. **(nói thẳng)** Địa chỉ sai chính tả thì điểm 0; không chi nhánh nào đủ cả đơn thì từ chối `OUT_OF_STOCK`, không tách đơn. Nên diễn đạt "chi nhánh khớp địa chỉ nhất và còn đủ hàng" thay vì "gần nhất".

**Q14. Khách đổi ý ở trang QR, bấm Back thì mất giỏ không?**
Không. Đơn chuyển khoản / thẻ chưa trả có nút **Huỷ thanh toán**: đơn huỷ, trả lượt voucher, đúng các sản phẩm của đơn quay lại giỏ. Bấm Back thì giỏ nhắc đơn đang chờ thanh toán với hai lựa chọn.

### G3. Thanh toán

**Q15. Chuyển khoản VietQR: tiền về thì đơn biết bằng cách nào?**
Nội dung chuyển khoản là mã đơn `DH` + 8 số. Ngân hàng / dịch vụ trung gian gọi webhook (kiểu SePay, kèm khoá bí mật); backend chỉ nhận tiền vào, bỏ qua `external_id` đã có, kiểm đúng số tài khoản nhận, đọc mã đơn, khoá đơn, kiểm đúng hình thức, đang chờ và **đúng số tiền** thì `payments` → `PAID`, `bank_transactions` → `MATCHED`. Không khớp thì giữ ở trang Đối soát cho ADMIN.

**Q16. Khách chuyển thiếu, thừa hoặc sai nội dung thì sao?**
Không tự xác nhận. Giao dịch được lưu `REVIEW` / `UNMATCHED` kèm lý do; ADMIN gán thủ công (có thể chấp nhận số tiền khác kèm lý do) hoặc bỏ qua (bắt buộc ghi lý do), thao tác có nhật ký.

**Q17. Webhook bị gửi lặp hoặc giả mạo?**
Lặp: `bank_transactions.external_id` là `unique`, đã có thì bỏ qua và trả OK. Giả mạo: webhook xác thực bằng khoá bí mật; số tài khoản không phải của cửa hàng bị xếp `UNMATCHED`. **(nói thẳng)** Chế độ trình diễn có ô giả lập tiền về và tự xác nhận sau một phút; phải tắt khi chạy thật.

**Q18. Vì sao không tin trang "thanh toán thành công" của Stripe?**
Địa chỉ quay về khách sửa được. Backend hỏi lại Stripe phiên đã trả chưa và kiểm đúng số tiền và đơn vị tiền rồi mới ghi `PAID`; webhook Stripe thêm kiểm chữ ký. Chỉ dùng khoá thử, không trừ tiền thật.

**Q19. Trả góp 0%: luồng và ai chịu phí?**
Khách chọn đối tác và kỳ hạn (đơn từ 3.000.000đ) → hồ sơ `PENDING_APPROVAL` → đối tác duyệt hoặc từ chối qua webhook → duyệt thì chốt phí (`fee_percent`, `fee_amount`, `net_amount`), đơn coi như đã thanh toán và được xác nhận → giao xong, đối tác chuyển tiền, nhân viên ghi `SETTLED`. Cửa hàng chịu phí và nhận số còn lại. Đối tác là mô phỏng.

**Q20. Hoàn tiền có tự chuyển tiền không?**
Không. Khoản chuyển `REFUND_PENDING`; nhân viên hoàn **ngoài hệ thống** rồi bấm xác nhận (ghi người, giờ). Khách huỷ đơn chuyển khoản đã trả phải nhập tài khoản nhận hoàn. **(nói thẳng)** Hệ thống quản lý sổ sách, chưa nối ngân hàng để chi tiền.

**Q21. Đơn chuyển khoản treo mãi không trả thì sao?**
**(nói thẳng)** Chưa có tác vụ tự huỷ đơn quá hạn (backend chỉ có hai `@Scheduled`: `StockAlertJob`, `WishlistPriceAlertJob`). Khách hoặc nhân viên huỷ tay; đếm ngược trên trang QR chỉ là hiển thị. Hướng cải tiến: tác vụ định kỳ huỷ đơn chuyển khoản / thẻ `PENDING` quá N giờ.

### G4. Vòng đời đơn, kho

**Q22. Đơn có những trạng thái nào, ai chuyển, có nhảy cóc được không?**
`PENDING → CONFIRMED → SHIPPING → DELIVERED`, `CANCELLED` từ `PENDING` / `CONFIRMED`. Nhân viên / quản lý chi nhánh chuyển; `canMoveTo` chặn nhảy bước (`INVALID_ORDER_STATUS`); khách chỉ tự huỷ khi `PENDING`. Mỗi bước khoá đơn nên hai người cùng bấm sẽ xếp hàng.

**Q23. Xác nhận, giao, huỷ đơn mỗi bước làm gì?**
Xác nhận: kiểm thanh toán / trả góp đã duyệt, chốt giá vốn từng dòng, trừ kho + sổ kho `OUT`. Giao: `delivered_at`, COD thành `PAID` và tích điểm, phát phiếu bảo hành, ghi hoa hồng. Huỷ: hoàn kho đúng số đã trừ (`RETURN`), xử lý khoản thanh toán, trả lượt voucher, hoàn điểm. Xem C7.

**Q24. Nhập hàng và giá vốn tính thế nào, vì sao chốt giá vốn lúc xác nhận?**
Phiếu nhập `DRAFT` sửa tự do; `COMPLETED` mới cộng tồn, ghi sổ kho, cập nhật giá vốn bình quân gia quyền = (tồn × giá vốn cũ + nhập × giá nhập) ÷ (tồn + nhập). Giá vốn đổi sau mỗi lần nhập nên phải **chốt vào dòng đơn lúc xác nhận** để lợi nhuận đơn cũ không đổi. **(nói thẳng)** Đơn xác nhận trước khi có giá vốn thì thiếu; báo cáo đếm riêng số sản phẩm chưa có giá vốn.

**Q25. Chuyển kho giữa hai chi nhánh và hàng "đang trên đường" nằm đâu?**
Phiếu `DRAFT → IN_TRANSIT → RECEIVED` (hoặc `CANCELLED`): gửi thì tồn bên gửi giảm ngay, nhận thì tồn bên nhận tăng, huỷ phiếu đang chuyển thì hàng về bên gửi. Hàng đang chuyển không thuộc chi nhánh nào để tránh bán trùng. Sổ kho ghi `TRANSFER_OUT` / `TRANSFER_IN`, không tính là hàng nhập nên giá vốn không méo. **(nói thẳng)** Chưa có nhắc phiếu treo quá hạn.

### G5. Hậu mãi, điểm, đánh giá

**Q26. Trả hàng: điều kiện, luồng và số tiền hoàn?**
Trong 7 ngày kể từ `delivered_at` (quy tắc cứng). Nhân viên duyệt → nhận hàng (chọn từng món còn bán được mới cộng lại kho, `return_items.restocked`) → hoàn tiền **đúng số khách đã trả** (sau voucher, điểm, combo). Điểm đã dùng hoàn lại, điểm đã tích tương ứng bị trừ.

**Q27. Phiếu bảo hành sinh khi nào?**
Khi đơn sang `DELIVERED`, theo số tháng bảo hành của sản phẩm tính từ ngày giao, mỗi dòng đơn một phiếu (`warranties.order_item_id unique`). Khách chỉ gửi yêu cầu khi còn hạn và chỉ một yêu cầu đang mở cho mỗi dòng đơn.

**Q28. Điểm tích khi nào, tính thế nào, hạng có bị hạ không?**
1 điểm / 10.000đ tiền hàng thực trả × hệ số hạng, tích khi đơn đã thanh toán (COD thì khi giao). Dùng 1 điểm = 1.000đ, tối đa 10% giá trị hàng. Hạng theo tổng chi tiêu (Bạc 50 triệu, Vàng 150 triệu, Kim cương 300 triệu; ADMIN chỉnh được); hạng đã đạt không bị hạ, kể cả khi sau đó huỷ / trả hàng.

**Q29. "Đã mua hàng" trên đánh giá kiểm thế nào, đánh giá xấu xử lý ra sao?**
Nhãn suy ra từ đơn đã giao của chính người viết, không do người viết tự khai. Đánh giá hiện ngay; ADMIN ẩn vi phạm kèm lý do (`hidden_reason` bắt buộc khi ẩn) và điểm sản phẩm tính lại ngay. **(nói thẳng)** Không duyệt trước nên đánh giá xấu có thể hiện một thời gian.

### G6. Báo cáo, nhật ký, vận hành

**Q30. Doanh thu tính từ đâu, hoa hồng ghi cho ai?**
Doanh thu từ đơn `DELIVERED` theo `delivered_at`; hoàn tiền theo ngày hoàn tất. Hoa hồng 1% tổng đơn, ghi lúc giao cho nhân viên đã xác nhận đơn (`sales_records`). **(nói thẳng)** Hoa hồng không tự bị trừ khi đơn bị trả hàng.

**Q31. Nhật ký thao tác ghi gì, có đủ làm bằng chứng không?**
Mỗi request ghi (POST / PUT / PATCH / DELETE) thành công của nhân sự thành một dòng `audit_logs` (ai, vai trò, giờ, hành động, IP, dữ liệu đã che mật khẩu / thẻ / CCCD / token); chỉ ADMIN xem; chỉ thêm. **(nói thẳng)** Ghi đồng bộ sau thao tác và lỗi ghi bị bỏ qua nên có thể mất dòng; lượt chỉ xem không ghi.

**Q32. Email đơn hàng gửi thế nào để không làm hỏng đơn?**
Đổi trạng thái phát sự kiện; mail dựng và gửi sau khi giao dịch commit, trên luồng riêng; mỗi mail ghi `email_log` (`SENT / FAILED / SKIPPED`). Mail không chứa số điện thoại hay địa chỉ chi tiết; liên kết theo dõi đơn chứa mã ngẫu nhiên 64 ký tự (`orders.tracking_token`).

**Q33. Chatbot có xem được đơn của người khác không?**
Không: công cụ chatbot gọi backend bằng chính token của khách nên vẫn bị kiểm quyền như request thường (đơn người khác trả 404). Thêm giỏ hoặc huỷ đơn luôn cần khách bấm xác nhận. AI ngừng thì cửa hàng vẫn bán, chatbot trả lời theo từ khoá hoặc báo tạm ngưng.

**Q34. Em tự đánh giá điểm yếu lớn nhất của nghiệp vụ là gì?**
Xem mục I1: chưa nối dịch vụ thật (hoàn tiền, vận chuyển, trả góp, ngân hàng mô phỏng), thiếu tác vụ tự động (huỷ đơn treo, nhắc phiếu chuyển kho / đơn giao quá lâu), đặt hàng không giữ hàng và không tách đơn, đăng ký không xác minh email, hoa hồng không bị đảo khi trả hàng.

---

## H. Câu hỏi bảo vệ về PostgreSQL và Redis

### H1. PostgreSQL: thiết kế

**Q35. Vì sao chọn PostgreSQL, vì sao không MySQL hoặc NoSQL?**
Dữ liệu bán hàng có quan hệ chặt (đơn – dòng đơn – thanh toán – kho) và cần giao dịch ACID và khoá dòng, nên chọn cơ sở dữ liệu quan hệ. PostgreSQL thêm `pgvector` (lưu vector chatbot cùng database, không cần hệ thống vector riêng), partial unique index, `check`, `jsonb`, `tsvector`. Đánh đổi: phải tự quản migration.

**Q36. Hibernate `ddl-auto: validate` nghĩa là gì, vì sao không để tự tạo bảng?**
Hibernate chỉ kiểm entity khớp bảng, không sửa. Cấu trúc do `techshopping.sql` quyết định để ràng buộc (check, partial index, trigger-like quy tắc, view, extension) nằm trong SQL chứ không phụ thuộc cách Hibernate sinh. Đổi cấu trúc là chạy migration thủ công.

**Q37. Database được tạo thế nào khi chạy Docker lần đầu và khi đã có dữ liệu?**
Compose gắn các file vào `docker-entrypoint-initdb.d`, **chỉ chạy khi volume `postgres_data` trống**: schema, database test, dữ liệu mẫu. Database cũ phải chạy tay các file `database/migrations/*.sql` theo thứ tự trong `README.md` của thư mục đó.

**Q38. Vì sao `product_variants` giữ giá, tồn kho, giá vốn mà không phải `products`?**
Một máy có nhiều lựa chọn (RAM, bộ nhớ, màu) với giá và số hàng khác nhau; giỏ, dòng đơn, tồn kho, phiếu nhập đều theo mã phiên bản. `products` giữ thông tin chung (tên, thương hiệu, danh mục, mô tả). Cột `products.base_price / stock_quantity` còn tồn tại nhưng nguồn sự thật cho bán hàng là phiên bản và bảng `inventory`.

**Q39. Tồn kho lưu thế nào, làm sao truy vết thay đổi?**
`inventory(store_id, variant_id, quantity)` khoá ghép, `quantity >= 0`. Mọi biến động ghi thêm một dòng `stock_movements` (loại, số thay đổi, đơn / phiếu / người làm). Nhờ sổ kho, huỷ đơn hoàn đúng số đã trừ và có thể đối chiếu lại. **(nói thẳng)** Bảng `products` và `product_variants` vẫn còn cột `stock_quantity`; API trả `stockQuantity` (xem `dto/response/product/ProductResponse`) nhưng nguồn sự thật để trừ / hoàn kho là `inventory`. Nên mở `ProductResponse` kiểm cách tính trước khi nói con số này lấy từ đâu.

**Q40. Vì sao dùng `decimal(15,2)` cho tiền?**
Số thập phân chính xác, không có sai số làm tròn của số thực; 15 chữ số đủ cho giá trị đơn lớn.

**Q41. Đơn hàng lưu "bản sao" những gì và vì sao?**
Tên, SĐT, địa chỉ người nhận, phí giao, tiền giảm; ở dòng đơn: giá lúc đặt, giảm voucher / combo / điểm, `unit_cost`; tên combo; thông tin xuất hoá đơn. Để lịch sử đơn không đổi khi khách sửa hồ sơ, admin đổi giá hoặc xoá combo.

**Q42. Xoá người dùng hoặc sản phẩm thì dữ liệu liên quan thế nào?**
Dùng **xoá mềm** (`users.deleted_at`, `products.deleted_at`); sản phẩm đã có đơn nên ngừng bán. Khoá ngoại không cho xoá cứng khi còn đơn. `audit_logs` cố ý không có khoá ngoại tới `users` để nhật ký còn nguyên khi tài khoản bị xoá.

**Q43. Kể vài ràng buộc DB bảo vệ nghiệp vụ ngay cả khi mã Java sai.**
`inventory.quantity >= 0`; `uq_payments_order_main` (mỗi đơn một khoản chính); `bank_transactions.external_id unique` (webhook lặp); `uq_employee_assignments_active` (một phân công đang hiệu lực); `uq_warranty_requests_open` (một yêu cầu bảo hành mở trên mỗi dòng đơn); `voucher_usages.order_id unique`; `check` trạng thái và `rejection_reason` bắt buộc khi từ chối; `reviews.rating 1–5`.

**Q44. Trạng thái đơn hàng có `check` ở DB không?**
**(nói thẳng)** Em chưa thấy `check` trạng thái trên bảng `orders`; luồng hợp lệ do Java kiểm (`canMoveTo`). Các bảng thanh toán, trả góp, hậu mãi, chuyển kho, phiếu nhập, giao dịch ngân hàng, liên hệ thì có `check`. Hướng cải tiến: thêm `check` trạng thái cho `orders`.

**Q45. `timestamp` không múi giờ có vấn đề gì?**
**(nói thẳng)** Cả hệ thống ngầm dùng một múi giờ; nếu triển khai nhiều múi giờ sẽ nhập nhằng (báo cáo theo ngày giao). Hướng cải tiến: `timestamptz`.

### H2. PostgreSQL: giao dịch, khoá, hiệu năng

**Q46. Đặt hàng là một giao dịch, sập giữa chừng thì sao?**
`@Transactional` bao cả luồng: lỗi thì lui hết, không có đơn nửa vời, voucher hay điểm đã trừ nửa chừng. Email chỉ gửi sau commit nên không gửi mail cho đơn đã lui.

**Q47. Em dùng khoá gì để chống đua nhau, ở đâu, vì sao bi quan?**
`PESSIMISTIC_WRITE` (`SELECT … FOR UPDATE`) trên giỏ, đơn, tồn kho, voucher, sản phẩm, giao dịch ngân hàng, phiếu nhập / chuyển và yêu cầu hậu mãi. Vì tranh chấp thật (chiếc cuối cùng, lượt voucher cuối) và sai thì bán trùng hoặc mất tiền; chấp nhận xếp hàng.

**Q48. Làm sao tránh deadlock khi xác nhận đơn nhiều dòng?**
Khoá tồn kho theo **thứ tự mã phiên bản** (và khoá sản phẩm theo thứ tự id); hai giao dịch cùng khoá theo một thứ tự nên không khoá chéo nhau.

**Q49. Huỷ đơn hoàn kho đúng số đã trừ bằng cách nào?**
Đọc lại các dòng `OUT` của đơn trong `stock_movements` rồi ghi dòng `RETURN` và cộng lại `inventory` về đúng chi nhánh đã trừ. Đơn `PENDING` chưa trừ kho thì không có gì để hoàn.

**Q50. Tìm kiếm sản phẩm dùng gì, có chỉ mục không?**
Lọc theo từ khoá, danh mục, hãng, khoảng giá có phân trang (`ProductFilterSpecifications`); có chỉ mục GIN `to_tsvector('english', name)` và chỉ mục theo `category_id`, `brand_id`, `slug`, `is_active`. Đây là tìm văn bản của database, không phải tìm ngữ nghĩa; tìm theo ý là việc của chatbot.

**Q51. Báo cáo doanh thu có chậm không, tối ưu thế nào?**
Chỉ mục từng phần `orders(delivered_at) where status = 'DELIVERED'` và `return_requests(completed_at) where status = 'REFUNDED'`, chỉ mục doanh số theo chi nhánh / nhân viên; kết quả báo cáo cache Redis 5 phút.

**Q52. pgvector dùng để làm gì, chỉ mục thế nào?**
Bảng `kb_chunks` lưu đoạn tài liệu và `embedding vector(384)` (mô hình `multilingual-e5-small`); chỉ mục HNSW `vector_cosine_ops` để truy hồi gần đúng nhanh, cộng `search_tsv` (tsvector không dấu, tên nặng hơn nội dung) với GIN để tìm từ khoá; hai kết quả trộn lại (RAG lai). `metadata jsonb` để lọc.

**Q53. Dữ liệu mẫu là thật hay giả?**
Catalogue sản phẩm crawl thật từ Thế Giới Di Động (`Raw_data`, mã `TGDD-<id>`); khách, đơn, đánh giá mẫu là **dữ liệu minh hoạ** (email `@example.test`, mật khẩu chung `SampleOnly123!`), khách mô phỏng hành vi không đăng nhập được. Phải nói rõ khi trình bày số liệu doanh thu.

**Q54. Có sao lưu, phục hồi không?**
**(nói thẳng)** Trong cấu hình Docker này chỉ có volume `postgres_data`, chưa có sao lưu tự động hay replica. Khi chạy thật cần `pg_dump` định kỳ hoặc sao lưu volume; các migration "đổi dữ liệu thật" được ghi chú sao lưu trước.

### H3. Redis

**Q55. Redis dùng để làm gì trong dự án?**
Bốn việc: cache đọc, refresh token, token đặt lại mật khẩu, bộ đếm giới hạn / khoá đăng nhập. Không lưu đơn, tiền, kho, giỏ, điểm. Xem E1–E2.

**Q56. Vì sao refresh token lưu trong Redis chứ không trong PostgreSQL?**
Cần hết hạn tự động (TTL 7 ngày), tra theo khoá nhanh, thu hồi hàng loạt qua tập `auth:user-refresh:<id>`, và mất thì chỉ phải đăng nhập lại. Lưu băm SHA-256 nên lộ Redis không lộ token dùng được. Đánh đổi: Redis chết là mất hết phiên.

**Q57. "Xoay vòng" refresh token và `GETDEL` để làm gì?**
Mỗi lần làm mới, token cũ bị `GETDEL` (đọc và xoá nguyên tử) nên chỉ dùng được một lần; ai đó chép được token cũ cũng không dùng lại. Hai request đồng thời cùng một token thì chỉ một cái thắng.

**Q58. Access token có lưu trong Redis không? Khoá tài khoản có hiệu lực ngay không?**
Access token JWT (30 phút) không lưu trong Redis. Hiệu lực ngay nhờ hai điều: kiểm quyền mỗi request đọc từ PostgreSQL (tài khoản bị khoá bị từ chối) và `revokeAll` xoá refresh token nên không cấp được access token mới.

**Q59. Cache đọc hoạt động thế nào, giữ dữ liệu cũ bao lâu?**
`ReadCache` tra `cache:<tên>:<ver>:<khoá>`; không có thì đọc PostgreSQL và lưu: danh mục / thương hiệu 1 giờ, sản phẩm / phiên bản / ảnh / thông số 10 phút, báo cáo 5 phút. Khi dữ liệu đổi thì xoá mục hoặc tăng số phiên bản của cả nhóm, và việc xoá chạy sau commit. Tồn kho không cache.

**Q60. Vì sao xoá cache "sau khi commit"?**
Nếu xoá trước commit, một request khác có thể đọc lại bản cũ từ database (giao dịch chưa xong) rồi nạp vào cache, và dữ liệu cũ kẹt tới hết TTL. Xoá sau commit loại trừ khả năng đó.

**Q61. Tăng số phiên bản (`:ver`) thay vì xoá từng khoá, lợi gì?**
Vô hiệu cả nhóm bằng một lệnh `INCR`, không phải quét khoá; các mục cũ không còn được tra đến và tự hết hạn.

**Q62. Redis chết thì chuyện gì xảy ra?**
Cache: đọc thẳng PostgreSQL (chậm hơn, vẫn đúng). Bộ giới hạn: mở khi lỗi (cho qua, chỉ log). Nhưng làm mới token không chạy được nên khách phải đăng nhập lại khi access token hết hạn, và quên mật khẩu không hoạt động. Mua bán, thanh toán, kho không phụ thuộc Redis. Xem E4.

**Q63. Khoá đăng nhập hoạt động thế nào, vì sao khoá cả tên đăng nhập không tồn tại?**
`INCR auth:login-fail:<đối tượng>` hạn 15 phút; đủ 5 lần thì đặt `auth:login-lock:<đối tượng>` 15 phút và trả 429, kể cả nhập đúng mật khẩu. Đối tượng là `u<id>` hoặc `x<băm tên gõ vào>`: tên không tồn tại cũng bị đếm và khoá như tên thật nên phản hồi không lộ tài khoản nào có thật.

**Q64. Bộ giới hạn tốc độ là cửa sổ cố định hay trượt? Có điểm yếu không?**
Cửa sổ cố định: `INCR`, lần đầu `EXPIRE`. Điểm yếu: ngay quanh biên cửa sổ có thể gửi gấp đôi; chấp nhận được cho mục đích chống lạm dụng thô. IP lấy từ request nên phía sau proxy cần cấu hình đúng địa chỉ gốc.

**Q65. Token quên mật khẩu lưu thế nào, vì sao an toàn?**
Token ngẫu nhiên; chỉ lưu bản băm trong Redis (`auth:password-reset:<băm>`) hạn 30 phút; dùng một lần (`GETDEL`); yêu cầu mới xoá token cũ; đặt lại xong thì thu hồi mọi phiên. Phản hồi luôn như nhau dù email có tồn tại hay không.

**Q66. Trong Redis có dữ liệu nhạy cảm không? Có đặt mật khẩu Redis không?**
Chỉ có băm token, mã người dùng, bộ đếm và JSON dữ liệu công khai đã cache; không có mật khẩu hay thẻ. **(nói thẳng)** Compose không đặt mật khẩu Redis và mở cổng 6379; chấp nhận cho máy phát triển, khi chạy thật phải đặt mật khẩu và không mở cổng ra ngoài.

**Q67. Có dữ liệu nào vừa ở Redis vừa ở PostgreSQL không, sai lệch thì sao?**
Chỉ cache đọc: bản gốc luôn ở PostgreSQL; sai lệch tối đa bằng TTL và được xoá chủ động khi sửa dữ liệu. Các dữ liệu khác (refresh token, bộ đếm) chỉ có ở Redis nên không có chuyện lệch.

### H4. Câu hỏi tình huống về dữ liệu

**Q68. Khách đặt hàng, trang web cache cũ vẫn hiện còn hàng thì sao?**
Tồn kho không cache; khi đặt, backend kiểm lại từ PostgreSQL. Phần cache chỉ là thông tin sản phẩm (giá hiển thị, mô tả), mà giá tính tiền do server tính lại từ dữ liệu gốc.

**Q69. Admin đổi giá mà trang chi tiết còn hiện giá cũ?**
Đổi giá xoá mục cache sản phẩm / phiên bản sau commit nên bình thường mới ngay. Tối đa cũ trong 10 phút nếu có lỗi xoá cache (lỗi xoá chỉ được log). **(nói thẳng)** Khuyến mãi tự bắt đầu / kết thúc theo giờ không có sự kiện đổi dữ liệu nên giá hiển thị có thể lệch tới hết TTL; nên mở lại phần cache khuyến mãi nếu hội đồng hỏi.

**Q70. Mất cả hai (PostgreSQL volume hỏng) thì sao?**
Redis không giữ dữ liệu nghiệp vụ nên mất Redis không đáng ngại. Mất volume PostgreSQL là mất tất cả; phải phục hồi từ bản sao lưu, khi đó chưa có quy trình tự động (xem Q54).

---

## I. Điểm yếu nên tự nói trước và danh sách "mở file kiểm lại"

### I1. Điểm yếu chung

1. **Chưa nối dịch vụ thật:** hoàn tiền (làm tay), vận chuyển (chỉ có mã vận đơn), trả góp (đối tác mô phỏng), ngân hàng (webhook kiểu SePay có chế độ giả lập), Stripe (chỉ khoá thử).
2. **Thiếu tác vụ tự động** (chỉ có 2 `@Scheduled`): không tự huỷ đơn chuyển khoản / thẻ treo, không nhắc phiếu chuyển kho, không nhắc đơn `SHIPPING` quá lâu.
3. **Đặt hàng không giữ hàng, không tách đơn;** "gần nhất" chỉ khớp chữ quận / thành phố.
4. **Đăng ký thường không xác minh email.**
5. **Hoa hồng không bị đảo khi trả hàng;** nhật ký thao tác có thể mất dòng và không ghi lượt xem.
6. **Khuyến nghị** nâng cấp / mua kèm chưa hơn đường cơ sở trên dữ liệu mô phỏng (`AI_Service/CauHoi.md`).
7. **Chưa có xác thực hai lớp cho ADMIN;** khôi phục ADMIN duy nhất phải qua vận hành.
8. **Dữ liệu:** `orders.status` không có `check`; `timestamp` không múi giờ; chưa có sao lưu tự động; Redis không mật khẩu và không volume; migration áp tay.

### I2. Mở file kiểm lại trước ngày bảo vệ

| Câu hội đồng có thể hỏi | File cần đọc |
|---|---|
| Cấu trúc bảng, ràng buộc, chỉ mục (D) | `database/techshopping.sql`, `database/migrations/` |
| Khoá Redis, TTL (E) | `security/RefreshTokenService`, `cache/ReadCache`, `service/auth/LoginAttemptLimiter`, `AuthRequestRateLimiter`, `PasswordResetService`, `service/mail/MailRateLimiter`, `application.yml` (`app.cache`, `app.auth.rate-limit`) |
| Nhập kho Excel có "tất cả hoặc không" (Q24, C8) | `service/impl/inventory/StockImportService.java` |
| Hoa hồng ghi lúc nào, cho ai (Q30) | `service/impl/order/SalesRecorder.java` |
| Tìm kiếm khớp những trường nào (Q50) | `repository/product/ProductFilterSpecifications.java` |
| Cột `stock_quantity` cũ còn dùng không (Q39) | entity `ProductVariant`, `Product` |
| `support_tickets` không có mã dùng (D3) | `grep -ri support_tickets backend/` (đã kiểm: không có kết quả) |
| Tác vụ nền | tìm `@Scheduled` (hiện `StockAlertJob`, `WishlistPriceAlertJob`) |
