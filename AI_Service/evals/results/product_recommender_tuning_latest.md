# Similar / Up-sell / Cross-sell parameter sweep (2026-11-29T18:18:58)

- Events train/validation/test: 16692 / 2523 / 5837.
- Orders train/validation/test: 2206 / 308 / 638.
- ALS kept at configured values: `{'factors': 16, 'regularization': 1.0, 'confidence': 5.0, 'iterations': 15, 'half_life_days': 90.0}`.
- Selection: NDCG@4 for Similar/Up-sell strong-interaction proxies; HitRate@4 for Cross-sell baskets.
- Limitation: Similar and Up-sell use future ADD_TO_CART/PURCHASE or PURCHASE events as relevance proxies, not recommendation impressions, acceptance, or causal conversion. Cross-sell uses other products in a held-out order. Cross-sell personalization blending is not tuned because this basket test does not evaluate user-specific acceptance.

## similar

| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |
|---|---:|---:|---:|---:|---:|
| `{"brand": 0.1, "price": 0.25, "specs": 0.65}` | 114 | 0.0291 | 0.1162 | 0.0657 | 0.1162 |
| `{"brand": 0.3333333333333333, "price": 0.3333333333333333, "specs": 0.3333333333333333}` | 114 | 0.0331 | 0.1323 | 0.0744 | 0.1323 |
| `{"brand": 0.1, "price": 0.5, "specs": 0.4}` | 114 | 0.0287 | 0.1148 | 0.0661 | 0.1148 |
| `{"brand": 0.1, "price": 0.15, "specs": 0.75}` | 114 | 0.0291 | 0.1162 | 0.0657 | 0.1162 |
| `{"brand": 0.2, "price": 0.2, "specs": 0.6}` | 114 | 0.0312 | 0.1250 | 0.0712 | 0.1250 |

Selected: `{'price': 0.3333333333333333, 'specs': 0.3333333333333333, 'brand': 0.3333333333333333}`.
Untouched test selected/current: {'users': 261, 'precision': 0.0248, 'recall': 0.0913, 'ndcg': 0.0641, 'hitRate': 0.0992} / {'users': 261, 'precision': 0.0251, 'recall': 0.0918, 'ndcg': 0.0614, 'hitRate': 0.1003}.
Paired difference (ndcg): +0.0028, 95% CI [-0.0049, +0.0103], 261 users; supported=False.
Decision: candidate does not show a positive paired 95% CI; keep current production defaults.

## upsell

| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |
|---|---:|---:|---:|---:|---:|
| `0.1` | 9 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `0.2` | 9 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `0.3` | 9 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `0.4` | 9 | 0.0417 | 0.1667 | 0.1257 | 0.1667 |
| `0.5` | 9 | 0.0417 | 0.1667 | 0.1257 | 0.1667 |

Selected: `0.4`.
Untouched test selected/current: {'users': 31, 'precision': 0.0457, 'recall': 0.1828, 'ndcg': 0.1205, 'hitRate': 0.1828} / {'users': 31, 'precision': 0.0403, 'recall': 0.1613, 'ndcg': 0.1171, 'hitRate': 0.1613}.
Paired difference (ndcg): +0.0034, 95% CI [-0.0380, +0.0504], 31 users; supported=False.
Decision: candidate does not show a positive paired 95% CI; keep current production defaults.

## crossSell

| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |
|---|---:|---:|---:|---:|---:|
| `current` | 80 | 0.0047 | 0.0187 | 0.0164 | 0.0187 |
| `confidence_emphasis` | 80 | 0.0047 | 0.0187 | 0.0164 | 0.0187 |
| `lift_emphasis` | 80 | 0.0047 | 0.0187 | 0.0164 | 0.0187 |
| `stronger_support` | 80 | 0.0047 | 0.0187 | 0.0164 | 0.0187 |
| `lower_confidence_floor` | 80 | 0.0047 | 0.0187 | 0.0164 | 0.0187 |

Selected: `{'name': 'current', 'scoring': {'co_purchase_base': 0.45, 'co_buyer_base': 0.25, 'confidence_weight': 0.25, 'lift_weight': 0.1, 'lift_scale': 5.0, 'declared_relation_weight': 1.0, 'personal_weight': 0.4}, 'min_pairs': 2, 'min_confidence': 0.05, 'min_buyers': 2}`.
Untouched test selected/current: {'users': 98, 'precision': 0.0038, 'recall': 0.0153, 'ndcg': 0.0099, 'hitRate': 0.0153} / {'users': 98, 'precision': 0.0038, 'recall': 0.0153, 'ndcg': 0.0099, 'hitRate': 0.0153}.
Paired difference (hitRate): +0.0000, 95% CI [+0.0000, +0.0000], 98 users; supported=False.
Decision: candidate does not show a positive paired 95% CI; keep current production defaults.
Popular baseline: {'users': 98, 'precision': 0.0134, 'recall': 0.0485, 'ndcg': 0.0408, 'hitRate': 0.0536}.
Selected − popular HitRate@4: -0.0383, 95% CI [-0.0765, +0.0000].
