# Đánh giá offline hệ thống khuyến nghị (2026-11-29 12:53:31)

- Chia theo thời gian từng người dùng: 70% hành vi đầu để huấn luyện, 10% tiếp theo để tinh chỉnh (validation), 20% cuối để kiểm thử (16692 / 2523 / 5837 lượt).
- Tham số chọn trên validation (343 người dùng): ALS 16 chiều, λ = 0.1, a = 5.0; α = 0.3; nửa đời giảm trọng số 30 ngày; MMR λ = 0.9; ngưỡng cold-start k = 12.
- Kiểm thử: học lại trên huấn luyện + validation, chấm 537 người dùng có ít nhất 2 lượt tương tác và có sản phẩm mới trong phần kiểm thử; 4302 sản phẩm đang bán. Khoảng tin cậy 95%: bootstrap 1000 lần theo người dùng.

## Kiểm thử (đúng = mọi tương tác)

| Mô hình | Precision@10 | Recall@10 | NDCG@10 (KTC 95%) | HitRate@10 | Coverage | Diversity |
|---|---|---|---|---|---|---|
| Phổ biến (baseline) | 0.0061 | 0.0329 | 0.0256 (0.0149–0.0371) | 0.0596 | 0.0042 | 0.7319 |
| Item-kNN (baseline) | 0.0177 | 0.0613 | 0.0425 (0.0321–0.0531) | 0.1378 | 0.2527 | 0.6355 |
| CBF (α=1) | 0.0216 | 0.0805 | 0.0553 (0.0428–0.0670) | 0.1695 | 0.2448 | 0.1659 |
| CF/ALS (α=0) | 0.0231 | 0.0826 | 0.0542 (0.0421–0.0661) | 0.1639 | 0.0953 | 0.5319 |
| Hybrid α=0.3 | 0.0266 | 0.0971 | 0.0627 (0.0496–0.0761) | 0.1899 | 0.1204 | 0.4237 |
| Hybrid α=0.6 | 0.0276 | 0.1007 | 0.0668 (0.0532–0.0806) | 0.2067 | 0.2127 | 0.2787 |
| Hybrid α=0.3 + MMR λ=0.9 | 0.0264 | 0.0947 | 0.0617 (0.0494–0.0750) | 0.1899 | 0.1162 | 0.4718 |
| Hybrid α=0.6 + MMR λ=0.7 | 0.0261 | 0.0926 | 0.0623 (0.0500–0.0757) | 0.1899 | 0.1702 | 0.4712 |

Chênh lệch trên cùng người dùng (KTC 95%; không chứa 0 = chênh lệch có ý nghĩa):

- NDCG@10: Hybrid α=0.3 − CF/ALS (α=0): +0.0086 (+0.0031 đến +0.0143), có ý nghĩa
- NDCG@10: Hybrid α=0.3 − CBF (α=1): +0.0074 (-0.0038 đến +0.0182), chưa đủ chắc chắn
- NDCG@10: Hybrid α=0.3 − Item-kNN (baseline): +0.0202 (+0.0111 đến +0.0295), có ý nghĩa
- NDCG@10: Hybrid α=0.3 − Phổ biến (baseline): +0.0371 (+0.0215 đến +0.0533), có ý nghĩa

Chênh lệch trên cùng người dùng (KTC 95%; không chứa 0 = chênh lệch có ý nghĩa):

- NDCG@10: Hybrid α=0.3 + MMR λ=0.9 − Hybrid α=0.3: -0.0010 (-0.0031 đến +0.0009), chưa đủ chắc chắn
- Diversity: Hybrid α=0.3 + MMR λ=0.9 − Hybrid α=0.3: +0.0481 (+0.0439 đến +0.0528), có ý nghĩa

## Kiểm thử (đúng = chỉ thêm giỏ / mua, 385 người dùng)

| Mô hình | Precision@10 | Recall@10 | NDCG@10 (KTC 95%) | HitRate@10 |
|---|---|---|---|---|
| Phổ biến (baseline) | 0.0039 | 0.0294 | 0.0213 (0.0104–0.0344) | 0.0390 |
| Item-kNN (baseline) | 0.0065 | 0.0524 | 0.0271 (0.0166–0.0398) | 0.0649 |
| CBF (α=1) | 0.0094 | 0.0732 | 0.0398 (0.0262–0.0561) | 0.0883 |
| CF/ALS (α=0) | 0.0073 | 0.0606 | 0.0300 (0.0189–0.0424) | 0.0727 |
| Hybrid α=0.3 | 0.0104 | 0.0835 | 0.0399 (0.0270–0.0538) | 0.0987 |
| Hybrid α=0.6 | 0.0104 | 0.0874 | 0.0451 (0.0305–0.0618) | 0.1013 |
| Hybrid α=0.3 + MMR λ=0.9 | 0.0101 | 0.0818 | 0.0392 (0.0267–0.0530) | 0.0987 |
| Hybrid α=0.6 + MMR λ=0.7 | 0.0101 | 0.0797 | 0.0405 (0.0281–0.0563) | 0.0987 |

Chênh lệch trên cùng người dùng (KTC 95%; không chứa 0 = chênh lệch có ý nghĩa):

- NDCG@10: Hybrid α=0.3 − CF/ALS (α=0): +0.0099 (+0.0007 đến +0.0189), có ý nghĩa
- NDCG@10: Hybrid α=0.3 − CBF (α=1): +0.0001 (-0.0105 đến +0.0110), chưa đủ chắc chắn
- NDCG@10: Hybrid α=0.3 − Item-kNN (baseline): +0.0128 (+0.0023 đến +0.0240), có ý nghĩa
- NDCG@10: Hybrid α=0.3 − Phổ biến (baseline): +0.0186 (+0.0004 đến +0.0356), có ý nghĩa

## Khách mới (1–1 lượt tương tác, 171 người dùng)

| Mô hình | Precision@10 | Recall@10 | NDCG@10 (KTC 95%) | HitRate@10 |
|---|---|---|---|---|
| Phổ biến (baseline) | 0.0029 | 0.0292 | 0.0153 (0.0023–0.0317) | 0.0292 |
| CBF (khách mới) | 0.0029 | 0.0292 | 0.0175 (0.0035–0.0352) | 0.0292 |

Chênh lệch trên cùng người dùng (KTC 95%; không chứa 0 = chênh lệch có ý nghĩa):

- NDCG@10: CBF (khách mới) − Phổ biến (baseline): +0.0023 (-0.0174 đến +0.0217), chưa đủ chắc chắn

## Cold-start: NDCG@10 theo số lượt của khách mới (kiểm thử)

Cắt lịch sử của 30% khách còn m lượt đầu rồi học lại; Hybrid được dùng ALS ngay từ lượt đầu để so với chỉ CBF.

| Số lượt m | Người dùng | Phổ biến | Chỉ CBF | Hybrid |
|---|---|---|---|---|
| 1 | 90 | 0.0329 | 0.1658 | 0.1602 |
| 2 | 90 | 0.0330 | 0.1694 | 0.1771 |
| 3 | 90 | 0.0336 | 0.1743 | 0.1838 |
| 5 | 90 | 0.0348 | 0.1716 | 0.1652 |
| 8 | 90 | 0.0313 | 0.1593 | 0.1618 |
| 12 | 90 | 0.0271 | 0.1710 | 0.1836 |

## Danh sách yêu thích (LIKE): có so với bỏ (724 lượt LIKE trong phần học)

| Mô hình | Precision@10 | Recall@10 | NDCG@10 (KTC 95%) | HitRate@10 |
|---|---|---|---|---|
| Có LIKE (mọi tương tác) | 0.0264 | 0.0947 | 0.0617 (0.0497–0.0756) | 0.1899 |
| Bỏ LIKE (mọi tương tác) | 0.0264 | 0.0948 | 0.0633 (0.0509–0.0773) | 0.1881 |
| Có LIKE (thêm giỏ / mua) | 0.0101 | 0.0818 | 0.0392 (0.0262–0.0532) | 0.0987 |
| Bỏ LIKE (thêm giỏ / mua) | 0.0106 | 0.0848 | 0.0418 (0.0279–0.0569) | 0.1013 |

Chênh lệch trên cùng người dùng (KTC 95%; không chứa 0 = chênh lệch có ý nghĩa):

- NDCG@10: Có LIKE (mọi tương tác) − Bỏ LIKE (mọi tương tác): -0.0015 (-0.0045 đến +0.0014), chưa đủ chắc chắn
- NDCG@10: Có LIKE (thêm giỏ / mua) − Bỏ LIKE (thêm giỏ / mua): -0.0025 (-0.0059 đến +0.0001), chưa đủ chắc chắn

## Mua kèm (638 đơn kiểm thử, 199 cặp đơn – sản phẩm)

Luật cùng đơn học trên 2514 đơn đặt trước; luật "khách mua A cũng mua B" học từ hành vi trước ngày cắt (100 sản phẩm có luật); 48% sản phẩm trong đơn kiểm thử có danh sách mua kèm.

| Cách gợi ý | HitRate@4 | Precision@4 | Có gợi ý |
|---|---|---|---|
| Mua kèm (đang dùng: cùng đơn + khách mua A cũng mua B + phụ kiện) | 0.0302 | 0.0088 | 48% |
| Chỉ luật cùng đơn (cách cũ) | 0.0251 | 0.0075 | 42% |
| Chỉ khách mua A cũng mua B | 0.0302 | 0.0088 | 47% |
| Bán chạy nhất (baseline) | 0.0603 | 0.0151 | 100% |

- HitRate@4: Mua kèm (đang dùng: cùng đơn + khách mua A cũng mua B + phụ kiện) − Bán chạy nhất (baseline): -0.0302 (KTC 95%: -0.0704 đến +0.0101), chưa đủ chắc chắn
- HitRate@4: Mua kèm (đang dùng: cùng đơn + khách mua A cũng mua B + phụ kiện) − Chỉ luật cùng đơn (cách cũ): +0.0050 (KTC 95%: +0.0000 đến +0.0201), chưa đủ chắc chắn

## Nâng cấp

98% trong 4302 sản phẩm đang bán có gợi ý nâng cấp; gợi ý đầu tiên đắt hơn trung bình 10%.

## Tinh chỉnh trên validation

Tham số ALS (chỉ ALS, NDCG@10):

| Số chiều | λ | a | NDCG |
|---|---|---|---|
| 16 | 0.1 | 5.0 | 0.0734 |
| 16 | 1.0 | 5.0 | 0.0728 |
| 32 | 0.1 | 5.0 | 0.0720 |
| 32 | 1.0 | 5.0 | 0.0699 |
| 64 | 0.1 | 5.0 | 0.0682 |
| 64 | 1.0 | 5.0 | 0.0682 |
| 32 | 1.0 | 10.0 | 0.0676 |
| 64 | 0.1 | 10.0 | 0.0663 |
| 32 | 0.1 | 10.0 | 0.0646 |
| 64 | 1.0 | 10.0 | 0.0614 |
| 64 | 0.1 | 20.0 | 0.0604 |
| 16 | 0.1 | 10.0 | 0.0592 |
| 32 | 0.1 | 20.0 | 0.0583 |
| 16 | 1.0 | 10.0 | 0.0581 |
| 32 | 1.0 | 20.0 | 0.0576 |
| 64 | 1.0 | 20.0 | 0.0546 |
| 16 | 1.0 | 20.0 | 0.0437 |
| 16 | 0.1 | 20.0 | 0.0436 |

| Mô hình | Precision@10 | Recall@10 | NDCG@10 | HitRate@10 | Coverage |
|---|---|---|---|---|---|
| Phổ biến (baseline) | 0.0052 | 0.0304 | 0.0158 | 0.0525 | 0.0037 |
| CF/ALS (α=0) | 0.0207 | 0.1206 | 0.0734 | 0.1895 | 0.0988 |
| Hybrid α=0.1 | 0.0227 | 0.1307 | 0.0798 | 0.2041 | 0.1037 |
| Hybrid α=0.2 | 0.0224 | 0.1251 | 0.0795 | 0.1983 | 0.1113 |
| Hybrid α=0.3 | 0.0254 | 0.1416 | 0.0838 | 0.2274 | 0.1204 |
| Hybrid α=0.4 | 0.0251 | 0.1433 | 0.0829 | 0.2274 | 0.1332 |
| Hybrid α=0.5 | 0.0251 | 0.1443 | 0.0833 | 0.2303 | 0.1611 |
| Hybrid α=0.6 | 0.0251 | 0.1428 | 0.0816 | 0.2274 | 0.1829 |
| Hybrid α=0.7 | 0.0236 | 0.1350 | 0.0785 | 0.2099 | 0.1994 |
| Hybrid α=0.8 | 0.0207 | 0.1201 | 0.0712 | 0.1837 | 0.2071 |
| Hybrid α=0.9 | 0.0201 | 0.1121 | 0.0678 | 0.1808 | 0.2122 |
| CBF (α=1) | 0.0187 | 0.1045 | 0.0602 | 0.1749 | 0.2129 |

Nửa đời giảm trọng số hành vi cũ (α đã chọn):

| Nửa đời | NDCG |
|---|---|
| không giảm | 0.0838 |
| 30 ngày | 0.0933 |
| 90 ngày | 0.0907 |

MMR (α và nửa đời đã chọn; chọn λ đa dạng nhất mà NDCG ≥ 95% của λ = 1):

| λ | NDCG@10 | Diversity |
|---|---|---|
| 1.0 | 0.0933 | 0.4293 |
| 0.9 | 0.0914 | 0.4798 |
| 0.8 | 0.0876 | 0.5502 |
| 0.7 | 0.0790 | 0.6370 |
| 0.6 | 0.0661 | 0.7303 |
| 0.5 | 0.0557 | 0.7902 |

Ngưỡng cold-start (chọn k = m nhỏ nhất mà từ đó Hybrid ≥ CBF; được k = 12):

| Số lượt m | Người dùng | Phổ biến | Chỉ CBF | Hybrid |
|---|---|---|---|---|
| 1 | 90 | 0.0283 | 0.1513 | 0.1384 |
| 2 | 90 | 0.0285 | 0.1412 | 0.1408 |
| 3 | 90 | 0.0288 | 0.1462 | 0.1501 |
| 5 | 90 | 0.0266 | 0.1566 | 0.1546 |
| 8 | 89 | 0.0255 | 0.1743 | 0.1709 |
| 12 | 88 | 0.0251 | 0.1349 | 0.1625 |

Hệ thống đang dùng: α = 0.6, ALS 16 chiều, λ = 1.0, a = 5.0, nửa đời 90.0, MMR λ = 0.7, k = 2.
