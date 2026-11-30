"""CBF, Hybrid, khách mới, mua kèm, nâng cấp; số liệu là ví dụ tính tay."""

import copy
import pickle
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app import config
from app.recommender import engine
from app.recommender.evaluation import intra_list_diversity
from tests.conftest import interactions_frame

# Ví dụ "khách An": vector [điện thoại, laptop, Apple, giá chuẩn hoá]
VECTORS = {
    "A": [1, 0, 1, 0.8],   # iPhone 17 (đã thêm giỏ + bấm)
    "B": [0, 1, 0, 0.6],   # laptop Lenovo (đã mua)
    "C": [1, 0, 1, 0.4],   # iPhone 16e
    "D": [1, 0, 0, 0.5],   # Samsung
    "E": [0, 1, 0, 0.7],   # Lenovo Yoga
}


def hand_model() -> engine.Model:
    names = list(VECTORS)
    created = datetime(2026, 10, 1)
    items = pd.DataFrame({"name": names, "category_id": [1, 2, 1, 1, 2], "brand": ["x"] * 5, "price": [1.0] * 5,
                          "is_active": [True] * 5, "review_count": [0] * 5, "updated_at": [created] * 5,
                          "created_at": [created] * 5}, index=pd.Index(range(1, 6), name="product_id"))
    vectors = engine._unit_rows(np.array([VECTORS[k] for k in names], dtype=float))
    return engine.Model(items=items, vectors=vectors, index={pid: row for row, pid in enumerate(items.index)},
                        item_factors=np.zeros((5, 2)), popularity=np.zeros(5), co_purchase={},
                        relations=pd.DataFrame(), trained_at=created)


def test_cbf_profile_and_cosine_match_the_worked_example(monkeypatch):
    monkeypatch.setattr(config, "COLD_START_K", 5)       # ví dụ tính tay dùng k = 5
    # An: iPhone 17 thêm giỏ + bấm (r = 4,159), laptop Lenovo mua (r = 3,466)
    events = interactions_frame([(1, 1, "ADD_TO_CART", 1), (1, 1, "CLICK", 1), (1, 2, "PURCHASE", 1)])
    rec = engine.Recommender(load_interactions=lambda user_id=None: events)
    rec._model = hand_model()

    cbf, cf = rec._cbf_cf(rec._user_state(1))

    # các vector sản phẩm được chuẩn hoá độ dài 1 trước khi lấy trung bình có trọng số thành hồ sơ khách
    assert round(cbf[2], 3) == 0.748   # iPhone 16e
    assert round(cbf[3], 3) == 0.662   # Samsung
    assert round(cbf[4], 3) == 0.765   # Lenovo Yoga
    assert cf is None                  # 3 lượt < k = 5: chưa dùng ALS


def test_hybrid_min_max_then_weighted_sum_matches_the_worked_example():
    # iPhone 16e, Samsung, Lenovo Yoga: CBF từ ví dụ trên, CF = x_An · y với x_An = [0,9; 0,3]
    cbf = np.array([0.748, 0.662, 0.765])
    cf = np.array([0.93, 0.18, 0.36])

    score, s_cbf, s_cf = engine.Recommender()._hybrid(cbf, cf, np.arange(3), alpha=0.4)

    assert s_cbf == pytest.approx([0.835, 0.0, 1.0], abs=1e-3)
    assert s_cf == pytest.approx([1.0, 0.0, 0.24])
    assert score == pytest.approx([0.934, 0.0, 0.544], abs=1e-3)
    assert list(np.argsort(-score)) == [0, 2, 1]   # iPhone 16e nhờ ALS vượt Lenovo Yoga dù CBF thấp hơn


def test_hybrid_without_cf_is_cbf_only():
    score, s_cbf, s_cf = engine.Recommender()._hybrid(np.array([0.2, 0.6, 0.4]), None, np.arange(3), alpha=0.4)

    assert s_cf is None
    assert score == pytest.approx([0.0, 1.0, 0.5])


def test_unit_rows_and_min_max_helpers():
    rows = engine._unit_rows(np.array([[3.0, 4.0], [0.0, 0.0]]))
    assert rows[0] == pytest.approx([0.6, 0.8])
    assert list(rows[1]) == [0.0, 0.0]
    assert list(engine._min_max(np.array([2.0, 2.0]))) == [0.0, 0.0]


def test_co_purchase_keeps_pairs_with_lift_above_one_and_two_orders():
    # 20 đơn: iPhone (1) ở 10 đơn, ốp (8) ở 6 đơn, cả hai ở 5 đơn; sạc (4) ở 13 đơn, cùng iPhone 5 đơn
    baskets = ([(o, p) for o in range(1, 6) for p in (1, 8, 4)] + [(o, 1) for o in range(6, 11)] + [(11, 8)]
               + [(o, 4) for o in range(12, 20)] + [(20, 3), (20, 5)])
    result = engine._co_purchase(pd.DataFrame(baskets, columns=["order_id", "product_id"]))

    partner, confidence, lift = next(entry for entry in result[1] if entry[0] == 8)
    assert confidence == pytest.approx(0.5)            # 5 / 10
    assert lift == pytest.approx(0.5 / (6 / 20))       # 1,667: mua iPhone → mua ốp nhiều hơn bình thường
    assert 4 not in [entry[0] for entry in result[1]]  # lift(iPhone → sạc) = 0,5 / 0,65 < 1
    assert 3 not in result                             # cặp chỉ xuất hiện trong 1 đơn


def test_co_buyers_counts_customers_not_orders_and_keeps_other_categories_only():
    # hand_model: danh mục 1 = điện thoại (1 iPhone 17, 3 iPhone 16e, 4 Samsung), 2 = laptop (2 Lenovo, 5 Yoga)
    model = hand_model()
    events = interactions_frame([(u, 1, "PURCHASE", 1) for u in (1, 2, 3, 4)] +      # 4 khách mua iPhone 17
                                [(u, 2, "ADD_TO_CART", 1) for u in (1, 2, 3)] +      # 3 người trong đó thêm laptop
                                [(u, 3, "PURCHASE", 1) for u in (1, 2)] +            # 2 người mua thêm iPhone 16e
                                [(u, 4, "PURCHASE", 1) for u in range(5, 11)] +      # 6 khách khác mua Samsung
                                [(u, 5, "VIEW", 1) for u in (1, 2, 3)])              # chỉ xem: không tính
    result = engine._co_buyers(events, model.items, model.index)
    assert result[1] == [(2, pytest.approx(3 / 4), pytest.approx((3 / 4) / (3 / 10)))]   # khác đơn vẫn tính
    assert result[2][0][0] == 1 and result[2][0][1] == pytest.approx(1.0)
    assert 3 not in [p for p, _, _ in result[1]]   # iPhone 16e cùng danh mục: sản phẩm thay thế, không phải đồ đi kèm
    assert 5 not in [p for p, _, _ in result[1]]   # Yoga chỉ được xem


def test_cross_sell_uses_co_buyer_rules_with_their_reason():
    model = hand_model()
    model.co_buyers = {1: [(2, 0.75, 2.5)]}
    model.relations = pd.DataFrame(columns=["product_id", "related_product_id", "relation_type", "strength"])
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model
    suggested = rec.cross_sell(1, None, 4)
    assert [r.product_id for r in suggested] == [2]
    assert suggested[0].reason == "Khách mua sản phẩm này cũng mua"
    assert suggested[0].score == pytest.approx(0.75)


def test_cross_sell_accepts_scoring_variants_without_changing_the_default():
    model = hand_model()
    model.co_buyers = {1: [(2, 0.75, 2.5)]}
    model.relations = pd.DataFrame(columns=["product_id", "related_product_id", "relation_type", "strength"])
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model

    custom = engine.LegacyCrossSellScoring(
        co_buyer_base=0.1, confidence_weight=0.5, lift_weight=0.2, lift_scale=3
    )
    suggested = rec.cross_sell(1, None, 4, legacy_scoring=custom)

    assert suggested[0].score == pytest.approx(
        0.1 + 0.5 * 0.75 + 0.2
    )
    assert rec.cross_sell(1, None, 4)[0].score == pytest.approx(0.75)


def test_cross_sell_prefers_same_order_evidence_over_co_buyers():
    model = hand_model()
    model.co_purchase = {1: [(2, 0.75, 2.5)]}
    model.co_buyers = {1: [(2, 0.75, 2.5)]}
    model.relations = pd.DataFrame(columns=["product_id", "related_product_id", "relation_type", "strength"])
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model

    suggested = rec.cross_sell(1, None, 4)

    assert suggested[0].reason == "Thường được mua cùng sản phẩm này"
    assert suggested[0].score == pytest.approx(0.75)


def test_cross_sell_standard_ranking_uses_source_priority_confidence_and_lift():
    model = hand_model()
    model.co_purchase = {1: [(2, 0.7, 2.0)]}
    model.co_buyers = {1: [(5, 0.95, 4.0), (2, 0.8, 3.0)]}
    model.relations = pd.DataFrame(
        [(1, 3, "ACCESSORY", 0.4)],
        columns=["product_id", "related_product_id", "relation_type", "strength"],
    )
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model

    suggestions = rec.cross_sell(1, None, 4)

    assert [item.product_id for item in suggestions] == [3, 2, 5]
    assert [item.score for item in suggestions] == pytest.approx([0.4, 0.7, 0.95])
    assert [item.reason for item in suggestions] == [
        engine.ACCESSORY_REASON,
        "Thường được mua cùng sản phẩm này",
        "Khách mua sản phẩm này cũng mua",
    ]


def test_cross_sell_rules_drop_accessories_that_do_not_fit_the_device():
    # luật mua chung học từ hành vi vẫn phải qua luật phụ kiện: cáp Lightning không gợi ý cho máy Android,
    # điện thoại khác hãng không gợi ý cho điện thoại
    model = hand_model()
    model.items["brand"] = ["vivo", "Apple", "Ugreen", "Samsung", "Lenovo"]
    model.items["category"] = ["Điện Thoại", "Phụ Kiện", "Phụ Kiện", "Điện Thoại", "Phụ Kiện"]
    model.items["name"] = ["vivo Y05e", "Cáp sạc Type-C - Lightning 1m Apple", "Tai nghe Bluetooth Ugreen",
                           "Galaxy A07", "Pin sạc dự phòng 10000mAh Lenovo"]
    model.co_buyers = {1: [(2, 0.9, 3.0), (3, 0.5, 2.0), (5, 0.4, 2.0), (4, 0.6, 2.0)]}   # 4: điện thoại khác hãng
    model.relations = pd.DataFrame(columns=["product_id", "related_product_id", "relation_type", "strength"])
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model
    assert [r.product_id for r in rec.cross_sell(1, None, 4)] == [3, 5]


def test_cross_sell_applies_compatibility_rules_to_declared_relations_too():
    model = hand_model()
    model.items["category"] = ["Điện Thoại", "Phụ Kiện", "Phụ Kiện", "Điện Thoại", "Phụ Kiện"]
    model.items["name"] = ["vivo Y05e", "Cáp sạc Type-C - Lightning 1m Apple", "Tai nghe Bluetooth Ugreen",
                           "Galaxy A07", "Pin sạc dự phòng Lenovo"]
    model.relations = pd.DataFrame(
        [(1, 2, "ACCESSORY", 0.9), (1, 3, "ACCESSORY", 0.8)],
        columns=["product_id", "related_product_id", "relation_type", "strength"],
    )
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model

    assert [item.product_id for item in rec.cross_sell(1, None, 4)] == [3]


def test_cross_sell_from_an_accessory_keeps_only_compatible_same_order_devices():
    # Tai nghe mua cùng điện thoại hợp lệ; camera IP không phải phụ kiện tương thích với điện thoại/laptop.
    model = hand_model()
    model.items["brand"] = ["TP-Link", "Apple", "Sony", "Samsung", "Lenovo"]
    model.items["category"] = ["Phụ Kiện", "Điện Thoại", "Phụ Kiện", "Điện Thoại", "Laptop"]
    model.items["name"] = ["Camera IP 360 Độ 2MP TP-Link Tapo C200C", "iPhone 18 Pro",
                           "Tai nghe Bluetooth Chụp Tai Sony WH-CH520", "Galaxy S26", "Lenovo Yoga"]
    model.co_buyers = {1: [(2, 0.9, 3.0), (4, 0.5, 2.0), (5, 0.5, 2.0)], 3: [(2, 0.9, 3.0), (4, 0.5, 2.0)]}
    model.co_purchase = {3: [(2, 0.9, 3.0), (4, 0.5, 2.0)]}
    model.relations = pd.DataFrame(columns=["product_id", "related_product_id", "relation_type", "strength"])
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model

    assert rec.cross_sell(1, None, 4) == []
    assert [item.product_id for item in rec.cross_sell(3, None, 4)] == [2, 4]


def test_cross_sell_keeps_same_order_accessory_to_device_evidence():
    model = hand_model()
    model.items["brand"] = ["TP-Link", "Apple", "Sony", "Samsung", "Lenovo"]
    model.items["category"] = ["Phụ Kiện", "Điện Thoại", "Phụ Kiện", "Điện Thoại", "Laptop"]
    model.items["name"] = ["Camera IP TP-Link Tapo C200C", "iPhone 18 Pro", "Tai nghe Sony WH-CH520",
                           "Galaxy S26", "Lenovo Yoga"]
    model.co_purchase = {3: [(2, 0.8, 2.0)]}
    model.co_buyers = {3: [(4, 0.8, 2.0)]}
    model.relations = pd.DataFrame(columns=["product_id", "related_product_id", "relation_type", "strength"])
    rec = engine.Recommender(load_interactions=lambda user_id=None: interactions_frame([]))
    rec._model = model

    suggested = rec.cross_sell(3, None, 4)

    assert [item.product_id for item in suggested] == [2]
    assert suggested[0].reason == "Thường được mua cùng sản phẩm này"


def test_retraining_is_due_24_hours_after_training_not_after_start_up():
    # mô hình nạp từ file đã 2 ngày tuổi → huấn luyện lại ngay; mới 6 giờ tuổi → chờ 18 giờ nữa
    now = datetime(2026, 11, 11, 12, 0)
    day = 24 * 3600
    assert engine.seconds_until_retrain(datetime(2026, 11, 9, 22, 0), day, now) == 0
    assert engine.seconds_until_retrain(datetime(2026, 11, 11, 6, 0), day, now) == 18 * 3600


# ---------- trên catalogue nhỏ (conftest) ----------

def test_user_with_enough_interactions_gets_hybrid_without_seen_or_inactive_products(toy_recommender):
    recs = toy_recommender.recommend(200, n=5)
    ids = [r.product_id for r in recs]

    assert recs and all(r.cf_score is not None for r in recs)   # ≥ k lượt → có điểm ALS
    assert not {1, 2, 7} & set(ids)                             # đã tương tác
    assert 9 not in ids                                         # ngừng bán
    assert [r.score for r in recs] == sorted([r.score for r in recs], reverse=True)


def test_case_for_a_phone_model_is_shown_only_to_users_who_looked_at_that_model(toy_recommender):
    items = toy_recommender.model.items
    items.loc[8, ["name", "category"]] = ["Ốp lưng iPhone 16e", "Phụ Kiện"]
    assert 8 not in [r.product_id for r in toy_recommender.recommend(105, n=8)]    # khách chỉ xem Samsung
    assert 8 in [r.product_id for r in toy_recommender.recommend(200, n=8)]        # khách đã xem iPhone 16e
    # đánh giá offline không bật bộ lọc này (số liệu đánh giá là của mô hình chưa lọc)
    assert 8 in [r.product_id for r in toy_recommender.recommend_alphas(105, 8, [0.6])[0]]


def test_new_user_below_k_gets_cbf_only(toy_recommender, monkeypatch):
    monkeypatch.setattr(config, "COLD_START_K", 5)
    recs = toy_recommender.recommend(201, n=3)

    assert recs and all(r.cf_score is None for r in recs)


def test_cold_start_k_can_be_passed_without_changing_config(toy_recommender, monkeypatch):
    # đánh giá offline thử nhiều ngưỡng k: truyền tham số, không sửa config.COLD_START_K đang phục vụ khách
    monkeypatch.setattr(config, "COLD_START_K", 5)
    forced = toy_recommender.recommend_alphas(201, 3, [0.5], cold_start_k=1)[0]
    default = toy_recommender.recommend_alphas(201, 3, [0.5])[0]

    assert forced and any(r.cf_score is not None for r in forced)
    assert all(r.cf_score is None for r in default)
    assert config.COLD_START_K == 5


def test_unknown_user_gets_popular_products(toy_recommender):
    recs = toy_recommender.recommend(999, n=4)

    assert len(recs) == 4
    assert 9 not in [r.product_id for r in recs]
    assert {r.reason for r in recs} <= {"Được nhiều khách hàng quan tâm", "Sản phẩm nổi bật", "Sản phẩm mới"}


# ---------- khách mới: bảng hỏi sở thích ----------

PHONE, LAPTOP, ACCESSORY = 1, 2, 3


def test_personal_basis_is_behaviour_then_answers_then_popular(toy_recommender):
    answers = engine.Preferences(category_ids=(LAPTOP,))
    assert toy_recommender.personal(200, 4, preferences=answers)[1] == engine.BASIS_BEHAVIOR   # đã có hành vi
    assert toy_recommender.personal(999, 4, preferences=answers)[1] == engine.BASIS_PREFERENCES
    assert toy_recommender.personal(999, 4)[1] == engine.BASIS_POPULAR                        # chưa trả lời
    # danh mục không còn sản phẩm đang bán → không có gì để gợi ý theo câu trả lời
    assert toy_recommender.personal(999, 4, preferences=engine.Preferences(category_ids=(77,)))[1] == \
        engine.BASIS_POPULAR


def test_answer_score_counts_matched_questions_per_category(toy_recommender):
    # tầm giá trong danh mục: điện thoại 1, 3 "Cao", 2 "Trung", 4 "Thấp"; laptop 6 "Cao", 5 "Trung", 7 "Thấp"
    answers = engine.Preferences(category_ids=(PHONE, LAPTOP), brand_ids=(1,), price_levels=("HIGH",),
                                 need_ids=(10, 20))     # Apple, cao cấp, chụp ảnh (điện thoại), học tập (laptop)
    recs = toy_recommender.from_preferences(answers, n=7)
    score = {r.product_id: r.score for r in recs}

    assert set(score) == {1, 2, 3, 4, 5, 6, 7}              # chỉ danh mục đã chọn, bỏ sản phẩm ngừng bán (9)
    assert score[1] == pytest.approx(4 / 4)                 # danh mục + Apple + cao cấp + chụp ảnh
    assert score[3] == pytest.approx(3 / 4)                 # Samsung: trượt câu hãng
    assert score[2] == pytest.approx(2 / 4)
    assert score[4] == pytest.approx(1 / 4)
    assert score[7] == pytest.approx(3 / 4)                 # MacBook: Apple + học tập, giá thấp
    assert score[5] == score[6] == pytest.approx(2 / 4)
    assert [r.product_id for r in recs[:2]] == [1, 7]       # điểm tối đa trước; bằng số khớp, giá cao trước
    assert recs[0].reason == "Hợp với lựa chọn của bạn: Apple · cao cấp · chụp ảnh, quay phim"
    assert all(r.cf_score is None and r.cbf_score is None for r in recs)


def test_high_price_preference_orders_price_descending_before_mmr_tiebreak(toy_recommender):
    items = toy_recommender.model.items
    items.loc[1, "rating"] = 1.0
    items.loc[3, "rating"] = 5.0

    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(PHONE,), price_levels=("HIGH",)
    ), n=4)

    assert [item.product_id for item in recs[:2]] == [1, 3]
    assert recs[0].score == recs[1].score == pytest.approx(1.0)


def test_custom_requirements_are_parsed_locally_and_products_matching_every_criterion_rank_first(toy_recommender):
    parsed = engine._parse_custom_requirements(
        "Laptop dưới 25 triệu, RAM từ 16 GB để học và chỉnh ảnh", toy_recommender.model
    )
    assert parsed.max_price == pytest.approx(25_000_000)
    assert parsed.min_features == (("ram_gb_raw", 16.0, "RAM ≥ 16GB"),)
    assert {20, 21}.issubset(parsed.need_ids)

    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(PHONE,), brand_ids=(2,), price_levels=("HIGH",), custom_requirements="RAM từ 12 GB"
    ), n=4)

    assert recs[0].product_id == 3
    assert recs[0].score == pytest.approx(1.0)
    assert "Khớp 4/4 tiêu chí" in recs[0].reason
    assert "RAM ≥ 12GB" in recs[0].reason


def test_custom_brand_requirement_filters_other_brands_and_overrides_checkbox(toy_recommender):
    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(PHONE,), brand_ids=(2,), custom_requirements="Tôi chỉ cần hãng apple thôi"
    ), n=8)

    assert recs
    assert {item.product_id for item in recs} == {1, 2}
    assert all(toy_recommender.model.items.loc[item.product_id, "brand"] == "Apple" for item in recs)


def test_custom_macos_requirement_filters_to_laptops_that_run_macos(toy_recommender):
    parsed = engine._parse_custom_requirements("Chạy hệ điều hành macOS", toy_recommender.model)
    assert parsed.operating_system == "macos"

    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(LAPTOP,), brand_ids=(1,), need_ids=(20,),
        custom_requirements="Chạy hệ điều hành macOS",
    ), n=4)

    assert [item.product_id for item in recs] == [7]
    assert "hệ điều hành macos" in recs[0].reason


def test_requirement_analysis_reports_supported_cpu_gpu_and_unsupported_remainder(toy_recommender):
    analysis = toy_recommender.analyze_requirements(
        "Laptop CPU i7, GPU RTX 4060, màn hình OLED"
    )

    assert analysis["complete"] is False
    assert "Danh mục: Laptop" in analysis["recognized"]
    assert "CPU: i7" in analysis["recognized"]
    assert "GPU: rtx 4060" in analysis["recognized"]
    assert analysis["unrecognized"] == ["OLED"]


def test_cpu_gpu_requirements_are_mandatory_and_combined(toy_recommender):
    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(LAPTOP,), custom_requirements="Laptop CPU Ryzen 7, GPU RTX 4060"
    ), n=4)

    assert [item.product_id for item in recs] == [6]


def test_partially_unrecognized_requirements_do_not_apply_only_the_recognized_part(toy_recommender):
    analysis = toy_recommender.analyze_requirements("Hãng Apple, màn hình OLED")
    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(PHONE,), custom_requirements="Hãng Apple, màn hình OLED"
    ), n=4)

    assert analysis["recognized"] == ["Hãng: Apple"]
    assert analysis["unrecognized"] == ["OLED"]
    assert recs == []


def test_empty_result_diagnostics_show_which_mandatory_filter_reached_zero(toy_recommender):
    diagnostics = toy_recommender.preference_diagnostics(engine.Preferences(
        category_ids=(LAPTOP,), custom_requirements="Laptop CPU i7, GPU RTX 4060"
    ))

    assert diagnostics[0] == "Danh mục đã chọn: còn 3 sản phẩm"
    assert "CPU: i7: 3 → 1 sản phẩm" in diagnostics
    assert "GPU: rtx 4060: 1 → 0 sản phẩm" in diagnostics


def test_load_or_train_retrains_legacy_model_without_operating_system_data(
    monkeypatch, tmp_path, toy_recommender
):
    legacy_model = copy.deepcopy(toy_recommender.model)
    legacy_model.items = legacy_model.items.drop(columns=["operating_system", "cpu_specs", "gpu_specs"])
    with (tmp_path / engine.MODEL_FILE).open("wb") as file:
        pickle.dump(legacy_model, file)
    monkeypatch.setattr(config, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(engine, "train_model", lambda: toy_recommender.model)

    recommender = engine.Recommender()
    recommender.load_or_train()

    assert {"operating_system", "cpu_specs", "gpu_specs"}.issubset(recommender.model.items.columns)


def test_unrecognized_free_text_returns_no_unverified_recommendations(toy_recommender):
    recs = toy_recommender.from_preferences(engine.Preferences(
        category_ids=(LAPTOP,), custom_requirements="mình cần máy thật tuyệt vời"
    ), n=2)

    assert recs == []


def test_unmatched_custom_requirement_does_not_fall_back_to_popular(toy_recommender):
    recs, basis = toy_recommender.personal(999, preferences=engine.Preferences(
        category_ids=(PHONE,), custom_requirements="RAM từ 64 GB"
    ))

    assert recs == []
    assert basis == engine.BASIS_PREFERENCES


def test_answers_ignore_other_customers_behaviour_when_scores_tie(toy_recommender):
    # chỉ chọn danh mục: mọi laptop cùng điểm; MacBook (7) được nhiều khách xem nhất nhưng Yoga (6) đánh giá cao hơn
    toy_recommender.model.items.loc[6, "rating"] = 4.9
    recs = toy_recommender.from_preferences(engine.Preferences(category_ids=(LAPTOP,)), n=3)

    assert recs[0].product_id == 6
    assert {r.score for r in recs} == {1.0}
    assert recs[0].reason == "Thuộc danh mục Laptop bạn quan tâm"


def test_answers_skip_brand_question_for_a_category_without_the_chosen_brand(toy_recommender):
    # chọn Samsung: Samsung không bán laptop nên laptop không bị trừ điểm vì câu "hãng"
    recs = toy_recommender.from_preferences(engine.Preferences(category_ids=(PHONE, LAPTOP), brand_ids=(2,)), n=7)
    score = {r.product_id: r.score for r in recs}

    assert score[3] == score[4] == 1.0 and score[1] == 0.5
    assert score[5] == score[6] == score[7] == 1.0


def test_answers_leave_out_cases_for_a_phone_model_and_excluded_products(toy_recommender):
    items = toy_recommender.model.items
    items.loc[8, ["name", "category"]] = ["Ốp lưng iPhone 16e", "Phụ Kiện"]
    recs = toy_recommender.from_preferences(engine.Preferences(category_ids=(ACCESSORY, PHONE)), n=8, exclude=[1])
    ids = [r.product_id for r in recs]

    assert 8 not in ids and 1 not in ids
    assert set(ids) == {2, 3, 4}


def test_upsell_same_category_at_most_30_percent_dearer_with_better_specs(toy_recommender):
    # iPhone 16e 16,99 triệu → tối đa 22,09 triệu: Galaxy S25 (20 triệu, RAM 12 GB, 256 GB) hợp lệ;
    # iPhone 17 (28,49 triệu) quá đắt, Galaxy A56 rẻ hơn
    recs = toy_recommender.upsell(2)

    assert [r.product_id for r in recs] == [3]
    assert recs[0].reason.startswith("Nâng cấp RAM 12GB, bộ nhớ 256GB")


def test_upsell_price_ceiling_is_configurable_for_offline_tuning(toy_recommender):
    assert toy_recommender.upsell(2, max_price_delta=0.10) == []
    assert [item.product_id for item in toy_recommender.upsell(2, max_price_delta=0.20)] == [3]
    with pytest.raises(ValueError, match="non-negative"):
        toy_recommender.upsell(2, max_price_delta=-0.1)


def test_upsell_requires_an_improvement_and_never_downgrades_a_spec(toy_recommender):
    # iPhone 17 cùng hãng nhưng thông số bằng nhau không phải nâng cấp; Galaxy A56 có RAM thấp hơn.
    items = toy_recommender.model.items
    items.loc[1, ["price", "ram_gb_raw", "storage_gb_raw"]] = [19_000_000, 8, 128]
    items.loc[4, ["price", "ram_gb_raw", "storage_gb_raw"]] = [18_000_000, 6, 256]

    recs = {r.product_id: r for r in toy_recommender.upsell(2)}

    assert set(recs) == {3}


def test_upsell_of_another_brand_needs_a_better_spec(toy_recommender):
    # Galaxy S25 cùng RAM, bộ nhớ với iPhone 16e nhưng khác hãng: chỉ đắt hơn, không phải nâng cấp
    toy_recommender.model.items.loc[3, ["ram_gb_raw", "storage_gb_raw"]] = [8, 128]

    assert toy_recommender.upsell(2) == []


def test_accessory_upsell_requires_a_measurable_improvement(toy_recommender):
    # Không có thông số định lượng để so sánh thì giá cao hơn không đủ để gọi là nâng cấp.
    items = toy_recommender.model.items
    rows = [8, 5, 6, 7]
    items.loc[rows, "category_id"] = ACCESSORY
    items.loc[rows, "category"] = "Phụ Kiện"
    items.loc[rows, ["ram_gb_raw", "storage_gb_raw", "camera_mp_raw"]] = np.nan
    items.loc[rows, "name"] = ["Ốp lưng MagSafe iPhone 16 Nhựa Trong Apple", "Ốp lưng Magnetic iPhone 16 TORRAS",
                               "Ốp lưng Magnetic iPhone 17 Pro Max TORRAS", "Loa Bluetooth JBL Go 5"]
    items.loc[rows, "price"] = [890_000, 990_000, 950_000, 1_000_000]

    assert toy_recommender.upsell(8) == []


def test_laptop_upsell_accepts_a_higher_gpu_tier_in_the_same_generation(toy_recommender):
    items = toy_recommender.model.items
    items.loc[5, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5050, 8 GB", 16, 512
    ]
    items.loc[6, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5060, 8 GB", 16, 512
    ]

    recs = toy_recommender.upsell(5)

    assert [r.product_id for r in recs] == [6]
    assert recs[0].reason.startswith("Nâng cấp GPU RTX 5060")


def test_laptop_upsell_rejects_an_incomparable_gpu_despite_more_ram(toy_recommender):
    items = toy_recommender.model.items
    items.loc[5, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5050, 8 GB", 16, 512
    ]
    items.loc[6, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "Intel Core Ultra 9 288V", "Intel Arc Graphics", 32, 512
    ]

    assert toy_recommender.upsell(5) == []


@pytest.mark.parametrize("missing_field", ["cpu_specs", "gpu_specs"])
def test_laptop_upsell_requires_cpu_and_gpu_data(toy_recommender, missing_field):
    items = toy_recommender.model.items
    items.loc[5, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5050, 8 GB", 16, 512
    ]
    items.loc[6, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5050, 8 GB", 32, 512
    ]
    items.loc[6, missing_field] = ""

    assert toy_recommender.upsell(5) == []


def test_laptop_upsell_rejects_a_lower_gpu_tier_despite_more_ram(toy_recommender):
    items = toy_recommender.model.items
    items.loc[5, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5060, 8 GB", 16, 512
    ]
    items.loc[6, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5050, 8 GB", 32, 512
    ]

    assert toy_recommender.upsell(5) == []


def test_laptop_upsell_can_compare_apple_cpu_generations(toy_recommender):
    items = toy_recommender.model.items
    items.loc[7, ["cpu_specs", "gpu_specs", "ram_gb_raw", "storage_gb_raw"]] = [
        "Apple M3", "Apple GPU", 16, 256
    ]
    items.loc[6, ["name", "category", "brand", "price", "cpu_specs", "gpu_specs",
                  "ram_gb_raw", "storage_gb_raw"]] = [
        "MacBook Air M4", "Laptop", "Apple", 32_000_000, "Apple M4", "Apple GPU", 16, 256
    ]
    items.loc[5, ["category", "brand", "price", "cpu_specs", "gpu_specs",
                  "ram_gb_raw", "storage_gb_raw"]] = [
        "Laptop", "Apple", 30_000_000, "Apple M2", "Apple GPU", 16, 256
    ]

    recs = toy_recommender.upsell(7)

    assert [r.product_id for r in recs] == [6]
    assert recs[0].reason.startswith("Nâng cấp CPU Apple M4")


def test_similar_stays_in_the_category(toy_recommender):
    ids = [r.product_id for r in toy_recommender.similar(5, n=3)]

    assert set(ids) <= {6, 7}


def test_similar_ranks_shared_specs_over_brand_and_price(toy_recommender):
    items = toy_recommender.model.items
    items.loc[5, ["ram_gb_raw", "storage_gb_raw"]] = [16, 512]
    items.loc[6, ["ram_gb_raw", "storage_gb_raw"]] = [32, 1024]
    items.loc[7, ["ram_gb_raw", "storage_gb_raw"]] = [16, 512]

    recs = toy_recommender.similar(5, n=2, method="weighted")

    assert [item.product_id for item in recs] == [7, 6]
    assert recs[0].score > recs[1].score
    assert recs[0].score < 0.99
    assert recs[0].reason.startswith("Thông số tương đồng: RAM, bộ nhớ")


def test_similar_cosine_ranks_with_the_item_feature_vectors(toy_recommender):
    model = toy_recommender.model
    anchor = model.index[5]
    same_category = model.items["category_id"].to_numpy() == model.items["category_id"].iloc[anchor]
    candidates = np.flatnonzero(model.valid & same_category)
    candidates = toy_recommender._same_accessory_kind(anchor, candidates[candidates != anchor])
    expected_scores = model.vectors[candidates] @ model.vectors[anchor]
    expected = toy_recommender._rank(candidates, expected_scores)[:2]

    actual = toy_recommender.similar(5, n=2)

    assert [item.product_id for item in actual] == [model.items.index[candidates[row]] for row in expected]
    assert [item.score for item in actual] == pytest.approx([expected_scores[row] for row in expected])


def test_similar_weights_are_configurable_and_validated(toy_recommender):
    items = toy_recommender.model.items
    items.loc[5, ["ram_gb_raw", "storage_gb_raw"]] = [16, 512]
    items.loc[6, ["ram_gb_raw", "storage_gb_raw"]] = [32, 1024]
    items.loc[7, ["ram_gb_raw", "storage_gb_raw"]] = [16, 512]

    specs_only = toy_recommender.similar(
        5, n=2, weights=engine.SimilarWeights(0, 1, 0), method="weighted"
    )
    price_only = toy_recommender.similar(
        5, n=2, weights=engine.SimilarWeights(1, 0, 0), method="weighted"
    )

    assert specs_only[0].product_id == 7
    assert [item.score for item in specs_only] != [item.score for item in price_only]
    with pytest.raises(ValueError, match="sum to 1"):
        engine.SimilarWeights(0.5, 0.5, 0.5)


def test_similar_laptops_uses_cpu_and_gpu_to_discriminate_close_candidates(toy_recommender):
    items = toy_recommender.model.items
    items.loc[5, ["cpu_specs", "gpu_specs"]] = ["AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5050, 8 GB"]
    items.loc[6, ["cpu_specs", "gpu_specs"]] = ["Intel Core i7-14650HX", "NVIDIA GeForce RTX 5050, 8 GB"]
    items.loc[7, ["cpu_specs", "gpu_specs"]] = ["AMD Ryzen 9 8940HX", "NVIDIA GeForce RTX 5060, 8 GB"]
    items.loc[7, ["brand", "price"]] = ["Lenovo", 39_000_000]

    recs = toy_recommender.similar(5, n=2, method="weighted")

    assert recs[0].product_id == 7
    assert "CPU" in recs[0].reason and "GPU" in recs[0].reason
    assert recs[0].score < 0.99


def test_similar_accessory_keeps_the_kind(toy_recommender):
    # danh mục Phụ kiện gồm nhiều loại hàng: "Tương tự" của camera IP trước đây là chuột, tai nghe, balo
    items = toy_recommender.model.items
    rows = [5, 6, 7, 8]
    items.loc[rows, "category_id"] = ACCESSORY
    items.loc[rows, "category"] = "Phụ Kiện"
    items.loc[rows, "name"] = ["Camera IP 360 Độ 3MP EZVIZ TY1", "Camera IP Ngoài trời 360 Độ 3MP Dahua",
                               "Chuột Bluetooth Silent Logitech Signature M650", "Tai nghe Bluetooth Sony WH-CH520"]

    assert [r.product_id for r in toy_recommender.similar(5, n=4)] == [6]


def test_recommend_alphas_gives_the_same_lists_as_one_alpha_at_a_time(toy_recommender):
    alphas = [0.0, 0.3, 1.0]
    together = toy_recommender.recommend_alphas(200, 4, alphas)

    for alpha, lists in zip(alphas, together):
        single = toy_recommender.recommend(200, n=4, alpha=alpha)
        assert [r.product_id for r in lists] == [r.product_id for r in single]


def test_cf_reason_names_the_closest_product_the_customer_showed_interest_in(toy_recommender):
    recs = toy_recommender.recommend(200, n=5, alpha=0.0)
    cf_reasons = [r.reason for r in recs if r.reason.startswith("Khách quan tâm")]

    assert cf_reasons
    assert all(any(name in reason for name in ("iPhone 17", "iPhone 16e", "MacBook Air")) for reason in cf_reasons)


def test_model_keeps_its_training_params_for_fold_in(monkeypatch, toy_recommender):
    model = toy_recommender.model

    assert model.param("factors") == model.item_factors.shape[1]
    assert model.param("confidence") == config.ALS_CONFIDENCE
    del model.params                                    # mô hình lưu từ trước khi có params
    assert model.param("regularization") == config.ALS_REGULARIZATION


def test_mmr_skips_a_near_duplicate_of_what_is_already_picked(toy_recommender):
    # 3 ứng viên: A và B giống hệt nhau (cos = 1), C khác hẳn (cos = 0); điểm Hybrid 1,0 / 0,9 / 0,6
    toy_recommender.model.vectors = np.zeros((9, 2))
    toy_recommender.model.vectors[[0, 1, 2]] = [[1, 0], [1, 0], [0, 1]]
    candidates, score = np.array([0, 1, 2]), np.array([1.0, 0.9, 0.6])

    def order(lam):
        return list(candidates[toy_recommender._mmr(candidates, score, 3, lam)])

    assert order(1.0) == [0, 1, 2]          # không xếp lại: theo điểm
    # λ = 0,5: chọn A (0,5·1); rồi B = 0,5·0,9 − 0,5·1 = −0,05 < C = 0,5·0,6 − 0 = 0,3 → C trước B
    assert order(0.5) == [0, 2, 1]
    # λ = 0,8: B = 0,72 − 0,2 = 0,52 > C = 0,48 → điểm vẫn thắng, giữ nguyên thứ tự
    assert order(0.8) == [0, 1, 2]


def test_mmr_keeps_the_same_top_pick_and_list_length(toy_recommender):
    plain = toy_recommender.recommend_alphas(200, 4, [0.5], mmr_lambda=1.0)[0]
    diverse = toy_recommender.recommend_alphas(200, 4, [0.5], mmr_lambda=0.5)[0]

    assert len(diverse) == len(plain)
    assert diverse[0].product_id == plain[0].product_id

    def diversity(recs):
        m = toy_recommender.model
        return intra_list_diversity(m.vectors[[m.index[r.product_id] for r in recs]])

    assert diversity(diverse) >= diversity(plain)
