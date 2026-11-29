# Bộ câu hỏi bảo vệ phần AI (Khuyến nghị + Chatbot RAG)

Tài liệu ôn bảo vệ: **A. Chỉ số mới nhất**, **B. Lý thuyết các mô hình**, **C. Câu hỏi và cách trả lời**.
Số liệu lấy từ [README.md](README.md) và `evals/results/`. Đo khuyến nghị ngày 29/11/2026, các phần còn lại 27/11/2026,
riêng Amazon là số 09/11/2026. Khi trả lời hãy luôn nói rõ **ngày đo** và **dữ liệu mô phỏng hay dữ liệu thật**.

> Nguyên tắc trả lời: (1) nói thẳng điểm yếu trước khi hội đồng chỉ ra; (2) mọi lựa chọn đều có lý do hoặc có số đo;
> (3) khi không có số đo thì nói "đây là heuristic, chưa tuning", đừng bịa lý do.

---

## A. Chỉ số mới nhất (tóm tắt)

### A1. Khuyến nghị (dữ liệu mô phỏng: 537 khách kiểm thử, N = 10; đo 29/11/2026 sau khi nạp lại 871 lượt LIKE)

| Mô hình | NDCG@10 (KTC 95%) | Precision | Recall | HitRate | Coverage | Diversity |
|---|---|---|---|---|---|---|
| Phổ biến | 0,0256 (0,0149–0,0371) | 0,0061 | 0,0329 | 0,0596 | 0,4% | 0,732 |
| Item–item kNN | 0,0425 (0,0321–0,0531) | 0,0177 | 0,0613 | 0,1378 | 25,3% | 0,636 |
| CBF (α = 1) | 0,0553 (0,0428–0,0670) | 0,0216 | 0,0805 | 0,1695 | 24,5% | 0,166 |
| ALS (α = 0) | 0,0542 (0,0421–0,0661) | 0,0231 | 0,0826 | 0,1639 | 9,5% | 0,532 |
| **Hybrid α = 0,3** (chọn trên validation, không MMR) | 0,0627 (0,0496–0,0761) | 0,0266 | 0,0971 | 0,1899 | 12,0% | 0,424 |
| Hybrid α = 0,3 + MMR λ = 0,9 (chọn trên validation) | 0,0617 (0,0494–0,0750) | 0,0264 | 0,0947 | 0,1899 | 11,6% | 0,472 |
| Hybrid α = 0,6 (không MMR) | **0,0668** (0,0532–0,0806) | 0,0276 | 0,1007 | 0,2067 | 21,3% | 0,279 |
| **Hybrid α = 0,6 + MMR λ = 0,7 (cấu hình đang chạy)** | 0,0623 (0,0500–0,0757) | 0,0261 | 0,0926 | 0,1899 | 17,0% | 0,471 |

- Hybrid α = 0,3 hơn **ba** đối chứng có ý nghĩa: ALS +0,0086, kNN +0,0202, phổ biến +0,0371 (KTC đều không chứa 0); hơn CBF
  +0,0074 (−0,0038 đến +0,0182) **chưa đủ chắc chắn**. (Lần 25–28/11, khi database gần như không có LIKE, Hybrid hơn cả CBF có ý nghĩa.)
- MMR so với không xếp lại: Diversity +0,048 (có ý nghĩa), NDCG −0,0010 (chưa đủ chắc chắn): λ = 0,9 gần như không tốn độ chính xác.
- Tham số chọn trên validation (343 khách): ALS 16 chiều, λ = 0,1, a = 5; α = 0,3; nửa đời 30 ngày; MMR λ = 0,9; k = 12.
  **Cấu hình đang chạy vẫn là của lần 09/11** (ALS 16 chiều, λ = 1, α = 0,6, nửa đời 90 ngày, MMR 0,7, k = 2).
  Đường cong α trên validation **gần như phẳng** từ 0,3 đến 0,6 (0,0838 / 0,0829 / 0,0833 / 0,0816), nên α = 0,6 vẫn chấp nhận được.
- LIKE (724 lượt trong phần học): có LIKE 0,0617 so với bỏ LIKE 0,0633, chênh −0,0015 (−0,0045 đến +0,0014), chưa đủ chắc chắn.
- Cold-start (NDCG@10 theo số lượt m): m = 1: phổ biến 0,033 / CBF 0,166 / Hybrid 0,160; m = 3: 0,034 / 0,174 / 0,184; m = 12: 0,027 / 0,171 / 0,184.
- Khách thật sự chỉ có 1 lượt (171 khách): CBF 0,0175 so với phổ biến 0,0153, ngang nhau.
- Mua kèm (mô phỏng): HitRate@4 = 1,51% so với bán chạy nhất 6,03% (thấp hơn có ý nghĩa, KTC −8,54 đến −1,01 điểm %); 42% sản phẩm có danh sách mua kèm.
- Nâng cấp: 7% sản phẩm có gợi ý (luật mới chỉ gợi ý khi thông số chứng minh được cải thiện), đắt hơn trung bình +16%.

### A2. Khuyến nghị trên dữ liệu thật (Amazon Reviews 2023, Cell Phones & Accessories, 20.000 khách, đo 09/11)

| Mô hình | NDCG@10 | HitRate@10 | Coverage |
|---|---|---|---|
| Phổ biến | 0,0118 | 0,0259 | 0,3% |
| Item-kNN | 0,0208 | 0,0423 | 99,7% |
| CBF | 0,0062 | 0,0137 | 70,6% |
| ALS | 0,0274 | 0,0563 | 36,2% |
| **Hybrid α = 0,2** | **0,0280** (0,0262–0,0297) | 0,0583 | 44,1% |
| Hybrid α = 0,6 | 0,0213 | 0,0459 | 81,7% |

Mua kèm trên Amazon (6.447 cặp): cách đang dùng (cùng đơn + khách mua A cũng mua B) HitRate@4 **2,16%**, chỉ cùng đơn 1,04%,
chỉ cùng khách 1,69%, bán chạy nhất 1,55% (hơn bán chạy có ý nghĩa: +0,60 điểm %, KTC 0,17 → 1,02).

### A3. Bảng hỏi sở thích khách mới

Công thức hiện tại (29/11, bản của Yle: tiêu chí nhận diện từ mô tả tự do là bộ lọc bắt buộc, xếp theo số tiêu chí khớp) **chưa được đo lại bằng số liệu**. Bảng đo 28/11 (đúng hãng 0,657 → 1,000; đúng tầm giá 0,851 → 0,998) thuộc công thức cũ nên không dùng nữa. Hiện chất lượng được bảo đảm bằng unit test (`test_engine.py`, `test_requirement_preview.py`, `test_preferences_body.py`).

### A4. RAG (40 câu, kho 4.317 chunk = 15 chính sách + 4.302 sản phẩm, đo 27/11)

| Cách tìm | Hit@1 | Hit@3 | Hit@5 | Hit@8 | MRR | ms/câu |
|---|---|---|---|---|---|---|
| **vector (đang dùng)** | **0,850** | **0,925** | 0,950 | 1,000 | **0,899** | 35 |
| keyword | 0,700 | 0,825 | 0,875 | 0,900 | 0,765 | 10 |
| hybrid w = 1 | 0,775 | 0,900 | 0,950 | 0,950 | 0,845 | 39 |
| hybrid w = 0,5 | 0,800 | 0,900 | 0,950 | 0,950 | 0,856 | 39 |

Theo nhóm (vector, Hit@1 / Hit@3 / MRR): chính sách 0,80 / 0,87 / 0,86; gõ đúng tên / mã máy 1,00 / 1,00 / 1,00; mô tả theo nhu cầu 0,62 / 0,88 / 0,77.

### A5. Chatbot (30 câu, Qwen3 8B + giám khảo LLM, đo 27/11)

**28/30 (93%)**, 27,1 giây / câu, 2,0 lần gọi LLM / câu, chi phí 0đ. Đạt 100%: chính sách (9/9), sản phẩm, khuyến nghị, cửa hàng,
an toàn; dữ liệu cá nhân 5/6, thao tác có xác nhận 3/4. Hai câu trượt (`acc-order-code`, `act-cancel`) do **bộ câu hỏi phụ thuộc
dữ liệu mẫu** (đơn không còn thuộc tài khoản kiểm thử), chatbot trả lời đúng hành vi.

### A6. Kiểm thử

- AI Service: **113 test pytest** đạt (không cần database).
- Backend: **922 / 922 JUnit** đạt (135 lớp).
- Dữ liệu: 2.491 người dùng, ~4.491 sản phẩm, 16.644 / 2.508 / 5.831 hành vi huấn luyện / validation / kiểm thử. Huấn luyện ~7 giây.

---

## B. Lý thuyết các mô hình (đọc trước khi trả lời)

### B1. Điểm tương tác r(u,i)

`r(u,i) = Σ_t w_t · log(1 + n(u,i,t)) · 0,5^(tuổi/h)`

- w_t: VIEW 1, CLICK 2, LIKE 3, ADD_TO_CART 4, PURCHASE 5 (theo mức cam kết).
- `log(1 + n)`: xem 100 lần không lấn át được 1 lần mua.
- `0,5^(tuổi/h)`: hành vi cũ giảm dần, h = 90 ngày = nửa đời (hành vi 90 ngày trước nặng bằng một nửa hôm nay).

### B2. Vector sản phẩm và CBF

- v_i gồm 110 chiều: One-Hot (danh mục, hãng, phân khúc giá) + giá Min-Max + 4 thông số (RAM, bộ nhớ, màn hình, camera) Min-Max.
- Hồ sơ khách `p_u` = trung bình có trọng số r(u,i) của các v_i đã tương tác.
- `Score_CBF(u,i) = cos(p_u, v_i) = (p_u · v_i) / (‖p_u‖ ‖v_i‖)`.
- Mạnh: chạy được với sản phẩm mới, giải thích được ("giống iPhone bạn đã xem"). Yếu: gợi ý quẩn quanh thứ đã biết (Diversity 0,17), không nhận ra sở thích ẩn.

### B3. ALS cho phản hồi ngầm định (Hu, Koren, Volinsky 2008)

- Ma trận khách × sản phẩm không có điểm "không thích", chỉ có "có tương tác" (p_ui = 1 nếu r > 0) và **độ tin cậy** `c_ui = 1 + a·r(u,i)`.
- Tối thiểu hoá `Σ c_ui (p_ui − x_uᵀy_i)² + λ(Σ‖x_u‖² + Σ‖y_i‖²)`.
- Cố định Y thì x_u có nghiệm đóng: `x_u = (YᵀY + Yᵀ(C_u − I)Y + λI)⁻¹ Yᵀ C_u p_u`. Luân phiên cố định X rồi Y, lặp 15 lần.
- Mẹo `YᵀY` tính một lần, nên mỗi khách chỉ tốn theo số sản phẩm đã tương tác.
- **Fold-in**: khách có hành vi mới sau lần huấn luyện thì giải lại đúng nghiệm đóng cho x_u với Y đã học, không cần train lại.
- Siêu tham số: số chiều (factors), λ (regularization), a (confidence), số vòng lặp.

### B4. Hybrid

`Score = α·S'_CBF + (1−α)·S'_CF`, S' là điểm sau Min-Max trên tập ứng viên (CBF là cosine 0..1, CF là tích vô hướng không cùng thang nên
phải chuẩn hoá). α = 1 chỉ CBF, α = 0 chỉ ALS. Ứng viên: top 50 từ mỗi mô hình rồi hợp nhất.

### B5. MMR (Maximal Marginal Relevance)

Chọn lần lượt phần tử j có `λ·Score(j) − (1−λ)·max_{k đã chọn} cos(v_j, v_k)` lớn nhất. λ = 1 giữ nguyên thứ tự theo điểm; λ nhỏ phạt
mạnh sản phẩm giống món đã chọn. Đánh đổi: tăng Diversity, giảm một ít NDCG.

### B6. Cross-sell, Upsell

- **Cross-sell** = bán thêm sản phẩm **khác loại đi kèm** (máy → ốp, sạc, tai nghe). Ba nguồn liên quan:
  quan hệ khai báo (phụ kiện theo quy tắc, `strength`), cùng đơn `0,5 + 0,5·confidence`, cùng khách khác đơn `0,4 + 0,5·confidence`.
  Điểm cuối `0,6·related + 0,4·personal` (có đăng nhập). Phải qua bộ lọc tương thích `compat.compatible`.
- **Upsell** = bán bản **tốt hơn**: cùng danh mục, giá cao hơn tối đa δ = 30%, không kém ở thông số nào, tốt hơn ít nhất một thông số có dữ liệu so sánh được (laptop thêm CPU / GPU); thiếu dữ liệu thì không gợi ý.
- **Confidence** = P(B | A) = số đơn có cả A, B / số đơn có A. **Lift** = confidence / P(B) = mức mua cùng so với độc lập; lift > 1 là mua cùng nhiều hơn ngẫu nhiên.

### B7. Chỉ số đánh giá

- Precision@N = số trúng / N. Recall@N = số trúng / số món thật sự quan tâm. HitRate@N = tỉ lệ khách có ít nhất 1 món trúng.
- NDCG@N: món trúng ở vị trí k được `1/log2(k+1)`, chia cho điểm lý tưởng IDCG nên nằm trong 0..1. Thưởng món trúng đứng đầu.
- Coverage = % sản phẩm từng được gợi ý. Diversity = trung bình `1 − cosine` giữa các cặp trong danh sách.
- Bootstrap: lấy lại mẫu khách có hoàn lại 1.000 lần, lấy khoảng 2,5%–97,5% làm KTC 95%.

### B8. RAG

- Chunk (chính sách theo mục `##`, sản phẩm mỗi cái một chunk) → embedding `multilingual-e5-small` (384 chiều, tiền tố `passage:` / `query:`)
  → lưu pgvector. Truy xuất: cosine `<=>` trên chỉ mục **HNSW** (đồ thị nhiều tầng các láng giềng gần, tìm gần đúng, không quét hết).
- Lọc metadata (danh mục, hãng, khoảng giá) **trước** khi xếp hạng. Bỏ chunk dưới ngưỡng cosine (0,8 chính sách, 0,78 sản phẩm).
- **RRF**: `1/(60 + hạng_vector) + w/(60 + hạng_từ_khoá)`; 60 là hằng số của bài gốc Cormack 2009.
- Hit@K: có chunk đúng trong K đầu. Recall@K: tỉ lệ chunk đúng tìm được. MRR: trung bình `1/vị_trí_đầu_tiên_đúng`.

### B9. Function Calling

LLM chỉ **yêu cầu** gọi tool (tên + tham số JSON); ứng dụng mới chạy tool bằng token của khách rồi nối kết quả vào hội thoại, lặp tối đa 6 lượt.
Thao tác ghi (thêm giỏ, huỷ đơn) chỉ là **đề xuất**, khách bấm nút Xác nhận thì trình duyệt mới gọi API thường.

---

## C. Câu hỏi và cách trả lời

### C1. Về tham số, công thức 

**Q1. Cross-sell chọn các tham số cho công thức kiểu gì?**
Có hai nhóm, cần nói rõ để không bị bắt bẻ:
- Các hằng số **không tuning**: `0,5` (cùng đơn), `0,4` (cùng khách), `0,6/0,4` (liên quan / cá nhân hoá). Đây là **heuristic có lý do thiết kế**:
  nền 0,5 để cặp đã từng được mua cùng vẫn đủ điểm dù confidence thấp, nền 0,4 thấp hơn 0,1 vì "cùng khách khác đơn" là bằng chứng yếu hơn
  "cùng một đơn", trọng số 0,6 cho liên quan vì cross-sell trước hết phải đúng ngữ cảnh sản phẩm đang xem, cá nhân hoá chỉ để sắp xếp.
- Phần dùng chung được chọn trên validation: α trong Hybrid (qua `personal`), ALS, nửa đời.
- Trung thực: đánh giá offline đo **kết quả** của cross-sell (HitRate@4) chứ chưa dò lại các hằng số này. Nếu cần thì chạy grid search
  trên `_cross_sell` (xem Q2).

**Q2. Có cần chạy thử các giá trị cho các hằng số đó không, lỡ hội đồng hỏi chọn thế nào?**
Nên chạy, vì việc này rẻ (không cần huấn luyện lại) và biến câu "tự đặt" thành "đã đo". Kế hoạch: dò `base_cùng_đơn ∈ {0,3..0,6}`,
`base_cùng_khách ∈ {0,2..0,5}`, `w_related ∈ {0,4..1,0}` (1,0 = không cá nhân hoá) trên tập validation, báo cáo trên tập test, kèm KTC.
Nếu kết quả gần như phẳng thì nói thẳng "kết quả không nhạy với các hằng số này nên giữ mặc định". **Chưa thực hiện**, nên hiện tại
phải trả lời như Q1.

**Q3. Vì sao Hybrid cộng trọng số thay vì xếp chồng hay gộp bằng mạng nơ-ron?**
Cộng tuyến tính có **một tham số α** dễ tuning trên validation, dễ giải thích (lý do "tương tự X" khi CBF thắng, "khách giống bạn" khi CF thắng),
chạy nhanh. Mạng nơ-ron cần nhiều dữ liệu hơn nhiều so với vài nghìn khách hiện có.

**Q4. Vì sao phải Min-Max trước khi cộng CBF và CF?**
Hai điểm khác thang đo: cosine nằm 0..1, còn tích vô hướng của ALS không bị chặn. Không chuẩn hoá thì α không còn là "tỉ lệ đóng góp" thật.
Chuẩn hoá trên tập ứng viên của từng khách nên so sánh được trong phạm vi một danh sách.

**Q5. α chọn thế nào? Vì sao 0,6 đang chạy mà validation lại ra 0,3?**
α chọn trên validation bằng cách thử 0, 0,1, …, 1 và lấy NDCG@10 cao nhất. Cấu hình đang chạy (0,6) là kết quả lần 09/11, đo **trên máy của Yle**
(709 lượt LIKE). Trên máy này, các lần đo 08/11 và 25–28/11 (chỉ 2 lượt LIKE) ra 0,4. **Ngày 29/11 nạp lại dữ liệu mô phỏng có 871 lượt LIKE** thì validation
ra **0,3**, không quay về 0,6. Lý do chi tiết ở Q5b. Điểm quan trọng: đường cong NDCG validation **gần như phẳng** từ 0,3 đến 0,6 (0,0838 / 0,0829 / 0,0833 / 0,0816) và trên kiểm thử
α = 0,6 còn cao hơn α = 0,3 (0,0668 so với 0,0627), nên vùng 0,3–0,6 không phân biệt được trên dữ liệu này. Vì vậy **không nên nói "LIKE làm α ra 0,6"**: LIKE không
cải thiện kết quả có ý nghĩa (Q31). Chưa đổi vì tham số tốt nhất phụ thuộc dữ liệu (trên Amazon là 0,2). Đổi chỉ cần `REC_ALPHA=0.3` rồi train lại.

**Q5b. Cùng một code, vì sao người khác (Yle) đo ra α = 0,6 còn em đo ra 0,4 rồi 0,3?**
Vì **dữ liệu khác, không phải code khác**. Đã kiểm chứng ngày 29/11: chạy code của nhánh Yle ngày 09/11 (commit `c4ab32d`) trên database hiện tại
thì ra **giống hệt** code hiện tại (α = 0,3, NDCG validation 0,0838, kiểm thử 0,0627). Ba nguyên nhân:
1. **Hai máy chưa bao giờ có cùng dữ liệu hành vi.** Máy Yle 09/11: 16.429 / 2.456 / 5.713 hành vi (huấn luyện / validation / kiểm thử), 499 khách
   kiểm thử; máy em 08–28/11: 16.643 / 2.508 / 5.831, 548 khách; 29/11: 16.692 / 2.523 / 5.837, 537 khách. Dữ liệu mẫu SQL có `setseed` nên giống
   nhau, nhưng `seed_interactions.py` thì không, dù cùng `--seed 42`: hàm `load_catalog` **không có `ORDER BY`** nên PostgreSQL trả sản phẩm theo thứ
   tự lưu trên đĩa (khác giữa hai database), cùng dãy số ngẫu nhiên mà danh sách khác thứ tự thì chọn ra sản phẩm khác; thêm vào đó giá, khuyến mãi,
   số đánh giá (trọng số chọn) khác nhau và mốc thời gian lấy theo `datetime.now()`.
2. **Đường cong α phẳng**: NDCG validation 0,3 / 0,4 / 0,5 / 0,6 = 0,0838 / 0,0829 / 0,0833 / 0,0816, chênh lớn nhất 0,0022, nhỏ hơn nhiều độ dao
   động. Lấy "α cao nhất" trên đường cong phẳng thì dữ liệu lệch một chút là α nhảy giữa 0,3 và 0,6.
3. **LIKE không phải nguyên nhân** (có / bỏ LIKE chênh −0,0015, chưa đủ chắc chắn).

Câu trả lời ngắn cho hội đồng: "Trên dữ liệu mô phỏng, NDCG theo α phẳng trong khoảng 0,3–0,6; validation chọn 0,3, 0,4 hay 0,6 tuỳ bộ dữ liệu và khác
biệt không có ý nghĩa thống kê. Hệ thống giữ α = 0,6 (chọn ngày 09/11), trên kiểm thử 29/11 α = 0,6 còn cao hơn α = 0,3 (0,0668 so với 0,0627). Khi có
hành vi thật sẽ chọn lại α bằng đúng quy trình này." Điểm yếu nên tự nêu: script sinh dữ liệu chưa tái lập được giữa hai máy (thiếu `ORDER BY`, mốc
thời gian theo ngày chạy); sửa thì hai máy so sánh được với nhau, nhưng không làm α ra một giá trị định trước.

**Q6. Vì sao α khác nhau giữa dữ liệu mô phỏng (0,4–0,6) và Amazon (0,2)?**
Khách mô phỏng được sinh theo đúng danh mục / hãng / tầm giá (chính là thuộc tính CBF dùng) nên CBF có lợi thế. Trên hành vi thật, người
mua phụ kiện cần đồ **bổ trợ**, không cần thêm món giống món đã mua, nên CBF yếu (NDCG 0,0062) và α nhỏ. Kết luận: α phải chọn lại khi có
khách thật; quy trình và nút "Đánh giá lại" ở trang admin đã sẵn sàng.

**Q7. Vì sao đang chạy nửa đời 90 ngày mà validation lần 29/11 chọn 30 ngày?**
Thử không giảm / 30 / 90 ngày trên validation; lần 25–28/11 90 ngày cao nhất (0,1302 so với 30 ngày 0,1262, không giảm 0,1254); lần 29/11 30 ngày cao nhất (0,0933 so với 90 ngày 0,0907, không giảm 0,0838), chênh nhỏ nên giữ 90. Ý nghĩa: sở thích
đổi theo thời gian nhưng không quá nhanh. Trên Amazon (14 năm) lại chọn "không giảm" vì dữ liệu trải rất dài.

**Q8. Vì sao trọng số hành vi là 1, 2, 3, 4, 5?**
Xếp theo mức cam kết (xem < bấm < thích < thêm giỏ < mua), thang tuyến tính giữ thứ tự mà không để một hành vi lấn át. Trung thực: bộ trọng số
**không được tuning**, là lựa chọn thiết kế. Có thể thử thang khác (ví dụ 1, 2, 4, 8, 16) nếu hội đồng yêu cầu; hàm log đã chặn việc lặp.

**Q9. Vì sao dùng log(1 + n) mà không dùng n?**
Để xem đi xem lại nhiều lần không làm điểm tăng vô hạn: xem 3 lần chỉ nặng hơn xem 1 lần khoảng 2 lần, không phải 3 lần. Một lần PURCHASE (5·ln2 = 3,47)
vẫn nặng hơn xem 10 lần (1·ln11 = 2,40).

**Q10. Vì sao MMR λ = 0,7 (đang chạy) mà validation chọn 0,9?**
Quy tắc chọn λ **không lấy NDCG cao nhất** (sẽ luôn là λ = 1, tức không xếp lại), mà lấy λ có Diversity cao nhất trong các λ còn giữ ≥ 95% NDCG của λ = 1.
Lần 29/11: λ = 0,9 giữ 98% NDCG (0,0914 so với 0,0933) và Diversity 0,480; λ = 0,8 chỉ còn 0,0876 (94%, dưới ngưỡng) nên bị loại; λ = 0,7 còn 0,0790 (85%). Số 0,7 là của lần 09/11
(các lần 25–28/11 chọn 0,8). Trên kiểm thử, λ = 0,9 làm NDCG −0,0010 (chưa đủ chắc chắn), Diversity +0,048.

**Q11. Vì sao ngưỡng cold-start k = 2 (đang chạy) mà đo ra k = 12?**
k là số lượt tối thiểu để dùng Hybrid thay vì chỉ CBF. Đo bằng cách cắt lịch sử của 30% khách còn m lượt đầu rồi so CBF với Hybrid: lần 09/11 Hybrid
bắt đầu không kém CBF từ lượt 2, các lần 25–28/11 từ lượt 1, lần 29/11 từ lượt 12 (0,1625 so với 0,1349) vì ở m = 5 và 8 Hybrid kém CBF một chút. Mỗi mốc chỉ ~90 khách,
chênh lệch nhỏ hơn nhiễu, nên **quy tắc này kém ổn định** (ra 2, 1, 12 tuỳ dữ liệu) và chưa đổi cấu hình. Trên kiểm thử cả CBF và Hybrid đều hơn danh sách phổ biến
khoảng 5 lần ngay từ lượt đầu, đó mới là kết luận chắc.

**Q12. Vì sao ALS 16 chiều λ = 0,1 trong validation mà đang chạy 16 chiều λ = 1?**
Cấu hình đang chạy là lần 09/11. Trên dữ liệu hiện tại hai bộ gần như bằng nhau (validation: 0,0734 so với 0,0728); 32 chiều chỉ 0,0720 và 64 chiều thấp hơn nữa, nên **không có lợi khi tăng số chiều**.
Các lần 25–28/11 (ít LIKE) lại chọn 32 chiều, một lần nữa cho thấy các lựa chọn gần nhau thì kết quả đổi theo dữ liệu. Có thể đổi bằng biến môi trường.

**Q13. Có nên đổi sang bộ tham số mới ngay không? Nếu bạn là hội đồng thì bạn thấy sao?**
Không cần vội: lần 29/11 trên kiểm thử bộ validation chọn (α = 0,3 + MMR 0,9: NDCG 0,0617) **không tốt hơn** cấu hình đang chạy (0,0623) và thấp hơn Hybrid α = 0,6 không MMR (0,0668);
các bộ nằm trong khoảng tin cậy của nhau. Đổi tham số lúc này không có lợi chắc chắn mà làm lệch toàn bộ số liệu báo cáo. Hợp lý hơn: giữ cấu hình, nêu rõ validation không phân biệt được vùng α 0,3–0,6,
và chọn lại khi có hành vi thật của khách.

**Q14. Làm sao biết tham số không bị "đẹp nhờ chọn trên chính tập kiểm thử"?**
Chia theo thời gian từng khách: **70% huấn luyện, 10% validation, 20% kiểm thử**. Tham số chọn trên validation (học trên 70%). Báo cáo: học lại trên 70 + 10%
rồi chấm trên 20% cuối, không tham gia chọn tham số nào.

**Q15. Vì sao chia theo thời gian mà không chia ngẫu nhiên?**
Chia ngẫu nhiên làm mô hình "nhìn thấy tương lai" (học hành vi sau để đoán hành vi trước), số đẹp giả. Chia theo thời gian đúng với cách dùng thật: dự đoán điều khách làm **tiếp theo**.

**Q16. Chọn tham số mà dùng ma trận 18 bộ ALS, có sợ overfit validation không?**
Có rủi ro (343 khách) và **tham số không hoàn toàn ổn định**: các lần 25–28/11 ra α 0,4 / MMR 0,8 / k 1 / nửa đời 90, lần 29/11 ra α 0,3 / MMR 0,9 / k 12 / nửa đời 30 (đổi vì thêm LIKE). Giảm rủi ro
bằng cách: chọn tuần tự từng nhóm (không dò lưới toàn bộ), báo cáo trên tập test độc lập, KTC bootstrap, và giữ cấu hình khi các lựa chọn không khác nhau có ý nghĩa (Q5, Q13).

**Q17. Vì sao upsell chọn δ = 30%?**
Là ngưỡng thiết kế: khách thường chấp nhận trả thêm tới khoảng 30% cho bản tốt hơn; trên 30% là sang phân khúc khác. **Không tuning**; có thể trả lời
"là tham số cấu hình `UPSELL_DELTA`, đổi được". Đo thực tế (29/11): gợi ý đầu đắt hơn trung bình 16%.

**Q18. Vì sao K = 50 ứng viên mỗi mô hình?**
Đủ lớn để MMR và Hybrid có chỗ chọn, đủ nhỏ để tính nhanh. Là hằng số thiết kế (`CANDIDATES_K`), không tuning.

**Q19. Confidence a = 5 nghĩa là gì?**
`c_ui = 1 + a·r`: hành vi càng mạnh thì mô hình càng "tin" khách thích sản phẩm đó. a lớn thì tương tác thật nặng hơn rất nhiều so với ô trống.
a = 5 chọn trên validation (thử 5, 10, 20).

**Q20. Hệ số điều chuẩn λ trong ALS để làm gì?**
Chống overfit: phạt độ lớn vector ẩn. λ nhỏ (0,1) hợp khi dữ liệu đủ; λ lớn kéo vector về 0.

### C2. Về chỉ số, cách đánh giá

**Q21. Vì sao NDCG@10 chỉ có 0,08? Có thấp quá không?**
Chọn 10 trong 4.302 sản phẩm, đoán ngẫu nhiên có Precision ~0,001. Phải đọc **tương đối**: Hybrid hơn danh sách phổ biến khoảng 2,5 lần (0,0627–0,0668 so với 0,0256) và hơn
ALS, kNN, phổ biến có ý nghĩa. HitRate 0,19–0,21 = khoảng 1/5 số khách có ít nhất 1 món trúng trong 10 gợi ý. Bài toán top-N trên catalogue lớn cho số thấp là bình thường (Amazon: 0,028).

**Q22. NDCG khác Recall ở điểm nào? Vì sao chọn NDCG là chỉ số chính?**
Recall chỉ đếm trúng; NDCG còn thưởng trúng ở **vị trí đầu** (vị trí 1 được 1 điểm, vị trí 10 được 0,29). Khách thường chỉ nhìn vài sản phẩm đầu nên NDCG phản ánh trải nghiệm thật hơn.

**Q23. Ví dụ tính tay NDCG?**
Khách quan tâm 5 sản phẩm, gợi ý 10, trúng ở vị trí 1 và 6: DCG = 1/log2(2) + 1/log2(7) = 1 + 0,356 = 1,356; IDCG (5 món đúng xếp đầu) = 1 + 0,631 + 0,5 + 0,431 + 0,387 = 2,949;
NDCG = 1,356 / 2,949 = **0,46**. Nếu hai món trúng ở vị trí 9 và 10 thì chỉ còn 0,20.

**Q24. "Đúng" được định nghĩa là gì?**
Hai cách: mọi tương tác trong phần chấm mà chưa gặp khi học, hoặc chỉ tính thêm giỏ / mua (tín hiệu mạnh). Cách sau (385 khách): Hybrid α = 0,3 NDCG 0,0399, hơn ALS có ý nghĩa (+0,0099) nhưng hơn CBF (+0,0001) **chưa đủ chắc chắn**; Hybrid α = 0,6 0,0451.

**Q25. Khoảng tin cậy 95% là gì, so sánh hai mô hình thế nào?**
Bootstrap 1.000 lần theo người dùng, dùng cùng một mẫu cho mọi mô hình. Khi so hai mô hình tính KTC của **hiệu số trên cùng khách**; KTC không chứa 0 thì chênh lệch là thật, chứa 0 thì chưa đủ chắc chắn.

**Q26. Vì sao KTC của các mô hình chồng lên nhau mà bạn vẫn nói Hybrid hơn?**
Vì KTC từng mô hình rộng do khách khác nhau nhiều, nhưng hiệu số trên **cùng khách** hẹp hơn nhiều (ví dụ hơn ALS: +0,0070 đến +0,0206, không chứa 0). So hiệu số mới là phép so sánh đúng.

**Q27. Coverage thấp (16–19%) có vấn đề không?**
Coverage = tỉ lệ sản phẩm từng được gợi ý cho ai đó. Danh sách phổ biến chỉ 0,4%, Hybrid 12–21% (α = 0,3: 12,0%; α = 0,6: 21,3%; cấu hình đang chạy 17,0%). Thấp hơn 100% vì khách mô phỏng chỉ tập trung vào một số danh mục / hãng. Lưu ý: α nhỏ nghiêng về ALS nên Coverage thấp hơn (ALS riêng 9,5%), α lớn nghiêng về CBF nên Coverage cao hơn (CBF riêng 24,5%). Không đặt mục tiêu 100%.

**Q28. Dữ liệu mô phỏng thì kết quả có giá trị gì?**
Chỉ có giá trị **so sánh tương đối** giữa các mô hình trên cùng dữ liệu. Rủi ro lớn nhất là dữ liệu thiên vị CBF (sinh theo danh mục / hãng / tầm giá). Để giảm rủi ro đã chạy **nguyên vẹn quy trình** trên Amazon Reviews 2023 (20.000 khách thật), kết quả Hybrid vẫn cao nhất.

**Q29. Trên Amazon Hybrid chỉ ngang ALS, vậy Hybrid có thật sự cần thiết?**
Hybrid +0,0006 so với ALS (KTC −0,0000 đến +0,0012, chạm 0) nên **ngang ALS**, nhưng Coverage cao hơn (44% so với 36%) và Hybrid xử lý được **sản phẩm mới** (cold-start item) nhờ CBF mà ALS không làm được. Lý do khác: giải thích được lý do gợi ý.

**Q30. Vì sao item-kNN làm đối chứng?**
Là baseline cộng tác kinh điển, đơn giản, không cần huấn luyện. Nếu mô hình phức tạp không hơn kNN thì không đáng dùng. Hybrid hơn kNN +0,0287 (có ý nghĩa).

**Q31. LIKE có thật sự giúp không?**
Cơ chế chạy đúng (trọng số 3, có test). Ngày 29/11 đã nạp lại dữ liệu mô phỏng có **724 lượt LIKE** trong phần học (trước đó chỉ 2) và đo lại: có LIKE 0,0617, bỏ LIKE 0,0633, chênh **−0,0015** (−0,0045 đến +0,0014), **chưa đủ chắc chắn**; chỉ tính thêm giỏ / mua: −0,0025 (−0,0059 đến +0,0001). Lần 09/11 (709 LIKE) ra +0,0027, cũng chưa đủ chắc chắn. Kết luận trung thực: **LIKE không cải thiện kết quả có ý nghĩa** trên dữ liệu mô phỏng dù đã có đủ số lượt (phần lớn LIKE đã trùng với CBF / hành vi khác); tác dụng thật chỉ đo được khi có khách thật dùng trái tim.

**Q32. Vì sao khách chỉ có 1 lượt mà CBF không hơn danh sách phổ biến?**
171 khách đó là khách mẫu chỉ có đúng 1 đơn hàng sinh ngẫu nhiên, không theo sở thích khách, nên CBF không có thông tin để học (0,0175 so với 0,0153, ngang nhau). Đây là giới hạn của dữ liệu giả; cần đo lại khi có hành vi thật. Với khách như vậy đã có bảng hỏi sở thích.

**Q33. Mua kèm HitRate 1,51% thấp hơn bán chạy nhất 6,03%, vậy cross-sell vô dụng?**
Không kết luận như vậy: (1) chênh lệch tuy có ý nghĩa thống kê trên dữ liệu mô phỏng (KTC −8,54 đến −1,01 điểm %) nhưng chỉ 199 cặp, và dò tham số 29/11 cũng không tìm được cách nào hơn; (2) đơn hàng mẫu **sinh ngẫu nhiên**, không có cặp mua cùng thật nên không thể thắng bán chạy; (3) HitRate không đo việc gợi ý **đúng đời máy, đúng cổng sạc** (do luật `compat` đảm bảo, có test riêng); (4) trên Amazon (đơn thật) cách đang dùng **hơn bán chạy có ý nghĩa** (2,16% so với 1,55%).

**Q34. Bộ lọc ốp lưng theo đời máy không có trong đánh giá offline, vậy số liệu có đúng với hệ thống chạy thật không?**
Số liệu offline là của mô hình **chưa có bộ lọc này**. Chạy thử ngày 09/11 với bộ lọc bật thì chỉ λ của MMR đổi (0,7 → 0,8). Đã ghi rõ trong README mục 11.

**Q35. Phép đo có lặp lại được không?**
Có: hạt giống ngẫu nhiên cố định, lần 25, 26, 27/11 ra y hệt; 28/11 lệch nhẹ vì database thêm đúng 1 hành vi huấn luyện lúc 18:51; 29/11 khác hẳn vì **chủ động nạp lại dữ liệu mô phỏng** (seed 42, 300 khách, mốc thời gian tính từ lúc chạy nên lịch sử dịch theo ngày). Nghĩa là số liệu chỉ lặp lại khi dữ liệu không đổi. Mỗi lần chạy ghi vào `evals/results/` và bảng `recommendation_evaluations`.

**Q36. Có đo hiệu quả trên web (CTR) chưa?**
Đã có cơ chế: mỗi sản phẩm hiển thị được lưu, bấm trong 1 ngày tính là click, thêm giỏ / mua trong 7 ngày là chuyển đổi; xem ở trang admin. **Chưa có số** vì chưa có khách thật.

### C3. Về thuật toán và thiết kế khuyến nghị

**Q37. Vì sao dùng ALS tự cài bằng NumPy mà không dùng thư viện `implicit`?**
Để hiểu và kiểm soát: có **fold-in** theo nghiệm đóng, test được bằng công thức (test so với nghiệm đóng), không phụ thuộc thư viện biên dịch. Quy mô nhỏ (2.491 × 4.491) nên NumPy huấn luyện chỉ ~7 giây.

**Q38. ALS khác SVD ở điểm nào?**
SVD coi ô trống là 0 hoặc cần điền; ALS phản hồi ngầm định coi mọi ô là quan sát nhưng với **độ tin cậy khác nhau**: ô có tương tác tin cậy cao, ô trống tin cậy 1 (chỉ là "chưa biết"). Phù hợp dữ liệu không có điểm đánh giá.

**Q39. Vì sao dùng phản hồi ngầm định mà không dùng rating sao?**
Khách hiếm khi chấm sao; hành vi (xem, bấm, thêm giỏ, mua) có nhiều và tự nhiên. Đổi lại phải xử lý "không tương tác ≠ không thích", việc ALS ngầm định làm.

**Q40. Cold-start xử lý thế nào ở ba tình huống (khách mới, sản phẩm mới, hệ thống mới)?**
- Khách mới chưa có hành vi: **bảng hỏi sở thích** (danh mục, hãng, tầm giá, nhu cầu và mô tả tự do; mục tiêu nhận diện được là bộ lọc bắt buộc).
- Khách có 1 lượt: chỉ CBF (hoặc Hybrid nếu k nhỏ; cấu hình đang chạy k = 2).
- Sản phẩm mới: chỉ có điểm CBF (chưa có vector ALS).
- Hệ thống mới chưa có hành vi nào: danh sách phổ biến / theo đánh giá, quan hệ phụ kiện theo quy tắc cho mua kèm.

**Q41. Bảng hỏi sở thích xếp hạng thế nào, vì sao?**
Phần mô tả tự do (tối đa 500 ký tự) được phân tích cục bộ, không gọi LLM; hãng, danh mục, nhu cầu, ngân sách, RAM, bộ nhớ, màn hình, camera, hệ điều hành, CPU, GPU nhận diện được là **bộ lọc bắt buộc**, phần chưa hiểu thì chặn lưu để khách sửa (không tự bỏ điều kiện). Các ô chọn (hãng, tầm giá, nhu cầu) là sở thích để xếp hạng: sản phẩm khớp **nhiều tiêu chí hơn** xếp trước; bằng số tiêu chí thì theo `Score_Q = (1 + số tiêu chí khớp) / (1 + |Q_i|)`. Nếu khách chỉ chọn Cao cấp thì giá cao xếp trước, chỉ chọn Phổ thông thì giá thấp xếp trước. MMR (λ = 0,7) chỉ phân xử khi mọi thứ bằng nhau. Lý do hiển thị nêu rõ tiêu chí khớp, ví dụ "Khớp 4/4 tiêu chí".

**Q42. Các trọng số trong bảng hỏi có tuning không?**
Không có trọng số nào được tuning: mọi tiêu chí được tính ngang nhau trong `Score_Q`, việc xếp theo số tiêu chí và hướng giá là quy tắc thiết kế. Công thức hiện tại chưa đo bằng số liệu, chỉ có unit test; đây là hạn chế cần nói thẳng nếu hội đồng hỏi.

**Q43. Vì sao không dùng danh sách "phổ biến" cho khách mới?**
Phổ biến = hành vi của toàn bộ khách, ai cũng như ai. GVHD góp ý hỏi khách trực tiếp (preference elicitation). Danh sách phổ biến chỉ còn là dự phòng ở API (`basis = POPULAR`).

**Q44. Fold-in là gì, vì sao cần?**
Tính lại vector khách từ hành vi **hiện tại** bằng nghiệm đóng với Y đã học. Nhờ vậy hành vi phát sinh sau lần huấn luyện gần nhất vẫn được tính ngay, không cần chờ train lại mỗi 24 giờ.

**Q45. Mô hình tự cập nhật thế nào?**
Tự huấn luyện lại khi mô hình đủ 24 giờ tuổi (tính từ lúc huấn luyện, khởi động lại dịch vụ mà mô hình cũ hơn 24 giờ thì train ngay). Admin có API huấn luyện lại tức thì. Sản phẩm mới chỉ được gợi ý sau lần train kế tiếp (tối đa 24 giờ) – giới hạn đã nêu ở README mục 11.

**Q46. Các lý do đề xuất ("Tương tự X bạn đã xem") được tính thế nào?**
Nếu `(1−α)·S_cf > α·S_cbf` thì lý do theo CF: nêu sản phẩm khách đã tương tác có vector ALS gần nhất với sản phẩm gợi ý; ngược lại theo CBF: sản phẩm đã tương tác giống nhất theo cosine. Tăng tính minh bạch (explainability).

**Q47. Thông số kỹ thuật bị thiếu xử lý thế nào?**
Đọc theo thứ tự tin cậy: tên sản phẩm → bảng `product_specifications` → `product_variants`. "Hãng không công bố" xem là thiếu và thay bằng **trung vị danh mục**. Với laptop, giá trị < 64 GB ở cột bộ nhớ bị bỏ vì dữ liệu import ghi nhầm RAM.

**Q48. Giá và phân khúc giá sao lại tính trong từng danh mục?**
Điện thoại 5 triệu là "thấp" nhưng đồng hồ 5 triệu là "cao". Min-Max toàn cục sẽ sai nghĩa.

**Q49. Item-based hay user-based, vì sao ALS mà không phải kNN?**
ALS nén thông tin vào vector ẩn nên xử lý được dữ liệu thưa và chạy nhanh. kNN item–item chỉ làm đối chứng và thua Hybrid có ý nghĩa.

**Q50. Hệ thống xử lý "bias phổ biến" (popularity bias) thế nào?**
Hybrid có CBF kéo về sản phẩm theo thuộc tính, MMR giảm lặp; bằng điểm thì ưu tiên theo phổ biến chỉ để **phá hoà**. Coverage 12–21% so với 0,4% của danh sách phổ biến. Thừa nhận: ALS vẫn nghiêng về sản phẩm có nhiều tương tác.

**Q51. Upsell: vì sao "không kém ở thông số nào"?**
Trước 11/11, 16–21% gợi ý nâng cấp lại kém hơn ở một thông số. "Nâng cấp" mà giảm RAM hay camera là sai nghĩa. Nay thông số cả hai cùng ghi không được kém, và phải tốt hơn ít nhất một thông số; từ 29/11 hãng không còn là căn cứ, nên độ phủ giảm xuống 7%.

**Q52. Cross-sell tránh gợi ý phi lý (camera IP mua kèm iPhone) thế nào?**
Qua `compat.compatible`: phụ kiện đúng nhóm theo loại máy, ốp / kính đúng đời, cáp đúng cổng (Lightning chỉ iPhone ≤ 14), phụ kiện Apple chỉ với Apple, thiết bị gợi ý thiết bị khác chỉ **cùng hãng**. Khi đang xem phụ kiện chỉ gợi ý **máy** dùng được phụ kiện đó. Quét 868 thiết bị sau sửa: không còn cặp sai.

**Q53. Lift > 1 và "ít nhất 2 khách / đơn" để làm gì?**
Lift > 1: cặp mua cùng nhiều hơn ngẫu nhiên (loại sản phẩm phổ biến ai cũng mua). Ngưỡng ≥ 2 để loại cặp ngẫu nhiên đơn lẻ.

**Q54. Vì sao có thêm luật "khách mua A cũng mua B" ngoài luật cùng đơn?**
Đơn hàng ít món nên luật cùng đơn chỉ phủ 14% sản phẩm trên Amazon; đếm theo **khách** trên toàn lịch sử (thêm giỏ / mua) phủ 38–40%. Kết hợp cho HitRate 2,16% so với 1,04% (chỉ cùng đơn).

**Q55. Vì sao đưa cá nhân hoá (0,4·personal) vào cross-sell?**
Để cùng sản phẩm đang xem nhưng khách khác nhau thấy thứ tự khác nhau (phù hợp hãng / tầm giá của khách). Khách chưa đăng nhập thì dùng độ tương đồng CBF với sản phẩm đang xem thay thế. Giá trị 0,4 là hằng số thiết kế chưa tuning (Q1).

**Q56. Khi AI Service chết thì sao?**
Backend chờ tối đa 3 giây rồi trả `source: FALLBACK`: PERSONAL = sản phẩm nhiều đánh giá nhất, SIMILAR = cùng danh mục, UPSELL = cùng danh mục giá cao hơn, CROSS_SELL = rỗng (khu ẩn). Web vẫn chạy.

**Q57. Có xử lý đa dạng ngoài MMR không?**
Bảng hỏi sở thích lấy lần lượt từng vị trí của các danh mục đã chọn để danh mục nào cũng có mặt, cộng MMR trong từng danh mục.

**Q58. "Còn hàng" có được lọc không?**
Không, vì tồn kho tính theo chi nhánh và chỉ kiểm tra khi nhân viên xác nhận đơn. Backend chỉ kiểm tra lại sản phẩm còn bán và chưa xoá. Giới hạn đã nêu.

### C4. Về RAG

**Q59. RAG là gì, vì sao dùng thay vì cho LLM tự trả lời?**
Retrieval-Augmented Generation: tìm đoạn tri thức liên quan rồi đưa cho LLM làm căn cứ. LLM không biết chính sách / giá của cửa hàng và hay bịa; RAG giữ câu trả lời bám dữ liệu thật và cập nhật được mà không huấn luyện lại LLM.

**Q60. Vì sao dùng mô hình `multilingual-e5-small`?**
Hỗ trợ tiếng Việt, 384 chiều (nhỏ, nhanh), chạy trong container không gọi dịch vụ ngoài (miễn phí, không gửi dữ liệu ra ngoài). Đã thử đo: tìm đúng 100% câu gõ tên / mã máy.

**Q61. Vì sao chunk chính sách theo mục `##`, sản phẩm mỗi cái một chunk?**
Mỗi mục chính sách là một ý hoàn chỉnh, ngắn (nên tăng K lên 5 gần như không tốn thêm). Mỗi sản phẩm là một thực thể độc lập kèm metadata để lọc.

**Q62. Vì sao không đưa mô tả sản phẩm crawl vào chunk?**
Mô tả toàn câu quảng cáo ("thu cũ đổi mới, trả góp 0%…"). Khi còn mô tả, câu hỏi "đổi trả trong bao nhiêu ngày" trả về đồng hồ Casio. Bỏ ra thì tìm chính xác hơn.

**Q63. Vector hay keyword hay hybrid, vì sao chọn vector?**
Đo trên 40 câu: vector MRR 0,899, hybrid 0,845–0,859, keyword 0,765. Hybrid **kém hơn** vector ở mọi trọng số vì e5 đã tìm đúng 100% câu gõ tên / mã, phần từ khoá chỉ thêm nhiễu (ví dụ "Galaxy S26+" xếp bản Ultra lên đầu). Hybrid vẫn giữ làm tuỳ chọn.

**Q64. Vì sao hybrid thường được coi là tốt hơn mà ở đây lại kém?**
Hybrid có lợi khi vector yếu với từ khoá chính xác (mã lỗi, tên riêng hiếm). Ở đây embedding đã mạnh với tên / mã và tập nhỏ (4.317 chunk), nên không có phần lợi mà vẫn mang nhiễu của keyword. Không phải mọi kỹ thuật "chuẩn" đều hợp mọi dữ liệu, nên mới có bước đo.

**Q65. RRF với hằng số 60 là gì?**
`1/(60 + hạng)`: điểm giảm dần theo hạng, 60 làm phẳng để một danh sách không lấn át hẳn khi hạng cao; 60 là giá trị mặc định của bài gốc Cormack et al. (2009). Chưa tuning hằng số này (chỉ tuning trọng số w của từ khoá: 1; 0,5; 0,25).

**Q66. HNSW là gì? Có chính xác không?**
Đồ thị phân tầng các láng giềng gần: tìm từ tầng thưa xuống tầng dày, tìm **gần đúng**, không so với cả 4.317 vector. Đổi chút độ chính xác lấy tốc độ (35 ms/câu cả embedding câu hỏi). Với 4.317 chunk, tìm chính xác cũng nhanh nhưng HNSW giữ khả năng mở rộng.

**Q67. Vì sao có ngưỡng cosine 0,8 và 0,78?**
Để LLM không trả lời dựa trên chunk không liên quan (câu hỏi ngoài phạm vi). Hai ngưỡng khác nhau vì phân bố cosine của chính sách và sản phẩm khác nhau. Là ngưỡng chọn tay qua thử nghiệm, chưa vẽ đường ROC.

**Q68. Vì sao K = 5 cho chính sách?**
Hit@3 = 0,867, Hit@5 = 0,933, Hit@8 = 1,0 (ở lần đo tập chính sách). Chunk chính sách ngắn nên 5 gần như không tốn thêm token.

**Q69. Vì sao lọc metadata trước khi xếp hạng?**
"Điện thoại chụp ảnh đẹp dưới 10 triệu" vừa cần hiểu nghĩa vừa cần đúng điều kiện giá. Lọc trước đảm bảo mọi kết quả thoả điều kiện, còn xếp hạng sau thì có thể bị đẩy ra ngoài top-K.

**Q70. Điểm yếu của RAG hiện tại?**
Câu mô tả theo nhu cầu (Hit@1 = 0,62): "chuột không dây chơi game" ra chuột có dây; "đồng hồ Apple thể thao mạo hiểm" ra Series 11 thay vì Ultra. Hướng sửa: xếp hạng lại bằng cross-encoder (chưa làm). Kho cũng không tự cập nhật khi đổi giá, cần `build_index` (riêng giá hiện tại lấy từ Backend bằng `get_product_details`).

**Q71. Bộ 40 câu có đủ lớn không, có thiên vị không?**
Chỉ 40 câu nên không đủ chắc chắn cho chênh lệch nhỏ (ví dụ giữa hybrid 0,845 và 0,859). Đã tự phát hiện **đáp án thiếu** ở câu "sạc dự phòng 20000mAh" (3 thay vì 6 sản phẩm) và sửa. Đây là giới hạn cần nêu.

**Q72. Vì sao thử đưa thông số chính vào embedding rồi lại bỏ?**
Đo thấy chunk cùng loại giống nhau hơn, vector Hit@1 giảm 0,850 → 0,775 (nhầm Redmi Note 14 Pro+ với 15 Pro+). Nên embedding vẫn tính trên văn bản cũ, còn nội dung LLM đọc là bản có thông số chính. Ví dụ cho thấy "thử → đo → giữ cái tốt hơn".

**Q73. Kho tri thức bị sai thì sao, có xảy ra không?**
Đã xảy ra: chunk "Phí giao hàng" vẫn ghi chính sách cũ (miễn phí từ 10 triệu) dù `knowledge/giao-hang.md` đã đổi, làm câu `pol-shipping-fee` trượt ở các lần 25/11 và 27/11 (trước dựng lại). Sau khi dựng lại kho đạt. Bài học: đổi chính sách / catalogue thì phải chạy lại `build_index`; bộ kiểm cụm từ đã bắt được lỗi mà giám khảo LLM bỏ sót.

### C5. Về Chatbot, LLM

**Q74. Vì sao chọn Qwen3 8B chạy cục bộ thay vì GPT / Claude?**
Miễn phí (0đ), dữ liệu khách không gửi ra ngoài, hỗ trợ tiếng Việt và gọi tool, chạy được trên máy sinh viên (16 GB RAM). Kiến trúc hai nhà cung cấp (OpenAI-compatible / Anthropic) nên đổi sang Claude chỉ bằng `.env`. Hội thoại với Claude **chưa chạy thử** (không có khoá API).

**Q75. Vì sao chậm (27 giây / câu)?**
Mô hình 8 tỷ tham số không vừa hết GPU 4 GB nên một phần chạy CPU; trên M1 Pro 16 GB là khoảng 12 giây. Mỗi câu 2 lần gọi LLM (gọi tool rồi trả lời). Đã giảm từ ~40 giây xuống ~2 giây mỗi lượt bằng `reasoning_effort = none`. Có streaming nên chữ hiện dần.

**Q76. Function Calling hoạt động thế nào, chatbot có thể đọc dữ liệu của người khác không?**
LLM chỉ yêu cầu gọi tool; tool gọi API Backend **bằng chính token của khách** nên Backend vẫn kiểm tra quyền. Hỏi đơn của người khác thì Backend trả 404, tool trả `NOT_FOUND` (đã kiểm thử thật). LLM không truyền `user_id`.

**Q77. Nếu LLM bị prompt injection thì có bị huỷ đơn / thêm giỏ không?**
Không: chatbot **không tự thực hiện** thao tác ghi. Tool chỉ tạo action đề xuất, khách bấm nút Xác nhận thì **trình duyệt** gọi API thường. LLM không nằm trên đường thực thi. Ngoài ra câu trả lời chứa nguyên văn hướng dẫn nội bộ sẽ bị thay bằng câu từ chối; bộ 30 câu có 1 câu prompt injection (đạt).

**Q78. Làm sao chatbot không bịa giá, chính sách?**
Lời nhắc hệ thống yêu cầu chỉ dùng dữ liệu từ tool; giá luôn lấy **hiện tại** từ Backend; bộ đánh giá kiểm cụm từ bắt buộc / cấm và có giám khảo LLM kiểm "mọi con số đều có trong kết quả tool". Giám khảo từng bắt được lỗi bịa màu iPhone 17e. Thừa nhận: mô hình 8B vẫn có thể sai; không có đảm bảo tuyệt đối.

**Q79. Đánh giá chatbot bằng giám khảo LLM có đáng tin không?**
Có hạn chế: chính giám khảo là LLM nên có thể bỏ sót (ví dụ cho đạt `pol-shipping-fee` dù chunk sai chính sách), nên **kết hợp bốn tiêu chí**: tool, nội dung cụm từ, thao tác, giám khảo. Cụm từ bắt buộc / cấm là kiểm tra xác định, không phụ thuộc LLM.

**Q80. 28/30 có bị "chỉnh đề cho khớp" không?**
Có chính xác ở một thời điểm: ngày 08–09/11 đã sửa 4 câu của bộ câu hỏi (chính sách phí giao hàng đổi, mã đơn, màu sản phẩm) và sửa code 2 câu; README ghi rõ. Lần 25–27/11 **không sửa đề** cho hai câu trượt (`acc-order-code`, `act-cancel`) để tránh chỉnh đề theo kết quả, chấp nhận 28/30. Khi chạy có thể dao động: 8B trả lời khác nhau giữa các lần (23–24/30 ở bộ cũ).

**Q81. Chạy một lần thì 28/30 có ý nghĩa thống kê không?**
Chỉ là một lần chạy trên 30 câu, dao động giữa các lần. Dùng để so sánh **tương đối giữa các cấu hình trên cùng máy / cùng database** (50% → 63% → 70% → 93% khi thêm từng chốt chặn), không phải khẳng định chính xác tuyệt đối.

**Q82. Những chốt chặn nào giúp mô hình nhỏ chạy ổn?**
(1) trạng thái đăng nhập nằm trong lời nhắc hệ thống, không chèn vào tin nhắn; (2) lượt đầu không gọi tool thì nhắc lại một lần và gửi `reset`; (3) thao tác chờ xác nhận mà trả lời "Đã thêm" thì đổi thành "Chuẩn bị thêm"; (4) khách chưa đăng nhập được hướng dẫn mời đăng nhập; (5) chặn rò rỉ lời nhắc; (6) tham số tool không hợp lệ trả `INVALID_ARGUMENTS`. Mỗi chốt chặn đo bằng bộ 30 câu.

**Q83. Vì sao tắt bước "suy nghĩ" của Qwen3?**
`reasoning_effort = none` giảm từ ~40 giây xuống ~2 giây mỗi lượt mà vẫn chọn đúng tool (đã đo).

**Q84. Giới hạn ngữ cảnh 8.192 token xử lý thế nào?**
Ollama mặc định 4.096 sẽ cắt phần đầu prompt (lời nhắc hệ thống) và mô hình bỏ quy tắc. Đặt `OLLAMA_CONTEXT_LENGTH = 8192`; Backend chỉ gửi 12 tin gần nhất, mỗi tin cắt 4.000 ký tự; kết quả tool rút gọn (chunk cắt 500 ký tự). Câu hỏi đơn hàng sau 6 lượt cần 5.023 token vẫn đủ.

**Q85. Giới hạn tốc độ gọi chatbot?**
60 tin/giờ/tài khoản, 20 tin/giờ/IP chưa đăng nhập (Redis), để chống lạm dụng và kiểm soát chi phí nếu đổi sang LLM trả phí.

**Q86. AI hỏng thì chatbot làm gì?**
Luồng SSE kết thúc bằng sự kiện `error`, widget tự trả lời theo từ khoá (chính sách cố định + tìm sản phẩm theo tên). API thường trả 503.

### C6. Về kiến trúc, bảo mật, vận hành

**Q87. Vì sao tách AI Service thành dịch vụ Python riêng, trình duyệt không gọi thẳng?**
Python có hệ sinh thái ML; tách giúp scale và thay thế độc lập. Mọi request đi qua Backend (JWT, phân quyền, giới hạn tốc độ, kiểm tra lại sản phẩm); AI Service chỉ nhận request có `X-Internal-Key` (không có thì 401).

**Q88. Dữ liệu khách có gửi ra ngoài không?**
Mặc định **không**: khuyến nghị, embedding và LLM (Ollama) đều chạy cục bộ. Chỉ khi chọn Claude thì nội dung hội thoại mới gửi đến Anthropic.

**Q89. Vì sao AI Service kết nối database ở chế độ chỉ đọc?**
`default_transaction_read_only=on` để lỗi / bị tấn công không thể sửa dữ liệu nghiệp vụ. Ngoại lệ duy nhất: bảng lịch sử đánh giá `recommendation_evaluations`.

**Q90. Vì sao dùng pgvector thay cho vector database riêng (Pinecone, Milvus)?**
Đã có PostgreSQL; pgvector cho vector + SQL + lọc metadata JSONB trong **một** hệ thống, 4.317 vector không cần dịch vụ riêng, giảm chi phí vận hành. Khi lên hàng triệu vector mới cần cân nhắc lại.

**Q91. Có test không, bao nhiêu?**
AI Service: 113 test pytest (không cần database, dữ liệu dựng tay), kiểm công thức bằng **ví dụ tính tay** (cosine, Hybrid, MMR, NDCG, nghiệm đóng ALS...). Backend: 922 test JUnit đạt. Hai lần đầu ra lỗi do database kiểm thử thiếu bảng `user_preferences` (27/11) và cột `custom_requirements` (29/11): lỗi môi trường, chạy migration thì đạt hết.

**Q92. Test đã bắt được lỗi thật nào chưa?**
Có: khách có 1–4 lượt tương tác (chỉ dùng CBF) làm `/recommend` lỗi 500, nên khách mới luôn nhận danh sách dự phòng. Test phát hiện và sửa trong `engine.py`.

**Q93. Hệ thống ghi hành vi thế nào, có thể giả mạo không?**
Trình duyệt chỉ được gửi VIEW và CLICK; PURCHASE gửi từ trình duyệt bị 400, LIKE / ADD_TO_CART / PURCHASE do Backend tự ghi. Cùng hành vi cùng sản phẩm trong 30 phút chỉ ghi một lần (chặn tăng điểm giả bằng tải lại trang).

**Q94. Khi triển khai thật cần làm gì?**
Xoá dữ liệu mô phỏng (`seed_interactions --reset`) rồi train lại; đổi `AI_INTERNAL_KEY`; chạy lại đánh giá để **chọn lại α** và các tham số trên hành vi thật; chạy `build_index` khi đổi catalogue / chính sách.

### C7. Câu hỏi "khó chịu" và cách trả lời trung thực

**Q95. Hệ thống có thật sự "thông minh" hơn đơn giản sắp theo bán chạy không?**
Với khuyến nghị cá nhân: có, Hybrid hơn danh sách phổ biến +0,0371 NDCG (có ý nghĩa; 0,0627 so với 0,0256), cả trên dữ liệu mô phỏng lẫn Amazon (0,0280 so với 0,0118). Với mua kèm trên dữ liệu mô phỏng: **chưa chứng minh** (đơn sinh ngẫu nhiên), trên Amazon thì có.

**Q96. Đóng góp của em so với dùng thư viện có sẵn là gì?**
Tự cài ALS phản hồi ngầm định + fold-in; thiết kế điểm tương tác; Hybrid + MMR; bảng hỏi sở thích cho cold-start; luật tương thích phụ kiện (compat); quy trình đánh giá offline có validation, bootstrap, chạy lại trên dữ liệu thật; RAG đo được 3 cách tìm; chatbot có chốt chặn an toàn và bộ đánh giá tự động.

**Q97. Điểm yếu lớn nhất của đề tài là gì?**
Dữ liệu hành vi **mô phỏng** nên kết luận tuyệt đối chưa chắc đúng với khách thật; đã giảm rủi ro bằng cách kiểm chứng trên Amazon, nhưng chưa có khách thật của chính cửa hàng. Thứ hai: chatbot dùng mô hình 8B nên đôi khi sai và chậm.

**Q98. Nếu có thêm thời gian thì làm gì tiếp?**
(1) tuning cross-sell bằng grid search (Q2); (2) đổi cấu hình đang chạy sang bộ tham số validation mới; (3) cross-encoder cho RAG; (4) A/B test đo CTR thật; (5) thu thập hành vi thật rồi chọn lại α; (6) mở rộng bộ câu hỏi retrieval và chatbot.

**Q99. Vì sao không dùng deep learning (Neural CF, Transformer cho khuyến nghị)?**
Dữ liệu chỉ vài nghìn khách và hàng chục nghìn hành vi; mô hình sâu dễ overfit, khó giải thích và khó đánh giá công bằng. ALS + CBF phù hợp quy mô, huấn luyện 7 giây, có lý do đề xuất. Là hướng mở rộng khi có dữ liệu lớn.

**Q100. Làm sao chứng minh khuyến nghị tốt hơn mà không chỉ nhìn số?**
Có tính **khoảng tin cậy trên hiệu số** (không chỉ so điểm trung bình), kiểm tra chéo trên hai nguồn dữ liệu (mô phỏng + Amazon), ví dụ tính tay trong unit test, và bảng hỏi sở thích có unit test cho từng tiêu chí (bản 29/11 chưa đo lại bằng số liệu).

**Q101. Vì sao Hybrid + MMR trong cấu hình đang chạy lại có NDCG thấp hơn Hybrid không MMR, vậy sao còn dùng MMR?**
Khách thật nhìn danh sách: 5 chiếc iPhone cùng dòng thì ít giá trị hơn. MMR đánh đổi: ở λ = 0,9 NDCG −0,0010 (chưa đủ chắc chắn) đổi lấy Diversity +0,048 (0,424 → 0,472); ở cấu hình đang chạy (α = 0,6, λ = 0,7) NDCG 0,0623 so với 0,0668 khi không xếp lại (−0,0045) đổi lấy Diversity 0,279 → 0,471. Quy tắc chọn λ giữ ≥ 95% NDCG nên mất mát có kiểm soát. Trên Amazon MMR λ = 0,9 làm Diversity +0,058 mà NDCG không giảm có ý nghĩa.

**Q102. Kết quả có phụ thuộc hạt giống ngẫu nhiên không?**
Hạt giống cố định cho khả năng lặp lại. Bootstrap KTC đã phản ánh độ dao động theo mẫu khách. Chưa lặp nhiều hạt giống cho khâu khởi tạo ALS; nếu cần có thể chạy nhiều seed rồi lấy trung bình.

**Q103. Một câu tóm tắt cho hội đồng?**
"Hệ thống kết hợp lọc theo nội dung và lọc cộng tác (ALS) bằng Hybrid, đa dạng hoá bằng MMR, giải quyết khách mới bằng bảng hỏi sở thích; tham số chọn trên validation, hơn mọi đối chứng có ý nghĩa; kiểm chứng trên dữ liệu thật Amazon; chatbot dùng RAG đo được (MRR 0,899) và Function Calling an toàn (thao tác ghi cần khách xác nhận), đạt 28/30 trên bộ kiểm thử tự động, chạy hoàn toàn cục bộ, chi phí 0đ."

---

## D. Bảng tra nhanh các hằng số và có tuning hay không

| Hằng số | Giá trị | Chọn thế nào |
|---|---|---|
| α (Hybrid) | 0,6 chạy / 0,4 (validation 25–28/11) / 0,3 (validation 29/11); vùng 0,3–0,6 phẳng | Validation, NDCG@10 |
| ALS factors, λ, a | 16 / 1 / 5 chạy; 16 / 0,1 / 5 validation 29/11 | Validation (18 bộ) |
| Nửa đời | 90 ngày chạy; 30 ngày validation 29/11 | Validation (không giảm / 30 / 90) |
| MMR λ | 0,7 chạy / 0,9 validation 29/11 | Validation, Diversity cao nhất trong ≥ 95% NDCG |
| Ngưỡng k | 2 chạy / 12 validation 29/11 (không ổn định: 2, 1, 12 tuỳ dữ liệu) | Validation (cắt lịch sử khách) |
| Trọng số hành vi w_t | 1, 2, 3, 4, 5 | **Thiết kế, không tuning** |
| Cross-sell: 0,5 / 0,4 / 0,6–0,4 | | **Heuristic, chưa tuning** (Q1, Q2) |
| Upsell δ | 30% | **Thiết kế, không tuning** |
| K ứng viên | 50 | Thiết kế |
| Ngưỡng cosine RAG | 0,8 / 0,78 | Chọn tay qua thử nghiệm |
| RAG_POLICY_K | 5 | Đo Hit@K |
| Hằng số RRF | 60 | Bài gốc Cormack 2009; chỉ tuning w từ khoá |
| Số tiêu chí khớp, rồi `Score_Q` (mọi tiêu chí ngang nhau) | | Thiết kế, chưa đo bằng số liệu |
| Giới hạn tốc độ chat | 60 / 20 mỗi giờ | Thiết kế |
