"""Offline validation/test sweeps for Similar, Up-sell, and Cross-sell heuristics."""

import dataclasses
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from app import config
from app.recommender import engine, evaluation

TOP_N = 4
SIMILAR_WEIGHTS = (
    engine.SimilarWeights(),
    engine.SimilarWeights(1 / 3, 1 / 3, 1 / 3),
    engine.SimilarWeights(0.50, 0.40, 0.10),
    engine.SimilarWeights(0.15, 0.75, 0.10),
    engine.SimilarWeights(0.20, 0.60, 0.20),
)
UPSELL_DELTAS = (0.10, 0.20, config.UPSELL_DELTA, 0.40, 0.50)


@dataclasses.dataclass(frozen=True)
class CrossSellVariant:
    name: str
    legacy_scoring: engine.LegacyCrossSellScoring | None
    min_pairs: int = 2
    min_confidence: float = 0.05
    min_buyers: int = 2


CROSS_SELL_VARIANTS = (
    CrossSellVariant("legacy_weighted", engine.LegacyCrossSellScoring()),
    CrossSellVariant("association_rules", None),
    CrossSellVariant("stronger_support", None, min_pairs=3, min_buyers=3),
    CrossSellVariant("lower_confidence_floor", None, min_confidence=0.02),
)


def _configured_als_params() -> dict:
    return {
        "factors": config.ALS_FACTORS,
        "regularization": config.ALS_REGULARIZATION,
        "confidence": config.ALS_CONFIDENCE,
        "iterations": config.ALS_ITERATIONS,
        "half_life_days": config.HALF_LIFE_DAYS,
    }


def _user_query_scores(rows: list[tuple[int, dict]]) -> dict[int, dict]:
    grouped = defaultdict(list)
    for user_id, score in rows:
        grouped[int(user_id)].append(score)
    return {
        user_id: {key: float(np.mean([row[key] for row in values]))
                  for key in evaluation.METRICS}
        for user_id, values in grouped.items()
    }


def _proxy_scores(session: evaluation.Session, source: pd.DataFrame, judge: pd.DataFrame,
                  strategy: str, parameter,
                  similar_method: Literal["weighted", "cosine"] = "weighted") -> dict[int, dict]:
    """Strong-interaction proxy: rank future, previously unseen products after a training interaction."""
    if source.empty or judge.empty or not session.valid_count:
        return {}
    source = source[source["interaction_type"].isin(engine.BUYER_TYPES)]
    judge_types = ("PURCHASE",) if strategy == "upsell" else engine.BUYER_TYPES
    judge = judge[judge["interaction_type"].isin(judge_types)]
    targets_by_user = {int(user): set(group["product_id"])
                       for user, group in judge.groupby("user_id")}
    source_by_user = source.groupby("user_id")["product_id"].apply(lambda values: sorted(set(values)))
    rows = []
    model = session.model
    max_price = float(model.items.loc[model.valid, "price"].max())
    similar_cache = {}
    upsell_eligibility_cache = {}
    upsell_ranking_cache = {}

    for user_id, anchors in source_by_user.items():
        user_id = int(user_id)
        targets = targets_by_user.get(user_id, set())
        seen = session.seen.get(user_id, set())
        for anchor in anchors:
            if anchor not in model.index or not model.valid[model.index[anchor]]:
                continue
            if strategy == "similar":
                if anchor not in similar_cache:
                    similar_cache[anchor] = [
                        item.product_id for item in session.rec.similar(
                            anchor, session.valid_count, weights=parameter, method=similar_method
                        )
                    ]
                available = [pid for pid in similar_cache[anchor] if pid not in seen]
                relevant = targets.intersection(available)
            else:
                if anchor not in upsell_eligibility_cache:
                    anchor_price = float(model.items.loc[anchor, "price"])
                    maximum_delta = max(0.0, max_price / anchor_price - 1.0) if anchor_price > 0 else 0.0
                    possible = session.rec.upsell(anchor, None, session.valid_count, maximum_delta)
                    upsell_eligibility_cache[anchor] = {
                        item.product_id for item in possible
                    }
                eligible = upsell_eligibility_cache[anchor] - seen
                relevant = targets.intersection(eligible)
                if relevant:
                    ranking_key = (user_id, anchor, parameter)
                    if ranking_key not in upsell_ranking_cache:
                        upsell_ranking_cache[ranking_key] = [
                            item.product_id for item in session.rec.upsell(
                                anchor, user_id, session.valid_count, parameter
                            )
                        ]
                    available = [pid for pid in upsell_ranking_cache[ranking_key] if pid not in seen]
                else:
                    available = []
            if relevant:
                rows.append((user_id, evaluation.metrics(available[:TOP_N], relevant, TOP_N)))
    return _user_query_scores(rows)


def _cross_recommender(session: evaluation.Session, train_baskets: pd.DataFrame,
                       learn_events: pd.DataFrame, variant: CrossSellVariant) -> engine.Recommender:
    co_purchase = engine._co_purchase(train_baskets, variant.min_pairs, variant.min_confidence)
    co_buyers = {}
    if not train_baskets.empty and "order_date" in train_baskets:
        cutoff = pd.Timestamp(train_baskets["order_date"].max())
        before = learn_events[pd.to_datetime(learn_events["timestamp"]) <= cutoff]
        co_buyers = engine._co_buyers(
            evaluation.aggregate(before), session.model.items, session.model.index,
            min_buyers=variant.min_buyers,
        )
    return evaluation._variant(session, co_purchase=co_purchase, co_buyers=co_buyers)


def _cross_scores(session: evaluation.Session, train_baskets: pd.DataFrame,
                  judge_baskets: pd.DataFrame, learn_events: pd.DataFrame,
                  variant: CrossSellVariant | None) -> dict[int, dict]:
    if train_baskets.empty or judge_baskets.empty:
        return {}
    recommender = (_cross_recommender(session, train_baskets, learn_events, variant)
                   if variant else None)
    popular = [int(product_id) for product_id, _ in Counter(train_baskets["product_id"]).most_common()]
    rows = []
    for _, order in judge_baskets.groupby("order_id"):
        products = set(int(pid) for pid in order["product_id"])
        if len(products) < 2:
            continue
        if pd.isna(order["user_id"].iloc[0]):
            continue
        user_id = int(order["user_id"].iloc[0])
        for product_id in products:
            if product_id not in session.model.index:
                continue
            relevant = products - {product_id}
            if recommender is None:
                recommended = [pid for pid in popular if pid != product_id][:TOP_N]
            else:
                recommended = [item.product_id for item in recommender.cross_sell(
                    product_id, None, TOP_N, legacy_scoring=variant.legacy_scoring
                )]
            rows.append((user_id, evaluation.metrics(recommended, relevant, TOP_N)))
    return _user_query_scores(rows)


def _summary(scores: dict[int, dict]) -> dict:
    users = list(scores.values())
    return {
        "users": len(users),
        **{metric: round(float(np.mean([row[metric] for row in users])), 4) if users else 0.0
           for metric in evaluation.METRICS},
    }


def _paired_ci(chosen: dict[int, dict], baseline: dict[int, dict], metric: str,
               bootstrap: int, seed: int) -> dict:
    users = sorted(set(chosen).intersection(baseline))
    if not users:
        return {"users": 0, "difference": 0.0, "ci95": [0.0, 0.0], "supported": False}
    differences = np.array([chosen[user][metric] - baseline[user][metric] for user in users])
    samples = evaluation._samples(len(users), bootstrap, seed)
    low, high = evaluation.bootstrap_mean_ci(differences, samples) if samples is not None else (0.0, 0.0)
    return {
        "users": len(users),
        "difference": round(float(differences.mean()), 4),
        "ci95": [round(low, 4), round(high, 4)],
        "supported": bool(low > 0),
    }


def _test_selected(kind: str, session: evaluation.Session, learn: pd.DataFrame, test: pd.DataFrame,
                   train_baskets: pd.DataFrame, test_baskets: pd.DataFrame, selected, bootstrap: int,
                   seed: int) -> dict:
    if kind == "similar":
        method, weights = selected
        chosen = _proxy_scores(session, learn, test, kind, weights, similar_method=method)
        baseline = _proxy_scores(
            session, learn, test, kind, engine.SimilarWeights(), similar_method="cosine"
        )
        metric = "ndcg"
    elif kind == "upsell":
        chosen = _proxy_scores(session, learn, test, kind, selected)
        baseline = _proxy_scores(session, learn, test, kind, config.UPSELL_DELTA)
        metric = "ndcg"
    else:
        chosen = _cross_scores(session, train_baskets, test_baskets, learn, selected)
        current = next(variant for variant in CROSS_SELL_VARIANTS if variant.name == "legacy_weighted")
        baseline = _cross_scores(session, train_baskets, test_baskets, learn, current)
        popular = _cross_scores(session, train_baskets, test_baskets, learn, None)
        metric = "hitRate"
    result = {
        "selected": _summary(chosen),
        "current": _summary(baseline),
        "comparisonSelectedMinusCurrent": _paired_ci(chosen, baseline, metric, bootstrap, seed),
        "metric": metric,
    }
    if kind == "crossSell":
        result["popularBaseline"] = _summary(popular)
        result["comparisonSelectedMinusPopular"] = _paired_ci(chosen, popular, metric, bootstrap, seed + 1)
    return result


def evaluate(train_ratio: float = 0.7, validation_ratio: float = 0.1,
             bootstrap: int = 1000, seed: int = 42) -> dict:
    """Select scoring settings on validation and compare on the chronological test split."""
    if train_ratio <= 0 or validation_ratio <= 0 or train_ratio + validation_ratio >= 1:
        raise ValueError("Train and validation ratios must be positive and sum to less than 1.")
    started = datetime.now()
    events = evaluation.load_events()
    if events.empty:
        raise ValueError("No interaction events are available for product-recommender tuning.")
    train, validation, test = evaluation.split3(events, train_ratio, validation_ratio)
    if train.empty or validation.empty or test.empty:
        raise ValueError("Chronological event split produced an empty train, validation, or test partition.")
    baskets = evaluation.load_baskets()
    train_baskets, basket_rest = evaluation.split_baskets(baskets, train_ratio)
    validation_baskets, test_baskets = evaluation.split_baskets(
        basket_rest, validation_ratio / (1 - train_ratio)
    )
    learn = pd.concat([train, validation], ignore_index=True)
    params = _configured_als_params()
    validation_session = evaluation.Session(train, params, train_baskets)
    test_session = evaluation.Session(learn, params, pd.concat([train_baskets, validation_baskets]))

    similar_candidates = {
        "cosine": ("cosine", engine.SimilarWeights()),
        **{
            json.dumps(dataclasses.asdict(weights), sort_keys=True): ("weighted", weights)
            for weights in SIMILAR_WEIGHTS
        },
    }
    similar_validation = {
        name: _proxy_scores(
            validation_session, train, validation, "similar", weights, similar_method=method
        )
        for name, (method, weights) in similar_candidates.items()
    }
    similar_selected_name = max(
        similar_candidates,
        key=lambda name: (
            _summary(similar_validation[name])["ndcg"],
            name == "cosine",
        ),
    )
    similar_selected = similar_candidates[similar_selected_name]
    upsell_validation = {
        str(delta): _proxy_scores(validation_session, train, validation, "upsell", delta)
        for delta in UPSELL_DELTAS
    }
    upsell_selected = max(
        UPSELL_DELTAS,
        key=lambda delta: (_summary(upsell_validation[str(delta)])["ndcg"], delta == config.UPSELL_DELTA),
    )

    cross_validation = {
        variant.name: _cross_scores(validation_session, train_baskets, validation_baskets, train, variant)
        for variant in CROSS_SELL_VARIANTS
    }
    cross_selected = max(
        CROSS_SELL_VARIANTS,
        key=lambda variant: (
            _summary(cross_validation[variant.name])["hitRate"],
            variant.name == "association_rules",
        ),
    )

    selected = {
        "similar": (
            {"method": "cosine"} if similar_selected[0] == "cosine"
            else {"method": "weighted", "weights": dataclasses.asdict(similar_selected[1])}
        ),
        "upsell": upsell_selected,
        "crossSell": dataclasses.asdict(cross_selected),
    }
    test_results = {
        "similar": _test_selected("similar", test_session, learn, test, train_baskets,
                                  test_baskets, similar_selected, bootstrap, seed),
        "upsell": _test_selected("upsell", test_session, learn, test, train_baskets,
                                 test_baskets, upsell_selected, bootstrap, seed + 1),
        "crossSell": _test_selected("crossSell", test_session, learn, test, train_baskets,
                                    test_baskets, cross_selected, bootstrap, seed + 2),
    }
    result = {
        "evaluatedAt": datetime.now().isoformat(timespec="seconds"),
        "split": {
            "trainEvents": len(train), "validationEvents": len(validation), "testEvents": len(test),
            "trainOrders": int(train_baskets["order_id"].nunique()),
            "validationOrders": int(validation_baskets["order_id"].nunique()),
            "testOrders": int(test_baskets["order_id"].nunique()),
            "alsParams": params,
        },
        "selectionMetric": "NDCG@4 for Similar/Up-sell strong-interaction proxies; HitRate@4 for Cross-sell baskets",
        "proxyLimitations": (
            "Similar and Up-sell use future ADD_TO_CART/PURCHASE or PURCHASE events as relevance proxies, "
            "not recommendation impressions, acceptance, or causal conversion. Cross-sell uses other products "
            "in a held-out order; its basket test does not measure user-specific acceptance. This test split "
            "has been inspected in prior evaluations, so treat results as comparative, not a pristine holdout."
        ),
        "candidateValidation": {
            "similar": {key: _summary(scores) for key, scores in similar_validation.items()},
            "upsell": {key: _summary(scores) for key, scores in upsell_validation.items()},
            "crossSell": {key: _summary(scores) for key, scores in cross_validation.items()},
        },
        "selected": selected,
        "test": test_results,
        "recommendation": {
            name: (
                "Standard confidence/lift ranking retained for interpretability; this test does not establish a "
                "performance improvement"
                if name == "crossSell" and cross_selected.legacy_scoring is None
                else "candidate does not show a positive paired 95% CI; keep current production defaults"
                if not data["comparisonSelectedMinusCurrent"]["supported"]
                else "candidate improves the selected metric on this held-out sample; review before changing defaults"
            )
            for name, data in test_results.items()
        },
        "seconds": round((datetime.now() - started).total_seconds(), 1),
    }
    return result


def markdown(result: dict) -> str:
    lines = [
        f"# Similar / Up-sell / Cross-sell parameter sweep ({result['evaluatedAt']})",
        "",
        f"- Events train/validation/test: {result['split']['trainEvents']} / "
        f"{result['split']['validationEvents']} / {result['split']['testEvents']}.",
        f"- Orders train/validation/test: {result['split']['trainOrders']} / "
        f"{result['split']['validationOrders']} / {result['split']['testOrders']}.",
        f"- ALS kept at configured values: `{result['split']['alsParams']}`.",
        f"- Selection: {result['selectionMetric']}.",
        f"- Limitation: {result['proxyLimitations']}",
    ]
    for name in ("similar", "upsell", "crossSell"):
        lines += ["", f"## {name}", "", "| Candidate | Users | Precision@4 | Recall@4 | NDCG@4 | HitRate@4 |",
                  "|---|---:|---:|---:|---:|---:|"]
        rows = result["candidateValidation"][name]
        for candidate, score in rows.items():
            lines.append(f"| `{candidate}` | {score['users']} | {score['precision']:.4f} | "
                         f"{score['recall']:.4f} | {score['ndcg']:.4f} | {score['hitRate']:.4f} |")
        heldout = result["test"][name]
        comparison = heldout["comparisonSelectedMinusCurrent"]
        lines += [
            "",
            f"Selected: `{result['selected'][name]}`.",
            f"Test selected/current: {heldout['selected']} / {heldout['current']}.",
            f"Paired difference ({heldout['metric']}): {comparison['difference']:+.4f}, "
            f"95% CI [{comparison['ci95'][0]:+.4f}, {comparison['ci95'][1]:+.4f}], "
            f"{comparison['users']} users; supported={comparison['supported']}.",
            f"Decision: {result['recommendation'][name]}.",
        ]
        if name == "crossSell":
            popular = heldout["popularBaseline"]
            comparison = heldout["comparisonSelectedMinusPopular"]
            lines += [
                f"Popular baseline: {popular}.",
                f"Selected − popular HitRate@4: {comparison['difference']:+.4f}, 95% CI "
                f"[{comparison['ci95'][0]:+.4f}, {comparison['ci95'][1]:+.4f}].",
            ]
    return "\n".join(lines) + "\n"


def save(result: dict, directory: Path = config.EVAL_RESULTS_DIR) -> tuple[Path, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "product_recommender_tuning_latest.json"
    markdown_path = directory / "product_recommender_tuning_latest.md"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(markdown(result), encoding="utf-8")
    return json_path, markdown_path


if __name__ == "__main__":
    report = evaluate()
    json_file, markdown_file = save(report)
    print(markdown_file)
    print(json_file)
