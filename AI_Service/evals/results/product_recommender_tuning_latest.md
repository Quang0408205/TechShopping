# Similar / Up-sell / Cross-sell parameter sweep (2026-11-29T17:02:35)

- Events train/validation/test: 16429 / 2456 / 5713.
- Orders train/validation/test: 2203 / 308 / 614.
- ALS kept at configured values: `{'factors': 16, 'regularization': 1.0, 'confidence': 5.0, 'iterations': 15, 'half_life_days': 90.0}`.
- Selection: NDCG@4 for Similar/Up-sell strong-interaction proxies; HitRate@4 for Cross-sell baskets.
- Limitation: Similar and Up-sell use future ADD_TO_CART/PURCHASE or PURCHASE events as relevance proxies, not recommendation impressions, acceptance, or causal conversion. Cross-sell uses other products in a held-out order. Cross-sell personalization blending is not tuned because this basket test does not evaluate user-specific acceptance.

## similar

| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |
|---|---:|---:|---:|---:|---:|
| `{"brand": 0.1, "price": 0.25, "specs": 0.65}` | 126 | 0.0197 | 0.0786 | 0.0480 | 0.0786 |
| `{"brand": 0.3333333333333333, "price": 0.3333333333333333, "specs": 0.3333333333333333}` | 126 | 0.0165 | 0.0658 | 0.0385 | 0.0658 |
| `{"brand": 0.1, "price": 0.5, "specs": 0.4}` | 126 | 0.0193 | 0.0774 | 0.0435 | 0.0774 |
| `{"brand": 0.1, "price": 0.15, "specs": 0.75}` | 126 | 0.0207 | 0.0826 | 0.0512 | 0.0826 |
| `{"brand": 0.2, "price": 0.2, "specs": 0.6}` | 126 | 0.0189 | 0.0757 | 0.0466 | 0.0757 |

Selected: `{'price': 0.15, 'specs': 0.75, 'brand': 0.1}`.
Untouched test selected/current: {'users': 260, 'precision': 0.0218, 'recall': 0.082, 'ndcg': 0.0592, 'hitRate': 0.0874} / {'users': 260, 'precision': 0.0227, 'recall': 0.0855, 'ndcg': 0.061, 'hitRate': 0.0909}.
Paired difference (ndcg): -0.0017, 95% CI [-0.0055, +0.0007], 260 users; supported=False.
Decision: candidate does not show a positive paired 95% CI; keep current production defaults.

## upsell

| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |
|---|---:|---:|---:|---:|---:|
| `0.1` | 10 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `0.2` | 10 | 0.0083 | 0.0333 | 0.0144 | 0.0333 |
| `0.3` | 10 | 0.0083 | 0.0333 | 0.0144 | 0.0333 |
| `0.4` | 10 | 0.0083 | 0.0333 | 0.0144 | 0.0333 |
| `0.5` | 10 | 0.0333 | 0.1333 | 0.1144 | 0.1333 |

Selected: `0.5`.
Untouched test selected/current: {'users': 33, 'precision': 0.0152, 'recall': 0.0606, 'ndcg': 0.0494, 'hitRate': 0.0606} / {'users': 33, 'precision': 0.0152, 'recall': 0.0455, 'ndcg': 0.0271, 'hitRate': 0.0606}.
Paired difference (ndcg): +0.0223, 95% CI [-0.0240, +0.0909], 33 users; supported=False.
Decision: candidate does not show a positive paired 95% CI; keep current production defaults.

## crossSell

| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |
|---|---:|---:|---:|---:|---:|
| `current` | 58 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `confidence_emphasis` | 58 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `lift_emphasis` | 58 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `stronger_support` | 58 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| `lower_confidence_floor` | 58 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

Selected: `{'name': 'current', 'scoring': {'co_purchase_base': 0.45, 'co_buyer_base': 0.25, 'confidence_weight': 0.25, 'lift_weight': 0.1, 'lift_scale': 5.0, 'declared_relation_weight': 1.0, 'personal_weight': 0.4}, 'min_pairs': 2, 'min_confidence': 0.05, 'min_buyers': 2}`.
Untouched test selected/current: {'users': 132, 'precision': 0.0057, 'recall': 0.0227, 'ndcg': 0.0156, 'hitRate': 0.0227} / {'users': 132, 'precision': 0.0057, 'recall': 0.0227, 'ndcg': 0.0156, 'hitRate': 0.0227}.
Paired difference (hitRate): +0.0000, 95% CI [+0.0000, +0.0000], 132 users; supported=False.
Decision: candidate does not show a positive paired 95% CI; keep current production defaults.
Popular baseline: {'users': 132, 'precision': 0.0047, 'recall': 0.0189, 'ndcg': 0.0116, 'hitRate': 0.0189}.
Selected − popular HitRate@4: +0.0038, 95% CI [-0.0189, +0.0303].
