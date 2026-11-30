"""
Recommendation Engine: CBF + CF (ALS) → Hybrid → lọc → xếp hạng → Top-N,
cùng Upselling / Cross-selling. Huấn luyện offline (train) → lưu models/; khi có request chỉ tính điểm.
"""

import logging
import pickle
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from typing import Literal

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

from app import config
from app.recommender import als, data
from app.recommender.compat import ACCESSORY_CATEGORY, MODEL_SPECIFIC, accessory_kind, compatible, phone_model
from app.recommender.features import NUMERIC_FEATURES, build_item_features, extract_numeric_specs, interaction_scores

log = logging.getLogger(__name__)

MODEL_FILE = "recommender.pkl"
ACCESSORY_REASON = "Phụ kiện phù hợp với sản phẩm này"

# Căn cứ của danh sách "Dành cho bạn" (giao diện đổi tiêu đề theo căn cứ; POPULAR → hiện bảng hỏi)
BASIS_BEHAVIOR, BASIS_PREFERENCES, BASIS_POPULAR = "BEHAVIOR", "PREFERENCES", "POPULAR"
# Câu "Tầm giá" của bảng hỏi ↔ phân khúc giá (phân vị 1/3, 2/3 trong từng danh mục, features.build_item_features)
PRICE_LEVELS = {"LOW": "Thấp", "MID": "Trung", "HIGH": "Cao"}
PRICE_LABELS = {"Thấp": "phổ thông", "Trung": "tầm trung", "Cao": "cao cấp"}


@dataclass(frozen=True)
class Preferences:
    """Câu trả lời bảng hỏi của khách: danh mục quan tâm (bắt buộc), tầm giá, hãng, nhu cầu (có thể bỏ trống)."""
    category_ids: tuple[int, ...]
    brand_ids: tuple[int, ...] = ()
    price_levels: tuple[str, ...] = ()
    need_ids: tuple[int, ...] = ()
    custom_requirements: str = ""


@dataclass(frozen=True)
class SimilarWeights:
    """Legacy weighted score, retained for offline comparison with cosine."""

    price: float = 0.25
    specs: float = 0.65
    brand: float = 0.10

    def __post_init__(self):
        values = (self.price, self.specs, self.brand)
        if any(not np.isfinite(value) or value < 0 for value in values) or not np.isclose(sum(values), 1.0):
            raise ValueError("Similar weights must be non-negative and sum to 1.")


@dataclass(frozen=True)
class LegacyCrossSellScoring:
    """Legacy weighted blend, retained only to reproduce the previous offline baseline."""

    co_purchase_base: float = 0.45
    co_buyer_base: float = 0.25
    confidence_weight: float = 0.25
    lift_weight: float = 0.10
    lift_scale: float = 5.0
    declared_relation_weight: float = 1.0
    personal_weight: float = 0.40

    def __post_init__(self):
        weights = (self.co_purchase_base, self.co_buyer_base, self.confidence_weight,
                   self.lift_weight, self.declared_relation_weight, self.personal_weight)
        if any(not np.isfinite(value) or value < 0 for value in weights):
            raise ValueError("Cross-sell weights must be finite and non-negative.")
        if not np.isfinite(self.lift_scale) or self.lift_scale <= 1:
            raise ValueError("Cross-sell lift scale must be greater than 1.")
        if self.personal_weight > 1:
            raise ValueError("Cross-sell personal weight must be at most 1.")


@dataclass
class Recommendation:
    product_id: int
    score: float
    reason: str
    cbf_score: float | None = None
    cf_score: float | None = None

    def to_dict(self) -> dict:
        return {
            "productId": int(self.product_id),
            "score": round(float(self.score), 3),
            "reason": self.reason,
            "cbfScore": None if self.cbf_score is None else round(float(self.cbf_score), 3),
            "cfScore": None if self.cf_score is None else round(float(self.cf_score), 3),
        }


@dataclass
class Model:
    items: pd.DataFrame                 # thuộc tính sản phẩm đã làm giàu, index = product_id
    vectors: np.ndarray                 # v_i đã chuẩn hoá độ dài (để cosine = tích vô hướng)
    index: dict[int, int]               # product_id → dòng trong vectors / item_factors
    item_factors: np.ndarray            # Y của ALS
    popularity: np.ndarray              # Σ_u r(u,i)
    co_purchase: dict[int, list[tuple[int, float, float]]]  # i → [(j, confidence, lift)]: cùng một đơn
    relations: pd.DataFrame
    trained_at: datetime
    stats: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)  # tham số ALS + half_life_days đã dùng khi học (fold-in dùng lại)
    co_buyers: dict = field(default_factory=dict)  # i → [(j, confidence, lift)]: khách mua i cũng mua j (khác danh mục)
    needs: dict = field(default_factory=dict)          # need_id → (category_id, tên nhu cầu): bảng hỏi của khách mới
    product_needs: dict = field(default_factory=dict)  # dòng sản phẩm → frozenset(need_id) sản phẩm đáp ứng

    def param(self, key: str):
        """Tham số lúc học; mô hình lưu trước khi có `params` → giá trị trong config."""
        defaults = {"factors": config.ALS_FACTORS, "regularization": config.ALS_REGULARIZATION,
                    "confidence": config.ALS_CONFIDENCE, "iterations": config.ALS_ITERATIONS,
                    "half_life_days": config.HALF_LIFE_DAYS}
        return getattr(self, "params", {}).get(key, defaults[key])

    @property
    def valid(self) -> np.ndarray:
        """3.5.5 c: chỉ sản phẩm đang bán và có giá (giống CartMapper.isPurchasable ở backend)."""
        return (self.items["is_active"].to_numpy(bool)) & (self.items["price"].to_numpy(float) > 0)


@dataclass(frozen=True)
class _ParsedRequirements:
    category_ids: frozenset[int] = frozenset()
    brand_ids: frozenset[int] = frozenset()
    need_ids: frozenset[int] = frozenset()
    min_price: float | None = None
    max_price: float | None = None
    min_features: tuple[tuple[str, float, str], ...] = ()
    operating_system: str | None = None
    price_levels: frozenset[str] = frozenset()
    cpu_models: tuple[str, ...] = ()
    gpu_models: tuple[str, ...] = ()


_MONEY = r"(\d+(?:[.,]\d+)?)\s*(triệu|tr|m|nghìn|ngàn|k|đồng|đ)?"
_NEED_ALIASES = {
    ("choi game", "gaming", "game"): ("game",),
    ("chup anh", "quay phim", "nhiep anh", "chinh anh"): ("chup anh", "quay phim", "do hoa"),
    ("do hoa", "thiet ke", "edit video"): ("do hoa",),
    ("hoc", "hoc tap", "van phong", "sinh vien", "lam viec"): ("hoc tap", "van phong"),
}
_OPERATING_SYSTEMS = {
    "macos": ("macos", "mac os"),
    "windows": ("windows",),
    "linux": ("linux", "ubuntu", "fedora", "debian"),
    "chrome os": ("chrome os", "chromeos"),
}
_TEXT_PRICE_LEVELS = {
    "Thấp": ("pho thong", "gia re", "binh dan"),
    "Trung": ("tam trung",),
    "Cao": ("cao cap", "cao-cap", "flagship", "premium"),
}
_CPU_PATTERNS = (
    r"\b(?:intel\s+)?core\s+ultra\s+[579](?:[-\s]?\d{3,5}[a-z]{0,2})?\b",
    r"\b(?:intel\s+)?(?:core\s*)?i[3579](?:[-\s]?\d{3,5}[a-z]{0,2})?\b",
    r"\b(?:amd\s+)?ryzen\s+[3579](?:[-\s]?\d{4}[a-z]{0,2})?\b",
    r"\b(?:apple\s+)?m[1-5](?:\s+(?:pro|max|ultra))?\b",
)
_GPU_PATTERNS = (
    r"\b(?:(?:nvidia\s+)?(?:geforce\s+)?)rtx\s*\d{3,4}(?:\s*(?:ti|super))?\b",
    r"\b(?:(?:nvidia\s+)?(?:geforce\s+)?)gtx\s*\d{3,4}(?:\s*(?:ti|super))?\b",
    r"\b(?:amd\s+)?radeon\s*(?:rx\s*)?\d{3,4}[a-z]?\b",
    r"\b(?:intel\s+)?arc\s+[ab]\d{3}[a-z]?\b",
)
_REQUIREMENT_FILLER_WORDS = {
    "toi", "minh", "muon", "can", "tim", "mua", "chon", "chiec", "may", "san", "pham", "chi", "thoi",
    "hang", "thuong", "hieu", "loai", "gia", "ngan", "sach", "duoi", "tren", "toi", "da",
    "thieu", "it", "nhat", "khong", "qua", "den", "tu", "tam", "cao", "cap", "pho", "thong",
    "binh", "dan", "flagship", "premium", "laptop", "notebook", "dien", "thoai", "phu", "kien",
    "tinh", "bang", "he", "dieu", "hanh", "chay", "dung", "de", "su", "va", "hoac", "voi",
    "nhe", "nha", "la", "co", "ram", "gb", "tb", "ssd", "bo", "nho", "luu", "tru", "o",
    "cung", "man", "hinh", "inch", "camera", "anh", "do", "phan", "giai", "mp", "cpu", "gpu",
    "chip", "card", "do", "hoa", "intel", "amd", "nvidia", "geforce", "radeon", "graphics",
    "processor", "he", "die", "hdh", "os", "hoc", "tap", "van", "phong", "sinh", "vien", "lam",
    "viec", "choi", "game", "gaming", "chup", "quay", "phim", "nhiep", "chinh", "edit", "video",
    "macos", "windows", "linux", "ubuntu", "fedora", "debian", "chromeos", "trieu", "tr", "m",
    "nghin", "ngan", "k", "dong", "d", "hz", "mhz", "ghz",
}


def _normalize_preference_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _normalize_spec_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _normalize_preference_text(value)).strip()


def _contains_phrase(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text))


def _spec_string(value: object) -> str:
    return "" if pd.isna(value) else str(value)


def _numeric_closeness(values: np.ndarray, anchor: float, scale_values: np.ndarray) -> np.ndarray:
    finite = scale_values[np.isfinite(scale_values)]
    if finite.size == 0:
        return np.full(len(values), 0.5)
    span = finite.max() - finite.min()
    if span == 0:
        return (values == anchor).astype(float)
    return np.clip(1 - np.abs(values - anchor) / span, 0, 1)


def _compare_cpu_specs(anchor: str, candidate: str) -> int | None:
    """Compare only identical CPU descriptions or Apple chips of the same family and tier."""
    left, right = _normalize_spec_text(anchor), _normalize_spec_text(candidate)
    if not left or not right:
        return None
    if left == right:
        return 0

    pattern = re.compile(r"\bapple\s+([am])\s*(\d+)\s*(pro|max|ultra)?\b")
    anchor_models, candidate_models = pattern.findall(left), pattern.findall(right)
    if len(anchor_models) != 1 or len(candidate_models) != 1:
        return None
    anchor_family, anchor_generation, anchor_tier = anchor_models[0]
    candidate_family, candidate_generation, candidate_tier = candidate_models[0]
    if (anchor_family, anchor_tier) != (candidate_family, candidate_tier):
        return None
    return (int(candidate_generation) > int(anchor_generation)) - (
        int(candidate_generation) < int(anchor_generation)
    )


def _compare_gpu_specs(anchor: str, candidate: str) -> int | None:
    """Compare identical GPU descriptions or RTX/GTX tiers within the same generation."""
    left, right = _normalize_spec_text(anchor), _normalize_spec_text(candidate)
    if not left or not right:
        return None
    if left == right:
        return 0

    pattern = re.compile(r"\b(rtx|gtx)\s*(\d{4})\s*(ti|super)?\b")
    anchor_models, candidate_models = pattern.findall(left), pattern.findall(right)
    if len(anchor_models) != 1 or len(candidate_models) != 1:
        return None
    anchor_series, anchor_model, anchor_variant = anchor_models[0]
    candidate_series, candidate_model, candidate_variant = candidate_models[0]
    anchor_model, candidate_model = int(anchor_model), int(candidate_model)
    if anchor_series != candidate_series or anchor_model // 100 != candidate_model // 100:
        return None
    if anchor_model % 100 == candidate_model % 100 and anchor_variant != candidate_variant:
        return None
    anchor_rank = (anchor_model % 100, anchor_variant)
    candidate_rank = (candidate_model % 100, candidate_variant)
    if anchor_rank == candidate_rank:
        return 0
    return 1 if candidate_rank > anchor_rank else -1


def _similarity_cpu_specs(anchor: str, candidate: str) -> float:
    left, right = _normalize_spec_text(anchor), _normalize_spec_text(candidate)
    if not left or not right:
        return 0.5
    if left == right:
        return 1.0

    apple_pattern = re.compile(r"\bapple\s+([am])\s*(\d+)\s*(pro|max|ultra)?\b")
    anchor_apple, candidate_apple = apple_pattern.findall(left), apple_pattern.findall(right)
    if len(anchor_apple) == 1 and len(candidate_apple) == 1:
        family_a, generation_a, tier_a = anchor_apple[0]
        family_b, generation_b, tier_b = candidate_apple[0]
        if (family_a, tier_a) == (family_b, tier_b):
            return max(0.0, 1 - 0.15 * abs(int(generation_a) - int(generation_b)))

    family_patterns = (
        (r"\bamd\s+ryzen\s+([3579])\b", "amd ryzen"),
        (r"\bintel\s+core\s+ultra\s+([579])\b", "intel core ultra"),
        (r"\bintel\s+core\s+i([3579])\b", "intel core"),
    )
    for pattern, family in family_patterns:
        anchor_match, candidate_match = re.search(pattern, left), re.search(pattern, right)
        if anchor_match and candidate_match:
            return 0.75 if anchor_match.group(1) == candidate_match.group(1) and family in left and family in right else 0.25
    return 0.25


def _similarity_gpu_specs(anchor: str, candidate: str) -> float:
    left, right = _normalize_spec_text(anchor), _normalize_spec_text(candidate)
    if not left or not right:
        return 0.5
    if left == right:
        return 1.0

    pattern = re.compile(r"\b(rtx|gtx)\s*(\d{4})\s*(ti|super)?\b")
    anchor_models, candidate_models = pattern.findall(left), pattern.findall(right)
    if len(anchor_models) == 1 and len(candidate_models) == 1:
        series_a, model_a, variant_a = anchor_models[0]
        series_b, model_b, variant_b = candidate_models[0]
        model_a, model_b = int(model_a), int(model_b)
        if series_a == series_b and model_a // 100 == model_b // 100:
            tier_difference = abs(model_a % 100 - model_b % 100)
            if tier_difference == 0:
                return 0.9 if variant_a != variant_b else 0.95
            return max(0.0, 1 - tier_difference / 60)
        return 0.25
    if "intel arc" in left and "intel arc" in right:
        return 0.6
    if "radeon" in left and "radeon" in right:
        return 0.6
    return 0.25


def _money_value(amount: str, unit: str) -> float:
    value = float(amount.replace(",", "."))
    if unit in {"trieu", "tr", "m"}:
        return value * 1_000_000
    if unit in {"nghin", "ngan", "k"}:
        return value * 1_000
    if unit in {"dong", "d"} or value >= 100_000:
        return value
    return value * 1_000_000


def _model_mentions(query: str, patterns: tuple[str, ...]) -> tuple[str, ...]:
    mentions = []
    for pattern in patterns:
        for match in re.finditer(pattern, query):
            mention = _normalize_spec_text(match.group())
            if mention not in mentions:
                mentions.append(mention)
    return tuple(mentions)


def _parse_custom_requirements(text: str, model: Model) -> _ParsedRequirements:
    query = _normalize_preference_text(text)
    if not query:
        return _ParsedRequirements()

    categories = set()
    for category_id, category_name in model.items[["category_id", "category"]].drop_duplicates().itertuples(
            index=False, name=None):
        normalized = _normalize_preference_text(str(category_name).strip())
        if normalized and normalized != "nan" and _contains_phrase(query, normalized):
            categories.add(int(category_id))

    brands = set()
    for brand_id, brand_name in model.items[["brand_id", "brand"]].drop_duplicates().itertuples(index=False, name=None):
        normalized = _normalize_preference_text(str(brand_name).strip())
        if normalized and normalized != "unknown" and _contains_phrase(query, normalized):
            brands.add(int(brand_id))

    parsed_needs = set()
    normalized_needs = {
        need_id: _normalize_preference_text(name)
        for need_id, (_, name) in model.needs.items()
    }
    for need_id, name in normalized_needs.items():
        if _contains_phrase(query, name):
            parsed_needs.add(need_id)
    for aliases, markers in _NEED_ALIASES.items():
        if any(_contains_phrase(query, alias) for alias in aliases):
            parsed_needs.update(need_id for need_id, name in normalized_needs.items()
                                if any(marker in name for marker in markers))

    min_price = max_price = None
    range_match = re.search(
        rf"(?:tu|tren)\s*{_MONEY}\s*(?:den|toi|-)\s*{_MONEY}", query
    )
    if range_match:
        min_price = _money_value(range_match.group(1), range_match.group(2) or "")
        max_price = _money_value(range_match.group(3), range_match.group(4) or "")
    else:
        max_match = re.search(rf"(?:duoi|toi da|khong qua|<=|<)\s*{_MONEY}", query)
        min_match = re.search(rf"(?:tren|toi thieu|it nhat|>=|>)\s*{_MONEY}", query)
        if max_match:
            max_price = _money_value(max_match.group(1), max_match.group(2) or "")
        if min_match:
            min_price = _money_value(min_match.group(1), min_match.group(2) or "")

    features: list[tuple[str, float, str]] = []
    ram_patterns = (
        r"\bram\s*(?:tu|toi thieu|it nhat)?\s*(\d+(?:[.,]\d+)?)\s*gb\b",
        r"\b(\d+(?:[.,]\d+)?)\s*gb\s*ram\b",
    )
    for pattern in ram_patterns:
        match = re.search(pattern, query)
        if match:
            value = float(match.group(1).replace(",", "."))
            features.append(("ram_gb_raw", value, f"RAM ≥ {value:g}GB"))
            break

    operating_system = next(
        (name for name, aliases in _OPERATING_SYSTEMS.items()
         if any(_contains_phrase(query, alias) for alias in aliases)),
        None,
    )
    price_levels = frozenset(
        level for level, aliases in _TEXT_PRICE_LEVELS.items()
        if any(_contains_phrase(query, alias) for alias in aliases)
    )

    storage_match = re.search(
        r"(?:bo nho|luu tru|ssd|o cung)\s*(?:tu|toi thieu|it nhat)?\s*"
        r"(\d+(?:[.,]\d+)?)\s*(tb|gb)\b",
        query,
    )
    if storage_match:
        value = float(storage_match.group(1).replace(",", "."))
        unit = storage_match.group(2)
        if unit == "tb":
            value *= 1024
        features.append(("storage_gb_raw", value,
                         f"bộ nhớ ≥ {value / 1024:g}TB" if unit == "tb" else f"bộ nhớ ≥ {value:g}GB"))

    screen_match = re.search(r"(?:man hinh\s*)?(\d+(?:[.,]\d+)?)\s*(?:inch|\")", query)
    if screen_match:
        value = float(screen_match.group(1).replace(",", "."))
        features.append(("screen_inch_raw", value, f"màn hình ≥ {value:g} inch"))

    camera_match = re.search(r"(?:camera|may anh|do phan giai)\s*(?:tu|toi thieu|it nhat)?\s*(\d+(?:[.,]\d+)?)\s*mp\b",
                             query)
    if camera_match:
        value = float(camera_match.group(1).replace(",", "."))
        features.append(("camera_mp_raw", value, f"camera ≥ {value:g}MP"))

    return _ParsedRequirements(
        category_ids=frozenset(categories),
        brand_ids=frozenset(brands),
        need_ids=frozenset(parsed_needs),
        min_price=min_price,
        max_price=max_price,
        min_features=tuple(features),
        operating_system=operating_system,
        price_levels=price_levels,
        cpu_models=_model_mentions(query, _CPU_PATTERNS),
        gpu_models=_model_mentions(query, _GPU_PATTERNS),
    )


def _recognized_requirement_labels(parsed: _ParsedRequirements, model: Model) -> list[str]:
    labels = []
    items = model.items
    if parsed.category_ids:
        categories = items.loc[items["category_id"].isin(parsed.category_ids), "category"].dropna().astype(str)
        labels.extend(f"Danh mục: {name}" for name in categories.drop_duplicates())
    if parsed.brand_ids:
        brands = items.loc[items["brand_id"].isin(parsed.brand_ids), "brand"].dropna().astype(str)
        labels.extend(f"Hãng: {name}" for name in brands.drop_duplicates())
    for need_id in sorted(parsed.need_ids):
        if need_id in model.needs:
            labels.append(f"Nhu cầu: {model.needs[need_id][1]}")
    if parsed.min_price is not None or parsed.max_price is not None:
        lower = f"{parsed.min_price / 1_000_000:g} triệu" if parsed.min_price is not None else "0"
        upper = f"{parsed.max_price / 1_000_000:g} triệu" if parsed.max_price is not None else "không giới hạn"
        labels.append(f"Ngân sách: {lower} – {upper}")
    labels.extend(label for _, _, label in parsed.min_features)
    if parsed.operating_system:
        labels.append(f"Hệ điều hành: {parsed.operating_system}")
    labels.extend(f"Tầm giá: {level.lower()}" for level in sorted(parsed.price_levels))
    labels.extend(f"CPU: {model_name}" for model_name in parsed.cpu_models)
    labels.extend(f"GPU: {model_name}" for model_name in parsed.gpu_models)
    return list(dict.fromkeys(labels))


def _unrecognized_requirement_parts(text: str, parsed: _ParsedRequirements, model: Model) -> list[str]:
    query = _normalize_preference_text(text)
    covered = [False] * len(query)

    def cover(match: re.Match) -> None:
        covered[match.start():match.end()] = [True] * (match.end() - match.start())

    def cover_phrases(phrases) -> None:
        for phrase in phrases:
            normalized = _normalize_preference_text(str(phrase).strip())
            if not normalized:
                continue
            pattern = rf"(?<![a-z0-9]){re.escape(normalized)}(?![a-z0-9])"
            for match in re.finditer(pattern, query):
                cover(match)

    if parsed.category_ids:
        cover_phrases(model.items.loc[model.items["category_id"].isin(parsed.category_ids), "category"].dropna().unique())
    if parsed.brand_ids:
        cover_phrases(model.items.loc[model.items["brand_id"].isin(parsed.brand_ids), "brand"].dropna().unique())
    if parsed.need_ids:
        cover_phrases(model.needs[need_id][1] for need_id in parsed.need_ids if need_id in model.needs)
        for aliases, markers in _NEED_ALIASES.items():
            if any(need_id in parsed.need_ids and any(marker in _normalize_preference_text(model.needs[need_id][1])
                                                       for marker in markers)
                   for need_id in model.needs):
                cover_phrases(aliases)
    if parsed.operating_system:
        cover_phrases(_OPERATING_SYSTEMS[parsed.operating_system])
    for level in parsed.price_levels:
        cover_phrases(_TEXT_PRICE_LEVELS[level])

    range_pattern = rf"(?:tu|tren)\s*{_MONEY}\s*(?:den|toi|-)\s*{_MONEY}"
    range_match = re.search(range_pattern, query)
    if range_match and (parsed.min_price is not None or parsed.max_price is not None):
        cover(range_match)
    elif parsed.min_price is not None or parsed.max_price is not None:
        for pattern in (rf"(?:duoi|toi da|khong qua|<=|<)\s*{_MONEY}",
                        rf"(?:tren|toi thieu|it nhat|>=|>)\s*{_MONEY}"):
            match = re.search(pattern, query)
            if match:
                cover(match)

    feature_patterns = {
        "ram_gb_raw": (r"\bram\s*(?:tu|toi thieu|it nhat)?\s*\d+(?:[.,]\d+)?\s*gb\b",
                       r"\b\d+(?:[.,]\d+)?\s*gb\s*ram\b"),
        "storage_gb_raw": (r"(?:bo nho|luu tru|ssd|o cung)\s*(?:tu|toi thieu|it nhat)?\s*"
                           r"\d+(?:[.,]\d+)?\s*(?:tb|gb)\b",),
        "screen_inch_raw": (r"(?:man hinh\s*)?\d+(?:[.,]\d+)?\s*(?:inch|\")",),
        "camera_mp_raw": (r"(?:camera|may anh|do phan giai)\s*(?:tu|toi thieu|it nhat)?\s*"
                          r"\d+(?:[.,]\d+)?\s*mp\b",),
    }
    for field, _, _ in parsed.min_features:
        for pattern in feature_patterns[field]:
            match = re.search(pattern, query)
            if match:
                cover(match)
                break

    if parsed.cpu_models:
        for pattern in _CPU_PATTERNS:
            for match in re.finditer(pattern, query):
                cover(match)
    if parsed.gpu_models:
        for pattern in _GPU_PATTERNS:
            for match in re.finditer(pattern, query):
                cover(match)

    unknown_tokens = []
    for match in re.finditer(r"[a-z0-9]+", query):
        if any(covered[match.start():match.end()]) or match.group() in _REQUIREMENT_FILLER_WORDS:
            continue
        unknown_tokens.append(match)

    parts = []
    for token in unknown_tokens:
        if parts and not any(covered[parts[-1][1]:token.start()]):
            parts[-1] = (parts[-1][0], token.end())
        else:
            parts.append((token.start(), token.end()))
    return list(dict.fromkeys(text[start:end].strip() for start, end in parts))


def analyze_custom_requirements(text: str, model: Model) -> dict:
    """Tách điều kiện đã hiểu khỏi các cụm chưa hỗ trợ để giao diện không âm thầm bỏ qua yêu cầu."""
    parsed = _parse_custom_requirements(text, model)
    recognized = _recognized_requirement_labels(parsed, model)
    unrecognized = _unrecognized_requirement_parts(text, parsed, model) if text.strip() else []
    if text.strip() and not recognized and not unrecognized:
        unrecognized = [text.strip()]
    return {
        "recognized": recognized,
        "unrecognized": unrecognized,
        "complete": bool(recognized) and not unrecognized,
    }


def seconds_until_retrain(trained_at: datetime, every_seconds: float, now: datetime | None = None) -> float:
    """Còn bao lâu nữa mô hình đủ `every_seconds` tuổi; 0 khi đã quá hạn (huấn luyện lại ngay)."""
    age = ((now or datetime.now()) - trained_at).total_seconds()
    return max(0.0, every_seconds - age)


def _unit_rows(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1, norms)


def _min_max(values: np.ndarray) -> np.ndarray:
    low, high = values.min(), values.max()
    return np.zeros_like(values) if high == low else (values - low) / (high - low)


def _co_purchase(baskets: pd.DataFrame, min_pairs: int = 2, min_confidence: float = 0.05):
    """3.5.6 b: confidence(i→j) = count(i,j)/count(i); lift = confidence / (count(j)/|O|); giữ lift > 1."""
    if baskets.empty:
        return {}
    orders = baskets.groupby("order_id")["product_id"].apply(lambda s: sorted(set(s)))
    total = len(orders)
    single, pair = Counter(), Counter()
    for products in orders:
        single.update(products)
        pair.update(combinations(products, 2))
    result: dict[int, list] = {}
    for (i, j), together in pair.items():
        if together < min_pairs:
            continue
        for a, b in ((i, j), (j, i)):
            confidence = together / single[a]
            lift = confidence / (single[b] / total)
            if lift > 1 and confidence >= min_confidence:
                result.setdefault(a, []).append((b, confidence, lift))
    return result


BUYER_TYPES = ("ADD_TO_CART", "PURCHASE")


def _co_buyers(interactions: pd.DataFrame, items: pd.DataFrame, index: dict[int, int], min_buyers: int = 2,
               top: int = 20) -> dict[int, list[tuple[int, float, float]]]:
    """
    3.5.6 b: "khách mua A cũng mua B" (item-to-item, Linden và cộng sự 2003). Đếm theo từng khách trên toàn bộ lịch sử
    thêm giỏ / mua, không cần cùng một đơn: confidence(i→j) = số khách có cả i và j / số khách có i;
    lift = confidence / (số khách có j / số khách). Chỉ giữ j khác danh mục với i (đồ đi kèm, không phải sản phẩm
    thay thế), ít nhất `min_buyers` khách chung và lift > 1; mỗi i giữ `top` cặp confidence cao nhất.
    """
    bought = interactions[interactions["interaction_type"].isin(BUYER_TYPES)]
    bought = bought[bought["product_id"].isin(index.keys())][["user_id", "product_id"]].drop_duplicates()
    if bought.empty:
        return {}
    users = {u: row for row, u in enumerate(bought["user_id"].unique())}
    matrix = csr_matrix((np.ones(len(bought)), (bought["user_id"].map(users).to_numpy(int),
                                                 bought["product_id"].map(index).to_numpy(int))),
                        shape=(len(users), len(index)))
    together = (matrix.T @ matrix).tocsr()
    together.setdiag(0)
    together.eliminate_zeros()
    buyers = np.asarray(matrix.sum(axis=0)).ravel()
    category = items["category_id"].to_numpy()
    ids = items.index.to_numpy()
    result: dict[int, list] = {}
    for i in np.flatnonzero(buyers):
        start, end = together.indptr[i], together.indptr[i + 1]
        partners, counts = together.indices[start:end], together.data[start:end]
        keep = (counts >= min_buyers) & (category[partners] != category[i])
        if not keep.any():
            continue
        partners, counts = partners[keep], counts[keep]
        confidence = counts / buyers[i]
        lift = confidence / (buyers[partners] / len(users))
        keep = lift > 1
        order = np.argsort(-confidence[keep], kind="stable")[:top]
        result[int(ids[i])] = [(int(ids[j]), float(c), float(v))
                               for j, c, v in zip(partners[keep][order], confidence[keep][order], lift[keep][order])]
    return result


def _needs(frame: pd.DataFrame, index: dict[int, int]) -> tuple[dict, dict]:
    """(need_id → (category_id, tên), dòng sản phẩm → frozenset(need_id)) từ bảng của data.load_needs."""
    needs = {int(row.need_id): (int(row.category_id), str(row.name))
             for row in frame.drop_duplicates("need_id").itertuples()}
    pairs = frame.dropna(subset=["product_id"])
    product_needs: dict[int, set] = {}
    for pid, need in zip(pairs["product_id"].astype(int), pairs["need_id"].astype(int)):
        if pid in index:
            product_needs.setdefault(index[pid], set()).add(need)
    return needs, {row: frozenset(values) for row, values in product_needs.items()}


def train_model(load_interactions=data.load_interactions, load_baskets=data.load_order_baskets,
                params: dict | None = None, now=None, load_needs=None) -> Model:
    """
    load_interactions / load_baskets: nguồn hành vi và đơn hàng (mặc định cả database; đánh giá offline truyền phần
    huấn luyện). params: factors, regularization, confidence, iterations, half_life_days (thiếu → config).
    now: mốc tính tuổi hành vi khi giảm dần trọng số (mặc định lúc học).
    load_needs: nhu cầu của sản phẩm cho bảng hỏi (mặc định data.load_needs).
    """
    started = datetime.now()
    params = {"factors": config.ALS_FACTORS, "regularization": config.ALS_REGULARIZATION,
              "confidence": config.ALS_CONFIDENCE, "iterations": config.ALS_ITERATIONS,
              "half_life_days": config.HALF_LIFE_DAYS, **(params or {})}
    products = data.load_products()
    if "brand_id" not in products:          # nguồn ngoài (scripts/eval_amazon.py) không có mã hãng
        products["brand_id"] = 0
    specs = data.load_specs()
    items, vectors = build_item_features(products, specs)
    raw = extract_numeric_specs(products, specs)
    for feature in NUMERIC_FEATURES:
        items[feature + "_raw"] = raw[feature]
    index = {int(pid): row for row, pid in enumerate(items.index)}
    needs, product_needs = _needs((load_needs or data.load_needs)(), index)

    interactions = load_interactions()
    scores = interaction_scores(interactions, params["half_life_days"], now)
    scores = scores[scores["product_id"].isin(index.keys())]
    users = {int(u): row for row, u in enumerate(sorted(scores["user_id"].unique()))}
    matrix = csr_matrix(
        (scores["r"].to_numpy(float),
         (scores["user_id"].map(users).to_numpy(int), scores["product_id"].map(index).to_numpy(int))),
        shape=(len(users), len(index)))
    if matrix.nnz:
        _, item_factors = als.train(matrix, params["factors"], params["regularization"], params["confidence"],
                                    params["iterations"])
    else:
        item_factors = np.zeros((len(index), params["factors"]))

    model = Model(
        items=items,
        vectors=_unit_rows(vectors),
        index=index,
        item_factors=item_factors,
        popularity=np.asarray(matrix.sum(axis=0)).ravel(),
        co_purchase=_co_purchase(load_baskets()),
        co_buyers=_co_buyers(interactions, items, index),
        relations=data.load_relations(),
        trained_at=datetime.now(),
        params=params,
        needs=needs,
        product_needs=product_needs,
    )
    model.stats = {
        "products": len(index), "users": len(users), "interactions": int(matrix.nnz),
        "features": int(vectors.shape[1]), "co_purchase_items": len(model.co_purchase),
        "co_buyer_items": len(model.co_buyers),
        "relations": len(model.relations), "seconds": round((datetime.now() - started).total_seconds(), 1),
    }
    log.info("Recommender trained: %s", model.stats)
    return model


class Recommender:
    """Giữ mô hình đã huấn luyện trong bộ nhớ; train() thay mô hình mới một cách an toàn giữa các request."""

    def __init__(self, load_interactions=data.load_interactions, now=None):
        """now: mốc tính tuổi hành vi của khách (đánh giá offline: cuối phần học; mặc định: lúc gợi ý)."""
        self._load_interactions = load_interactions
        self._now = now
        self._model: Model | None = None
        self._lock = threading.Lock()
        self._model_columns = None      # (mô hình, đời máy của phụ kiện theo đời máy, đời máy của thiết bị)

    # ---------- huấn luyện / nạp ----------

    def load_or_train(self) -> None:
        path = config.MODEL_DIR / MODEL_FILE
        if path.exists():
            with path.open("rb") as f:
                self._model = pickle.load(f)
            log.info("Recommender loaded from %s (trained %s)", path, self._model.trained_at)
            required_columns = {"brand_id", "operating_system", "cpu_specs", "gpu_specs"}
            if (not hasattr(self._model, "product_needs")
                    or not required_columns.issubset(self._model.items.columns)):
                log.info("Model file lacks questionnaire or specification data: retraining")
                self.train()
        else:
            self.train()

    def train(self) -> dict:
        model = train_model()
        config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
        with (config.MODEL_DIR / MODEL_FILE).open("wb") as f:
            pickle.dump(model, f)
        with self._lock:
            self._model = model
        return {"trainedAt": model.trained_at.isoformat(timespec="seconds"), **model.stats}

    @property
    def model(self) -> Model:
        if self._model is None:
            raise RuntimeError("Recommender is not trained yet")
        return self._model

    # ---------- điểm của một người dùng ----------

    def _user_state(self, user_id: int | None):
        """(dòng sản phẩm đã tương tác, r(u,i) tương ứng, tổng số lượt tương tác); None nếu chưa có."""
        if user_id is None:
            return None
        m = self.model
        interactions = self._load_interactions(user_id)
        interactions = interactions[interactions["product_id"].isin(m.index.keys())]
        if interactions.empty:
            return None
        scores = interaction_scores(interactions, m.param("half_life_days"), self._now)
        rows = scores["product_id"].map(m.index).to_numpy(int)
        return rows, scores["r"].to_numpy(float), int(interactions["n"].sum())

    def _cbf_cf(self, state, cold_start_k: int | None = None):
        """
        Score_CBF = cos(p_u, v_i); Score_CF = x_uᵀ y_i (None khi chưa đủ k tương tác hoặc ALS chưa có dữ liệu).
        cold_start_k: ngưỡng k (mặc định config.COLD_START_K); đánh giá offline truyền giá trị khác để thử nhiều ngưỡng
        mà không đổi cấu hình chung đang phục vụ khách.
        """
        m = self.model
        rows, r, count = state
        k = config.COLD_START_K if cold_start_k is None else cold_start_k
        profile = (r[:, None] * m.vectors[rows]).sum(axis=0) / r.sum()
        cbf = m.vectors @ (profile / (np.linalg.norm(profile) or 1))
        cf = None
        if count >= k and np.any(m.item_factors[rows]):
            x_u = als.fold_in(m.item_factors, rows, r, m.param("confidence"), m.param("regularization"))
            cf = m.item_factors @ x_u
        return cbf, cf

    def _hybrid(self, cbf, cf, candidates: np.ndarray, alpha: float):
        """3.5.5 b: chuẩn hoá Min-Max trên tập ứng viên rồi Score = α·S'_CBF + (1 − α)·S'_CF."""
        s_cbf = _min_max(cbf[candidates])
        if cf is None:
            return s_cbf, s_cbf, None
        s_cf = _min_max(cf[candidates])
        return alpha * s_cbf + (1 - alpha) * s_cf, s_cbf, s_cf

    def _rank(self, candidates: np.ndarray, score: np.ndarray, prior: tuple | None = None) -> np.ndarray:
        """
        3.5.5 d: điểm giảm dần; bằng điểm thì ưu tiên phổ biến hơn, rồi cập nhật gần đây hơn.
        prior: các cột (theo dòng sản phẩm, cột đầu quan trọng nhất) thay cho độ phổ biến khi bằng điểm.
        """
        m = self.model
        updated = m.items["updated_at"].to_numpy("datetime64[s]")[candidates].astype(float)
        prior = (m.popularity,) if prior is None else prior
        return np.lexsort((-updated, *[-np.asarray(p, float)[candidates] for p in reversed(prior)],
                           -np.round(score, 6)))

    def _mmr(self, candidates: np.ndarray, score: np.ndarray, n: int, lam: float,
             prior: tuple | None = None) -> np.ndarray:
        """
        Maximal Marginal Relevance: chọn lần lượt j = argmax [λ·Score(j) − (1 − λ)·max_{k đã chọn} cos(v_j, v_k)].
        Score (Hybrid, trong [0, 1]) và cosine (vector thuộc tính không âm, trong [0, 1]) cùng thang. λ = 1 → giống
        _rank; bằng nhau thì giữ thứ tự của _rank. Trả về vị trí trong `candidates` như _rank.
        """
        order = self._rank(candidates, score, prior)
        if lam >= 1 or len(order) <= 1:
            return order[:n]
        vectors = self.model.vectors[candidates[order]]
        relevance = score[order]
        closest = np.zeros(len(order))              # max cosine tới các sản phẩm đã chọn
        available = np.ones(len(order), bool)
        picked = []
        for _ in range(min(n, len(order))):
            best = int(np.argmax(np.where(available, lam * relevance - (1 - lam) * closest, -np.inf)))
            picked.append(best)
            available[best] = False
            closest = np.maximum(closest, vectors @ vectors[best])
        return order[picked]

    # ---------- khuyến nghị cá nhân hoá ----------

    def recommend(self, user_id: int | None, n: int = 8, exclude: list[int] | None = None,
                  alpha: float | None = None, preferences: Preferences | None = None) -> list[Recommendation]:
        """Danh sách hiển thị cho khách (xem personal)."""
        return self.personal(user_id, n, exclude, alpha, preferences)[0]

    def personal(self, user_id: int | None, n: int = 8, exclude: list[int] | None = None,
                 alpha: float | None = None, preferences: Preferences | None = None) -> tuple[list[Recommendation], str]:
        """
        Danh sách "Dành cho bạn" và căn cứ của nó:
          BEHAVIOR: khách đã có hành vi → như recommend_alphas, thêm bộ lọc phụ kiện theo đời máy;
          PREFERENCES: khách chưa có hành vi nhưng đã trả lời bảng hỏi → from_preferences (không dùng hành vi của
            khách khác);
          POPULAR: chưa có cả hai → danh sách phổ biến (giao diện hiện bảng hỏi thay cho danh sách này).
        """
        state = self._user_state(user_id)
        if state is not None:
            return self._behavior_lists(state, n, [config.ALPHA if alpha is None else alpha], self._allowed(exclude),
                                        own_models_only=True)[0], BASIS_BEHAVIOR
        if preferences is not None and preferences.category_ids:
            result = self.from_preferences(preferences, n, exclude)
            if result or (preferences.custom_requirements or "").strip():
                return result, BASIS_PREFERENCES
        return self.popular(n, self._allowed(exclude)), BASIS_POPULAR

    def _allowed(self, exclude: list[int] | None) -> np.ndarray:
        """Sản phẩm được phép gợi ý: đang bán, có giá, không nằm trong exclude."""
        m = self.model
        allowed = m.valid.copy()
        for pid in exclude or []:
            if pid in m.index:
                allowed[m.index[pid]] = False
        return allowed

    def recommend_alphas(self, user_id: int | None, n: int, alphas: list[float],
                         exclude: list[int] | None = None, mmr_lambda: float | None = None,
                         cold_start_k: int | None = None, own_models_only: bool = False) -> list[list[Recommendation]]:
        """
        Một danh sách Top-N cho mỗi α: hồ sơ khách, điểm CBF / CF và tập ứng viên không phụ thuộc α nên chỉ tính
        một lần (đánh giá offline thử nhiều α trên cùng khách). mmr_lambda: λ của MMR (mặc định config.MMR_LAMBDA).
        own_models_only: bỏ ốp lưng, kính cường lực… của đời máy khách chưa quan tâm. Chỉ bật khi hiển thị
        (recommend); đánh giá offline không bật, nên số liệu đánh giá là của mô hình chưa có bộ lọc này.
        Khách chưa có hành vi → danh sách phổ biến (đánh giá offline không có câu trả lời bảng hỏi).
        """
        return self._behavior_lists(self._user_state(user_id), n, alphas, self._allowed(exclude), mmr_lambda,
                                    cold_start_k, own_models_only)

    def _behavior_lists(self, state, n: int, alphas: list[float], allowed: np.ndarray,
                        mmr_lambda: float | None = None, cold_start_k: int | None = None,
                        own_models_only: bool = False) -> list[list[Recommendation]]:
        mmr_lambda = config.MMR_LAMBDA if mmr_lambda is None else mmr_lambda
        m = self.model
        if state is None:
            popular = self.popular(n, allowed)
            return [popular for _ in alphas]

        rows, r, count = state
        # bỏ sản phẩm đã mua (3.5.5 a) và cả sản phẩm đã xem: danh sách "dành cho bạn" chỉ gồm sản phẩm mới với khách
        allowed[rows] = False
        if own_models_only:
            # đo 09/11: 144/2.302 khách được gợi ý ốp lưng iPhone 15 Pro dù chưa xem máy này (CF học từ độ phổ biến)
            allowed &= self._own_model_mask(rows)
        cbf, cf = self._cbf_cf(state, cold_start_k)

        # 3.5.5 a: K ứng viên tốt nhất từ mỗi mô hình (đã bỏ sản phẩm không hợp lệ / đã mua)
        def top_k(scores):
            masked = np.where(allowed, scores, -np.inf)
            k = min(config.CANDIDATES_K, int(allowed.sum()))
            return np.argpartition(-masked, k - 1)[:k] if k else np.array([], dtype=int)

        # mảng rỗng phải là số nguyên: union1d với [] (số thực) làm chỉ số thành float → IndexError khi chỉ có CBF
        candidates = np.union1d(top_k(cbf), top_k(cf) if cf is not None else np.array([], dtype=int))
        candidates = candidates[allowed[candidates]].astype(int)
        if candidates.size == 0:
            popular = self.popular(n, allowed)
            return [popular for _ in alphas]

        lists = []
        for alpha in alphas:
            alpha = 1.0 if cf is None else alpha        # ít dữ liệu → chỉ CBF
            score, s_cbf, s_cf = self._hybrid(cbf, cf, candidates, alpha)
            result = []
            for pos in self._mmr(candidates, score, n, mmr_lambda):
                row = candidates[pos]
                from_cf = s_cf is not None and (1 - alpha) * s_cf[pos] > alpha * s_cbf[pos]
                result.append(Recommendation(
                    m.items.index[row], score[pos], self._reason_personal(row, rows, r, from_cf),
                    s_cbf[pos], None if s_cf is None else s_cf[pos]))
            lists.append(result)
        log.debug("%d interactions, alphas=%s", count, alphas)
        return lists

    def _own_model_mask(self, rows: np.ndarray) -> np.ndarray:
        """False ở phụ kiện theo đời máy (ốp lưng, kính cường lực…) của đời máy khách chưa xem / mua; đời máy của khách
        lấy từ cả thiết bị lẫn phụ kiện đã tương tác ('iPhone 16 Plus 128GB', 'Ốp lưng iPhone 16 Plus' → iphone 16 plus)."""
        m = self.model
        if self._model_columns is None or self._model_columns[0] is not m:
            names = m.items["name"].astype(str).tolist()
            accessory = (m.items["category"].astype(str) == ACCESSORY_CATEGORY).tolist()
            fitted = [(phone_model(x) or "") if a and MODEL_SPECIFIC.search(x) else "" for x, a in zip(names, accessory)]
            device = ["" if a else (phone_model(x) or "") for x, a in zip(names, accessory)]
            self._model_columns = (m, np.array(fitted, dtype=object), np.array(device, dtype=object))
        _, fitted, device = self._model_columns
        owned = (set(device[rows]) | set(fitted[rows])) - {""}
        return (fitted == "") | np.isin(fitted, list(owned))

    def from_preferences(self, preferences: Preferences, n: int = 8,
                         exclude: list[int] | None = None) -> list[Recommendation]:
        """
        Gợi ý cold-start theo các lựa chọn và yêu cầu nhận diện được từ câu mô tả; không dùng hành vi khách khác.
        Yêu cầu nhận diện được trong mô tả là bộ lọc bắt buộc; checkbox vẫn là sở thích để xếp hạng. Sau khi lọc,
        xếp trước sản phẩm khớp nhiều tiêu chí hơn; khi khách chọn riêng một tầm giá, ưu tiên giá thực tế theo tầm giá
        (cao cấp: cao trước, phổ thông: thấp trước). MMR chỉ phân xử khi số tiêu chí, điểm và giá đều bằng nhau.
        """
        m = self.model
        items = m.items
        allowed = self._allowed(exclude) & self._own_model_mask(np.array([], dtype=int))
        category = items["category_id"].to_numpy()
        brand = items["brand_id"].to_numpy()
        segment = items["price_segment"].to_numpy()
        price = items["price"].to_numpy(float)
        prior = (items["rating"].to_numpy(float) if "rating" in items else np.zeros(len(items)),
                 items["review_count"].to_numpy(float) if "review_count" in items else np.zeros(len(items)))
        parsed = _parse_custom_requirements(preferences.custom_requirements, m)
        custom_text = preferences.custom_requirements.strip()
        analysis = analyze_custom_requirements(custom_text, m)
        if custom_text and not analysis["complete"]:
            return []

        brands = set(preferences.brand_ids) | set(parsed.brand_ids)
        levels = {PRICE_LEVELS[level] for level in preferences.price_levels if level in PRICE_LEVELS}
        price_order = (-1 if levels == {PRICE_LEVELS["HIGH"]}
                       else 1 if levels == {PRICE_LEVELS["LOW"]}
                       else 0)
        needs = {need for need in (*preferences.need_ids, *parsed.need_ids) if need in m.needs}
        custom_need_categories = {m.needs[need][0] for need in parsed.need_ids if need in m.needs}

        ranked: dict[int, list[list[tuple[int, float, str]]]] = {}
        for category_id in dict.fromkeys(preferences.category_ids):
            if parsed.category_ids and category_id not in parsed.category_ids:
                continue
            if parsed.need_ids and category_id not in custom_need_categories:
                continue
            rows = np.flatnonzero(allowed & (category == category_id))
            if rows.size == 0:
                continue
            brands_here = brands & set(brand[rows].tolist())
            needs_here = {need for need in needs if m.needs[need][0] == category_id}
            custom_needs_here = {need for need in parsed.need_ids
                                 if need in m.needs and m.needs[need][0] == category_id}
            hard_match = np.ones(rows.size, dtype=bool)
            if parsed.brand_ids:
                hard_match &= np.isin(brand[rows], list(parsed.brand_ids))
            matched = np.ones(rows.size)
            asked = 1
            criteria: list[np.ndarray] = []
            extra_matches = [[] for _ in rows]

            if brands_here:
                criteria.append(np.isin(brand[rows], list(brands_here)))
                asked += 1
            if levels:
                criteria.append(np.isin(segment[rows], list(levels)))
                asked += 1
            if needs_here:
                for need in sorted(needs_here):
                    need_match = np.array([need in m.product_needs.get(row, frozenset()) for row in rows])
                    criteria.append(need_match)
                    if need in custom_needs_here:
                        hard_match &= need_match
                asked += len(needs_here)

            if parsed.price_levels:
                level_match = np.isin(segment[rows], list(parsed.price_levels))
                criteria.append(level_match)
                hard_match &= level_match
                asked += 1
                for position in np.flatnonzero(level_match):
                    extra_matches[position].append("tầm giá " + ", ".join(sorted(parsed.price_levels)).lower())

            if parsed.min_price is not None or parsed.max_price is not None:
                budget_match = np.ones(rows.size, dtype=bool)
                if parsed.min_price is not None:
                    budget_match &= price[rows] >= parsed.min_price
                if parsed.max_price is not None:
                    budget_match &= price[rows] <= parsed.max_price
                criteria.append(budget_match)
                hard_match &= budget_match
                asked += 1
                label = "ngân sách"
                for position in np.flatnonzero(budget_match):
                    extra_matches[position].append(label)

            for field, threshold, label in parsed.min_features:
                if field not in items:
                    hard_match[:] = False
                    continue
                values = items[field].to_numpy(float)[rows]
                if not np.isfinite(values).any():
                    hard_match[:] = False
                    continue
                feature_match = np.isfinite(values) & (values >= threshold)
                criteria.append(feature_match)
                hard_match &= feature_match
                asked += 1
                for position in np.flatnonzero(feature_match):
                    extra_matches[position].append(label)

            if parsed.operating_system:
                if "operating_system" not in items:
                    hard_match[:] = False
                else:
                    os_values = items["operating_system"].fillna("").astype(str).to_numpy()[rows]
                    os_match = np.array([
                        _contains_phrase(_normalize_preference_text(value), parsed.operating_system)
                        for value in os_values
                    ])
                    criteria.append(os_match)
                    hard_match &= os_match
                    asked += 1
                    label = f"hệ điều hành {parsed.operating_system}"
                    for position in np.flatnonzero(os_match):
                        extra_matches[position].append(label)

            for field, models, label in (
                ("cpu_specs", parsed.cpu_models, "CPU"),
                ("gpu_specs", parsed.gpu_models, "GPU"),
            ):
                if not models:
                    continue
                if field not in items:
                    hard_match[:] = False
                    continue
                values = items[field].fillna("").astype(str).to_numpy()[rows]
                specification_match = np.array([
                    any(_contains_phrase(_normalize_spec_text(value), model_name)
                        for model_name in models)
                    for value in values
                ])
                criteria.append(specification_match)
                hard_match &= specification_match
                asked += 1
                label = f"{label} " + " / ".join(models)
                for position in np.flatnonzero(specification_match):
                    extra_matches[position].append(label)

            if not hard_match.any():
                continue
            rows = rows[hard_match]
            matched = matched[hard_match]
            criteria = [criterion[hard_match] for criterion in criteria]
            extra_matches = [matches for matches, keep in zip(extra_matches, hard_match) if keep]
            if criteria:
                matched += np.sum(np.column_stack(criteria), axis=1)
            score = matched / asked
            match_count = matched.astype(int)
            for count in np.unique(match_count)[::-1]:
                group = np.flatnonzero(match_count == count)
                by_price: dict[float, list[int]] = {}
                for position in group:
                    row = int(rows[position])
                    price_key = (-price[row] if price_order < 0
                                 else price[row] if price_order > 0
                                 else 0.0)
                    by_price.setdefault(float(price_key), []).append(int(position))

                category_list = []
                for price_key in sorted(by_price):
                    tied = np.array(by_price[price_key], dtype=int)
                    tie_rows = rows[tied]
                    order = self._mmr(tie_rows, score[tied], len(tied), config.MMR_LAMBDA, prior)
                    for tie_position in order:
                        position = tied[tie_position]
                        row = int(rows[position])
                        category_list.append((
                            row,
                            float(score[position]),
                            self._reason_preferences(
                                row, brands_here, levels, needs_here,
                                extra_matches[position],
                                (int(match_count[position]), asked) if custom_text else None,
                            ),
                        ))
                ranked.setdefault(int(count), []).append(category_list)

        result = []
        selected_by_category: Counter[int] = Counter()
        for count in sorted(ranked, reverse=True):
            category_lists = ranked[count]
            for position in range(n):
                entries = [rows[position] for rows in category_lists if position < len(rows)]
                entries.sort(key=lambda entry: (-entry[1],
                                                selected_by_category[int(category[entry[0]])]))
                for row, score, reason in entries:
                    if len(result) == n:
                        return result
                    result.append(Recommendation(items.index[row], score, reason))
                    selected_by_category[int(category[row])] += 1
        return result

    def analyze_requirements(self, text: str) -> dict:
        return analyze_custom_requirements(text, self.model)

    def preference_diagnostics(self, preferences: Preferences, exclude: list[int] | None = None) -> list[str]:
        """Counts remaining after each mandatory custom filter, for explaining an empty cold-start result."""
        m = self.model
        parsed = _parse_custom_requirements(preferences.custom_requirements, m)
        analysis = analyze_custom_requirements(preferences.custom_requirements, m)
        if preferences.custom_requirements.strip() and not analysis["complete"]:
            unsupported = ", ".join(analysis["unrecognized"])
            return [f"Chưa áp dụng yêu cầu vì chưa nhận diện được: {unsupported}"]

        allowed = self._allowed(exclude) & self._own_model_mask(np.array([], dtype=int))
        category_ids = list(preferences.category_ids)
        if category_ids:
            allowed &= np.isin(m.items["category_id"].to_numpy(), category_ids)
        rows = np.flatnonzero(allowed)
        diagnostics = [f"Danh mục đã chọn: còn {len(rows)} sản phẩm"]

        def apply(label: str, matches: np.ndarray) -> None:
            nonlocal rows
            previous = len(rows)
            rows = rows[np.asarray(matches, dtype=bool)]
            diagnostics.append(f"{label}: {previous} → {len(rows)} sản phẩm")

        if parsed.category_ids:
            apply("Danh mục trong mô tả", np.isin(
                m.items["category_id"].to_numpy()[rows], list(parsed.category_ids)))
        if parsed.brand_ids:
            brand_names = m.items.loc[m.items["brand_id"].isin(parsed.brand_ids), "brand"]
            brand_label = ", ".join(brand_names.dropna().astype(str).drop_duplicates())
            apply(f"Hãng: {brand_label}", np.isin(m.items["brand_id"].to_numpy()[rows], list(parsed.brand_ids)))
        for need_id in sorted(parsed.need_ids):
            if need_id in m.needs:
                apply(f"Nhu cầu: {m.needs[need_id][1]}", np.array([
                    need_id in m.product_needs.get(row, frozenset()) for row in rows
                ]))
        if parsed.price_levels:
            apply("Tầm giá: " + ", ".join(sorted(parsed.price_levels)).lower(),
                  np.isin(m.items["price_segment"].to_numpy()[rows], list(parsed.price_levels)))
        if parsed.min_price is not None or parsed.max_price is not None:
            prices = m.items["price"].to_numpy(float)[rows]
            price_match = np.ones(len(rows), dtype=bool)
            if parsed.min_price is not None:
                price_match &= prices >= parsed.min_price
            if parsed.max_price is not None:
                price_match &= prices <= parsed.max_price
            apply("Ngân sách", price_match)
        for field, threshold, label in parsed.min_features:
            if field not in m.items:
                apply(label, np.zeros(len(rows), dtype=bool))
                continue
            values = m.items[field].to_numpy(float)[rows]
            apply(label, np.isfinite(values) & (values >= threshold))
        if parsed.operating_system:
            values = m.items["operating_system"].fillna("").astype(str).to_numpy()[rows]
            apply(f"Hệ điều hành: {parsed.operating_system}", np.array([
                _contains_phrase(_normalize_preference_text(value), parsed.operating_system)
                for value in values
            ]))
        for field, models, label in (
            ("cpu_specs", parsed.cpu_models, "CPU"),
            ("gpu_specs", parsed.gpu_models, "GPU"),
        ):
            if models:
                if field not in m.items:
                    apply(label, np.zeros(len(rows), dtype=bool))
                    continue
                values = m.items[field].fillna("").astype(str).to_numpy()[rows]
                apply(f"{label}: {' / '.join(models)}", np.array([
                    any(_contains_phrase(_normalize_spec_text(value), model_name)
                        for model_name in models)
                    for value in values
                ]))
        return diagnostics

    def _reason_preferences(self, row: int, brands: set, levels: set, needs: set,
                            extra_matches: list[str] | None = None,
                            match_summary: tuple[int, int] | None = None) -> str:
        m = self.model
        items = m.items
        matched = []
        if items["brand_id"].iloc[row] in brands:
            matched.append(str(items["brand"].iloc[row]))
        segment = items["price_segment"].iloc[row]
        if segment in levels:
            matched.append(PRICE_LABELS[segment])
        for need in sorted(m.product_needs.get(row, frozenset()) & needs):
            matched.append(m.needs[need][1].lower())
        if matched:
            reason = "Hợp với lựa chọn của bạn: " + " · ".join(matched)
        else:
            reason = "Thuộc danh mục " + str(items["category"].iloc[row]) + " bạn quan tâm"
        if extra_matches:
            reason += " · " + " · ".join(dict.fromkeys(extra_matches))
        if match_summary:
            reason += f" · Khớp {match_summary[0]}/{match_summary[1]} tiêu chí"
        return reason

    def popular(self, n: int, allowed: np.ndarray | None = None) -> list[Recommendation]:
        """người dùng mới / chưa đăng nhập → sản phẩm phổ biến (Σ r cao nhất) + sản phẩm mới."""
        m = self.model
        allowed = m.valid if allowed is None else allowed
        # model files trained before 2026-10-17 still have the old TGDĐ column name
        column = "review_count" if "review_count" in m.items else "tgdd_review_count"
        reviews = m.items[column].to_numpy(float)
        rows = np.flatnonzero(allowed)
        by_popularity = rows[np.lexsort((-reviews[rows], -m.popularity[rows]))]
        created = m.items["created_at"].to_numpy("datetime64[s]").astype(float)
        by_new = rows[np.argsort(-created[rows], kind="stable")]

        n_new = max(1, n // 4)
        score = _min_max(np.log1p(m.popularity))
        picked, result = set(), []
        for row in by_popularity:
            if len(result) >= n - n_new:
                break
            picked.add(row)
            reason = "Được nhiều khách hàng quan tâm" if m.popularity[row] > 0 else "Sản phẩm nổi bật"
            result.append(Recommendation(m.items.index[row], score[row], reason))
        for row in by_new:
            if len(result) >= n:
                break
            if row not in picked:
                result.append(Recommendation(m.items.index[row], score[row], "Sản phẩm mới"))
        return result

    # ---------- sản phẩm tương tự (CBF giữa 2 sản phẩm) ----------

    def similar(self, product_id: int, n: int = 4,
                weights: SimilarWeights = SimilarWeights(),
                method: Literal["weighted", "cosine"] = "cosine") -> list[Recommendation]:
        m = self.model
        if product_id not in m.index:
            return []
        i = m.index[product_id]
        same_category = m.items["category_id"].to_numpy() == m.items["category_id"].iloc[i]
        candidates = np.flatnonzero(m.valid & same_category)
        candidates = self._same_accessory_kind(i, candidates[candidates != i])
        if method == "weighted":
            score = self._similar_scores(i, candidates, weights)
        elif method == "cosine":
            score = m.vectors[candidates] @ m.vectors[i]
        else:
            raise ValueError(f"Unknown similarity method: {method}")
        order = self._rank(candidates, score)[:n]
        return [Recommendation(m.items.index[candidates[p]], score[p],
                               self._reason_similar(candidates[p], i)) for p in order]

    def _similar_scores(self, anchor: int, candidates: np.ndarray,
                        weights: SimilarWeights = SimilarWeights()) -> np.ndarray:
        """Pairwise similarity without the constant same-category one-hot dominating the score."""
        items = self.model.items
        price = items["price_norm"].to_numpy(float)
        price_similarity = np.clip(1 - np.abs(price[candidates] - price[anchor]), 0, 1)

        brands = items["brand"].fillna("Unknown").astype(str).to_numpy()
        normalized_brands = np.array([brand.strip().casefold() for brand in brands])
        known_brand = (normalized_brands != "") & (normalized_brands != "unknown")
        brand_similarity = np.where(
            known_brand[candidates] & known_brand[anchor],
            (normalized_brands[candidates] == normalized_brands[anchor]).astype(float),
            0.5,
        )

        spec_total = np.zeros(len(candidates))
        spec_count = np.zeros(len(candidates))
        category_rows = items["category_id"].to_numpy() == items["category_id"].iloc[anchor]
        for feature in NUMERIC_FEATURES:
            raw_column = f"{feature}_raw"
            if raw_column not in items:
                continue
            raw = items[raw_column].to_numpy(float)
            category_values = raw[category_rows]
            if not np.isfinite(category_values).any():
                continue
            comparable = np.isfinite(raw[candidates]) & np.isfinite(raw[anchor])
            closeness = np.full(len(candidates), 0.5)
            closeness[comparable] = _numeric_closeness(
                raw[candidates][comparable], raw[anchor], category_values
            )
            spec_total += closeness
            spec_count += 1
        if str(items["category"].iloc[anchor]).strip().casefold() == "laptop":
            for field, similarity in (
                ("cpu_specs", _similarity_cpu_specs),
                ("gpu_specs", _similarity_gpu_specs),
            ):
                if field not in items:
                    continue
                anchor_spec = _spec_string(items[field].iloc[anchor])
                for position, row in enumerate(candidates):
                    spec_total[position] += similarity(anchor_spec, _spec_string(items[field].iloc[row]))
                    spec_count[position] += 1
        spec_similarity = np.divide(
            spec_total, spec_count, out=np.full(len(candidates), 0.5), where=spec_count > 0
        )
        return (weights.price * price_similarity
                + weights.specs * spec_similarity
                + weights.brand * brand_similarity)

    # ---------- Upselling (3.5.6 a) ----------

    def upsell(self, product_id: int, user_id: int | None = None, n: int = 4,
               max_price_delta: float | None = None) -> list[Recommendation]:
        """
        Bản cao hơn phải có thông số chứng minh được cải thiện; giá và hãng không phải căn cứ nâng cấp.
        Laptop cần CPU/GPU có thể so sánh được. Khi thiếu hoặc không so sánh được dữ liệu, không gợi ý.
        """
        m = self.model
        if product_id not in m.index:
            return []
        i = m.index[product_id]
        items = m.items
        price = items["price"].to_numpy(float)
        price_delta = config.UPSELL_DELTA if max_price_delta is None else max_price_delta
        if not np.isfinite(price_delta) or price_delta < 0:
            raise ValueError("Upsell max price delta must be finite and non-negative.")
        same_category = items["category_id"].to_numpy() == items["category_id"].iloc[i]
        in_range = (price > price[i]) & (price <= price[i] * (1 + price_delta))
        mask = m.valid & same_category & in_range
        mask[i] = False

        raw = items[[f + "_raw" for f in ("ram_gb", "storage_gb", "camera_mp")]].to_numpy(float)
        is_laptop = str(items["category"].iloc[i]).strip().casefold() == "laptop"
        if is_laptop and not {"cpu_specs", "gpu_specs"}.issubset(items.columns):
            return []
        for row in np.flatnonzero(mask):
            improved = False
            comparable = True
            for anchor_value, candidate_value in zip(raw[i], raw[row]):
                if pd.isna(anchor_value) or pd.isna(candidate_value):
                    if pd.isna(anchor_value) != pd.isna(candidate_value):
                        comparable = False
                        break
                    continue
                if candidate_value < anchor_value:
                    comparable = False
                    break
                improved |= candidate_value > anchor_value

            if comparable and is_laptop:
                for field, compare in (("cpu_specs", _compare_cpu_specs), ("gpu_specs", _compare_gpu_specs)):
                    anchor_spec = _spec_string(items[field].iloc[i])
                    candidate_spec = _spec_string(items[field].iloc[row])
                    comparison = compare(anchor_spec, candidate_spec)
                    if comparison is None or comparison < 0:
                        comparable = False
                        break
                    improved |= comparison > 0
            if not comparable or not improved:
                mask[row] = False

        candidates = self._same_accessory_kind(i, np.flatnonzero(mask))
        if candidates.size == 0:
            return []
        score = self._personal_or_similar(user_id, i, candidates)
        order = self._rank(candidates, score)[:n]
        return [Recommendation(items.index[candidates[p]], score[p], self._reason_upsell(candidates[p], i))
                for p in order]

    # ---------- Cross-selling (3.5.6 b) ----------

    def cross_sell(self, product_id: int, user_id: int | None = None, n: int = 4,
                   legacy_scoring: LegacyCrossSellScoring | None = None) -> list[Recommendation]:
        """Rank compatible accessories by declared rules, then association confidence and lift."""
        if legacy_scoring is None:
            return self._cross_sell_association_rules(product_id, user_id, n)
        return self._cross_sell_legacy(product_id, user_id, n, legacy_scoring)

    def _cross_sell_association_rules(self, product_id: int, user_id: int | None,
                                      n: int) -> list[Recommendation]:
        m = self.model
        if product_id not in m.index:
            return []
        relevance: dict[int, tuple[int, float, float, str]] = {}

        def add(product: int, source_priority: int, confidence: float, lift: float, reason: str) -> None:
            evidence = (source_priority, confidence, lift, reason)
            if evidence[:3] > relevance.get(product, (0, 0.0, 0.0, ""))[:3]:
                relevance[product] = evidence

        rel = m.relations
        declared = rel[(rel["product_id"] == product_id) & rel["relation_type"].isin(data.CROSS_SELL_RELATIONS)]
        for row in declared.itertuples():
            add(int(row.related_product_id), 3, float(row.strength), 0.0, ACCESSORY_REASON)
        for j, confidence, lift in m.co_purchase.get(product_id, []):
            add(j, 2, confidence, lift, "Thường được mua cùng sản phẩm này")
        anchor_row = m.index[product_id]
        anchor_is_accessory = (
            "category" in m.items and m.items["category"].iloc[anchor_row] == ACCESSORY_CATEGORY
        )
        for j, confidence, lift in getattr(m, "co_buyers", {}).get(product_id, []):
            if (anchor_is_accessory and j in m.index
                    and m.items["category"].iloc[m.index[j]] != ACCESSORY_CATEGORY):
                continue
            add(j, 1, confidence, lift, "Khách mua sản phẩm này cũng mua")

        pairs = [(m.index[j], confidence, source, lift, reason)
                 for j, (source, confidence, lift, reason) in relevance.items()
                 if j in m.index and m.valid[m.index[j]]
                 and self._fits(m.index[product_id], m.index[j])]
        if not pairs:
            return []
        candidates = np.array([p[0] for p in pairs])
        source_priority = np.array([p[2] for p in pairs], dtype=float)
        confidence = np.zeros(len(m.items))
        lift = np.zeros(len(m.items))
        for row, pair in zip(candidates, pairs):
            confidence[row] = pair[1]
            lift[row] = pair[3]
        personal = self._personal_or_similar(user_id, None, candidates)
        personal_prior = np.zeros(len(m.items))
        if personal is not None:
            personal_prior[candidates] = personal
        order = self._rank(
            candidates, source_priority,
            prior=(confidence, lift, personal_prior, m.popularity),
        )[:n]
        return [Recommendation(m.items.index[candidates[p]], pairs[p][1], pairs[p][4]) for p in order]

    def _cross_sell_legacy(self, product_id: int, user_id: int | None, n: int,
                           scoring: LegacyCrossSellScoring) -> list[Recommendation]:
        """Previous hand-weighted score, available only for offline comparison."""
        m = self.model
        if product_id not in m.index:
            return []
        relevance: dict[int, tuple[float, str]] = {}
        rel = m.relations
        declared = rel[(rel["product_id"] == product_id) & rel["relation_type"].isin(data.CROSS_SELL_RELATIONS)]
        for row in declared.itertuples():
            relevance[int(row.related_product_id)] = (
                float(row.strength) * scoring.declared_relation_weight, ACCESSORY_REASON
            )
        for j, confidence, lift in m.co_purchase.get(product_id, []):
            lift_score = np.clip(np.log1p(max(lift, 1.0)) / np.log(scoring.lift_scale), 0, 1)
            score = (scoring.co_purchase_base + scoring.confidence_weight * confidence
                     + scoring.lift_weight * lift_score)
            if score > relevance.get(j, (0, ""))[0]:
                relevance[j] = (score, "Thường được mua cùng sản phẩm này")
        anchor_row = m.index[product_id]
        anchor_is_accessory = (
            "category" in m.items and m.items["category"].iloc[anchor_row] == ACCESSORY_CATEGORY
        )
        for j, confidence, lift in getattr(m, "co_buyers", {}).get(product_id, []):
            if (anchor_is_accessory and j in m.index
                    and m.items["category"].iloc[m.index[j]] != ACCESSORY_CATEGORY):
                continue
            lift_score = np.clip(np.log1p(max(lift, 1.0)) / np.log(scoring.lift_scale), 0, 1)
            score = (scoring.co_buyer_base + scoring.confidence_weight * confidence
                     + scoring.lift_weight * lift_score)
            if score > relevance.get(j, (0, ""))[0]:
                relevance[j] = (score, "Khách mua sản phẩm này cũng mua")

        pairs = [(m.index[j], score, why) for j, (score, why) in relevance.items()
                 if j in m.index and m.valid[m.index[j]] and self._fits(m.index[product_id], m.index[j])]
        if not pairs:
            return []
        candidates = np.array([pair[0] for pair in pairs])
        related = np.array([pair[1] for pair in pairs])
        personal = self._personal_or_similar(user_id, None, candidates)
        score = (related if personal is None else
                 (1 - scoring.personal_weight) * related + scoring.personal_weight * personal)
        order = self._rank(candidates, score)[:n]
        return [Recommendation(m.items.index[candidates[p]], score[p], pairs[p][2]) for p in order]

    def _same_accessory_kind(self, anchor_row: int, candidates: np.ndarray) -> np.ndarray:
        """Phụ kiện chỉ so với phụ kiện cùng loại (sạc với sạc, tai nghe với tai nghe; compat.accessory_kind), ốp lưng
        và kính cường lực còn phải cùng đời máy. Danh mục Phụ kiện gồm nhiều loại hàng khác hẳn nhau, nên trước
        11/11/2026 "Tương tự" của camera IP là chuột, tai nghe, balo (77% gợi ý khác loại). Sản phẩm khác: giữ nguyên."""
        items = self.model.items
        if items["category"].iloc[anchor_row] != ACCESSORY_CATEGORY:
            return candidates
        names = items["name"]
        anchor = names.iloc[anchor_row]
        kind = accessory_kind(anchor)
        model = phone_model(anchor) if MODEL_SPECIFIC.search(anchor) else None
        return np.array([j for j in candidates if accessory_kind(names.iloc[j]) == kind
                         and (model is None or phone_model(names.iloc[j]) == model)], dtype=int)

    def _fits(self, anchor_row: int, other_row: int) -> bool:
        """Gợi ý từ luật mua chung cũng phải vừa máy (luật Apple, đúng đời máy, cổng sạc...) như quan hệ khai báo;
        thiết bị gợi ý thiết bị khác chỉ khi cùng hãng (compat.compatible). Đang xem phụ kiện mà gợi ý máy thì xét
        theo chiều máy → phụ kiện: tai nghe → điện thoại được, camera IP / máy chiếu → điện thoại thì không (trước
        11/11/2026 chiều này không được lọc, dữ liệu mô phỏng cho ra "camera IP mua kèm iPhone 18 Pro")."""
        items = self.model.items
        device, accessory = items.iloc[anchor_row], items.iloc[other_row]
        if device.get("category") == ACCESSORY_CATEGORY and accessory.get("category") != ACCESSORY_CATEGORY:
            device, accessory = accessory, device
        screen = device.get("screen_inch_raw")          # thông số gốc như build_relations, không điền trung vị
        return compatible(str(device.get("name", "")), str(device.get("category", "")), str(device.get("brand", "")),
                          str(accessory.get("name", "")), str(accessory.get("category", "")),
                          f"{screen} inch" if pd.notna(screen) else None, str(accessory.get("brand", "")))

    def _personal_or_similar(self, user_id, anchor_row, candidates):
        """Score_Hybrid(u, j) khi người dùng có dữ liệu, ngược lại độ tương đồng CBF với sản phẩm đang xem."""
        m = self.model
        state = self._user_state(user_id)
        if state is not None:
            cbf, cf = self._cbf_cf(state)
            return self._hybrid(cbf, cf, candidates, config.ALPHA if cf is not None else 1.0)[0]
        if anchor_row is None:
            return None
        return m.vectors[candidates] @ m.vectors[anchor_row]

    # ---------- lý do đề xuất (lưu vào recommendations.reason) ----------

    def _reason_personal(self, row, rows, r, from_cf) -> str:
        m = self.model
        if from_cf:
            # sản phẩm đã tương tác có vector ALS gần nhất: "khách quan tâm X cũng quan tâm sản phẩm này"
            factors = m.item_factors[rows]
            norms = np.linalg.norm(factors, axis=1) * (np.linalg.norm(m.item_factors[row]) or 1)
            if np.any(norms > 0):
                closeness = (factors @ m.item_factors[row]) / np.where(norms > 0, norms, 1)
                nearest = rows[np.lexsort((-r, -np.round(closeness, 6)))[0]]
                return "Khách quan tâm " + str(m.items["name"].iloc[nearest]) + " cũng quan tâm sản phẩm này"
            return "Khách hàng có sở thích giống bạn cũng quan tâm"
        # sản phẩm đã tương tác giống nhất (bằng nhau thì lấy cái được quan tâm nhiều hơn)
        nearest = rows[np.lexsort((-r, -np.round(m.vectors[rows] @ m.vectors[row], 6)))[0]]
        return "Tương tự " + str(m.items["name"].iloc[nearest]) + " bạn đã quan tâm"   # đã xem, thích, thêm giỏ hoặc mua

    def _reason_similar(self, row, anchor) -> str:
        items = self.model.items
        similar_specs = []
        category_rows = items["category_id"].to_numpy() == items["category_id"].iloc[anchor]
        for feature, label in (
            ("ram_gb", "RAM"),
            ("storage_gb", "bộ nhớ"),
            ("screen_inch", "màn hình"),
            ("camera_mp", "camera"),
        ):
            raw_column = f"{feature}_raw"
            if raw_column not in items:
                continue
            anchor_value, row_value = items[raw_column].iloc[anchor], items[raw_column].iloc[row]
            if pd.isna(anchor_value) or pd.isna(row_value):
                continue
            raw = items[raw_column].to_numpy(float)
            closeness = _numeric_closeness(
                np.array([row_value]), anchor_value, raw[category_rows]
            )[0]
            if closeness >= 0.75:
                similar_specs.append(label)
        if str(items["category"].iloc[anchor]).strip().casefold() == "laptop":
            for field, label, similarity in (
                ("cpu_specs", "CPU", _similarity_cpu_specs),
                ("gpu_specs", "GPU", _similarity_gpu_specs),
            ):
                if field in items and similarity(
                    _spec_string(items[field].iloc[anchor]), _spec_string(items[field].iloc[row])
                ) >= 0.75:
                    similar_specs.append(label)

        if similar_specs:
            reason = "Thông số tương đồng: " + ", ".join(similar_specs)
        else:
            reason = "Sản phẩm gần nhất trong cùng danh mục"
        brand = _spec_string(items["brand"].iloc[row])
        anchor_brand = _spec_string(items["brand"].iloc[anchor])
        if brand.casefold() == anchor_brand.casefold() and brand.strip().casefold() not in {"", "unknown"}:
            reason += f" · cùng hãng {brand}"
        if abs(items["price_norm"].iloc[row] - items["price_norm"].iloc[anchor]) <= 0.25:
            reason += " · tầm giá gần nhau"
        return reason

    def _reason_upsell(self, row, anchor) -> str:
        items = self.model.items
        better = []
        for feature, label in (("ram_gb", "RAM"), ("storage_gb", "bộ nhớ"), ("camera_mp", "camera")):
            a, b = items[feature + "_raw"].iloc[anchor], items[feature + "_raw"].iloc[row]
            if pd.notna(a) and pd.notna(b) and b > a:
                better.append(f"{label} {b:g}{'MP' if feature == 'camera_mp' else 'GB'}")
        for field, compare, label in (
            ("cpu_specs", _compare_cpu_specs, "CPU"),
            ("gpu_specs", _compare_gpu_specs, "GPU"),
        ):
            if field not in items:
                continue
            a, b = _spec_string(items[field].iloc[anchor]), _spec_string(items[field].iloc[row])
            if compare(a, b) == 1:
                model = re.search(
                    r"\b(?:apple\s+)?(?:[am]\s*\d+\s*(?:pro|max|ultra)?|(?:rtx|gtx)\s*\d{4}\s*(?:ti|super)?)\b",
                    _normalize_spec_text(b),
                )
                if model:
                    model_name = " ".join(
                        part.upper() if part in {"rtx", "gtx"} else part.capitalize()
                        for part in model.group(0).split()
                    )
                    better.append(f"{label} {model_name}")
        extra = f"{items['price'].iloc[row] - items['price'].iloc[anchor]:,.0f}".replace(",", ".")
        text = "Nâng cấp " + ", ".join(better) if better else "Phiên bản cao cấp hơn"
        return f"{text}, chỉ thêm {extra}đ"


recommender = Recommender()
